"""Job: ¿ya quedó timbrado en el SAT el Complemento de Pago que se mandó a EGRID?
(petición del usuario, 2026-12-16 — mismo mecanismo que `consultar_estatus_timbrado.py`
para `FacturaCliente`, ver ADR-302 "Corrección posterior 2026-12-16").

Candidatas: `ComplementoPago.estatus_complemento_pago == 'enviado_a_timbrado'` — ya se le
mandó el envío (`ComplementoPagoService.timbrar_via_egrid`), falta confirmar. Consulta
`searching`/`GetInfoCFDI` con el `folioInterno`/`rfc_emisor` de
`ComplementoPagoService.identificador_egrid()`; si ya trae folio fiscal, llama a
`ComplementoPagoService.timbrar()` **tal cual existe** — sin duplicar esa lógica aquí.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth.identity import Area, CurrentUser
from app.core.integraciones_log import registrar_error_integracion
from app.integrations.egrid import get_timbrado_egrid
from app.jobs.consultar_estatus_timbrado import (
    _guardar_documento_descargado,
    _usuario_sistema_id,
)
from app.jobs.resultado import ResultadoJob
from app.modules.cobranza.cobranza_factura import (
    ComplementoPago,
    ComplementoPagoRepository,
    ComplementoPagoService,
    EstatusComplementoPago,
    TimbrarComplementoPagoIn,
)

NOMBRE = "consultar_estatus_timbrado_complemento_pago"

#: Mismo prefijo que `app/modules/cobranza/adjuntos.py`
#: (`TipoAdjuntoCobranza.COMPLEMENTO_PAGO_XML`/`_PDF`) — NO el de Factura. Bug real
#: corregido (2026-12-16, reportado por el usuario con captura): guardar bajo el
#: prefijo de Factura hacía que `GET /cobranza/adjuntos` rechazara la descarga con 404
#: (cada router de adjuntos, `app/shared/adjuntos_router.py`, solo sirve sus propios
#: prefijos).
_PREFIJO_XML_COMPLEMENTO = "cobranza/pagos/complemento/xml/"
_PREFIJO_PDF_COMPLEMENTO = "cobranza/pagos/complemento/pdf/"

#: Mismo "usuario sistema" que usa `consultar_estatus_timbrado.py` (admin sembrado
#: desde F0-04) — no hace falta sembrar uno nuevo solo para esto.
USUARIO_SISTEMA = CurrentUser(username="dev.admin", area=Area.ADMIN)


def ejecutar(db: Session) -> ResultadoJob:
    resultado = ResultadoJob()
    servicio = ComplementoPagoService(ComplementoPagoRepository(db, ComplementoPago))
    candidatas = db.scalars(
        select(ComplementoPago).where(
            ComplementoPago.estatus_complemento_pago
            == EstatusComplementoPago.ENVIADO_A_TIMBRADO.value,
            # Un Complemento `enviado_a_timbrado` por el flujo MANUAL (check apagado)
            # nunca se mandó a `sending` — consultarlo en EGRID estaría mal. Su folio
            # se captura a mano con "Registrar respuesta del timbrado", como siempre.
            ComplementoPago.timbrado_via_egrid.is_(True),
        )
    ).all()

    for complemento in candidatas:
        identificador = str(complemento.complemento_pago_id)
        try:
            folio_interno, rfc_emisor = servicio.identificador_egrid(
                complemento.pago_cliente_id
            )
            identificador = folio_interno
            consulta = get_timbrado_egrid().consultar(folio_interno, rfc_emisor)
            if not consulta.ok:
                # Mismo bug/fix que `consultar_estatus_timbrado.py` (petición del
                # usuario, 2026-12-20): un error técnico/de red debe quedar visible en
                # el propio Complemento de Pago, no solo en la bitácora del job.
                complemento.ultimo_error_timbrado = consulta.motivo
                registrar_error_integracion(
                    db=db,
                    operacion="consultar",
                    entidad_tipo="complemento_pago",
                    entidad_id=complemento.complemento_pago_id,
                    documento=folio_interno,
                    mensaje=consulta.motivo or "Rechazado por EGRID, sin más detalle.",
                    origen="job",
                    job_nombre=NOMBRE,
                    usuario_id=_usuario_sistema_id(db),
                )
                db.commit()
                resultado.fallidos += 1
                resultado.errores.append(f"{folio_interno}: {consulta.motivo}")
                continue
            if not consulta.uuid or consulta.estatus != "OK":
                # Mismo criterio que `consultar_estatus_timbrado.py` (petición del
                # usuario, 2026-12-17): rechazo LÓGICO real (EGRID contestó con un
                # estatus/msgError distinto de "OK") vs. "todavía pendiente, sin más
                # info" — si trae mensaje, se guarda en `ultimo_error_timbrado` tal
                # cual, sin cambiar el estado ni contar como "fallido" del job.
                if consulta.msg_error:
                    complemento.ultimo_error_timbrado = (
                        f"{consulta.estatus}: {consulta.msg_error}"
                        if consulta.estatus
                        else consulta.msg_error
                    )
                    db.commit()
                continue

            # Descarga del XML/PDF: "mejor esfuerzo", mismo criterio que la Factura —
            # si falla, el timbrado sigue adelante (campos en None, cargables a mano
            # después); el folio fiscal ya se confirmó arriba y no debe bloquearse.
            xml_path: str | None = None
            pdf_path: str | None = None
            try:
                documento = get_timbrado_egrid().obtener_documento(
                    consulta.uuid, obtener_pdf=True, obtener_xml=True
                )
                if documento.ok:
                    xml_path, pdf_path = _guardar_documento_descargado(
                        numero_factura=folio_interno,
                        xml_bytes=documento.xml_bytes,
                        pdf_bytes=documento.pdf_bytes,
                        prefijo_xml=_PREFIJO_XML_COMPLEMENTO,
                        prefijo_pdf=_PREFIJO_PDF_COMPLEMENTO,
                    )
            except Exception:  # noqa: BLE001 — mejor esfuerzo, ver comentario arriba.
                pass

            servicio.timbrar(
                complemento.pago_cliente_id,
                TimbrarComplementoPagoIn(
                    folio_fiscal_sat=consulta.uuid,
                    fecha_timbrado=date.today(),
                    serie_timbrado=None,
                    xml_path=xml_path,
                    pdf_path=pdf_path,
                ),
                USUARIO_SISTEMA,
            )
            resultado.procesados += 1
        except Exception as exc:  # noqa: BLE001 — un complemento con problemas no debe
            # tumbar el resto del lote; cada uno tiene su propio commit/rollback.
            db.rollback()
            resultado.fallidos += 1
            resultado.errores.append(f"{identificador}: {exc}")

    return resultado

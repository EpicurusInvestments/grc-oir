"""Job: ¿ya quedó timbrada en el SAT la factura que se mandó a EGRID? (petición del
usuario, 2026-12-05).

Candidatas: `FacturaCliente.estado_facturacion == 'enviada_a_timbrado'` — ya se le
mandó el envío (`FacturaClienteService.timbrar_via_egrid`), falta confirmar.
Consulta `searching`/`GetInfoCFDI`; si ya trae folio fiscal, llama a
`FacturaClienteService.timbrar()` **tal cual existe** — mismo handoff completo
F1/F3/NC que usa el registro manual, sin duplicar esa lógica aquí.
"""

from __future__ import annotations

import uuid as uuid_mod
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth.identity import Area, CurrentUser
from app.core.errors import NotFoundError
from app.core.integraciones_log import registrar_error_integracion
from app.integrations.almacenamiento import get_almacenamiento
from app.integrations.egrid import get_timbrado_egrid
from app.jobs.resultado import ResultadoJob
from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora
from app.modules.facturacion.factura_cliente import (
    EstadoFacturacion,
    FacturaCliente,
    FacturaClienteRepository,
    FacturaClienteService,
    TimbrarIn,
)
from app.modules.usuarios.lookup import resolver_usuario_id

#: Mismo prefijo que usa la subida manual de "Registrar respuesta del timbrado"
#: (`app/modules/facturacion/adjuntos.py`, `TipoAdjuntoFacturacion.CFDI_XML`/`_PDF`) —
#: para que el XML/PDF que guarda este job se vea y descargue exactamente igual que
#: uno cargado a mano.
_PREFIJO_XML = "facturacion/cfdi/xml/"
_PREFIJO_PDF = "facturacion/cfdi/pdf/"


def _guardar_documento_descargado(
    *,
    numero_factura: str,
    xml_bytes: bytes | None,
    pdf_bytes: bytes | None,
    prefijo_xml: str = _PREFIJO_XML,
    prefijo_pdf: str = _PREFIJO_PDF,
) -> tuple[str | None, str | None]:
    """Guarda el XML/PDF que EGRID regresó (si los regresó) y devuelve sus claves de
    almacenamiento (`xml_path`/`pdf_path` de `TimbrarIn`). `None` en lo que no se haya
    podido descargar — el timbrado ya se confirmó por `searching`, así que esto nunca
    debe tumbarlo; se puede cargar a mano después, igual que hoy.

    `prefijo_xml`/`prefijo_pdf` son parametrizables (default: los de Factura) para que
    `consultar_estatus_timbrado_complemento_pago.py` pueda reusar esta función sin
    duplicarla, pasando el prefijo de `app/modules/cobranza/adjuntos.py`
    (`TipoAdjuntoCobranza.COMPLEMENTO_PAGO_XML`/`_PDF`) — bug real corregido 2026-12-16:
    guardar bajo el prefijo de Factura hacía que el endpoint de adjuntos de Cobranza
    rechazara la descarga con 404 (cada router de adjuntos SOLO sirve sus propios
    prefijos, `app/shared/adjuntos_router.py`)."""
    almacenamiento = get_almacenamiento()
    xml_path: str | None = None
    pdf_path: str | None = None
    if xml_bytes:
        xml_path = almacenamiento.subir(
            prefijo=prefijo_xml,
            nombre_archivo=f"{uuid_mod.uuid4().hex}_{numero_factura}.xml",
            contenido=xml_bytes,
            content_type="application/xml",
        )
    if pdf_bytes:
        pdf_path = almacenamiento.subir(
            prefijo=prefijo_pdf,
            nombre_archivo=f"{uuid_mod.uuid4().hex}_{numero_factura}.pdf",
            contenido=pdf_bytes,
            content_type="application/pdf",
        )
    return xml_path, pdf_path


NOMBRE = "consultar_estatus_timbrado"

#: "Usuario sistema" para el `created_by`/handoff de los registros que crea este job —
#: reutiliza el admin sembrado desde F0-04 (`dev.admin`), mismo criterio que ya usan
#: los scripts de un solo uso (`scripts/seed_qa_cancelaciones.py`): no hace falta
#: sembrar un usuario nuevo solo para esto.
USUARIO_SISTEMA = CurrentUser(username="dev.admin", area=Area.ADMIN)


def _usuario_sistema_id(db: Session) -> uuid_mod.UUID | None:
    """`usuario_id` del "usuario sistema" para la bitácora de errores de integración
    (petición del usuario, 2026-12-20) — "mejor esfuerzo": si el entorno no tiene
    sembrado ese username (algunos fixtures de prueba usan otro), NO debe tumbar el
    registro del error real que SÍ importa (`ultimo_error_timbrado`)."""
    try:
        return resolver_usuario_id(db, USUARIO_SISTEMA.username)
    except NotFoundError:
        return None


def ejecutar(db: Session) -> ResultadoJob:
    resultado = ResultadoJob()
    servicio = FacturaClienteService(FacturaClienteRepository(db, FacturaCliente))
    candidatas = db.scalars(
        select(FacturaCliente).where(
            FacturaCliente.estado_facturacion == EstadoFacturacion.ENVIADA_A_TIMBRADO.value,
            # Check por factura (petición del usuario, 2026-12-13, reusando
            # `facturado_en_sistema_externo` desde 2026-12-15): una factura
            # `enviada_a_timbrado` por el flujo MANUAL nunca se mandó a `sending` —
            # consultarla en EGRID estaría mal. El folio de esas lo captura a mano
            # "Registrar respuesta del timbrado", como siempre.
            FacturaCliente.facturado_en_sistema_externo.is_(False),
        )
    ).all()

    for factura in candidatas:
        try:
            emisor = db.get(EmpresaFacturadora, factura.empresa_facturadora_id)
            consulta = get_timbrado_egrid().consultar(
                factura.numero_factura, emisor.rfc_empresa if emisor else ""
            )
            if not consulta.ok:
                # Bug real detectado en la ronda de pruebas QA (petición del usuario,
                # 2026-12-20): un error técnico/de red al consultar solo quedaba en la
                # bitácora interna del job (`job_ejecucion`, sin pantalla propia) — la
                # factura se quedaba `enviada_a_timbrado` sin ningún aviso visible para
                # el usuario. Se guarda aquí igual que un rechazo de negocio, para que
                # se vea en el banner de la pantalla; el job lo sigue reintentando.
                factura.ultimo_error_timbrado = consulta.motivo
                registrar_error_integracion(
                    db=db,
                    operacion="consultar",
                    entidad_tipo="factura_cliente",
                    entidad_id=factura.factura_id,
                    documento=factura.numero_factura,
                    mensaje=consulta.motivo or "Rechazado por EGRID, sin más detalle.",
                    origen="job",
                    job_nombre=NOMBRE,
                    usuario_id=_usuario_sistema_id(db),
                )
                db.commit()
                resultado.fallidos += 1
                resultado.errores.append(f"{factura.numero_factura}: {consulta.motivo}")
                continue
            if not consulta.uuid or consulta.estatus != "OK":
                # Rechazo LÓGICO real (EGRID contestó, pero con un estatus/msgError
                # que no es "OK") vs. "todavía pendiente, sin más info" (petición del
                # usuario, 2026-12-17): si trae mensaje, se guarda en
                # `ultimo_error_timbrado` para que el usuario lo vea tal cual — el
                # estado NO cambia (sigue `enviada_a_timbrado`), el job lo sigue
                # reintentando; no cuenta como "fallido" del job (la llamada a EGRID
                # sí funcionó, solo que el CFDI todavía no está listo o fue
                # rechazado).
                if consulta.msg_error:
                    factura.ultimo_error_timbrado = (
                        f"{consulta.estatus}: {consulta.msg_error}"
                        if consulta.estatus
                        else consulta.msg_error
                    )
                    db.commit()
                continue

            # Descarga del XML/PDF (petición del usuario, 2026-12-09): "mejor
            # esfuerzo" — si falla (red, almacenamiento), el timbrado sigue adelante
            # igual que antes (campos en None, cargables a mano después); el folio
            # fiscal ya se confirmó arriba y no debe bloquearse por esto.
            xml_path: str | None = None
            pdf_path: str | None = None
            try:
                documento = get_timbrado_egrid().obtener_documento(
                    consulta.uuid, obtener_pdf=True, obtener_xml=True
                )
                if documento.ok:
                    xml_path, pdf_path = _guardar_documento_descargado(
                        numero_factura=factura.numero_factura,
                        xml_bytes=documento.xml_bytes,
                        pdf_bytes=documento.pdf_bytes,
                    )
            except Exception:  # noqa: BLE001 — mejor esfuerzo, ver comentario arriba.
                pass

            servicio.timbrar(
                factura.factura_id,
                TimbrarIn(
                    folio_fiscal_sat=consulta.uuid,
                    fecha_timbrado=date.today(),
                    serie_timbrado=None,
                    xml_path=xml_path,
                    pdf_path=pdf_path,
                ),
                USUARIO_SISTEMA,
            )
            resultado.procesados += 1
        except Exception as exc:  # noqa: BLE001 — una factura con problemas no debe
            # tumbar el resto del lote; cada una tiene su propio commit/rollback.
            db.rollback()
            resultado.fallidos += 1
            resultado.errores.append(f"{factura.numero_factura}: {exc}")

    return resultado

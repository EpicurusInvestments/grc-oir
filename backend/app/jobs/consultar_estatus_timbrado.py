"""Job: ¿ya quedó timbrada en el SAT la factura que se mandó a EGRID? (petición del
usuario, 2026-12-05).

Candidatas: `FacturaCliente.estado_facturacion == 'enviada_a_timbrado'` — ya se le
mandó el envío (`FacturaClienteService.timbrar_via_egrid`), falta confirmar.
Consulta `searching`/`GetInfoCFDI`; si ya trae folio fiscal, llama a
`FacturaClienteService.timbrar()` **tal cual existe** — mismo handoff completo
F1/F3/NC que usa el registro manual, sin duplicar esa lógica aquí.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth.identity import Area, CurrentUser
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

NOMBRE = "consultar_estatus_timbrado"

#: "Usuario sistema" para el `created_by`/handoff de los registros que crea este job —
#: reutiliza el admin sembrado desde F0-04 (`dev.admin`), mismo criterio que ya usan
#: los scripts de un solo uso (`scripts/seed_qa_cancelaciones.py`): no hace falta
#: sembrar un usuario nuevo solo para esto.
USUARIO_SISTEMA = CurrentUser(username="dev.admin", area=Area.ADMIN)


def ejecutar(db: Session) -> ResultadoJob:
    resultado = ResultadoJob()
    servicio = FacturaClienteService(FacturaClienteRepository(db, FacturaCliente))
    candidatas = db.scalars(
        select(FacturaCliente).where(
            FacturaCliente.estado_facturacion == EstadoFacturacion.ENVIADA_A_TIMBRADO.value
        )
    ).all()

    for factura in candidatas:
        try:
            emisor = db.get(EmpresaFacturadora, factura.empresa_facturadora_id)
            consulta = get_timbrado_egrid().consultar(
                factura.numero_factura, emisor.rfc_empresa if emisor else ""
            )
            if not consulta.ok:
                resultado.fallidos += 1
                resultado.errores.append(f"{factura.numero_factura}: {consulta.motivo}")
                continue
            if not consulta.uuid or consulta.estatus != "OK":
                # Todavía no hay folio que registrar — se reintenta en la siguiente
                # corrida, no es un error.
                continue

            servicio.timbrar(
                factura.factura_id,
                TimbrarIn(
                    folio_fiscal_sat=consulta.uuid,
                    fecha_timbrado=date.today(),
                    serie_timbrado=None,
                    xml_path=None,
                    pdf_path=None,
                    facturado_en_sistema_externo=False,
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

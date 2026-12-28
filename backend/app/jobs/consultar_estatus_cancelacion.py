"""Job: ¿ya confirmó el SAT la cancelación que se le pidió a EGRID? (petición del
usuario, 2026-12-05).

Candidatas: `FacturaCliente.estado_facturacion == 'pendiente_cancelado_pac'` — ya se
le pidió la cancelación a EGRID (`FacturaClienteService._cancelar_via_egrid`) y quedó
"en proceso". Consulta `ObtenerEstatus`:
- `estadoSAT == "Cancelado"` → se confirma: dispara la cascada completa
  (`FacturaClienteService._cancelar_efectivo`, el MISMO cuerpo que usa la cancelación
  instantánea, sin duplicar esa lógica aquí).
- `estatusCancelacionSAT == "Solicitud Rechazada"` → el receptor no aceptó: la factura
  regresa al estado de origen (`entregada`/`timbrada`, inferido de
  `fecha_entrega_factura` — mismo criterio que ya usa `revertir_cobro`).
- cualquier otro estatus (p.ej. "En proceso"): no se toca, se reintenta después.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth.identity import Area, CurrentUser
from app.core.integraciones_log import registrar_error_integracion
from app.integrations.egrid import DatosCancelacionCfdi, get_timbrado_egrid
from app.jobs.consultar_estatus_timbrado import _usuario_sistema_id
from app.jobs.resultado import ResultadoJob
from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora
from app.modules.facturacion.factura_cliente import (
    EstadoFacturacion,
    FacturaCliente,
    FacturaClienteRepository,
    FacturaClienteService,
)

NOMBRE = "consultar_estatus_cancelacion"

#: Mismo "usuario sistema" que `consultar_estatus_timbrado.py` — ver ese módulo.
USUARIO_SISTEMA = CurrentUser(username="dev.admin", area=Area.ADMIN)

_MOTIVO_DEFAULT = "Cancelación confirmada por EGRID."


def ejecutar(db: Session) -> ResultadoJob:
    resultado = ResultadoJob()
    servicio = FacturaClienteService(FacturaClienteRepository(db, FacturaCliente))
    candidatas = db.scalars(
        select(FacturaCliente).where(
            FacturaCliente.estado_facturacion
            == EstadoFacturacion.PENDIENTE_CANCELADO_PAC.value
        )
    ).all()

    for factura in candidatas:
        try:
            emisor = db.get(EmpresaFacturadora, factura.empresa_facturadora_id)
            datos = DatosCancelacionCfdi(
                rfc_emisor=emisor.rfc_empresa if emisor else "",
                rfc_receptor=factura.rfc_facturacion,
                total_cfdi=f"{factura.total_factura:.2f}",
                uuid=factura.folio_fiscal_sat or "",
                tipo_de_cancelacion="02",
            )
            consulta = get_timbrado_egrid().consultar_estatus_cancelacion(datos)
            if not consulta.ok:
                # Mismo bug/fix que `consultar_estatus_timbrado.py` (petición del
                # usuario, 2026-12-20): un error técnico/de red debe quedar visible en
                # la propia factura, no solo en la bitácora del job.
                factura.ultimo_error_cancelacion = consulta.motivo
                registrar_error_integracion(
                    db=db,
                    operacion="consultar_estatus_cancelacion",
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

            if consulta.estado_sat == "Cancelado":
                servicio._cancelar_efectivo(
                    factura, USUARIO_SISTEMA, factura.motivo_cancelacion or _MOTIVO_DEFAULT
                )
                resultado.procesados += 1
            elif consulta.estatus_cancelacion_sat == "Solicitud Rechazada":
                factura.estado_facturacion = (
                    EstadoFacturacion.ENTREGADA.value
                    if factura.fecha_entrega_factura
                    else EstadoFacturacion.TIMBRADA.value
                )
                factura.ultimo_error_cancelacion = (
                    "EGRID reporta la solicitud de cancelación rechazada por el receptor."
                )
                db.commit()
                resultado.procesados += 1
            # cualquier otro estatus ("En proceso", etc.): nada que hacer todavía.
        except Exception as exc:  # noqa: BLE001 — una factura con problemas no debe
            # tumbar el resto del lote; cada una tiene su propio commit/rollback.
            db.rollback()
            resultado.fallidos += 1
            resultado.errores.append(f"{factura.numero_factura}: {exc}")

    return resultado

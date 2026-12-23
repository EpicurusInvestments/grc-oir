"""OrdenCliente (F1) — orden de transmisión recibida del anunciante o su agencia.

36 campos de la spec BD v2 ("FASE 1 — Órdenes de Transmisión") + 3 extensiones aditivas
aprobadas:

- **`estatus_orden`** usa el vocabulario de la spec (`recibida ... cancelada`), NO el del
  prototipo HTML aprobado (que usa un vocabulario "v5" distinto, construido para la demo
  de pantallas). El mapeo entre ambos vive en el adaptador del frontend (Tanda 4), no aquí.
- **`porcentaje_comision_*_snap`** (ADR-029): la spec NO los tiene, pero el propio catálogo
  Vendedor describe su `porcentaje_comision_default` como "sobreescribible por orden" — la
  spec contempla el override, solo le faltaba la columna. Se fijan al momento de la venta y
  no cambian si el catálogo cambia después.
- **Campos de cierre** (`odc_cerrada_ref`, `carta_conciliacion_ref`,
  `cierre_sin_odc_cerrada`, `cierre_sin_carta_conciliacion`, `fecha_cierre` — ADR-034): no
  están en la spec. Dos BOOLEAN en vez de un arreglo/JSON de "documentos faltantes" (spec
  BD v2 no usa JSON; F4 necesita reportar sobre esto). Se fijan una sola vez, al cerrar —
  no se recalculan si alguien sube el documento después.
- **`total_dias_campania`, `subtotal`, `iva`, `total`, `anio_venta`, `mes_venta`** son
  Calculado (spec): el SERVICIO los calcula con `Decimal` y los persiste (mismo patrón que
  `TarifaPlaza.tarifa_neta`) — nunca se aceptan del cliente ni se recalculan on-the-fly aquí.

**ADR-100 (petición del usuario) — se elimina el checklist de Vo.Bo.:** existía una
transición previa `recibida → capturada` gateada por un checklist de 10 ítems
(`OrdenClienteVoBoItem`, ADR-033) — un agregado del proyecto, no de la spec BD v2. Ahora
"Orden de Servicio" (nombre en pantalla de OrdenCliente) se guarda y pasa DIRECTO a
`capturada`: no hay checklist, no hay paso intermedio. `recibida` sigue existiendo en el
enum (la spec la define) pero queda **inalcanzable** por el flujo normal — mismo tipo de
hueco ya documentado para `cancelada` (ADR-035).

**ADR-180 (petición del usuario):** editar `fecha_inicio_campania`/`fecha_fin_campania`
en `OrdenClienteUpdate` (el `PUT` normal) ahora exige `motivo_cambio_fecha` (transitorio,
un solo motivo para ambas) y las audita en `LogCambioParametro` — mismo patrón que
`TarifaPlazaUpdate.motivo_cambio` (ADR-099), pero SIN pasar por
`field_permissions.verificar` (bloquearía a Ventas): se audita con
`audit.log_cambio_parametro` directo, igual que las comisiones en el alta.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    Unicode,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core import audit
from app.core.config import settings
from app.core.db import Base, datetime2, fecha_sql, get_db, texto_largo
from app.core.errors import DomainError, NotFoundError, PermissionDeniedError, StateTransitionError
from app.core.security import Area, CurrentUser, requiere_permiso
from app.integrations.almacenamiento import get_almacenamiento
from app.integrations.almacenamiento.documentos import (
    EXTENSIONES_PELIGROSAS,
    content_type_de_extension,
    leer_adjunto_libre,
)
from app.integrations.almacenamiento.port import AlmacenamientoPort
from app.modules.catalogos.agencia import Agencia
from app.modules.catalogos.anunciante import Anunciante, Marca
from app.modules.catalogos.categoria import Categoria
from app.modules.catalogos.contrato import Contrato
from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora
from app.modules.catalogos.vendedor import Vendedor
from app.modules.usuarios.lookup import resolver_usuario_id
from app.shared.base_repository import BaseRepository
from app.shared.base_service import BaseService
from app.shared.schemas import ListParams, Page

CENTAVOS = Decimal("0.01")
IVA_RATE = Decimal(str(settings.iva_rate))
# ADR-261 (corrige un bug real, petición del usuario con captura): `date.today()`
# depende de la zona horaria del SERVIDOR (en el contenedor, UTC) — un usuario en México
# (UTC-6) sigue en "hoy" entre las 18:00 y las 23:59 hora de CDMX mientras el servidor ya
# marca el día siguiente en UTC. Eso rechazaba `fecha_inicio_campania` = "hoy" (hora de
# México) como "fecha pasada" justo en esa ventana — reportado con una orden capturada a
# las 18:43 hora de CDMX (00:43 UTC del día siguiente). Se usa la zona horaria real del
# negocio, no la del proceso.
_ZONA_MEXICO = ZoneInfo("America/Mexico_City")


def _hoy_mexico() -> date:
    return datetime.now(_ZONA_MEXICO).date()

CAMPOS_COMISION: tuple[str, ...] = (
    "porcentaje_comision_vendedor_principal_snap",
    "porcentaje_comision_vendedor_secundario_snap",
    "porcentaje_comision_agencia_snap",
)


# ── Estados (spec BD v2, NO el vocabulario "v5" del prototipo — ver docstring) ──────────
class EstatusOrden(StrEnum):
    RECIBIDA = "recibida"
    CAPTURADA = "capturada"
    EN_TRANSMISION = "en_transmision"
    EN_VERIFICACION = "en_verificacion"
    ORDEN_CERRADA = "orden_cerrada"
    FACTURADA = "facturada"
    COBRADA = "cobrada"
    CANCELADA = "cancelada"


class EstatusPago(StrEnum):
    """Compartido por `estatus_pago_afiliado` y `estatus_pago_agencia` (spec)."""

    PENDIENTE = "pendiente"
    EN_REVISION = "en_revision"
    PAGADO = "pagado"


# Estados "congelados" (equivalente en spec de `FROZEN_STATES` del frontend, Tanda 5):
# una vez aquí, `PUT` rechaza cualquier edición — los % de comisión, específicamente,
# solo se ajustan por `PATCH /clientes/{id}/comisiones` (Dirección/Admin, ver docstring
# del servicio) incluso ANTES de llegar a estos estados.
FROZEN_STATES_OC: frozenset[str] = frozenset(
    {EstatusOrden.ORDEN_CERRADA.value, EstatusOrden.FACTURADA.value, EstatusOrden.COBRADA.value}
)


# ── Modelo ──────────────────────────────────────────────────────────────────────
class OrdenCliente(Base):
    __tablename__ = "orden_cliente"
    __table_args__ = (
        CheckConstraint(
            "estatus_orden IN ('recibida', 'capturada', 'en_transmision', "
            "'en_verificacion', 'orden_cerrada', 'facturada', 'cobrada', 'cancelada')",
            name="ck_orden_cliente_estatus_orden",
        ),
        CheckConstraint(
            "estatus_pago_afiliado IN ('pendiente', 'en_revision', 'pagado')",
            name="ck_orden_cliente_estatus_pago_afiliado",
        ),
        CheckConstraint(
            "estatus_pago_agencia IN ('pendiente', 'en_revision', 'pagado')",
            name="ck_orden_cliente_estatus_pago_agencia",
        ),
        CheckConstraint(
            "fecha_fin_campania >= fecha_inicio_campania",
            name="ck_orden_cliente_fechas_campania",
        ),
        CheckConstraint(
            "porcentaje_comision_vendedor_principal_snap IS NULL OR "
            "(porcentaje_comision_vendedor_principal_snap >= 0 AND "
            "porcentaje_comision_vendedor_principal_snap <= 100)",
            name="ck_orden_cliente_comision_vp_snap",
        ),
        CheckConstraint(
            "porcentaje_comision_vendedor_secundario_snap IS NULL OR "
            "(porcentaje_comision_vendedor_secundario_snap >= 0 AND "
            "porcentaje_comision_vendedor_secundario_snap <= 100)",
            name="ck_orden_cliente_comision_vs_snap",
        ),
        CheckConstraint(
            "porcentaje_comision_agencia_snap IS NULL OR "
            "(porcentaje_comision_agencia_snap >= 0 AND porcentaje_comision_agencia_snap <= 100)",
            name="ck_orden_cliente_comision_ag_snap",
        ),
        # Auditoría de migración a RDS (F1, Tanda 4): faltaban CHECK sobre montos y
        # cantidades — inconsistente con `orden_estacion_dia` (spots_* >= 0) y
        # `orden_estacion` (rango del %) en la MISMA migración. Sistema financiero: nada
        # impedía un precio_unitario negativo ni un total en cero/negativo.
        CheckConstraint("precio_unitario >= 0", name="ck_orden_cliente_precio_unitario"),
        # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): `total_spots`
        # (y el resto de los montos de abajo) ya NO se capturan aquí — son un ROLLUP de
        # las OrdenEstacion hijas (ver `recalcular_rollup_oc`). Una OC recién creada, sin
        # ninguna OE todavía, legítimamente tiene total_spots=0 — el CHECK se relaja de
        # `> 0` a `>= 0`.
        CheckConstraint("total_spots >= 0", name="ck_orden_cliente_total_spots"),
        # Extensión aditiva: spots bonificables (ADR-067) — se siguen transmitiendo y
        # asignando a estaciones igual que cualquier spot (no tocan `total_spots` ni
        # `OrdenEstacion`); solo dejan de cobrarse al cliente. No pueden ser más que el
        # total de spots de la orden.
        CheckConstraint(
            "cantidad_spots_bonificables >= 0", name="ck_orden_cliente_spots_bonificables"
        ),
        CheckConstraint(
            "cantidad_spots_bonificables <= total_spots",
            name="ck_orden_cliente_spots_bonificables_no_excede",
        ),
        CheckConstraint(
            "subtotal_spots_bonificables >= 0", name="ck_orden_cliente_subtotal_bonificables"
        ),
        CheckConstraint("subtotal >= 0", name="ck_orden_cliente_subtotal"),
        CheckConstraint("iva >= 0", name="ck_orden_cliente_iva"),
        CheckConstraint("total >= 0", name="ck_orden_cliente_total"),
        CheckConstraint("total_dias_campania >= 1", name="ck_orden_cliente_total_dias_campania"),
        CheckConstraint("mes_venta >= 1 AND mes_venta <= 12", name="ck_orden_cliente_mes_venta"),
    )

    orden_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    folio_orden: Mapped[str] = mapped_column(Unicode(20), unique=True, index=True)
    numero_orden_cliente: Mapped[str] = mapped_column(Unicode(50))
    fecha_venta: Mapped[date] = mapped_column(fecha_sql())
    # Calculado (spec) — persistido por el servicio, no por SQL Server/SQLite.
    anio_venta: Mapped[int] = mapped_column()
    mes_venta: Mapped[int] = mapped_column()

    empresa_facturadora_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "empresa_facturadora.empresa_facturadora_id",
            name="fk_orden_cliente_empresa_facturadora",
            ondelete="NO ACTION",
        ),
        index=True,
    )
    vendedor_principal_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "vendedor.vendedor_id", name="fk_orden_cliente_vendedor_principal", ondelete="NO ACTION"
        ),
        index=True,
    )
    vendedor_secundario_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "vendedor.vendedor_id",
            name="fk_orden_cliente_vendedor_secundario",
            ondelete="NO ACTION",
        ),
        default=None,
    )
    anunciante_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "anunciante.anunciante_id", name="fk_orden_cliente_anunciante", ondelete="NO ACTION"
        ),
        index=True,
    )
    # Filtro real de `OrdenClienteRepository._apply_filters` (agencia_id/contrato_id) —
    # indexados por eso, no por integridad referencial (aquí no hay DELETE físico).
    agencia_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agencia.agencia_id", name="fk_orden_cliente_agencia", ondelete="NO ACTION"),
        default=None,
        index=True,
    )
    contrato_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contrato.contrato_id", name="fk_orden_cliente_contrato", ondelete="NO ACTION"),
        default=None,
        index=True,
    )
    marca_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("marca.marca_id", name="fk_orden_cliente_marca", ondelete="NO ACTION"),
        default=None,
    )
    categoria_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "categoria.categoria_id", name="fk_orden_cliente_categoria", ondelete="NO ACTION"
        ),
        default=None,
    )

    producto: Mapped[str | None] = mapped_column(Unicode(200), default=None)
    direccion_facturacion: Mapped[str | None] = mapped_column(texto_largo(), default=None)
    facturacion_directa_cliente: Mapped[bool] = mapped_column(default=False)
    afiliado_factura_directo_al_cliente: Mapped[bool] = mapped_column(default=False)

    fecha_inicio_campania: Mapped[date] = mapped_column(fecha_sql())
    fecha_fin_campania: Mapped[date] = mapped_column(fecha_sql())
    # Calculado (spec): = DATEDIFF(fin, inicio) + 1. Persistido por el servicio.
    total_dias_campania: Mapped[int] = mapped_column()

    # ADR-167 (petición del usuario): texto libre y OPCIONAL (antes CHECK NOT NULL
    # `20s|30s|60s`) — se capturan eligiendo del catálogo `DuracionSpotCatalogo`
    # ("Producto Duración", F0-06), igual que Tarifa (ADR-166), pero aquí SÍ se permite
    # dejarlos sin capturar (p.ej. Mención, cuyo catálogo solo tiene "sin resultado").
    producto_tarifa: Mapped[str | None] = mapped_column(Unicode(60), default=None)
    duracion_spot: Mapped[str | None] = mapped_column(Unicode(60), default=None)
    # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): `precio_unitario`
    # deja de capturarse — la tarifa de venta ahora es por estación
    # (`OrdenEstacion.precio_unitario_cliente`). Esta columna queda CONGELADA en 0 al
    # crear la orden (ya no hay un solo precio que tenga sentido mostrar aquí); nada la
    # vuelve a tocar después.
    precio_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # CALCULADO — rollup de `OrdenEstacion` hijas no canceladas (antes se capturaba
    # aquí; ver `recalcular_rollup_oc`, llamado desde `OrdenEstacionService` tras
    # alta/edición de cualquier OE de esta orden).
    total_spots: Mapped[int] = mapped_column()
    # CALCULADO — rollup de `OrdenEstacion.cantidad_spots_bonificables_cliente`.
    # `subtotal_spots_bonificables` = rollup de (bonificables_cliente * precio_unitario_
    # cliente) por OE. Ambos nunca los captura el cliente, los persiste el servicio.
    cantidad_spots_bonificables: Mapped[int] = mapped_column(default=0)
    subtotal_spots_bonificables: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0")
    )
    # CALCULADOS — rollup de `OrdenEstacion.subtotal_venta/iva_venta/total_venta` de las
    # OE no canceladas de esta orden. Persistidos por el servicio, nunca aceptados del
    # cliente.
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    iva: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))

    # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): el combo
    # "Observación predefinida" (`observaciones_predefinidas`) desaparece — era texto
    # libre sin catálogo real detrás (ver docstring de ADR en el módulo), no aportaba
    # nada que `notas_facturacion` no cubra. `observaciones_libres` se renombra a
    # `notas_facturacion`: cambia de propósito (deja de ser una nota interna de la orden
    # y pasa a ser la nota que ve Facturación al preparar el CFDI) y de pantalla (se
    # captura en el Cierre, no en la captura/edición normal de la orden).
    notas_facturacion: Mapped[str | None] = mapped_column(texto_largo(), default=None)

    # Indexado: filtro real de `OrdenClienteRepository._apply_filters` (pantallas de lista).
    estatus_orden: Mapped[str] = mapped_column(
        Unicode(20), default=EstatusOrden.RECIBIDA.value, index=True
    )
    estatus_pago_afiliado: Mapped[str] = mapped_column(
        Unicode(20), default=EstatusPago.PENDIENTE.value
    )
    estatus_pago_agencia: Mapped[str] = mapped_column(
        Unicode(20), default=EstatusPago.PENDIENTE.value
    )

    archivo_orden_original_path: Mapped[str | None] = mapped_column(Unicode(500), default=None)

    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("usuario.usuario_id", name="fk_orden_cliente_created_by", ondelete="NO ACTION")
    )
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)
    updated_at: Mapped[datetime | None] = mapped_column(
        datetime2(), default=None, onupdate=datetime.now
    )

    # ── Extensión aditiva: comisiones snapshot (ADR-029) ──────────────────────────
    porcentaje_comision_vendedor_principal_snap: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), default=None
    )
    porcentaje_comision_vendedor_secundario_snap: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), default=None
    )
    porcentaje_comision_agencia_snap: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), default=None
    )

    # ── Extensión aditiva: campos de cierre (ADR-034) ─────────────────────────────
    odc_cerrada_ref: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    carta_conciliacion_ref: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    # Snapshot de lo que faltaba AL MOMENTO del cierre (no se recalcula si se sube después).
    cierre_sin_odc_cerrada: Mapped[bool] = mapped_column(default=False)
    cierre_sin_carta_conciliacion: Mapped[bool] = mapped_column(default=False)
    fecha_cierre: Mapped[date | None] = mapped_column(fecha_sql(), default=None)
    # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): checkbox del
    # Cierre — si la factura se emite "por conducto de" la agencia de esta orden.
    # Facturación lee esta bandera para agregar la nota correspondiente en
    # `observaciones_adicionales` de la FacturaCliente; aquí solo se persiste la
    # decisión capturada en el Cierre, no se construye ningún texto.
    facturacion_por_conducto_agencia: Mapped[bool] = mapped_column(default=False)


# ── Documentos adicionales del Cierre (petición del usuario, 2026-12-21) ───────────────
class OrdenClienteDocumento(Base):
    """Archivo adicional subido en el Cierre de la orden (cualquier formato salvo
    ejecutables/scripts, mismo criterio que "Material a Transmitir" —
    `leer_adjunto_libre`/`EXTENSIONES_PELIGROSAS`). Lista plana (sin concepto de
    "default" ni orden de reproducción, a diferencia de `OrdenEstacionAudio`): altas/bajas
    van por endpoints dedicados (`POST`/`GET`/`DELETE /clientes/{id}/documentos`), no por
    `cerrar()`/`update()` — igual criterio que `OrdenEstacionEvidencia`."""

    __tablename__ = "orden_cliente_documento"

    orden_cliente_documento_id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid4
    )
    orden_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "orden_cliente.orden_id",
            name="fk_orden_cliente_documento_orden_cliente",
            ondelete="NO ACTION",
        ),
        index=True,
    )
    ref: Mapped[str] = mapped_column(Unicode(500))
    nombre_archivo: Mapped[str] = mapped_column(Unicode(150))
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)


# ── Schemas de lectura (Tanda 3 — API de lectura; Create/Update llegan en Tanda 5) ────
class OrdenClienteRead(BaseModel):
    """Espejo de las columnas reales de `OrdenCliente` (sin `CatalogoReadBase`: esta
    entidad no tiene `activo`, usa la máquina de estados `estatus_orden`)."""

    model_config = ConfigDict(from_attributes=True)

    orden_id: uuid.UUID
    folio_orden: str
    numero_orden_cliente: str
    fecha_venta: date
    anio_venta: int
    mes_venta: int
    empresa_facturadora_id: uuid.UUID
    vendedor_principal_id: uuid.UUID
    vendedor_secundario_id: uuid.UUID | None = None
    anunciante_id: uuid.UUID
    agencia_id: uuid.UUID | None = None
    contrato_id: uuid.UUID | None = None
    marca_id: uuid.UUID | None = None
    categoria_id: uuid.UUID | None = None
    producto: str | None = None
    direccion_facturacion: str | None = None
    facturacion_directa_cliente: bool
    afiliado_factura_directo_al_cliente: bool
    fecha_inicio_campania: date
    fecha_fin_campania: date
    total_dias_campania: int
    producto_tarifa: str | None = None
    duracion_spot: str | None = None
    precio_unitario: Decimal
    total_spots: int
    cantidad_spots_bonificables: int
    subtotal_spots_bonificables: Decimal
    subtotal: Decimal
    iva: Decimal
    total: Decimal
    notas_facturacion: str | None = None
    estatus_orden: EstatusOrden
    estatus_pago_afiliado: EstatusPago
    estatus_pago_agencia: EstatusPago
    archivo_orden_original_path: str | None = None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime | None = None
    porcentaje_comision_vendedor_principal_snap: Decimal | None = None
    porcentaje_comision_vendedor_secundario_snap: Decimal | None = None
    porcentaje_comision_agencia_snap: Decimal | None = None
    odc_cerrada_ref: str | None = None
    carta_conciliacion_ref: str | None = None
    cierre_sin_odc_cerrada: bool
    cierre_sin_carta_conciliacion: bool
    fecha_cierre: date | None = None
    facturacion_por_conducto_agencia: bool = False
    #: ADR-285 (petición del usuario): cuántas `OrdenEstacion` tiene esta orden (columna
    #: "OT" de la lista) — se resuelve en el servicio, en lote por página, NUNCA trayendo
    #: las OE completas solo para contarlas (mismo patrón que `ordenes_asignadas` en
    #: `factura_afiliado.py`).
    oe_count: int = 0

    # Montos/porcentajes como STRING para preservar precisión Decimal (ADR-015 E-4).
    @field_serializer(
        "precio_unitario",
        "subtotal_spots_bonificables",
        "subtotal",
        "iva",
        "total",
        "porcentaje_comision_vendedor_principal_snap",
        "porcentaje_comision_vendedor_secundario_snap",
        "porcentaje_comision_agencia_snap",
    )
    def _serializa_decimal(self, valor: Decimal | None) -> str | None:
        return None if valor is None else str(valor)


class OrdenClienteListParams(ListParams):
    """`ListParams` + filtros propios. Hereda `activo`, pero NUNCA se expone como query
    param (el router no lo declara): `OrdenCliente` no tiene baja lógica, usa la máquina
    de estados `estatus_orden`. Se hereda solo por compatibilidad de tipo con
    `BaseRepository`/`BaseService`. Razonamiento completo — incluyendo el hueco real de
    que `cancelada` hoy no es alcanzable por ningún endpoint — en ADR-035
    (docs/arquitectura.md)."""

    estatus_orden: EstatusOrden | None = None
    anunciante_id: uuid.UUID | None = None
    agencia_id: uuid.UUID | None = None
    vendedor_principal_id: uuid.UUID | None = None
    contrato_id: uuid.UUID | None = None
    # ADR-285 (petición del usuario, con captura): paginación real de "Órdenes de
    # Servicio" — antes el frontend traía el 100% y calculaba esta bandeja ("Listas para
    # cerrar") filtrando en memoria. No es un filtro de una sola columna: exige
    # `estatus_orden` en gestión de estaciones Y que TODAS sus OrdenEstacion ya estén
    # `cerrada` (mismo criterio que `todasReconciliadas()` del frontend).
    listas_para_cerrar: bool | None = None
    # ADR-285: pill "Activas" de la propia pantalla — excluye los estatus ya archivados
    # (mismo criterio que `ESTADOS_INACTIVOS` del frontend, que colapsaba esto en
    # memoria sobre el arreglo completo).
    activas: bool | None = None


# ── Schemas de escritura (Tanda 5) ────────────────────────────────────────────────
class OrdenClienteCreate(BaseModel):
    numero_orden_cliente: str = Field(min_length=1, max_length=50)
    fecha_venta: date
    empresa_facturadora_id: uuid.UUID
    vendedor_principal_id: uuid.UUID
    vendedor_secundario_id: uuid.UUID | None = None
    anunciante_id: uuid.UUID
    agencia_id: uuid.UUID | None = None
    contrato_id: uuid.UUID | None = None
    marca_id: uuid.UUID | None = None
    categoria_id: uuid.UUID | None = None
    producto: str | None = Field(default=None, max_length=200)
    direccion_facturacion: str | None = Field(default=None, max_length=2000)
    facturacion_directa_cliente: bool = False
    afiliado_factura_directo_al_cliente: bool = False
    # PDF/imagen de la orden original recibida del cliente (spec BD v2) — clave del
    # almacenamiento (ver `app/modules/ordenes/adjuntos.py`), no una ruta de disco pese
    # al nombre heredado de la spec.
    archivo_orden_original_path: str | None = Field(default=None, max_length=500)
    fecha_inicio_campania: date
    fecha_fin_campania: date
    # ADR-167/168: ambos se eligen del catálogo Producto Duración (F0-06). `producto_tarifa`
    # es OBLIGATORIO al crear (ADR-168, petición del usuario: habilita el resto de "Campaña
    # y montos" en pantalla) — `duracion_spot` sigue opcional, a diferencia de Tarifa
    # (ADR-166) aquí SÍ se puede dejar sin capturar una duración real.
    producto_tarifa: str = Field(min_length=1, max_length=60)
    duracion_spot: str | None = Field(default=None, max_length=60)
    # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): `precio_unitario`/
    # `total_spots`/`cantidad_spots_bonificables` dejan de capturarse aquí — se mueven a
    # `OrdenEstacionCreate` (tarifa de venta por estación). El servicio los deja en 0 al
    # crear; se recalculan como rollup en cuanto se da de alta la primera OrdenEstacion.
    # PARÁMETROS SENSIBLES (snapshot, ADR-029): captura inicial libre por Ventas — no es
    # "cambio" (no requiere motivo); editarlos DESPUÉS sí lo es (ver
    # `OrdenClienteComisionesUpdate`, Dirección/Admin únicamente).
    porcentaje_comision_vendedor_principal_snap: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    porcentaje_comision_vendedor_secundario_snap: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    porcentaje_comision_agencia_snap: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    notas_facturacion: str | None = Field(default=None, max_length=1000)
    # ADR-249 (petición del usuario, reversa puntual de ADR-029): transitorio — nunca
    # llega a la BD (se descarta en `create()`). El servicio solo lo exige si algún % de
    # comisión capturado diverge del sugerido del catálogo (mismo criterio que el badge
    # "sobrescrito" del frontend) — si todos quedan tal cual el catálogo los sugirió, la
    # captura inicial sigue sin pedir motivo, como ya decía ADR-029.
    motivo_cambio_comision: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _valida_fechas(self) -> OrdenClienteCreate:
        if self.fecha_inicio_campania < _hoy_mexico():
            raise ValueError("fecha_inicio_campania no puede ser una fecha pasada.")
        if self.fecha_fin_campania < self.fecha_inicio_campania:
            raise ValueError("fecha_fin_campania debe ser mayor o igual que fecha_inicio_campania.")
        return self


class OrdenClienteUpdate(BaseModel):
    """Edición normal (Ventas, `ordenes:editar`) — 409 si la orden está congelada
    (`FROZEN_STATES_OC`). Los 3 % de comisión NO viven aquí (ver Hallazgo 2 del plan de
    la Tanda 5): `extra="forbid"` para RECHAZAR explícitamente si alguien los manda por
    error, en vez de ignorarlos en silencio.

    ADR-180 (petición del usuario): `motivo_cambio_fecha` es TRANSITORIO (nunca llega a
    la BD, se descarta en `_pre_update`) — requerido solo si `fecha_inicio_campania`/
    `fecha_fin_campania` de verdad cambian respecto al valor guardado (un solo motivo
    cubre ambos, mismo criterio que `TarifaPlazaUpdate.motivo_cambio`, ADR-099). A
    diferencia de los % de comisión, NO pasa por `field_permissions.verificar` (que
    bloquearía a Ventas, única área que captura/edita Órdenes de Servicio) — se audita
    con `audit.log_cambio_parametro` directo, mismo criterio que las comisiones en el
    ALTA (ver comentario en `create()`)."""

    model_config = ConfigDict(extra="forbid")

    numero_orden_cliente: str | None = Field(default=None, min_length=1, max_length=50)
    fecha_venta: date | None = None
    empresa_facturadora_id: uuid.UUID | None = None
    vendedor_principal_id: uuid.UUID | None = None
    vendedor_secundario_id: uuid.UUID | None = None
    anunciante_id: uuid.UUID | None = None
    agencia_id: uuid.UUID | None = None
    contrato_id: uuid.UUID | None = None
    marca_id: uuid.UUID | None = None
    categoria_id: uuid.UUID | None = None
    producto: str | None = Field(default=None, max_length=200)
    direccion_facturacion: str | None = Field(default=None, max_length=2000)
    facturacion_directa_cliente: bool | None = None
    afiliado_factura_directo_al_cliente: bool | None = None
    archivo_orden_original_path: str | None = Field(default=None, max_length=500)
    fecha_inicio_campania: date | None = None
    fecha_fin_campania: date | None = None
    producto_tarifa: str | None = Field(default=None, max_length=60)
    duracion_spot: str | None = Field(default=None, max_length=60)
    # Tarifa de Cliente por Estación: ver comentario de `OrdenClienteCreate` — ya no se
    # editan aquí, viven en `OrdenEstacionUpdate`.
    notas_facturacion: str | None = Field(default=None, max_length=1000)
    motivo_cambio_fecha: str | None = Field(default=None, max_length=500)


class OrdenClienteComisionesUpdate(BaseModel):
    """`PATCH /clientes/{id}/comisiones` — único canal para tocar los 3 % de comisión
    DESPUÉS de la captura inicial (propuesta §9: "el % de comisión de un vendedor puede
    editarse solo por Dirección"). Siempre auditado; `motivo_cambio` requerido si algo
    de verdad cambia (mismo patrón que `ContratoUpdate`)."""

    porcentaje_comision_vendedor_principal_snap: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    porcentaje_comision_vendedor_secundario_snap: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    porcentaje_comision_agencia_snap: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    motivo_cambio: str | None = Field(default=None, max_length=500)


class OrdenClienteCerrarIn(BaseModel):
    """`POST /clientes/{id}/cerrar`. Los % de comisión NO se mandan aquí: el servicio
    rellena cualquiera que siga `None` con el default vigente del catálogo (Vendedor/
    Agencia) — es completar un vacío, no una edición, así que no se audita ni exige
    `motivo_cambio` (a diferencia de `OrdenClienteComisionesUpdate`)."""

    odc_cerrada_ref: str | None = Field(default=None, max_length=500)
    carta_conciliacion_ref: str | None = Field(default=None, max_length=500)
    # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): la nota que ve
    # Facturación al preparar el CFDI se captura aquí, en el cierre — ya no en la
    # captura/edición normal de la orden (ver `OrdenCliente.notas_facturacion`).
    notas_facturacion: str | None = Field(default=None, max_length=1000)
    # Checkbox del Cierre — Facturación agrega "Por conducto de <agencia>" en
    # `observaciones_adicionales` cuando viene en `True` (requiere `agencia_id`).
    facturacion_por_conducto_agencia: bool = False


class OrdenClienteDocumentoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    orden_cliente_documento_id: uuid.UUID
    orden_id: uuid.UUID
    nombre_archivo: str
    created_at: datetime


# ── Repositorio ───────────────────────────────────────────────────────────────
class OrdenClienteRepository(BaseRepository[OrdenCliente]):
    def _apply_filters(self, stmt: Any, params: ListParams) -> Any:
        # NO se llama a super()._apply_filters: filtraría por `model.activo`, columna que
        # OrdenCliente no tiene (usa estatus_orden, no baja lógica) — ver OrdenClienteListParams.
        q = (getattr(params, "q", None) or "").strip()
        if q:
            # ADR-285: se agrega el nombre del anunciante (antes el frontend lo buscaba
            # en memoria sobre el arreglo completo) — LEFT JOIN, 1:1 desde OrdenCliente,
            # sin riesgo de duplicar filas.
            patron = f"%{q}%"
            stmt = stmt.outerjoin(
                Anunciante, Anunciante.anunciante_id == OrdenCliente.anunciante_id
            ).where(
                or_(
                    OrdenCliente.folio_orden.ilike(patron),
                    OrdenCliente.numero_orden_cliente.ilike(patron),
                    Anunciante.nombre_comercial.ilike(patron),
                )
            )
        estatus = getattr(params, "estatus_orden", None)
        if estatus is not None:
            stmt = stmt.where(OrdenCliente.estatus_orden == EstatusOrden(estatus).value)
        if getattr(params, "activas", None):
            stmt = stmt.where(
                OrdenCliente.estatus_orden.not_in(
                    (
                        EstatusOrden.FACTURADA.value,
                        EstatusOrden.COBRADA.value,
                        EstatusOrden.CANCELADA.value,
                    )
                )
            )
        for campo in ("anunciante_id", "agencia_id", "vendedor_principal_id", "contrato_id"):
            valor = getattr(params, campo, None)
            if valor is not None:
                stmt = stmt.where(getattr(OrdenCliente, campo) == valor)
        listas_para_cerrar = getattr(params, "listas_para_cerrar", None)
        if listas_para_cerrar:
            from app.modules.ordenes.orden_estacion import EstatusOrdenEstacion, OrdenEstacion

            existe_oe = (
                select(OrdenEstacion.orden_estacion_id)
                .where(OrdenEstacion.orden_id == OrdenCliente.orden_id)
                .exists()
            )
            existe_oe_sin_cerrar = (
                select(OrdenEstacion.orden_estacion_id)
                .where(
                    OrdenEstacion.orden_id == OrdenCliente.orden_id,
                    OrdenEstacion.estatus != EstatusOrdenEstacion.CERRADA.value,
                )
                .exists()
            )
            stmt = stmt.where(
                OrdenCliente.estatus_orden.in_(
                    (EstatusOrden.EN_TRANSMISION.value, EstatusOrden.EN_VERIFICACION.value)
                ),
                existe_oe,
                ~existe_oe_sin_cerrar,
            )
        return stmt

    def listar_documentos(self, orden_id: uuid.UUID) -> Sequence[OrdenClienteDocumento]:
        return (
            self.db.scalars(
                select(OrdenClienteDocumento)
                .where(OrdenClienteDocumento.orden_id == orden_id)
                .order_by(OrdenClienteDocumento.created_at)
            )
            .all()
        )


# ADR-237 (petición del usuario): formato nuevo `OS-AAAA-MM-######` (antes `OC-AAAA-####`).
# El viejo (`_FOLIO_RE_VIEJO`) NO se vuelve a generar, pero sigue haciendo falta para
# escanear el consecutivo — es GLOBAL y las órdenes viejas se quedan con su folio tal
# cual (petición del usuario: "las ordenes viejas dejalas asi"), así que el máximo debe
# considerar AMBOS formatos o el consecutivo se reiniciaría de golpe.
_FOLIO_RE_NUEVO = re.compile(r"^OS-\d{4}-\d{2}-(\d+)$")
_FOLIO_RE_VIEJO = re.compile(r"^OC-\d{4}-(\d+)$")


# Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): `total_spots`/
# `cantidad_spots_bonificables`/`subtotal_spots_bonificables`/`subtotal`/`iva`/`total` de
# OrdenCliente dejaron de capturarse — ahora son un ROLLUP de sus `OrdenEstacion` hijas NO
# canceladas. Función de módulo (no método del servicio) para que
# `OrdenEstacionService.create()`/`update()` la llamen sin tener que instanciar
# `OrdenClienteService` — mismo criterio que ya usan los imports diferidos entre ambos
# archivos para evitar el ciclo.
def recalcular_rollup_oc(db: Session, orden_id: uuid.UUID) -> None:
    """Agregados por SQL (no un loop en Python con una subconsulta por OE): una orden
    con muchas estaciones no debe pagar O(n) consultas extra cada vez que se da de alta
    una OE más.

    La sesión corre con `autoflush=False` (`app/core/db.py`) — las consultas de abajo
    van directo a la BD, así que un `OrdenEstacion`/`OrdenEstacionDia` recién agregado
    en la misma transacción (`db.add(...)` sin flush explícito, p.ej. el loop de días
    de `create()`) no sería visible para ellas sin este `flush()` inicial."""
    db.flush()

    from app.modules.ordenes.orden_estacion import (
        EstatusOrdenEstacion,
        OrdenEstacion,
        OrdenEstacionDia,
    )

    oc = db.get(OrdenCliente, orden_id)
    if oc is None:  # pragma: no cover — defensivo, el llamador siempre tiene una OC real
        return

    total_spots = (
        db.scalar(
            select(func.coalesce(func.sum(OrdenEstacionDia.spots_asignados), 0))
            .select_from(OrdenEstacionDia)
            .join(
                OrdenEstacion,
                OrdenEstacion.orden_estacion_id == OrdenEstacionDia.orden_estacion_id,
            )
            .where(
                OrdenEstacion.orden_id == orden_id,
                OrdenEstacion.estatus != EstatusOrdenEstacion.CANCELADA.value,
                OrdenEstacionDia.cancelada == False,  # noqa: E712
            )
        )
        or 0
    )

    agregados = db.execute(
        select(
            func.coalesce(func.sum(OrdenEstacion.cantidad_spots_bonificables_cliente), 0),
            func.coalesce(
                func.sum(
                    OrdenEstacion.cantidad_spots_bonificables_cliente
                    * OrdenEstacion.precio_unitario_cliente
                ),
                0,
            ),
            func.coalesce(func.sum(OrdenEstacion.subtotal_venta), 0),
            func.coalesce(func.sum(OrdenEstacion.iva_venta), 0),
            func.coalesce(func.sum(OrdenEstacion.total_venta), 0),
        ).where(
            OrdenEstacion.orden_id == orden_id,
            OrdenEstacion.estatus != EstatusOrdenEstacion.CANCELADA.value,
        )
    ).one()
    cantidad_spots_bonificables, subtotal_spots_bonificables, subtotal, iva, total = agregados

    oc.total_spots = total_spots
    oc.cantidad_spots_bonificables = cantidad_spots_bonificables
    oc.subtotal_spots_bonificables = Decimal(subtotal_spots_bonificables).quantize(CENTAVOS)
    oc.subtotal = Decimal(subtotal)
    oc.iva = Decimal(iva)
    oc.total = Decimal(total)


# ── Servicio ──────────────────────────────────────────────────────────────────
class OrdenClienteService(
    BaseService[OrdenCliente, OrdenClienteCreate, OrdenClienteUpdate, OrdenClienteRead]
):
    """`create`/`update` cubren la captura y edición normales (Ventas, `ordenes:editar`
    implica también `crear`). Las 4 transiciones de la máquina de estados (Vo.Bo.,
    cierre) y el canal sensible de comisiones son métodos dedicados, no genéricos —
    cada uno con su propia regla de negocio (ver docstring de cada uno)."""

    read_schema = OrdenClienteRead
    entidad = "OrdenCliente"

    def __init__(self, repo: OrdenClienteRepository) -> None:
        super().__init__(repo)
        self._repo = repo

    def _conteo_oes(self, ordenes: list[OrdenClienteRead]) -> dict[uuid.UUID, int]:
        """Cuántas `OrdenEstacion` tiene cada orden de una página/lectura, en UNA
        consulta — mismo patrón por lote que `_conteo_asignaciones` en
        `factura_afiliado.py`: evita N+1 contra `orden_estacion` por cada fila."""
        from app.modules.ordenes.orden_estacion import OrdenEstacion

        ids = {o.orden_id for o in ordenes}
        if not ids:
            return {}
        filas = self._repo.db.execute(
            select(OrdenEstacion.orden_id, func.count(OrdenEstacion.orden_estacion_id))
            .where(OrdenEstacion.orden_id.in_(ids))
            .group_by(OrdenEstacion.orden_id)
        ).all()
        return {fila[0]: fila[1] for fila in filas}

    def list(self, params: ListParams) -> Page[OrdenClienteRead]:
        pagina = super().list(params)
        conteos = self._conteo_oes(pagina.items)
        for o in pagina.items:
            o.oe_count = conteos.get(o.orden_id, 0)
        return pagina

    def get(self, id_: Any) -> OrdenClienteRead:
        leida = super().get(id_)
        leida.oe_count = self._conteo_oes([leida]).get(leida.orden_id, 0)
        return leida

    def historial_comisiones(self, orden_id: uuid.UUID) -> Sequence[audit.LogCambioParametroRead]:
        """Historial de cambios a parámetros sensibles de la OC, más reciente primero —
        mismo mecanismo de `LogCambioParametro` que usan los catálogos. A pesar del
        nombre (histórico, de cuando solo auditaba comisiones — ADR-029), desde ADR-180
        también incluye `fecha_inicio_campania`/`fecha_fin_campania`: `listar_historial`
        filtra solo por (entidad, entidad_id), no por campo, así que ambos tipos de
        cambio comparten el mismo balde. El panel de detalle los muestra juntos bajo
        "Historial de cambios" (ya no "... de comisión")."""
        return self.historial(orden_id)

    # ── helpers de validación ────────────────────────────────────────────────────
    def _verificar_fk(self, db: Session, modelo: type, id_: uuid.UUID, nombre: str) -> Any:
        obj = db.get(modelo, id_)
        if obj is None:
            raise NotFoundError(f"{nombre} no encontrado.", detalles={"id": str(id_)})
        return obj

    def _siguiente_folio(self, db: Session, anio: int, mes: int) -> str:
        """Correlativo GLOBAL (no reinicia por año NI por mes, ADR-237): el número sigue
        subiendo aunque cambie el año/mes de venta — `AAAA-MM` es solo la etiqueta del
        momento en que se creó, no particiona el consecutivo. Escanea folios en AMBOS
        formatos (`OS-AAAA-MM-######` nuevo y `OC-AAAA-####` viejo, ADR-237) porque las
        órdenes viejas no se regeneran y el consecutivo debe seguir siendo uno solo.

        ADR-254 (corrige un bug real, petición del usuario): el piso era 40 (sin ningún
        ADR que lo justificara — quedó así desde el primer commit de F1), así que con la
        tabla vacía el primer folio salía en 000041, no 000001. Piso en 0.

        ADR-275 (petición del usuario, con captura): los folios ya NO llevan ceros a la
        izquierda (`OS-2026-11-61`, antes `OS-2026-11-000061`) — los folios viejos no se
        reescriben (se siguen mostrando con su padding original, el frontend los formatea
        al desplegarlos), pero todo folio NUEVO nace ya sin padding."""
        existentes = db.scalars(select(OrdenCliente.folio_orden)).all()
        maximo = 0
        for folio in existentes:
            m = _FOLIO_RE_NUEVO.match(folio) or _FOLIO_RE_VIEJO.match(folio)
            if m:
                maximo = max(maximo, int(m.group(1)))
        return f"OS-{anio}-{mes:02d}-{maximo + 1}"

    def _validar_vendedores_distintos(
        self, vendedor_principal_id: uuid.UUID | None, vendedor_secundario_id: uuid.UUID | None
    ) -> None:
        """ADR-263 (petición del usuario): el frontend ya filtra las opciones de cada
        select para que no se pueda repetir el vendedor en ambos campos, pero el API se
        valida igual — nada impide un PATCH/POST directo con el mismo id en los dos."""
        if vendedor_secundario_id is not None and vendedor_secundario_id == vendedor_principal_id:
            raise DomainError(
                "El vendedor secundario no puede ser el mismo que el vendedor principal.",
                detalles={
                    "vendedor_principal_id": str(vendedor_principal_id),
                    "vendedor_secundario_id": str(vendedor_secundario_id),
                },
            )

    def _validar_fks_y_relaciones(self, db: Session, payload: dict[str, Any]) -> None:
        if "empresa_facturadora_id" in payload:
            self._verificar_fk(
                db, EmpresaFacturadora, payload["empresa_facturadora_id"], "EmpresaFacturadora"
            )
        if "vendedor_principal_id" in payload:
            self._verificar_fk(db, Vendedor, payload["vendedor_principal_id"], "Vendedor")
        if payload.get("vendedor_secundario_id") is not None:
            self._verificar_fk(db, Vendedor, payload["vendedor_secundario_id"], "Vendedor")
        if "anunciante_id" in payload:
            self._verificar_fk(db, Anunciante, payload["anunciante_id"], "Anunciante")
        if payload.get("agencia_id") is not None:
            self._verificar_fk(db, Agencia, payload["agencia_id"], "Agencia")
        if payload.get("categoria_id") is not None:
            self._verificar_fk(db, Categoria, payload["categoria_id"], "Categoria")

    def _validar_contrato_marca(
        self, db: Session, payload: dict[str, Any], anunciante_id: uuid.UUID
    ) -> None:
        if payload.get("contrato_id") is not None:
            contrato = self._verificar_fk(db, Contrato, payload["contrato_id"], "Contrato")
            if contrato.anunciante_id != anunciante_id:
                raise DomainError(
                    "El contrato indicado no pertenece al anunciante de la orden.",
                    detalles={
                        "contrato_id": str(payload["contrato_id"]),
                        "anunciante_id": str(anunciante_id),
                    },
                )
        if payload.get("marca_id") is not None:
            marca = self._verificar_fk(db, Marca, payload["marca_id"], "Marca")
            if marca.anunciante_id != anunciante_id:
                raise DomainError(
                    "La marca indicada no pertenece al anunciante de la orden.",
                    detalles={
                        "marca_id": str(payload["marca_id"]),
                        "anunciante_id": str(anunciante_id),
                    },
                )

    def _validar_facturacion_agencia(
        self, agencia_id: uuid.UUID | None, afiliado_factura_directo_al_cliente: bool
    ) -> None:
        """Bug corregido (petición del usuario, con captura): no se puede dejar
        "Facturación a la Agencia" (`afiliado_factura_directo_al_cliente = True`, nombre
        de columna de la spec v2, sin cambio) sin una `agencia_id` — el front ya lo
        impide en la UI (deshabilita el radio y revierte si se quita la agencia), pero
        el backend es quien manda: cubre llamadas directas a la API y órdenes ya
        guardadas con ese estado inconsistente antes de este fix."""
        if afiliado_factura_directo_al_cliente and agencia_id is None:
            raise DomainError(
                "No se puede facturar a la agencia sin haber seleccionado una agencia.",
                detalles={"agencia_id": None},
            )

    def _validar_comision_agencia_requiere_agencia(
        self, agencia_id: uuid.UUID | None, porcentaje_comision_agencia_snap: Decimal | None
    ) -> None:
        """Bug corregido (petición del usuario, con captura): sin agencia elegida no
        debe quedar un % de comisión de agencia capturado — es un estado inconsistente
        (comisión de una agencia que no existe en la orden). El front ya lo impide
        (deshabilita el campo), pero el backend es quien manda: cubre llamadas directas
        a la API, el canal dedicado de comisiones (`PATCH /comisiones`) y órdenes ya
        guardadas con ese estado inconsistente antes de este fix."""
        if agencia_id is None and porcentaje_comision_agencia_snap is not None:
            raise DomainError(
                "No se puede capturar un % de comisión de agencia sin haber "
                "seleccionado una agencia.",
                detalles={"agencia_id": None},
            )

    # ── alta ──────────────────────────────────────────────────────────────────────
    def _requiere_motivo_comision_en_alta(self, db: Session, payload: dict[str, Any]) -> bool:
        """ADR-249 (petición del usuario, reversa puntual de ADR-029): en alta, el
        motivo compartido de los 3 % de comisión se exige SOLO si alguno de los
        capturados diverge del % sugerido del catálogo del vendedor/agencia elegido —
        mismo criterio que el badge "sobrescrito" del frontend (`esComisionOverride`,
        tolerancia 0.01). Si todos quedan tal cual el catálogo los sugirió, la captura
        inicial sigue sin pedir nada (el resto de ADR-029 no cambia)."""

        def diverge(snap: Decimal | None, default: Decimal | None) -> bool:
            if snap is None or default is None:
                return False
            return abs(snap - default) > Decimal("0.01")

        vendedor_principal = db.get(Vendedor, payload["vendedor_principal_id"])
        if diverge(
            payload.get("porcentaje_comision_vendedor_principal_snap"),
            vendedor_principal.porcentaje_comision_default if vendedor_principal else None,
        ):
            return True

        vendedor_secundario_id = payload.get("vendedor_secundario_id")
        if vendedor_secundario_id is not None:
            vendedor_secundario = db.get(Vendedor, vendedor_secundario_id)
            if diverge(
                payload.get("porcentaje_comision_vendedor_secundario_snap"),
                vendedor_secundario.porcentaje_comision_default if vendedor_secundario else None,
            ):
                return True

        agencia_id = payload.get("agencia_id")
        if agencia_id is not None:
            agencia = db.get(Agencia, agencia_id)
            if diverge(
                payload.get("porcentaje_comision_agencia_snap"),
                agencia.porcentaje_comision_agencia_default if agencia else None,
            ):
                return True

        return False

    # ADR-277 (petición del usuario): si el anunciante tiene `monto_maximo_credito`
    # capturado (NULL o <= 0 = "sin tope", no se valida — petición explícita: "si el
    # monto no está capturado no se toma en cuenta"), no se permite capturar la orden
    # cuando su adeudo VENCIDO (no el saldo total, solo lo ya vencido) ya lo supera.
    # Solo aplica al ALTA — el requerimiento es "al generar una nueva orden", no a
    # editar una ya existente.
    def _validar_credito_anunciante(self, db: Session, anunciante_id: uuid.UUID) -> None:
        from app.modules.catalogos.anunciante import Anunciante
        from app.modules.cobranza.cobranza_factura import (
            CobranzaFactura,
            CobranzaFacturaRepository,
            CobranzaFacturaService,
        )

        anunciante = db.get(Anunciante, anunciante_id)
        tope = anunciante.monto_maximo_credito if anunciante else None
        if not tope or tope <= 0:
            return
        cobranza_svc = CobranzaFacturaService(
            CobranzaFacturaRepository(
                db, CobranzaFactura, default_order_by=[CobranzaFactura.fecha_estimada_cobro]
            )
        )
        adeudo = cobranza_svc.adeudo_vencido(anunciante_id)
        if adeudo > tope:
            raise DomainError(
                f"El cliente tiene un adeudo vencido de ${adeudo:,.2f}, que supera su "
                f"monto máximo de crédito (${tope:,.2f}). No se puede capturar la orden.",
                detalles={"adeudo_vencido": str(adeudo), "monto_maximo_credito": str(tope)},
            )

    def _pre_create(self, payload: dict[str, Any], usuario: CurrentUser) -> None:
        db = self._repo.db
        self._validar_fks_y_relaciones(db, payload)
        self._validar_credito_anunciante(db, payload["anunciante_id"])
        self._validar_vendedores_distintos(
            payload["vendedor_principal_id"], payload.get("vendedor_secundario_id")
        )
        self._validar_contrato_marca(db, payload, payload["anunciante_id"])
        self._validar_facturacion_agencia(
            payload.get("agencia_id"), payload["afiliado_factura_directo_al_cliente"]
        )
        self._validar_comision_agencia_requiere_agencia(
            payload.get("agencia_id"), payload.get("porcentaje_comision_agencia_snap")
        )

        fecha_venta = payload["fecha_venta"]
        payload["anio_venta"] = fecha_venta.year
        payload["mes_venta"] = fecha_venta.month
        payload["total_dias_campania"] = (
            payload["fecha_fin_campania"] - payload["fecha_inicio_campania"]
        ).days + 1
        # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): nada que
        # capturar todavía — se deja en 0 y `recalcular_rollup_oc` lo llena en cuanto se
        # dé de alta la primera `OrdenEstacion`.
        payload["precio_unitario"] = Decimal("0")
        payload["total_spots"] = 0
        payload["cantidad_spots_bonificables"] = 0
        payload["subtotal_spots_bonificables"] = Decimal("0")
        payload["subtotal"] = Decimal("0")
        payload["iva"] = Decimal("0")
        payload["total"] = Decimal("0")

        payload["orden_id"] = uuid4()
        payload["created_by"] = resolver_usuario_id(db, usuario.username)
        payload["folio_orden"] = self._siguiente_folio(db, fecha_venta.year, fecha_venta.month)
        payload["estatus_pago_afiliado"] = EstatusPago.PENDIENTE.value
        payload["estatus_pago_agencia"] = EstatusPago.PENDIENTE.value

    def create(self, data: OrdenClienteCreate, usuario: CurrentUser) -> OrdenClienteRead:
        payload = data.model_dump()
        # ADR-249: transitorio — nunca llega a la BD (no es columna de `OrdenCliente`).
        motivo_comision_raw = payload.pop("motivo_cambio_comision", None)
        motivo_comision = motivo_comision_raw.strip() if motivo_comision_raw else None

        self._pre_create(payload, usuario)
        # ADR-100: sin checklist de Vo.Bo. — se guarda y pasa directo a `capturada`.
        payload["estatus_orden"] = EstatusOrden.CAPTURADA.value

        db = self._repo.db
        if self._requiere_motivo_comision_en_alta(db, payload) and not motivo_comision:
            raise DomainError(
                "El motivo es obligatorio: alguno de los % de comisión capturados "
                "difiere del sugerido por el catálogo.",
            )

        obj = self.repo.create(payload)

        # Comisiones capturadas al vuelo: es ALTA, no "cambio" — motivo solo si de verdad
        # diverge del catálogo (ADR-249, reversa puntual de ADR-029 para ese caso; el
        # resto del criterio de ADR-029 no cambia). NOTA: se llama a
        # `audit.log_cambio_parametro` directo, NO a `registrar_cambio_sensible` — esa
        # función exige `field_permissions.verificar` (hoy hardcodeado a "solo Admin", el
        # placeholder de F0), que bloquearía a Ventas. La autorización real de este campo
        # ya la decide el ÁREA del endpoint (`ordenes:crear` = Ventas) y, después de la
        # captura, el chequeo explícito de `actualizar_comisiones` (Dirección/Admin) — no
        # el hook genérico de F0.
        for campo in CAMPOS_COMISION:
            valor = getattr(obj, campo)
            if valor is not None:
                audit.log_cambio_parametro(
                    db=db,
                    entidad=self.entidad,
                    entidad_id=obj.orden_id,
                    campo=campo,
                    anterior=None,
                    nuevo=valor,
                    usuario=usuario,
                    motivo=motivo_comision,
                )
        db.commit()
        db.refresh(obj)
        return self._to_read(obj)

    # ── edición normal ────────────────────────────────────────────────────────────
    def _pre_update(self, obj: OrdenCliente, payload: dict[str, Any], usuario: CurrentUser) -> None:
        motivo_fecha = payload.pop("motivo_cambio_fecha", None)  # transitorio: nunca llega a la BD
        if obj.estatus_orden in FROZEN_STATES_OC:
            raise StateTransitionError(
                f"No se puede editar una orden en estado '{obj.estatus_orden}'. Los % de "
                "comisión se ajustan por PATCH /clientes/{id}/comisiones.",
                detalles={"estatus_orden": obj.estatus_orden},
            )
        db = self._repo.db
        self._validar_fks_y_relaciones(db, payload)
        if "vendedor_principal_id" in payload or "vendedor_secundario_id" in payload:
            vp_efectivo = payload.get("vendedor_principal_id", obj.vendedor_principal_id)
            vs_efectivo = payload.get("vendedor_secundario_id", obj.vendedor_secundario_id)
            self._validar_vendedores_distintos(vp_efectivo, vs_efectivo)
        anunciante_efectivo = payload.get("anunciante_id", obj.anunciante_id)
        self._validar_contrato_marca(db, payload, anunciante_efectivo)
        afiliado_factura_efectivo = payload.get(
            "afiliado_factura_directo_al_cliente", obj.afiliado_factura_directo_al_cliente
        )
        self._validar_facturacion_agencia(
            payload.get("agencia_id", obj.agencia_id), afiliado_factura_efectivo
        )
        self._validar_comision_agencia_requiere_agencia(
            payload.get("agencia_id", obj.agencia_id),
            payload.get("porcentaje_comision_agencia_snap", obj.porcentaje_comision_agencia_snap),
        )

        if "fecha_inicio_campania" in payload or "fecha_fin_campania" in payload:
            f_ini = payload.get("fecha_inicio_campania", obj.fecha_inicio_campania)
            f_fin = payload.get("fecha_fin_campania", obj.fecha_fin_campania)
            # Solo si el valor REALMENTE cambia respecto al guardado: una orden ya en
            # curso legítimamente tiene su fecha de inicio en el pasado, y editar otro
            # campo (el front siempre reenvía el valor tal cual) no debe bloquearse por
            # eso — pero si alguien la MODIFICA, el nuevo valor sí debe ser hoy o futuro.
            if f_ini != obj.fecha_inicio_campania and f_ini < _hoy_mexico():
                raise DomainError(
                    "fecha_inicio_campania no puede ser una fecha pasada.",
                    detalles={"fecha_inicio_campania": str(f_ini)},
                )
            if f_fin < f_ini:
                raise DomainError(
                    "fecha_fin_campania debe ser mayor o igual que fecha_inicio_campania.",
                    detalles={"fecha_inicio": str(f_ini), "fecha_fin": str(f_fin)},
                )

            # Angostar el rango (inicio más tarde o fin más temprano que el guardado)
            # puede dejar fuera días de OrdenEstacionDia ya capturados en las OE hijas de
            # esta OC. Ampliarlo NUNCA rompe nada: todo día existente ya cabía en el rango
            # viejo, y por lo tanto cabe en uno más amplio — por eso solo se valida cuando
            # de verdad se angosta al menos un lado, no en bloque.
            if f_ini > obj.fecha_inicio_campania or f_fin < obj.fecha_fin_campania:
                from app.modules.ordenes.orden_estacion import OrdenEstacion, OrdenEstacionDia

                fuera_de_rango = db.scalar(
                    select(OrdenEstacionDia.orden_estacion_dia_id)
                    .join(
                        OrdenEstacion,
                        OrdenEstacion.orden_estacion_id == OrdenEstacionDia.orden_estacion_id,
                    )
                    .where(
                        OrdenEstacion.orden_id == obj.orden_id,
                        or_(
                            OrdenEstacionDia.fecha_transmision < f_ini,
                            OrdenEstacionDia.fecha_transmision > f_fin,
                        ),
                    )
                    .limit(1)
                )
                if fuera_de_rango is not None:
                    raise DomainError(
                        "El nuevo rango de campaña deja fuera días ya capturados en "
                        "órdenes estación de esta orden.",
                        detalles={
                            "fecha_inicio_campania": str(f_ini),
                            "fecha_fin_campania": str(f_fin),
                        },
                    )

            payload["total_dias_campania"] = (f_fin - f_ini).days + 1

            # ADR-180 (petición del usuario): si de verdad cambió alguna de las dos
            # fechas, exige un motivo (compartido entre ambas, mismo criterio que
            # `TarifaPlazaUpdate.motivo_cambio`) y audita cada campo que cambió por
            # separado. `log_cambio_parametro` directo (no `registrar_cambio_sensible`):
            # esa función exige `field_permissions.verificar`, hoy hardcodeado a "solo
            # Admin", que bloquearía a Ventas — única área que captura/edita OC.
            cambios_fecha = [
                (campo, anterior, nuevo)
                for campo, anterior, nuevo in (
                    ("fecha_inicio_campania", obj.fecha_inicio_campania, f_ini),
                    ("fecha_fin_campania", obj.fecha_fin_campania, f_fin),
                )
                if anterior != nuevo
            ]
            if cambios_fecha:
                motivo = (motivo_fecha or "").strip()
                if not motivo:
                    raise DomainError(
                        "Se requiere 'motivo_cambio_fecha' para modificar fecha_inicio_campania "
                        "o fecha_fin_campania.",
                        detalles={"campos": [c for c, _, _ in cambios_fecha]},
                    )
                for campo, anterior, nuevo in cambios_fecha:
                    audit.log_cambio_parametro(
                        db=db,
                        entidad=self.entidad,
                        entidad_id=obj.orden_id,
                        campo=campo,
                        anterior=anterior,
                        nuevo=nuevo,
                        usuario=usuario,
                        motivo=motivo,
                    )

        if "fecha_venta" in payload:
            payload["anio_venta"] = payload["fecha_venta"].year
            payload["mes_venta"] = payload["fecha_venta"].month
        # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21):
        # `precio_unitario`/`total_spots`/`cantidad_spots_bonificables`/`subtotal`/`iva`/
        # `total` ya no se editan por este PUT normal (no están en `OrdenClienteUpdate`)
        # — son rollup de las `OrdenEstacion`, recalculado por `recalcular_rollup_oc`.

    # ── comisiones (canal sensible dedicado — Hallazgo 2 del plan) ─────────────────
    def actualizar_comisiones(
        self, orden_id: uuid.UUID, payload: OrdenClienteComisionesUpdate, usuario: CurrentUser
    ) -> OrdenClienteRead:
        """Único canal para tocar los 3 % DESPUÉS de la captura inicial. Gateado por
        ÁREA (Dirección/Admin), no por `estatus_orden`: la propuesta dice que Ventas
        captura el resto de la orden pero NUNCA edita comisión — ni antes ni después
        de que la orden se congele."""
        if usuario.area not in (Area.DIRECCION, Area.ADMIN):
            raise PermissionDeniedError(
                f"El área '{usuario.area.value}' no puede modificar comisiones de "
                "OrdenCliente — solo Dirección."
            )
        obj = self._get_or_404(orden_id)
        db = self._repo.db

        cambios_dict = payload.model_dump(exclude_unset=True, exclude={"motivo_cambio"})
        cambios = {k: v for k, v in cambios_dict.items() if v != getattr(obj, k)}
        if not cambios:
            return self._to_read(obj)

        self._validar_comision_agencia_requiere_agencia(
            obj.agencia_id,
            cambios.get("porcentaje_comision_agencia_snap", obj.porcentaje_comision_agencia_snap),
        )

        motivo = (payload.motivo_cambio or "").strip()
        if not motivo:
            raise DomainError(
                "Se requiere 'motivo_cambio' para modificar % de comisión.",
                detalles={"campos": list(cambios)},
            )

        # `audit.log_cambio_parametro` directo (no `registrar_cambio_sensible`) — mismo
        # motivo que en `create()`: la autorización ya la decidió el chequeo de área de
        # arriba (Dirección/Admin), no el placeholder genérico "solo Admin" de F0.
        for campo, nuevo in cambios.items():
            anterior = getattr(obj, campo)
            audit.log_cambio_parametro(
                db=db,
                entidad=self.entidad,
                entidad_id=obj.orden_id,
                campo=campo,
                anterior=anterior,
                nuevo=nuevo,
                usuario=usuario,
                motivo=motivo,
            )
            setattr(obj, campo, nuevo)
        db.commit()
        db.refresh(obj)
        return self._to_read(obj)

    # ── cierre ────────────────────────────────────────────────────────────────────
    def cerrar(
        self, orden_id: uuid.UUID, input_: OrdenClienteCerrarIn, usuario: CurrentUser
    ) -> OrdenClienteRead:
        # Import diferido: evita el ciclo orden_cliente.py ↔ orden_estacion.py (mismo
        # patrón que `BaseService.historial()` con `app.core.audit`).
        from app.modules.ordenes.orden_estacion import EstatusOrdenEstacion, OrdenEstacion

        obj = self._get_or_404(orden_id)
        if obj.estatus_orden not in (
            EstatusOrden.EN_TRANSMISION.value,
            EstatusOrden.EN_VERIFICACION.value,
        ):
            raise StateTransitionError(
                "Solo se puede cerrar una orden en 'en_transmision' o 'en_verificacion'.",
                detalles={"estatus_orden": obj.estatus_orden},
            )
        db = self._repo.db
        oes = db.scalars(select(OrdenEstacion).where(OrdenEstacion.orden_id == orden_id)).all()
        if not oes:
            raise StateTransitionError(
                "No se puede cerrar una orden sin ninguna OrdenEstacion asignada."
            )
        pendientes = [
            oe.folio_orden_estacion
            for oe in oes
            if oe.estatus != EstatusOrdenEstacion.CERRADA.value
        ]
        if pendientes:
            raise StateTransitionError(
                "Todas las OrdenEstacion deben estar 'cerrada' antes de cerrar la orden.",
                detalles={"pendientes": pendientes},
            )

        # Backfill de comisiones NULAS con el default del catálogo — completar un vacío,
        # no una edición: no se audita ni exige motivo (a diferencia de `actualizar_comisiones`).
        if obj.porcentaje_comision_vendedor_principal_snap is None:
            vendedor = db.get(Vendedor, obj.vendedor_principal_id)
            if vendedor is not None:
                obj.porcentaje_comision_vendedor_principal_snap = (
                    vendedor.porcentaje_comision_default
                )
        if (
            obj.vendedor_secundario_id is not None
            and obj.porcentaje_comision_vendedor_secundario_snap is None
        ):
            vendedor_sec = db.get(Vendedor, obj.vendedor_secundario_id)
            if vendedor_sec is not None:
                obj.porcentaje_comision_vendedor_secundario_snap = (
                    vendedor_sec.porcentaje_comision_default
                )
        if obj.agencia_id is not None and obj.porcentaje_comision_agencia_snap is None:
            agencia = db.get(Agencia, obj.agencia_id)
            if agencia is not None:
                obj.porcentaje_comision_agencia_snap = agencia.porcentaje_comision_agencia_default

        obj.odc_cerrada_ref = input_.odc_cerrada_ref
        obj.carta_conciliacion_ref = input_.carta_conciliacion_ref
        obj.cierre_sin_odc_cerrada = input_.odc_cerrada_ref is None
        obj.cierre_sin_carta_conciliacion = input_.carta_conciliacion_ref is None
        if input_.notas_facturacion is not None:
            obj.notas_facturacion = input_.notas_facturacion
        obj.facturacion_por_conducto_agencia = input_.facturacion_por_conducto_agencia
        obj.fecha_cierre = _hoy_mexico()
        obj.estatus_orden = EstatusOrden.ORDEN_CERRADA.value

        db.commit()
        db.refresh(obj)
        return self._to_read(obj)

    # ── Documentos adicionales del Cierre (petición del usuario, 2026-12-21) ────────
    def documentos(self, orden_id: uuid.UUID) -> Sequence[OrdenClienteDocumentoRead]:
        self._get_or_404(orden_id)
        return [
            OrdenClienteDocumentoRead.model_validate(d)
            for d in self._repo.listar_documentos(orden_id)
        ]

    def agregar_documento(
        self,
        orden_id: uuid.UUID,
        archivo: UploadFile,
        usuario: CurrentUser,
        almacenamiento: AlmacenamientoPort,
    ) -> OrdenClienteDocumentoRead:
        db = self._repo.db
        self._get_or_404(orden_id)

        contenido, nombre_sano, extension = leer_adjunto_libre(
            archivo,
            max_bytes=settings.s3_max_pdf_bytes,
            extensiones_bloqueadas=EXTENSIONES_PELIGROSAS,
        )
        clave = almacenamiento.subir(
            prefijo=f"orden_cliente/documentos/{orden_id}/",
            nombre_archivo=f"{uuid4().hex}_{nombre_sano}",
            contenido=contenido,
            content_type=content_type_de_extension(extension),
        )
        obj = OrdenClienteDocumento(
            orden_cliente_documento_id=uuid4(),
            orden_id=orden_id,
            ref=clave,
            nombre_archivo=nombre_sano,
        )
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return OrdenClienteDocumentoRead.model_validate(obj)

    def _get_documento_or_404(
        self, db: Session, orden_id: uuid.UUID, documento_id: uuid.UUID
    ) -> OrdenClienteDocumento:
        obj = db.get(OrdenClienteDocumento, documento_id)
        if obj is None or obj.orden_id != orden_id:
            raise NotFoundError(
                "Documento no encontrado para esta orden.",
                detalles={"orden_cliente_documento_id": str(documento_id)},
            )
        return obj

    def obtener_documento(
        self, orden_id: uuid.UUID, documento_id: uuid.UUID
    ) -> OrdenClienteDocumento:
        """Fila cruda (no el schema `Read`): el router la usa para descargar de S3 con
        su `ref`/`nombre_archivo` reales."""
        self._get_or_404(orden_id)
        return self._get_documento_or_404(self._repo.db, orden_id, documento_id)

    def eliminar_documento(
        self, orden_id: uuid.UUID, documento_id: uuid.UUID, usuario: CurrentUser
    ) -> None:
        """El objeto en S3 no se borra (mismo trade-off ya aceptado para el resto de los
        adjuntos de Órdenes, ADR-042)."""
        db = self._repo.db
        self._get_or_404(orden_id)
        obj = self._get_documento_or_404(db, orden_id, documento_id)
        db.delete(obj)
        db.commit()

    # ── Handoff con F2 (Facturación) ──────────────────────────────────────────
    def marcar_facturada(self, orden_id: uuid.UUID) -> None:
        """`orden_cerrada → facturada`. La DISPARA F2 al timbrar la FacturaCliente.

        Por qué vive aquí y no en F2: `OrdenCliente` es el agregado de F1 y la regla de
        qué estados admiten pasar a `facturada` es suya. F1 ya promueve la OC desde
        `OrdenEstacionService` mutando el ORM directamente, pero eso ocurre DENTRO del
        mismo módulo; hacerlo desde F2 dejaría una regla de la máquina de estados de la
        OC escrita en el módulo equivocado.

        **No hace `commit`, a propósito.** El llamador (`FacturaClienteService.
        transicionar`) la invoca con la MISMA sesión antes de su propio `commit`, así que
        timbrar la factura y facturar la orden son una sola transacción atómica: si esto
        falla, el timbrado también se revierte y no queda una factura timbrada con su
        orden desincronizada.

        Idempotente: si la orden ya está `facturada` no hace nada (permite reintentar el
        timbrado sin romper). Desde `cobrada` tampoco retrocede: `cobrada` es un estado
        POSTERIOR, responsabilidad de F3, y volver a `facturada` sería un retroceso.
        """
        obj = self._get_or_404(orden_id)
        if obj.estatus_orden in (EstatusOrden.FACTURADA.value, EstatusOrden.COBRADA.value):
            return  # ya facturada (o más allá): nada que hacer
        if obj.estatus_orden != EstatusOrden.ORDEN_CERRADA.value:
            raise StateTransitionError(
                "Solo una orden en 'orden_cerrada' puede pasar a 'facturada'.",
                detalles={"orden_id": str(orden_id), "estatus_orden": obj.estatus_orden},
            )
        obj.estatus_orden = EstatusOrden.FACTURADA.value

    def revertir_facturacion(self, orden_id: uuid.UUID) -> None:
        """`facturada → orden_cerrada`. La DISPARA F2 al cancelar la FacturaCliente.

        Es el gemelo hacia atrás de `marcar_facturada` y comparte su contrato: vive aquí
        porque la máquina de estados de la OC es de F1, y **no hace `commit`** — el
        llamador la invoca con la misma sesión antes del suyo, así que cancelar la factura
        y revertir la orden son una sola transacción (ADR-047).

        Fix (petición del usuario, mismo criterio que ADR-286): ya NO se rechaza si la
        orden está `cobrada` — para cuando se llega aquí, `FacturaClienteService.cancelar`
        ya revirtió el cobro completo ANTES (vía
        `CobranzaFacturaService.eliminar_o_rechazar`, que cancela en cascada los pagos),
        así que este caso en la práctica ya no se alcanza. Si por algún camino residual
        SÍ se alcanzara con `cobrada` todavía puesta, cae al mismo `return` de abajo (no
        hace nada) en vez de tronar — no es su responsabilidad revertir el cobro, esa
        vive en F3.

        - `facturada` → vuelve a `orden_cerrada`: queda lista para facturarse de nuevo.
        - cualquier otro (incluida `cobrada`, caso residual de arriba) → no hace nada.
          Cubre sin enumerarlas las cancelaciones desde `preparada` y
          `enviada_a_timbrado`: ahí el handoff nunca llegó a ocurrir (se dispara al
          TIMBRAR), así que la orden sigue en `orden_cerrada` y no hay qué revertir.
        """
        obj = self._get_or_404(orden_id)
        if obj.estatus_orden != EstatusOrden.FACTURADA.value:
            return  # el handoff nunca ocurrió, o la orden ya bajó por otro camino
        obj.estatus_orden = EstatusOrden.ORDEN_CERRADA.value

    # ── Handoff con F3 (Cobranza) ─────────────────────────────────────────────
    def marcar_cobrada(self, orden_id: uuid.UUID) -> None:
        """`facturada → cobrada`. La DISPARA F3 cuando `CobranzaFactura.estatus_cobro`
        llega a `cobrada` (pago total recibido) — cierra la cascada de 3 pasos
        `CobranzaFactura → FacturaCliente → OrdenCliente` anticipada desde F2 (el
        comentario `# la dispara F3, no F2` en `TRANSICIONES`, y `FROZEN_STATES_OC` ya
        incluían `cobrada` a la espera de este método).

        Mismo contrato que `marcar_facturada`: **no hace `commit`** (el llamador la
        invoca con la misma sesión, antes de su propio commit) e **idempotente** (si ya
        está `cobrada` no hace nada, para poder recalcular sin romper si un pago se
        recibe dos veces por error de captura y se corrige).

        A diferencia de `marcar_facturada`/`revertir_facturacion`, esta transición
        **no se revierte desde aquí mismo**: tiene su gemelo hacia atrás,
        `revertir_cobro` (ADR-286), pero ese vive del lado de F3
        (`PagoClienteService.cancelar`), que ya validó ANTES de llamarlo que ninguna
        comisión (agencia/vendedor/afiliado) se haya comprometido basándose en este
        estado — este método no vuelve a validar nada, confía en ese punto de entrada
        único.
        """
        obj = self._get_or_404(orden_id)
        if obj.estatus_orden == EstatusOrden.COBRADA.value:
            return  # ya cobrada: idempotente
        if obj.estatus_orden != EstatusOrden.FACTURADA.value:
            raise StateTransitionError(
                "Solo una orden en 'facturada' puede pasar a 'cobrada'.",
                detalles={"orden_id": str(orden_id), "estatus_orden": obj.estatus_orden},
            )
        obj.estatus_orden = EstatusOrden.COBRADA.value

    def revertir_cobro(self, orden_id: uuid.UUID) -> None:
        """`cobrada → facturada`. Gemelo hacia atrás de `marcar_cobrada` (ADR-286) — la
        DISPARA F3 (`PagoClienteService.cancelar`, vía
        `FacturaClienteService.revertir_cobro`) al cancelar el pago que había completado
        el cobro de la `FacturaCliente` ligada.

        Mismo contrato que `revertir_facturacion`: **no hace `commit`** (el llamador la
        invoca con la misma sesión, antes de su propio commit) y **no valida nada por su
        cuenta** — quien llama a este método (la cascada completa, desde
        `PagoClienteService.cancelar`) ya confirmó, ANTES de tocar cualquier fila, que
        ninguna `FacturaAgencia`/`FacturaVendedor`/`FacturaAfiliado` se autorizó o pagó
        basándose en que esta orden estaba `cobrada` (eso sí sería un hecho consumado
        imposible de deshacer limpiamente). Si ese punto de entrada cambiara y llamara
        aquí sin validar, este método avanzaría la reversa igual — por diseño es "tonto",
        igual que su gemelo.
        """
        obj = self._get_or_404(orden_id)
        if obj.estatus_orden != EstatusOrden.COBRADA.value:
            return  # nunca llegó a cobrada (o ya se revirtió): nada que hacer
        obj.estatus_orden = EstatusOrden.FACTURADA.value


# ── Dependencia + router ──────────────────────────────────────────────────────
def get_orden_cliente_service(db: Session = Depends(get_db)) -> OrdenClienteService:
    repo = OrdenClienteRepository(
        db,
        OrdenCliente,
        search_columns=[OrdenCliente.folio_orden, OrdenCliente.numero_orden_cliente],
        # ADR-275 (petición del usuario): el folio ya no sirve como clave de orden —
        # ordenar como TEXTO deja de equivaler a ordenar por antigüedad en cuanto
        # conviven folios con y sin ceros a la izquierda. `created_at` es monótono con
        # el consecutivo y no depende del formato del folio.
        # ADR-285: DESCENDENTE — más reciente primero. Antes esto lo resolvía un
        # `.sort()` adicional en el frontend (`OrdenClienteListPage.tsx`) sobre el
        # arreglo completo ya cargado; al pasar a paginación real contra el backend, el
        # orden natural de la consulta tiene que ser el mismo que el usuario ya veía.
        default_order_by=[OrdenCliente.created_at.desc(), OrdenCliente.folio_orden],
    )
    return OrdenClienteService(repo)


router_clientes = APIRouter(prefix="/clientes", tags=["ordenes:clientes"])


@router_clientes.get("", response_model=Page[OrdenClienteRead])
def listar_ordenes_cliente(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    q: str | None = Query(
        None, description="Búsqueda por folio, número de orden del cliente o nombre del anunciante"
    ),
    estatus_orden: EstatusOrden | None = Query(None, description="Filtro por estatus_orden"),
    anunciante_id: uuid.UUID | None = Query(None),
    agencia_id: uuid.UUID | None = Query(None),
    vendedor_principal_id: uuid.UUID | None = Query(None),
    contrato_id: uuid.UUID | None = Query(None),
    listas_para_cerrar: bool | None = Query(
        None,
        description=(
            "Filtra las órdenes en gestión de estaciones con TODAS sus OrdenEstacion "
            "ya 'cerrada' (bandeja 'Listas para cerrar')"
        ),
    ),
    activas: bool | None = Query(
        None, description="Excluye 'facturada'/'cobrada'/'cancelada' (pill 'Activas')"
    ),
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> Page[OrdenClienteRead]:
    return svc.list(
        OrdenClienteListParams(
            page=page,
            size=size,
            q=q,
            estatus_orden=estatus_orden,
            anunciante_id=anunciante_id,
            agencia_id=agencia_id,
            vendedor_principal_id=vendedor_principal_id,
            contrato_id=contrato_id,
            listas_para_cerrar=listas_para_cerrar,
            activas=activas,
        )
    )


@router_clientes.get("/{item_id}", response_model=OrdenClienteRead)
def obtener_orden_cliente(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> OrdenClienteRead:
    return svc.get(item_id)


@router_clientes.get(
    "/{item_id}/historial-comisiones", response_model=list[audit.LogCambioParametroRead]
)
def historial_comisiones_orden_cliente(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> Sequence[audit.LogCambioParametroRead]:
    """Historial de cambios a los % de comisión snapshot (ADR-029) de una OrdenCliente."""
    return svc.historial_comisiones(item_id)


# ── Escritura (Tanda 5) ────────────────────────────────────────────────────────
@router_clientes.post("", response_model=OrdenClienteRead, status_code=201)
def crear_orden_cliente(
    payload: OrdenClienteCreate,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:crear")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> OrdenClienteRead:
    """Alta de OrdenCliente/"Orden de Servicio" (Ventas). Nace directo en `capturada`
    (ADR-100: sin checklist de Vo.Bo.)."""
    return svc.create(payload, usuario)


@router_clientes.put("/{item_id}", response_model=OrdenClienteRead)
def actualizar_orden_cliente(
    item_id: uuid.UUID,
    payload: OrdenClienteUpdate,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> OrdenClienteRead:
    """Edición normal (Ventas). 409 si la orden está en un estado congelado
    (`orden_cerrada`/`facturada`/`cobrada`)."""
    return svc.update(item_id, payload, usuario)


@router_clientes.patch("/{item_id}/comisiones", response_model=OrdenClienteRead)
def actualizar_comisiones_orden_cliente(
    item_id: uuid.UUID,
    payload: OrdenClienteComisionesUpdate,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> OrdenClienteRead:
    """Único canal para editar % de comisión DESPUÉS de la captura inicial — permiso
    de ROUTER deliberadamente `ordenes:leer` (Dirección solo tiene lectura del módulo);
    la autorización real (solo Dirección/Admin) se valida DENTRO del servicio, ver su
    docstring. 403 si el área no es Dirección/Admin; 400 si cambia algo sin
    `motivo_cambio`."""
    return svc.actualizar_comisiones(item_id, payload, usuario)


@router_clientes.post("/{item_id}/cerrar", response_model=OrdenClienteRead)
def cerrar_orden_cliente(
    item_id: uuid.UUID,
    payload: OrdenClienteCerrarIn,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> OrdenClienteRead:
    """Transición a `orden_cerrada`. 409 si la orden no está en `en_transmision`/
    `en_verificacion`, si no tiene ninguna OrdenEstacion, o si alguna no está `cerrada`.
    Rellena % de comisión que hayan quedado `null` con el default del catálogo."""
    return svc.cerrar(item_id, payload, usuario)


# ── Documentos adicionales del Cierre (petición del usuario, 2026-12-21) ────────────
@router_clientes.get("/{item_id}/documentos", response_model=list[OrdenClienteDocumentoRead])
def listar_documentos_orden_cliente(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> Sequence[OrdenClienteDocumentoRead]:
    """Documentos adicionales subidos en el Cierre de esta orden."""
    return svc.documentos(item_id)


@router_clientes.post(
    "/{item_id}/documentos", response_model=OrdenClienteDocumentoRead, status_code=201
)
def agregar_documento_orden_cliente(
    item_id: uuid.UUID,
    archivo: UploadFile = File(...),
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> OrdenClienteDocumentoRead:
    """Sube un documento adicional (cualquier formato salvo ejecutables/scripts,
    ≤ `S3_MAX_PDF_BYTES`) y lo agrega a la lista de esta orden — 404 si no existe."""
    return svc.agregar_documento(item_id, archivo, usuario, almacenamiento)


@router_clientes.get("/{item_id}/documentos/{documento_id}/archivo")
def descargar_documento_orden_cliente(
    item_id: uuid.UUID,
    documento_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> Response:
    documento = svc.obtener_documento(item_id, documento_id)
    contenido = almacenamiento.obtener(documento.ref)
    extension = (
        documento.nombre_archivo.rsplit(".", 1)[-1] if "." in documento.nombre_archivo else ""
    )
    return Response(
        content=contenido,
        media_type=content_type_de_extension(extension),
        headers={"Content-Disposition": f'attachment; filename="{documento.nombre_archivo}"'},
    )


@router_clientes.delete("/{item_id}/documentos/{documento_id}", status_code=204)
def eliminar_documento_orden_cliente(
    item_id: uuid.UUID,
    documento_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenClienteService = Depends(get_orden_cliente_service),
) -> None:
    """Quita un documento de la lista (el objeto en S3 no se borra, ver docstring del
    servicio)."""
    svc.eliminar_documento(item_id, documento_id, usuario)

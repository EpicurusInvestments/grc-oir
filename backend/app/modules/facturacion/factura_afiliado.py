"""FacturaAfiliado + FacturaAfiliadoOrden (F2) — factura que OIR RECIBE del afiliado.

Es un COSTO, no un ingreso: la emisora factura a OIR por los servicios de transmisión.
La captura es de **CxP** (no de Facturación — ver la matriz de la ficha), por eso su
permiso es `costos:*` y no `facturacion:*`.

`FacturaAfiliadoOrden` es la tabla N:M que reparte el costo de UNA factura entre varias
`OrdenEstacion` **cerradas**. Vive en este archivo, junto a su padre, con el mismo
criterio que `OrdenEstacionDia` vive dentro de `orden_estacion.py` en F1.

La validación de que la OE esté `cerrada` es una regla de NEGOCIO: se implementa en el
servicio (Tanda 2), no en el esquema — un CHECK no puede leer otra tabla, y una FK no
puede condicionarse a un estado.

`updated_at` es ADITIVO: la spec solo pide `created_at` para esta entidad, pero el
CLAUDE.md §6 lo exige en toda entidad y F1 ya sentó el precedente (se agregó a las tres
entidades de F1 que la spec tampoco lo pedía). Decisión confirmada para F2.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    Unicode,
    UniqueConstraint,
    Uuid,
    func,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.db import Base, datetime2, fecha_sql, get_db, texto_largo
from app.core.errors import ConflictError, DomainError, PermissionDeniedError, StateTransitionError
from app.core.security import Area, CurrentUser, requiere_permiso
from app.shared.base_repository import BaseRepository
from app.shared.base_service import BaseService
from app.shared.schemas import ListParams, Page


class EstatusFacturaProveedor(StrEnum):
    """Estados de las facturas que OIR RECIBE (afiliado, agencia y vendedor comparten
    estos 3 valores). Se define UNA vez aquí y `factura_agencia.py`/`factura_vendedor.py`
    lo importan — mismo criterio que `EstatusOrden`, definido en `orden_cliente.py` y
    reutilizado por `orden_estacion.py` en F1.

    ADR-282 (petición del usuario, con captura): se quitó el estatus intermedio
    `en_revision` — antes `recibida → en_revision → autorizada`, ahora `recibida →
    autorizada` directo. `recibida → autorizada` sigue sin ejecutarlo quien capturó: es
    de Dirección/Admin (regla de área explícita en el servicio, Tanda 2 — mismo patrón
    que el canal de comisiones de F1, que tampoco se resuelve con la matriz RBAC de
    módulo).
    """

    RECIBIDA = "recibida"
    AUTORIZADA = "autorizada"
    PAGADA = "pagada"


_ESTATUS_PROVEEDOR_SQL = ", ".join(f"'{e.value}'" for e in EstatusFacturaProveedor)

#: Dinero cuantizado a centavos, igual que F1 y `factura_cliente.py`.
CENTAVOS = Decimal("0.01")


# ── Modelo ──────────────────────────────────────────────────────────────────────
class FacturaAfiliado(Base):
    __tablename__ = "factura_afiliado"
    __table_args__ = (
        CheckConstraint(
            f"estatus_factura_afiliado IN ({_ESTATUS_PROVEEDOR_SQL})",
            name="ck_factura_afiliado_estatus",
        ),
        CheckConstraint("monto_factura_afiliado >= 0", name="ck_factura_afiliado_monto"),
        CheckConstraint("iva_factura_afiliado >= 0", name="ck_factura_afiliado_iva"),
        CheckConstraint("total_factura_afiliado >= 0", name="ck_factura_afiliado_total"),
        # Invariante de suma exacta con `ROUND(x, 2)` en ambos lados (ADR-039): ver la
        # explicación completa en `factura_cliente.py`. Aquí el IVA es CAPTURADO (la
        # spec lo marca "Manual": la factura del afiliado puede traer un IVA que no sea
        # exactamente el 16% — retenciones, exentos), así que NO se agrega un CHECK
        # `iva = monto * 0.16` como sí lo lleva FacturaCliente.
        CheckConstraint(
            "ROUND(total_factura_afiliado, 2) = "
            "ROUND(monto_factura_afiliado + iva_factura_afiliado, 2)",
            name="ck_factura_afiliado_total_suma",
        ),
    )

    factura_afiliado_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    afiliado_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "afiliado.afiliado_id", name="fk_factura_afiliado_afiliado", ondelete="NO ACTION"
        )
    )
    # Heredado del catálogo Afiliado al capturar (spec: origen "Derivado").
    razon_social_afiliada: Mapped[str | None] = mapped_column(Unicode(200), default=None)
    factura_emisora: Mapped[str] = mapped_column(Unicode(50))
    fecha_factura_afiliado: Mapped[date] = mapped_column(fecha_sql())

    monto_factura_afiliado: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    iva_factura_afiliado: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    # Calculado en el servicio: monto + iva.
    total_factura_afiliado: Mapped[Decimal] = mapped_column(Numeric(14, 2))

    archivo_nombre: Mapped[str | None] = mapped_column(Unicode(255), default=None)
    # CLAVE del almacenamiento (S3/local), no una ruta de disco (ADR-042).
    archivo_path: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    # ADITIVO: la factura del afiliado se sube en PDF y XML por separado (mismo patrón
    # que `FacturaCliente.xml_path`/`pdf_path` — CLAVE de almacenamiento, no nombre +
    # ruta). `archivo_nombre`/`archivo_path` (arriba) quedan sin tocar por compatibilidad,
    # aunque en la práctica no los llena ninguna pantalla todavía.
    archivo_pdf_path: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    archivo_xml_path: Mapped[str | None] = mapped_column(Unicode(500), default=None)

    estatus_factura_afiliado: Mapped[str] = mapped_column(
        Unicode(20), default=EstatusFacturaProveedor.RECIBIDA.value
    )

    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "usuario.usuario_id", name="fk_factura_afiliado_created_by", ondelete="NO ACTION"
        )
    )
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)
    # ADITIVO (la spec no lo pide) — ver docstring del módulo.
    updated_at: Mapped[datetime | None] = mapped_column(
        datetime2(), default=None, onupdate=datetime.now
    )


class FacturaAfiliadoOrden(Base):
    """Reparto del costo de una factura de afiliado entre varias OrdenEstacion cerradas."""

    __tablename__ = "factura_afiliado_orden"
    __table_args__ = (
        # Una OE no puede asignarse dos veces a la MISMA factura (el reparto sería
        # ambiguo). Sí puede aparecer en facturas distintas: la spec no lo prohíbe y el
        # negocio lo permite (una emisora puede facturar en parcialidades).
        UniqueConstraint(
            "factura_afiliado_id",
            "orden_estacion_id",
            name="uq_factura_afiliado_orden_factura_oe",
        ),
        CheckConstraint("monto_asignado >= 0", name="ck_factura_afiliado_orden_monto"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    factura_afiliado_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "factura_afiliado.factura_afiliado_id",
            name="fk_factura_afiliado_orden_factura",
            ondelete="NO ACTION",
        )
    )
    orden_estacion_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "orden_estacion.orden_estacion_id",
            name="fk_factura_afiliado_orden_oe",
            ondelete="NO ACTION",
        )
    )
    monto_asignado: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    notas_asignacion: Mapped[str | None] = mapped_column(texto_largo(), default=None)


# ── Schemas de lectura (Tanda 1) ─────────────────────────────────────────────────
class FacturaAfiliadoOrdenRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    factura_afiliado_id: uuid.UUID
    orden_estacion_id: uuid.UUID
    monto_asignado: Decimal
    notas_asignacion: str | None = None
    # Se resuelven en el servicio, en lote (mismo criterio que `ordenes_asignadas` en
    # `FacturaAfiliadoRead`): sin esto, la pantalla solo podía mostrar el UUID crudo de
    # la OE en la lista de asignaciones — el combo del alta sí muestra folio/estación
    # porque los trae de otro endpoint (`ordenes-facturables`), pero aquí no había de
    # dónde sacarlos hasta ahora.
    folio_orden_estacion: str = ""
    nombre_estacion: str | None = None
    #: Folio de la `OrdenCliente` ("orden de servicio") padre de esta OE — petición del
    #: usuario: desplegarlo como badge en el detalle de Requisiciones (Cobranza, F3).
    folio_orden: str = ""


class FacturaAfiliadoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    factura_afiliado_id: uuid.UUID
    afiliado_id: uuid.UUID
    razon_social_afiliada: str | None = None
    factura_emisora: str
    fecha_factura_afiliado: date
    monto_factura_afiliado: Decimal
    iva_factura_afiliado: Decimal
    total_factura_afiliado: Decimal
    archivo_nombre: str | None = None
    archivo_path: str | None = None
    archivo_pdf_path: str | None = None
    archivo_xml_path: str | None = None
    estatus_factura_afiliado: str
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime | None = None
    # Se resuelve en el servicio, en lote, para la lista (columna "OE Asig." de la
    # pantalla aprobada) — no es una columna de esta tabla, sino un conteo sobre
    # `FacturaAfiliadoOrden` (mismo criterio que `empresa_facturadora`/`folio_orden` en
    # `FacturaClienteRead`: se llena DESPUÉS de `model_validate`, con una sola consulta
    # por página en vez de N+1).
    ordenes_asignadas: int = 0


class OrdenEstacionFacturableAfiliadoRead(BaseModel):
    """Fila del combo "Folio de la Orden Interna" (alta de FacturaAfiliado): una OE
    `cerrada` del afiliado elegido, con lo que la emisora le cobra a OIR por ella —
    de ahí se precargan Monto/IVA/Total (editables) al elegir un folio."""

    model_config = ConfigDict(from_attributes=True)

    orden_estacion_id: uuid.UUID
    folio_orden_estacion: str
    nombre_estacion: str | None = None
    importe_emisora: Decimal
    iva_emisora: Decimal
    total_emisora: Decimal


class FacturaAfiliadoListParams(ListParams):
    """Hereda `activo` sin exponerlo: esta entidad no tiene baja lógica (ADR-035)."""

    afiliado_id: uuid.UUID | None = None
    estatus_factura_afiliado: str | None = None


# ── Schemas de escritura (Tanda 2) ───────────────────────────────────────────────
# Transiciones permitidas. `autorizada` exige área Dirección/Admin (ver el servicio).
# ADR-282: ya no hay paso intermedio `en_revision`. "Devolver a capturista" (frontend)
# es la misma transición `recibida -> recibida`, idempotente (ver `transicionar()`): no
# cambia el estatus, solo permite que Dirección deje la factura donde estaba tras
# revisarla sin autorizarla.
TRANSICIONES_PROVEEDOR: dict[str, set[str]] = {
    EstatusFacturaProveedor.RECIBIDA.value: {EstatusFacturaProveedor.AUTORIZADA.value},
    EstatusFacturaProveedor.AUTORIZADA.value: {EstatusFacturaProveedor.PAGADA.value},
    EstatusFacturaProveedor.PAGADA.value: set(),  # terminal
}


class FacturaAfiliadoCreate(BaseModel):
    """Captura de CxP. `razon_social_afiliada` y `total_factura_afiliado` NO se aceptan:
    la primera se hereda del catálogo Afiliado y la segunda se calcula."""

    model_config = ConfigDict(extra="forbid")

    afiliado_id: uuid.UUID
    factura_emisora: str = Field(min_length=1, max_length=50)
    fecha_factura_afiliado: date
    monto_factura_afiliado: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    # IVA CAPTURADO, no derivado: la factura del afiliado puede traer retenciones o
    # conceptos exentos (spec lo marca "Manual"), así que no se le impone el 16%.
    iva_factura_afiliado: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    archivo_nombre: str | None = Field(default=None, max_length=255)
    archivo_path: str | None = Field(default=None, max_length=500)
    archivo_pdf_path: str | None = Field(default=None, max_length=500)
    archivo_xml_path: str | None = Field(default=None, max_length=500)
    # Opcional: folios elegidos en el combo "Folio de la Orden Interna" del alta (permite
    # varios) — la factura queda asignada a cada una en la MISMA transacción (ADR
    # nuevo, ver docs/arquitectura.md), evitando el paso manual de "+ Asignar OE" para
    # el caso común. Cada una debe estar `cerrada`; no hay tope de "ya asignada": la
    # spec permite facturar una OE en parcialidades (ver
    # `FacturaAfiliadoOrden.__table_args__`). El monto asignado a cada una es su propio
    # `importe_emisora` — no una repartición manual del subtotal de la factura.
    ordenes_estacion_ids: list[uuid.UUID] = Field(default_factory=list)


class FacturaAfiliadoUpdate(BaseModel):
    """Edición: hace todo lo que hace el alta (petición del usuario), incluido
    reasignar el afiliado y editar qué OI tiene asignadas — mismo criterio que
    `FacturaAfiliadoCreate.ordenes_estacion_ids`: si se manda, el servicio deja las
    asignaciones EXACTAMENTE como pide la lista (agrega las nuevas, quita las que ya no
    están, deja intactas las que siguen). `None` (campo omitido) = no tocar
    asignaciones; `[]` = quitarlas todas."""

    model_config = ConfigDict(extra="forbid")

    afiliado_id: uuid.UUID | None = None
    factura_emisora: str | None = Field(default=None, min_length=1, max_length=50)
    fecha_factura_afiliado: date | None = None
    monto_factura_afiliado: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    iva_factura_afiliado: Decimal | None = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    archivo_nombre: str | None = Field(default=None, max_length=255)
    archivo_path: str | None = Field(default=None, max_length=500)
    archivo_pdf_path: str | None = Field(default=None, max_length=500)
    archivo_xml_path: str | None = Field(default=None, max_length=500)
    ordenes_estacion_ids: list[uuid.UUID] | None = None


class AsignarOrdenIn(BaseModel):
    """Asignación de una porción del costo a una OrdenEstacion CERRADA."""

    model_config = ConfigDict(extra="forbid")

    orden_estacion_id: uuid.UUID
    monto_asignado: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    notas_asignacion: str | None = None


class TransicionProveedorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estatus: str


# ── Repositorio ───────────────────────────────────────────────────────────────
class FacturaAfiliadoRepository(BaseRepository[FacturaAfiliado]):
    def _apply_filters(self, stmt: Any, params: ListParams) -> Any:
        # NO se llama a super()._apply_filters: la base filtra por `model.activo`.
        afiliado_id = getattr(params, "afiliado_id", None)
        if afiliado_id is not None:
            stmt = stmt.where(FacturaAfiliado.afiliado_id == afiliado_id)
        estatus = getattr(params, "estatus_factura_afiliado", None)
        if estatus is not None:
            stmt = stmt.where(FacturaAfiliado.estatus_factura_afiliado == estatus)
        if params.q:
            patron = f"%{params.q.strip()}%"
            stmt = stmt.where(
                FacturaAfiliado.factura_emisora.ilike(patron)
                | FacturaAfiliado.razon_social_afiliada.ilike(patron)
            )
        return stmt

    def listar_asignaciones(self, factura_afiliado_id: uuid.UUID) -> list[FacturaAfiliadoOrden]:
        return list(
            self.db.scalars(
                select(FacturaAfiliadoOrden)
                .where(FacturaAfiliadoOrden.factura_afiliado_id == factura_afiliado_id)
                .order_by(FacturaAfiliadoOrden.id)
            ).all()
        )


# ── Servicio ──────────────────────────────────────────────────────────────────
class FacturaAfiliadoService(
    BaseService[FacturaAfiliado, FacturaAfiliadoCreate, FacturaAfiliadoUpdate, FacturaAfiliadoRead]
):
    """Captura de CxP, máquina de estados con autorización de Dirección/Admin, y reparto
    del costo entre OrdenEstacion cerradas."""

    read_schema = FacturaAfiliadoRead
    entidad = "FacturaAfiliado"

    def __init__(self, repo: FacturaAfiliadoRepository) -> None:
        super().__init__(repo)
        self._repo = repo

    def asignaciones(self, factura_afiliado_id: uuid.UUID) -> list[FacturaAfiliadoOrdenRead]:
        self._get_or_404(factura_afiliado_id)
        leidas = [
            FacturaAfiliadoOrdenRead.model_validate(a)
            for a in self._repo.listar_asignaciones(factura_afiliado_id)
        ]
        datos_oe = self._datos_oe(leidas)
        for a in leidas:
            folio_oe, nombre, folio_orden = datos_oe.get(a.orden_estacion_id, ("", None, ""))
            a.folio_orden_estacion = folio_oe
            a.nombre_estacion = nombre
            a.folio_orden = folio_orden
        return leidas

    def _datos_oe(
        self, asignaciones: list[FacturaAfiliadoOrdenRead]
    ) -> dict[uuid.UUID, tuple[str, str | None, str]]:
        """Folio de la OE, estación y folio de la `OrdenCliente` padre, de las OE de una
        factura, en UNA consulta — mismo patrón por lote que `_conteo_asignaciones`. Sin
        esto, la lista de asignaciones solo podía mostrar el UUID crudo de la OE
        (pantalla aprobada: folio + estación; el folio de la orden de servicio se
        agrega para el badge del detalle de Requisiciones en Cobranza, F3)."""
        from app.modules.catalogos.estacion import Estacion
        from app.modules.ordenes.orden_cliente import OrdenCliente
        from app.modules.ordenes.orden_estacion import OrdenEstacion

        ids = {a.orden_estacion_id for a in asignaciones}
        if not ids:
            return {}
        filas = self._repo.db.execute(
            select(
                OrdenEstacion.orden_estacion_id,
                OrdenEstacion.folio_orden_estacion,
                Estacion.nombre_estacion,
                OrdenCliente.folio_orden,
            )
            .join(Estacion, Estacion.estacion_id == OrdenEstacion.estacion_id)
            .join(OrdenCliente, OrdenCliente.orden_id == OrdenEstacion.orden_id)
            .where(OrdenEstacion.orden_estacion_id.in_(ids))
        ).all()
        return {fila[0]: (fila[1], fila[2], fila[3]) for fila in filas}

    def _conteo_asignaciones(
        self, facturas: list[FacturaAfiliadoRead]
    ) -> dict[uuid.UUID, int]:
        """Cuántas OrdenEstacion tiene asignadas cada factura de una página, en UNA
        consulta (columna "OE Asig." de la pantalla aprobada) — mismo patrón por lote
        que `_nombres_emisoras` en `factura_cliente.py`."""
        ids = {f.factura_afiliado_id for f in facturas}
        if not ids:
            return {}
        filas = self._repo.db.execute(
            select(
                FacturaAfiliadoOrden.factura_afiliado_id, func.count(FacturaAfiliadoOrden.id)
            )
            .where(FacturaAfiliadoOrden.factura_afiliado_id.in_(ids))
            .group_by(FacturaAfiliadoOrden.factura_afiliado_id)
        ).all()
        return {fila[0]: fila[1] for fila in filas}

    def _enriquecida(self, leida: FacturaAfiliadoRead) -> FacturaAfiliadoRead:
        """Enriquece UNA lectura (alta/edición/transiciones) con `ordenes_asignadas` —
        mismo criterio que `_enriquecida` en `factura_cliente.py`: sin esto, la
        respuesta de un alta con OI ya asignadas mostraría el conteo en 0 hasta el
        próximo GET."""
        leida.ordenes_asignadas = self._conteo_asignaciones([leida]).get(
            leida.factura_afiliado_id, 0
        )
        return leida

    def list(self, params: ListParams) -> Page[FacturaAfiliadoRead]:
        pagina = super().list(params)
        conteos = self._conteo_asignaciones(pagina.items)
        for f in pagina.items:
            f.ordenes_asignadas = conteos.get(f.factura_afiliado_id, 0)
        return pagina

    def get(self, id_: Any) -> FacturaAfiliadoRead:
        return self._enriquecida(super().get(id_))

    def ordenes_facturables(
        self, afiliado_id: uuid.UUID, excluir_de_factura_id: uuid.UUID | None = None
    ) -> list[OrdenEstacionFacturableAfiliadoRead]:
        """OE `cerrada` del afiliado — combo "Folio de la Orden Interna" del alta.

        Excluye las que YA tienen una `FacturaAfiliadoOrden` registrada en OTRA factura
        (petición del usuario, con captura: "en el combo no deberían aparecer las
        órdenes que ya tengan una factura registrada") — revierte la decisión anterior
        de permitir "parcialidades" (una OE facturada en más de una factura), que la
        spec no prohibía pero que en la práctica el usuario no quiere. Al EDITAR una
        factura, `excluir_de_factura_id` es el id de esa misma factura: sus propias
        asignaciones no cuentan como "ya facturadas" — si no, desaparecerían del combo
        mientras se edita esa factura.
        """
        from app.modules.catalogos.estacion import Estacion
        from app.modules.ordenes.orden_estacion import EstatusOrdenEstacion, OrdenEstacion

        db = self._repo.db
        ya_facturadas_stmt = select(FacturaAfiliadoOrden.orden_estacion_id)
        if excluir_de_factura_id is not None:
            ya_facturadas_stmt = ya_facturadas_stmt.where(
                FacturaAfiliadoOrden.factura_afiliado_id != excluir_de_factura_id
            )
        ya_facturadas = set(db.scalars(ya_facturadas_stmt).all())

        filas = db.execute(
            select(
                OrdenEstacion.orden_estacion_id,
                OrdenEstacion.folio_orden_estacion,
                Estacion.nombre_estacion,
                OrdenEstacion.importe_emisora,
                OrdenEstacion.iva_emisora,
                OrdenEstacion.total_emisora,
            )
            .join(Estacion, Estacion.estacion_id == OrdenEstacion.estacion_id)
            .where(
                Estacion.afiliado_id == afiliado_id,
                OrdenEstacion.estatus == EstatusOrdenEstacion.CERRADA.value,
            )
            # ADR-275: ordenar por `created_at`, no por el folio como texto.
            .order_by(OrdenEstacion.created_at)
        ).all()
        return [
            OrdenEstacionFacturableAfiliadoRead(
                orden_estacion_id=f.orden_estacion_id,
                folio_orden_estacion=f.folio_orden_estacion,
                nombre_estacion=f.nombre_estacion,
                importe_emisora=f.importe_emisora,
                iva_emisora=f.iva_emisora,
                total_emisora=f.total_emisora,
            )
            for f in filas
            if f.orden_estacion_id not in ya_facturadas
        ]

    def _validar_ordenes_estacion(self, ids: list[uuid.UUID]) -> list[Any]:
        """Valida una lista de OI para el combo del alta/edición: sin repetidos, cada
        una debe existir y estar `cerrada`. Devuelve las `OrdenEstacion` ya validadas,
        en el mismo orden — compartido por `create()` y `update()` (vía
        `_aplicar_asignaciones()`) para no duplicar esta regla de negocio."""
        from app.modules.ordenes.orden_estacion import EstatusOrdenEstacion, OrdenEstacion

        db = self._repo.db
        oes: list[OrdenEstacion] = []
        ids_vistos: set[uuid.UUID] = set()
        for oe_id in ids:
            if oe_id in ids_vistos:
                raise DomainError(
                    "La misma OrdenEstacion no puede repetirse en la misma factura.",
                    detalles={"orden_estacion_id": str(oe_id)},
                )
            ids_vistos.add(oe_id)
            oe = db.get(OrdenEstacion, oe_id)
            if oe is None:
                raise DomainError(
                    "La OrdenEstacion indicada no existe.",
                    detalles={"orden_estacion_id": str(oe_id)},
                )
            if oe.estatus != EstatusOrdenEstacion.CERRADA.value:
                raise DomainError(
                    "Solo se puede asignar costo a una OrdenEstacion 'cerrada'.",
                    detalles={"orden_estacion_id": str(oe_id), "estatus": oe.estatus},
                )
            oes.append(oe)
        return oes

    def _aplicar_asignaciones(self, obj: FacturaAfiliado, nuevas_oes: list[Any]) -> None:
        """Deja las asignaciones de la factura EXACTAMENTE como pide `nuevas_oes` (ya
        validadas por `_validar_ordenes_estacion`): agrega las OI nuevas (con su propio
        `importe_emisora`, mismo criterio que `create()`) y quita las que ya no están —
        las que siguen se dejan intactas, sin recalcular su `monto_asignado` aunque el
        `importe_emisora` de la OE haya cambiado desde que se asignó (edición: "hacer
        todo como en la creación", petición del usuario, pero sin alterar en silencio
        un monto ya comprometido)."""
        db = self._repo.db
        existentes = {
            a.orden_estacion_id: a
            for a in self._repo.listar_asignaciones(obj.factura_afiliado_id)
        }
        ids_nuevos = {oe.orden_estacion_id for oe in nuevas_oes}

        for oe_id, asignacion in existentes.items():
            if oe_id not in ids_nuevos:
                db.delete(asignacion)

        for oe in nuevas_oes:
            if oe.orden_estacion_id in existentes:
                continue
            db.add(
                FacturaAfiliadoOrden(
                    id=uuid4(),
                    factura_afiliado_id=obj.factura_afiliado_id,
                    orden_estacion_id=oe.orden_estacion_id,
                    monto_asignado=Decimal(oe.importe_emisora).quantize(CENTAVOS),
                    notas_asignacion=None,
                )
            )
        db.commit()

    # ── Captura ───────────────────────────────────────────────────────────────
    def create(self, data: FacturaAfiliadoCreate, usuario: CurrentUser) -> FacturaAfiliadoRead:
        from app.modules.catalogos.afiliado import Afiliado
        from app.modules.usuarios.lookup import resolver_usuario_id

        db = self._repo.db
        afiliado = db.get(Afiliado, data.afiliado_id)
        if afiliado is None:
            raise DomainError(
                "El afiliado indicado no existe.", detalles={"afiliado_id": str(data.afiliado_id)}
            )

        oes = self._validar_ordenes_estacion(data.ordenes_estacion_ids)

        monto = Decimal(data.monto_factura_afiliado).quantize(CENTAVOS)
        iva = Decimal(data.iva_factura_afiliado).quantize(CENTAVOS)
        obj = FacturaAfiliado(
            factura_afiliado_id=uuid4(),
            **data.model_dump(
                exclude={
                    "monto_factura_afiliado",
                    "iva_factura_afiliado",
                    "ordenes_estacion_ids",
                }
            ),
            # Heredado del catálogo (spec: origen "Derivado").
            razon_social_afiliada=afiliado.razon_social_afiliado,
            monto_factura_afiliado=monto,
            iva_factura_afiliado=iva,
            total_factura_afiliado=(monto + iva).quantize(CENTAVOS),
            estatus_factura_afiliado=EstatusFacturaProveedor.RECIBIDA.value,
            created_by=resolver_usuario_id(db, usuario.username),
        )
        db.add(obj)
        for oe in oes:
            # A diferencia de `asignar_orden()` (un monto libre que Facturación decide),
            # aquí el monto asignado es el propio `importe_emisora` de la OE — lo que la
            # emisora cobra por ella —, no una repartición manual del subtotal capturado.
            db.add(
                FacturaAfiliadoOrden(
                    id=uuid4(),
                    factura_afiliado_id=obj.factura_afiliado_id,
                    orden_estacion_id=oe.orden_estacion_id,
                    monto_asignado=Decimal(oe.importe_emisora).quantize(CENTAVOS),
                    notas_asignacion=None,
                )
            )
        db.commit()
        db.refresh(obj)
        return self._enriquecida(self._to_read(obj))

    def update(
        self, id_: Any, data: FacturaAfiliadoUpdate, usuario: CurrentUser
    ) -> FacturaAfiliadoRead:
        """Edición solo antes de autorizar: una vez autorizada, el monto ya sirvió de base
        para la decisión de pago. Hace todo lo que hace el alta (petición del usuario):
        puede reasignar el afiliado y editar qué OI tiene asignadas."""
        from app.modules.catalogos.afiliado import Afiliado

        obj = self._get_or_404(id_)
        if obj.estatus_factura_afiliado != EstatusFacturaProveedor.RECIBIDA.value:
            raise ConflictError(
                "Una factura autorizada o pagada ya no se edita.",
                detalles={"estatus_factura_afiliado": obj.estatus_factura_afiliado},
            )
        payload = data.model_dump(exclude_unset=True)
        # No es columna de `FacturaAfiliado` — se reconcilia aparte, después de guardar
        # el resto (mismo criterio que `create()` la excluye del `model_dump` del alta).
        ordenes_estacion_ids = payload.pop("ordenes_estacion_ids", None)
        # Se valida ANTES de tocar la factura: si la lista trae una OE repetida,
        # inexistente o no `cerrada`, la edición se rechaza completa — no se quiere un
        # afiliado/monto ya guardado con las asignaciones a medio reconciliar.
        nuevas_oes = (
            self._validar_ordenes_estacion(ordenes_estacion_ids)
            if ordenes_estacion_ids is not None
            else None
        )

        if "afiliado_id" in payload:
            afiliado = self._repo.db.get(Afiliado, payload["afiliado_id"])
            if afiliado is None:
                raise DomainError(
                    "El afiliado indicado no existe.",
                    detalles={"afiliado_id": str(payload["afiliado_id"])},
                )
            # Heredado del catálogo (spec: origen "Derivado") — igual que en el alta,
            # se re-deriva al cambiar de afiliado en vez de dejar el nombre viejo.
            payload["razon_social_afiliada"] = afiliado.razon_social_afiliado

        # Recalcular el total ANTES de guardar, en el MISMO `payload` (bug real: hacerlo
        # en una segunda escritura aparte, después de `_repo.update()`, viola a medio
        # camino el CHECK `ck_factura_afiliado_total_suma` — ese primer `UPDATE` deja
        # monto/iva nuevos con el total TODAVÍA viejo, un estado que el CHECK nunca
        # permite ni de paso. Si solo vino uno de los dos campos, el otro lo toma de
        # `obj` (el valor ya persistido, `_repo.update()` todavía no corre). Mismo
        # criterio de "una sola escritura" que ya usan Agencia/Vendedor.
        if "monto_factura_afiliado" in payload or "iva_factura_afiliado" in payload:
            nuevo_monto = payload.get("monto_factura_afiliado", obj.monto_factura_afiliado)
            nuevo_iva = payload.get("iva_factura_afiliado", obj.iva_factura_afiliado)
            payload["total_factura_afiliado"] = (
                Decimal(nuevo_monto) + Decimal(nuevo_iva)
            ).quantize(CENTAVOS)

        obj = self._repo.update(obj, payload)

        if nuevas_oes is not None:
            self._aplicar_asignaciones(obj, nuevas_oes)

        return self._enriquecida(self._to_read(obj))

    # ── Máquina de estados ────────────────────────────────────────────────────
    def transicionar(
        self,
        factura_afiliado_id: uuid.UUID,
        destino: str,
        usuario: CurrentUser,
        *,
        autorizando: bool = False,
    ) -> FacturaAfiliadoRead:
        """Autorizar exige **Dirección o Admin**, no basta el permiso de módulo.

        Es el mismo patrón que el canal de comisiones de F1: la matriz RBAC da captura a
        CxP sobre TODO el módulo de costos, así que sin este chequeo quien captura podría
        autorizar su propia factura. La regla vive en el servicio porque es una
        autorización por ACCIÓN, no por módulo, y `_nivel()` no puede expresarla.
        """
        obj = self._get_or_404(factura_afiliado_id)
        if destino not in {e.value for e in EstatusFacturaProveedor}:
            raise DomainError(f"Estatus desconocido: '{destino}'.")
        if obj.estatus_factura_afiliado == destino:
            return self._enriquecida(self._to_read(obj))  # idempotente
        if destino not in TRANSICIONES_PROVEEDOR.get(obj.estatus_factura_afiliado, set()):
            raise StateTransitionError(
                f"No se puede pasar de '{obj.estatus_factura_afiliado}' a '{destino}'.",
                detalles={"estatus": obj.estatus_factura_afiliado, "destino": destino},
            )
        if destino == EstatusFacturaProveedor.AUTORIZADA.value and not autorizando:
            # Se llega aqui por el endpoint operativo (`/estatus`), que exige
            # `costos:editar` — permiso que Direccion NO tiene. Autorizar va por su
            # canal dedicado (`/autorizar`), igual que el canal de comisiones de F1.
            raise PermissionDeniedError(
                "Autorizar va por el canal dedicado POST /{id}/autorizar "
                "(solo Direccion/Admin), no por el cambio de estatus operativo."
            )
        obj.estatus_factura_afiliado = destino
        self._repo.db.commit()
        self._repo.db.refresh(obj)
        return self._enriquecida(self._to_read(obj))

    def revertir_a_recibida(self, factura_afiliado_id: uuid.UUID) -> None:
        """Fix (petición del usuario): al cancelar la `Requisicion` (`autorizada` o
        `pagada`) ligada a esta factura, la factura vuelve a `recibida` y se VACÍA de
        asignaciones — decisión explícita del usuario para que ninguna OI quede
        asignada a la vez a esta factura (reactivada, de nuevo editable) Y a una nueva.
        `monto_factura_afiliado`/`iva_factura_afiliado` NO se tocan (siempre son
        captura manual aquí, independientes de las OI asignadas).

        "Tonta" — no valida nada (mismo contrato que `revertir_facturacion`/
        `revertir_cobro` en F1/F2: la máquina de estados hacia atrás no pasa por
        `.transicionar()`, que solo conoce transiciones hacia ADELANTE). Sin `commit`
        propio — misma sesión que el llamador (`RequisicionService._revertir_factura_
        relacionada`)."""
        obj = self._get_or_404(factura_afiliado_id)
        for fila in self._repo.listar_asignaciones(factura_afiliado_id):
            self._repo.db.delete(fila)
        obj.estatus_factura_afiliado = EstatusFacturaProveedor.RECIBIDA.value

    def _validar_cobradas_antes_de_autorizar(self, factura_afiliado_id: uuid.UUID) -> None:
        """ADR-264 (petición del usuario, con captura): no se autoriza el pago al
        afiliado hasta que el CLIENTE ya pagó la orden de servicio (OS) de la que
        proviene cada OE asignada — protege el flujo de caja (OIR no desembolsa antes de
        haber cobrado). Se revisa la `OrdenCliente` PADRE de cada OE (vía
        `OrdenEstacion.orden_id`), no `OrdenEstacion.estatus`: esa OE ya está `cerrada`
        desde que se asignó (precondición de `_validar_ordenes_estacion`) y no tiene un
        sub-estado posterior — es la OC la que sigue avanzando a `facturada`/`cobrada`
        (`FROZEN_STATES_OE` no incluye nada después de `cerrada`). Sin OE asignadas, no
        hay nada que validar (pasa libre)."""
        from app.modules.ordenes.orden_cliente import EstatusOrden, OrdenCliente
        from app.modules.ordenes.orden_estacion import OrdenEstacion

        db = self._repo.db
        filas = db.execute(
            select(OrdenCliente.folio_orden, OrdenCliente.estatus_orden)
            .join(OrdenEstacion, OrdenEstacion.orden_id == OrdenCliente.orden_id)
            .join(
                FacturaAfiliadoOrden,
                FacturaAfiliadoOrden.orden_estacion_id == OrdenEstacion.orden_estacion_id,
            )
            .where(FacturaAfiliadoOrden.factura_afiliado_id == factura_afiliado_id)
        ).all()
        pendientes = sorted(
            {f.folio_orden for f in filas if f.estatus_orden != EstatusOrden.COBRADA.value}
        )
        if pendientes:
            raise DomainError(
                "No se puede autorizar el pago: la(s) orden(es) de servicio "
                f"{', '.join(pendientes)} todavía no ha(n) sido cobrada(s) al cliente.",
                detalles={"ordenes_pendientes_de_cobro": pendientes},
            )

    def autorizar(
        self, factura_afiliado_id: uuid.UUID, usuario: CurrentUser
    ) -> FacturaAfiliadoRead:
        """CANAL DEDICADO para `recibida -> autorizada`. Solo Direccion/Admin.

        Mismo diseno que el canal de comisiones de F1 (`PATCH /clientes/{id}/comisiones`):
        el permiso del ROUTER es `costos:leer` a proposito, porque Direccion NO tiene
        `costos:editar` en la matriz (captura es de CxP) — y la autorizacion REAL se
        valida aqui, por area. Sin este canal separado, la matriz de modulo dejaria a
        Direccion fuera de una accion que la ficha le asigna explicitamente.
        """
        if usuario.area not in (Area.DIRECCION, Area.ADMIN):
            raise PermissionDeniedError(
                f"El area '{usuario.area.value}' no puede autorizar facturas de afiliado "
                "- solo Direccion."
            )
        self._validar_cobradas_antes_de_autorizar(factura_afiliado_id)
        return self.transicionar(
            factura_afiliado_id,
            EstatusFacturaProveedor.AUTORIZADA.value,
            usuario,
            autorizando=True,
        )

    # ── Reparto entre OrdenEstacion cerradas ──────────────────────────────────
    def asignar_orden(
        self, factura_afiliado_id: uuid.UUID, data: AsignarOrdenIn, usuario: CurrentUser
    ) -> FacturaAfiliadoOrdenRead:
        """La OE debe estar **cerrada** (ficha): un costo no se imputa a transmisión que
        todavía no terminó de verificarse. Es una regla de negocio, no de esquema: una FK
        no puede condicionarse al estado de la fila referida."""
        from app.modules.ordenes.orden_estacion import EstatusOrdenEstacion, OrdenEstacion

        obj = self._get_or_404(factura_afiliado_id)
        db = self._repo.db
        oe = db.get(OrdenEstacion, data.orden_estacion_id)
        if oe is None:
            raise DomainError(
                "La OrdenEstacion indicada no existe.",
                detalles={"orden_estacion_id": str(data.orden_estacion_id)},
            )
        if oe.estatus != EstatusOrdenEstacion.CERRADA.value:
            raise DomainError(
                "Solo se puede asignar costo a una OrdenEstacion 'cerrada'.",
                detalles={
                    "orden_estacion_id": str(data.orden_estacion_id),
                    "estatus": oe.estatus,
                },
            )
        duplicada = db.scalar(
            select(FacturaAfiliadoOrden)
            .where(
                FacturaAfiliadoOrden.factura_afiliado_id == factura_afiliado_id,
                FacturaAfiliadoOrden.orden_estacion_id == data.orden_estacion_id,
            )
            .limit(1)
        )
        if duplicada is not None:
            raise ConflictError(
                "Esa OrdenEstacion ya está asignada a esta factura.",
                detalles={"orden_estacion_id": str(data.orden_estacion_id)},
            )
        asignacion = FacturaAfiliadoOrden(
            id=uuid4(),
            factura_afiliado_id=obj.factura_afiliado_id,
            orden_estacion_id=data.orden_estacion_id,
            monto_asignado=Decimal(data.monto_asignado).quantize(CENTAVOS),
            notas_asignacion=data.notas_asignacion,
        )
        db.add(asignacion)
        db.commit()
        db.refresh(asignacion)
        return FacturaAfiliadoOrdenRead.model_validate(asignacion)


# ── Dependencia + router ──────────────────────────────────────────────────────
def get_factura_afiliado_service(db: Session = Depends(get_db)) -> FacturaAfiliadoService:
    # Más reciente primero (petición del usuario): al capturar una factura nueva, sube
    # hasta arriba de la lista sin importar la fecha de la factura (que puede venir de
    # una campaña ya pasada) — se ordena por `created_at`, el momento real del alta.
    # Segundo criterio (el id) por si dos facturas caen en el mismo instante: sin él,
    # la paginación dejaría de ser determinista entre esas dos filas empatadas.
    return FacturaAfiliadoService(
        FacturaAfiliadoRepository(
            db,
            FacturaAfiliado,
            default_order_by=[
                FacturaAfiliado.created_at.desc(),
                FacturaAfiliado.factura_afiliado_id,
            ],
        )
    )


router_afiliados = APIRouter(prefix="/afiliados", tags=["facturacion:afiliados"])


@router_afiliados.get("", response_model=Page[FacturaAfiliadoRead])
def listar_facturas_afiliado(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None, description="Busca en folio de la emisora y razón social"),
    afiliado_id: uuid.UUID | None = Query(None),
    estatus_factura_afiliado: str | None = Query(None),
    usuario: CurrentUser = Depends(requiere_permiso("costos:leer")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> Page[FacturaAfiliadoRead]:
    return svc.list(
        FacturaAfiliadoListParams(
            page=page,
            size=size,
            q=q,
            afiliado_id=afiliado_id,
            estatus_factura_afiliado=estatus_factura_afiliado,
        )
    )


@router_afiliados.get(
    "/ordenes-facturables", response_model=list[OrdenEstacionFacturableAfiliadoRead]
)
def listar_ordenes_facturables_afiliado(
    afiliado_id: uuid.UUID = Query(...),
    excluir_de_factura_id: uuid.UUID | None = Query(
        None, description="Al editar: no excluye las asignaciones de esta misma factura."
    ),
    usuario: CurrentUser = Depends(requiere_permiso("costos:leer")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> list[OrdenEstacionFacturableAfiliadoRead]:
    """Combo "Folio de la Orden Interna" del alta: OE `cerrada` de ese afiliado, sin
    las que ya tienen factura registrada en OTRA. Declarado ANTES de `/{item_id}` — si
    no, FastAPI intentaría parsear "ordenes-facturables" como UUID de `item_id` y
    respondería 422."""
    return svc.ordenes_facturables(afiliado_id, excluir_de_factura_id)


@router_afiliados.get("/{item_id}", response_model=FacturaAfiliadoRead)
def obtener_factura_afiliado(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("costos:leer")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> FacturaAfiliadoRead:
    return svc.get(item_id)


@router_afiliados.get("/{item_id}/ordenes", response_model=list[FacturaAfiliadoOrdenRead])
def listar_asignaciones_factura_afiliado(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("costos:leer")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> list[FacturaAfiliadoOrdenRead]:
    """Reparto de esta factura entre las OrdenEstacion a las que se asignó."""
    return svc.asignaciones(item_id)


# ── Escritura + transiciones (Tanda 2) ────────────────────────────────────────
@router_afiliados.post("", response_model=FacturaAfiliadoRead, status_code=201)
def crear_factura_afiliado(
    payload: FacturaAfiliadoCreate,
    usuario: CurrentUser = Depends(requiere_permiso("costos:crear")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> FacturaAfiliadoRead:
    return svc.create(payload, usuario)


@router_afiliados.put("/{item_id}", response_model=FacturaAfiliadoRead)
def actualizar_factura_afiliado(
    item_id: uuid.UUID,
    payload: FacturaAfiliadoUpdate,
    usuario: CurrentUser = Depends(requiere_permiso("costos:editar")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> FacturaAfiliadoRead:
    return svc.update(item_id, payload, usuario)


@router_afiliados.post("/{item_id}/estatus", response_model=FacturaAfiliadoRead)
def cambiar_estatus_factura_afiliado(
    item_id: uuid.UUID,
    payload: TransicionProveedorIn,
    usuario: CurrentUser = Depends(requiere_permiso("costos:editar")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> FacturaAfiliadoRead:
    """`recibida → autorizada → pagada` (ADR-282: ya no hay paso intermedio). También
    sirve para "Devolver a capturista" (`recibida → recibida`, idempotente). **`autorizada`
    exige área Dirección o Admin** — 403 si lo intenta el propio CxP que capturó."""
    return svc.transicionar(item_id, payload.estatus, usuario)


@router_afiliados.post(
    "/{item_id}/ordenes", response_model=FacturaAfiliadoOrdenRead, status_code=201
)
def asignar_orden_a_factura_afiliado(
    item_id: uuid.UUID,
    payload: AsignarOrdenIn,
    usuario: CurrentUser = Depends(requiere_permiso("costos:editar")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> FacturaAfiliadoOrdenRead:
    """Reparte una porción del costo a una OrdenEstacion **cerrada** (400 si no lo está)."""
    return svc.asignar_orden(item_id, payload, usuario)


@router_afiliados.post("/{item_id}/autorizar", response_model=FacturaAfiliadoRead)
def autorizar_factura_afiliado(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("costos:leer")),
    svc: FacturaAfiliadoService = Depends(get_factura_afiliado_service),
) -> FacturaAfiliadoRead:
    """Canal dedicado `recibida → autorizada`. Permiso de router deliberadamente
    `costos:leer` (Dirección no tiene captura sobre el módulo); la autorización real
    —solo Dirección/Admin— se valida DENTRO del servicio. 403 para cualquier otra área,
    incluida la CxP que capturó la factura."""
    return svc.autorizar(item_id, usuario)

"""FacturaCliente (F2) — carátula de la factura al cliente.

El sistema **NUNCA timbra** (ADR-002): PREPARA emisor, receptor, conceptos, totales,
método de pago, cuenta contable y layout; exporta esa información al timbrador externo
(PAC) y REGISTRA lo que el PAC devuelve (folio fiscal, XML, PDF).

Relación 1:1 con `OrdenCliente` (spec): una OC tiene como máximo una factura VIGENTE. La
unicidad se garantiza en el ESQUEMA con un índice único FILTRADO que excluye las
canceladas (ADR-047), no solo en el servicio — así ninguna vía de escritura futura puede
violarla, y a la vez una OC cuya factura se canceló puede volver a facturarse.

Dos desviaciones aditivas aprobadas (ver `__init__.py` del módulo): `layout_factura`
como texto libre nullable y `metodo_pago_clave` como texto sin FK formal.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from math import ceil
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    Unicode,
    Uuid,
    case,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.config import settings
from app.core.db import Base, datetime2, fecha_sql, get_db, texto_largo
from app.core.errors import ConflictError, DomainError, StateTransitionError
from app.core.security import CurrentUser, requiere_permiso
from app.integrations.almacenamiento.documentos import leer_adjunto
from app.integrations.egrid import DatosCancelacionCfdi, get_timbrado_egrid
from app.integrations.timbrado import (
    DatosTimbrado,
    DomicilioFiscal,
    RenglonDetalle,
    get_timbrado_export,
    parsear_timbre_fiscal,
)
from app.shared.base_repository import BaseRepository
from app.shared.base_service import BaseService
from app.shared.schemas import ListParams, Page


class EstadoFacturacion(StrEnum):
    """Máquina de estados propia de la factura (spec + CLAUDE.md §6).

    `preparada` = lista para enviarse al timbrado externo; `timbrada` = se recibió el
    folio fiscal de vuelta. `cobrada` es el estado terminal que **F3 (Cobranza)** hará
    avanzar: F2 lo declara y construirá la transición, pero en F2 nadie la invoca
    (decisión confirmada — no se saca del enum para no encadenar una migración cuando
    llegue F3).
    """

    PREPARADA = "preparada"
    ENVIADA_A_TIMBRADO = "enviada_a_timbrado"
    TIMBRADA = "timbrada"
    ENTREGADA = "entregada"
    # Timbrado real vía EGRID (petición del usuario, 2026-12-05): cancelar una factura
    # YA TIMBRADA deja de ser instantáneo — EGRID cancela de forma asíncrona (puede
    # quedar "en proceso" o "rechazada" si el receptor no acepta). Una factura que
    # nunca se timbró se sigue cancelando igual que siempre (local, instantáneo).
    PENDIENTE_CANCELADO_PAC = "pendiente_cancelado_pac"
    COBRADA = "cobrada"
    CANCELADA = "cancelada"


# CHECK del estado derivado del enum: una sola fuente de verdad para el DDL del modelo
# (mismo patrón que `_GRUPOS_SQL` en `catalogos/constantes_sistema.py`).
_ESTADOS_SQL = ", ".join(f"'{e.value}'" for e in EstadoFacturacion)


class MotivoNotaCredito(StrEnum):
    """Notas de Crédito (petición del usuario, con captura): lista FIJA en código (no
    catálogo editable) — ligada a reglas del SAT, no a algo que el negocio amplíe a su
    gusto. Solo aplica cuando `FacturaCliente.tipo_comprobante == 'E'`."""

    DEVOLUCION_TOTAL = "devolucion_total"
    DEVOLUCION_PARCIAL = "devolucion_parcial"
    DESCUENTO = "descuento"
    BONIFICACION = "bonificacion"


_MOTIVOS_NOTA_CREDITO_SQL = ", ".join(f"'{e.value}'" for e in MotivoNotaCredito)

# Mismos helpers de dinero que F1 (`orden_cliente.py`): `Decimal` cuantizado a centavos y
# la tasa de IVA desde configuración central, nunca repetida como literal en el código.
CENTAVOS = Decimal("0.01")
IVA_RATE = Decimal(str(settings.iva_rate))


def _receptor_de(oc: Any) -> tuple[str, uuid.UUID]:
    """Quién recibe el CFDI de esta orden: el anunciante o la agencia (spec).

    Se devuelve como par comparable —(tipo, id)— para poder exigir que todas las órdenes de
    una factura múltiple coincidan. No basta con comparar `agencia_id`: dos órdenes de la
    misma agencia pueden diferir en `facturacion_directa_cliente`, y entonces una se factura
    al anunciante y la otra a la agencia.
    """
    if oc.facturacion_directa_cliente or oc.agencia_id is None:
        return ("anunciante", oc.anunciante_id)
    return ("agencia", oc.agencia_id)


def _tiene_factura_vigente(orden_id: Any) -> Any:
    """Subconsulta `EXISTS`: ¿esta orden está en alguna factura NO cancelada?

    Es la regla que dejó de poder expresar el esquema al pasar a N:M (ADR-064). La usan la
    bandeja y el combo de anunciantes; el alta hace la consulta equivalente pero devolviendo
    ADEMÁS qué factura ocupa cada orden, para poder nombrarla en el 409. Las tres deben
    ignorar las canceladas (ADR-047): si una las contara y otra no, una orden aparecería en
    la bandeja y sería rechazada al facturarla.
    """
    return (
        select(FacturaClienteOrden.orden_id)
        .join(
            FacturaCliente, FacturaCliente.factura_id == FacturaClienteOrden.factura_id
        )
        .where(
            FacturaClienteOrden.orden_id == orden_id,
            FacturaCliente.estado_facturacion != EstadoFacturacion.CANCELADA.value,
        )
        .exists()
    )


# ADR-279 (petición del usuario, con captura): reemplaza a `_producto_comun()` — antes
# el "Campaña" del archivo plano solo se llenaba si TODAS las órdenes compartían el
# mismo `producto`, si no caía al texto manual `descripcion_factura`. Ahora cada orden
# aporta su propio párrafo (siempre, nunca se adivina un valor común); con varias
# órdenes se apilan con salto de línea — la sección `Personalizados` del layout es
# clave-valor, no de ancho fijo, así que un salto interno no rompe nada.
def _concepto_orden(oc: Any, marca_nombre: str | None, agencia_nombre: str | None) -> str:
    partes = [
        oc.numero_orden_cliente,
        f"PARA SU PRODUCTO: {marca_nombre}" if marca_nombre else None,
        f"CAMPAÑA: {oc.producto}" if oc.producto else None,
        (
            f"Orden de Servicio {oc.folio_orden} PERIODO: "
            f"{oc.fecha_inicio_campania:%d/%m/%Y} - {oc.fecha_fin_campania:%d/%m/%Y}"
        ),
    ]
    if agencia_nombre:
        partes.append(f"POR CONDUCTO DE {agencia_nombre}")
    return "; ".join(p for p in partes if p)


# ADR-279 (petición del usuario, corrige un bug real): antes `Detalle` era SIEMPRE un
# solo renglón consolidado para toda la factura, sin importar cuántas órdenes/estaciones
# cubriera — ahora hay un renglón por cada Orden de Estación (estación) de cada orden,
# porque "cantidad de spots" y "precio del spot" solo existen a ese nivel.
def _renglones_detalle(db: Session, ordenes: list[Any]) -> list[RenglonDetalle]:
    from app.modules.catalogos.estacion import Estacion
    from app.modules.ordenes.orden_estacion import OrdenEstacion

    orden_ids = [oc.orden_id for oc in ordenes]
    if not orden_ids:
        return []
    oes = db.scalars(
        select(OrdenEstacion)
        .where(OrdenEstacion.orden_id.in_(orden_ids))
        .order_by(OrdenEstacion.created_at)
    ).all()
    estaciones = {
        e.estacion_id: e
        for e in db.scalars(
            select(Estacion).where(
                Estacion.estacion_id.in_({oe.estacion_id for oe in oes})
            )
        ).all()
    }
    renglones: list[RenglonDetalle] = []
    for oe in oes:
        estacion = estaciones.get(oe.estacion_id)
        concepto = " ".join(
            p
            for p in (
                estacion.siglas if estacion else None,
                estacion.frecuencia if estacion else None,
                oe.producto_tarifa,
                oe.duracion_spot,
            )
            if p
        )
        # Spots facturables de ESTA estación: se derivan de `importe_estacion /
        # precio_spot` (el costo NEGOCIADO con la estación, puramente interno) solo
        # para recuperar la CANTIDAD real — nunca se expone ese precio al cliente.
        precio_spot_estacion = Decimal(oe.precio_spot)
        importe_estacion = Decimal(oe.importe_estacion)
        cantidad = (
            int(
                (importe_estacion / precio_spot_estacion).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            )
            if precio_spot_estacion > 0
            else 0
        )
        # ADR-280 (petición del usuario, corrige un bug real): el COSTO/IMPORTE que ve
        # el CLIENTE en su factura es el precio que OIR le PACTÓ A ÉL — nunca el costo
        # interno que OIR negoció con la estación (`OrdenEstacion.precio_spot`); eso
        # filtraría el margen de OIR. Tarifa de Cliente por Estación (petición del
        # usuario, 2026-12-21): esa tarifa de venta ya no vive en
        # `OrdenCliente.precio_unitario` (una sola para toda la orden) — ahora es
        # `OrdenEstacion.precio_unitario_cliente`, propia de ESTA estación.
        precio_cliente = Decimal(oe.precio_unitario_cliente)
        importe_cliente = (Decimal(cantidad) * precio_cliente).quantize(CENTAVOS)
        renglones.append(
            RenglonDetalle(
                concepto=concepto,
                cantidad=cantidad,
                precio_unitario=precio_cliente,
                importe=importe_cliente,
            )
        )
    return renglones


# ADR-269 (petición del usuario, con captura): estándar nuevo — el prefijo (la serie,
# ADR-060 bis) ya NO es "cualquier letra", son exactamente estos 2 (según el sistema que
# recibe la factura): "FMEX" (directa) o "FSOIR" (para SAP), guion y solo dígitos (sin
# límite de longitud), p.ej. "FMEX-001246" o "FSOIR-99999". El prefijo se normaliza a
# mayúscula automáticamente en vez de rechazar minúsculas: el usuario no tiene que
# recordar la regla, solo teclearla como le salga.
#
# Notas de Crédito (petición del usuario, con captura): folio propio en el mismo campo,
# formato "NC-AAAA-MM-folio" (p.ej. "NC-2026-11-0071"). La correspondencia
# tipo_comprobante↔prefijo se valida aparte, en `FacturaClienteCreate` (necesita ver
# ambos campos a la vez; una regex sola no puede).
#
# ADR-295 (petición del usuario): el campo SIGUE siendo editable a mano (el usuario
# puede escribir lo que quiera, incluido un FMEX- aunque se le haya sugerido FSOIR-),
# pero `siguiente_numero_factura()` (abajo) ahora PROPONE un valor de inicio —
# consecutivo de FSOIR para facturas, de NC para notas de crédito.
NUMERO_FACTURA_REGEX = re.compile(r"^(?:(?:FMEX|FSOIR)-[0-9]+|NC-[0-9]{4}-[0-9]{2}-[0-9]+)$")
#: Consecutivo de `FSOIR-######` — igual criterio que `OrdenCliente._siguiente_folio()`
#: (ADR-237/254/275): GLOBAL, sin padding, nunca reinicia.
_FSOIR_RE = re.compile(r"^FSOIR-([0-9]+)$")
#: Consecutivo de `NC-AAAA-MM-######` — el número SÍ es global (mismo criterio que
#: arriba); `AAAA-MM` es solo la etiqueta de cuándo se generó, no particiona el conteo.
_NC_RE = re.compile(r"^NC-[0-9]{4}-[0-9]{2}-([0-9]+)$")


def _normaliza_numero_factura(valor: str) -> str:
    v = valor.strip().upper()
    if not NUMERO_FACTURA_REGEX.match(v):
        raise ValueError(
            "El número de factura debe tener el formato FMEX-NÚMEROS o FSOIR-NÚMEROS "
            "(ej. FMEX-001246): el prefijo, un guion y solo dígitos."
        )
    return v


_FOLIO_ULTIMO_SEGMENTO_REGEX = re.compile(r"^(\d+)([A-Za-z]*)$")


# ADR-278 (petición del usuario, con captura): mismo criterio que `fmtFolio` en
# `frontend/src/modules/ordenes/format.ts` (ADR-275) — el folio GUARDADO de una orden
# vieja sigue con ceros a la izquierda, pero en pantalla se muestra sin ellos. Si la
# búsqueda solo comparara contra el valor crudo, escribir el folio TAL COMO SE VE
# ("OS-2026-11-71") no encontraría la factura cuya orden quedó guardada como
# "OS-2026-11-000071" — este helper reproduce el mismo formateo para que la búsqueda
# encuentre la factura con cualquiera de las dos formas.
def _folio_sin_padding(folio: str) -> str:
    partes = folio.split("-")
    m = _FOLIO_ULTIMO_SEGMENTO_REGEX.match(partes[-1])
    if not m:
        return folio
    partes[-1] = str(int(m.group(1))) + m.group(2)
    return "-".join(partes)


# ADR-269 (petición del usuario, con captura): el folio fiscal del CFDI (UUID que
# devuelve el PAC al timbrar) se capturaba como texto libre — solo "no vacío". El UUID
# real tiene forma fija (8-4-4-4-12 en hexadecimal, con guiones en esas posiciones);
# validar la FORMA evita capturar basura por error de dedo, sin exigir que sea
# estrictamente UUID v4 (no todos los PAC respetan ese nibble de versión).
FOLIO_FISCAL_REGEX = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _valida_folio_fiscal(valor: str) -> str:
    v = valor.strip()
    if not FOLIO_FISCAL_REGEX.match(v):
        raise ValueError(
            "El folio fiscal debe ser un UUID válido (8-4-4-4-12 caracteres "
            "hexadecimales, ej. A1B2C3D4-E5F6-7890-ABCD-EF1234567890)."
        )
    return v


def _serie_desde_numero(numero_factura: str) -> str | None:
    """`IdDoc.Serie` del PAC (ADR-060 bis): la letra/prefijo ANTES del guion en el propio
    número de factura ("A-0010890" → "A"), no una constante aparte que mantener — las
    facturas reales ya siguen esa convención. `None` si el número no trae guion (se
    reporta como faltante igual que antes)."""
    prefijo, guion, _resto = numero_factura.partition("-")
    return prefijo.strip() or None if guion else None


# ── Modelo ──────────────────────────────────────────────────────────────────────
class FacturaCliente(Base):
    __tablename__ = "factura_cliente"
    __table_args__ = (
        # La relación con OrdenCliente vive en `factura_cliente_orden` (N:M, ADR-064),
        # NO en una columna de esta tabla. Con ella se fue el índice único filtrado
        # `uq_factura_cliente_orden_vigente` que garantizaba "una OC no puede tener dos
        # facturas vigentes": esa regla no es expresable en la tabla puente, porque
        # `estado_facturacion` vive AQUÍ. Ahora la valida el servicio con un 409 que
        # nombra las órdenes en conflicto — consecuencia aceptada al autorizar la
        # desviación, y la razón por la que ese chequeo tiene pruebas propias.
        CheckConstraint(
            f"estado_facturacion IN ({_ESTADOS_SQL})", name="ck_factura_cliente_estado"
        ),
        CheckConstraint(
            f"motivo_nota_credito IS NULL OR motivo_nota_credito IN "
            f"({_MOTIVOS_NOTA_CREDITO_SQL})",
            name="ck_factura_cliente_motivo_nota_credito",
        ),
        # Montos: negativos SOLO para una Nota de Crédito (`tipo_comprobante='E'`,
        # petición del usuario — "con signo negativo, para efecto de reportes"); para
        # cualquier otro tipo de comprobante, ninguno es legítimamente negativo (mismo
        # criterio que F1).
        #
        # Escrito como OR/AND, NO como `CASE WHEN ... THEN <predicado> ELSE <predicado>
        # END` (bug real encontrado al correr esta migración contra SQL Server real,
        # 2026-11-26): SQL Server rechaza un operador de comparación como valor
        # THEN/ELSE de un CASE ("Incorrect syntax near '<'") — un CASE solo puede
        # regresar un escalar, no un predicado booleano. SQLite sí lo permite (sin tipo
        # booleano real, trata el predicado como 0/1), por eso pasaba en local y tronaba
        # hasta que alguien corría la migración contra SQL Server (ver migración
        # `d44def894ea8`, que tiene la misma corrección). `COALESCE(...,'I')` evita que
        # la comparación con `tipo_comprobante` (nullable) propague NULL al OR exterior
        # — con NULL de por medio, `NULL OR FALSE` evalúa NULL y un CHECK trata NULL
        # como "no violado" (aceptaría una fila que debía rechazarse).
        CheckConstraint(
            "(COALESCE(tipo_comprobante, 'I') = 'E' AND subtotal_factura <= 0) "
            "OR (COALESCE(tipo_comprobante, 'I') <> 'E' AND subtotal_factura >= 0)",
            name="ck_factura_cliente_subtotal",
        ),
        CheckConstraint(
            "(COALESCE(tipo_comprobante, 'I') = 'E' AND iva_factura <= 0) "
            "OR (COALESCE(tipo_comprobante, 'I') <> 'E' AND iva_factura >= 0)",
            name="ck_factura_cliente_iva",
        ),
        CheckConstraint(
            "(COALESCE(tipo_comprobante, 'I') = 'E' AND total_factura <= 0) "
            "OR (COALESCE(tipo_comprobante, 'I') <> 'E' AND total_factura >= 0)",
            name="ck_factura_cliente_total",
        ),
        # ── Invariantes de suma exacta (ADR-039, aplicado desde el día 1 en F2) ──
        # `ROUND(x, 2)` en AMBOS lados, no comparación directa: en SQLite (desarrollo
        # local) `NUMERIC` se almacena como float64, así que sumar dos montos ya
        # redondeados puede diferir por 1 ULP del total guardado por separado. En SQL
        # Server `NUMERIC(14,2)` es de punto fijo real y `ROUND` es un no-op inofensivo.
        # No enmascara una violación real: una diferencia de 1 centavo sigue fallando.
        CheckConstraint(
            "ROUND(total_factura, 2) = ROUND(subtotal_factura + iva_factura, 2)",
            name="ck_factura_cliente_total_suma",
        ),
        # El IVA se deriva del subtotal con la tasa central (`settings.iva_rate`). Aquí
        # se escribe la tasa LITERAL 0.16 de la spec porque un CHECK no puede leer
        # configuración: si la tasa cambiara, este CHECK obliga a una migración
        # explícita — que es justo el aviso que se querría tener.
        # EXCEPCIÓN (petición del usuario, mismo criterio que ADR-290 en Agencia/
        # Vendedor): en una Nota de Crédito (`tipo_comprobante='E'`) el IVA es editable
        # y puede no ser exactamente 16% del monto (ajuste proporcional manual) — la
        # factura de Ingreso normal SIGUE exigiendo el 16% exacto, sin excepción.
        # Escrito como OR, NO como `CASE WHEN tipo_comprobante = 'E' THEN 1 = 1 ELSE
        # <predicado> END` (bug real, detectado al integrar el fix de ADR-298 de abajo
        # contra SQL Server: ese motor rechaza un operador de comparación como valor
        # THEN/ELSE de un CASE — "Incorrect syntax near '<'"; un CASE solo regresa un
        # escalar, no un predicado booleano. SQLite sí lo permite, por eso pasaba en
        # local). `COALESCE(tipo_comprobante, 'I')` evita que la columna nullable
        # (facturas viejas, nunca Nota de Crédito) propague NULL al OR exterior — con
        # NULL de por medio, `NULL OR falso` evalúa NULL y un CHECK lo trata como "pasa"
        # (bug real que detectó `test_check_del_iva_rechaza_una_tasa_distinta_del_16`).
        CheckConstraint(
            "(COALESCE(tipo_comprobante, 'I') = 'E') "
            "OR (ROUND(iva_factura, 2) = ROUND(subtotal_factura * 0.16, 2))",
            name="ck_factura_cliente_iva_calculado",
        ),
        CheckConstraint(
            "fecha_fin_transmision >= fecha_inicio_transmision",
            name="ck_factura_cliente_periodo",
        ),
    )

    factura_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    numero_factura: Mapped[str] = mapped_column(Unicode(30))
    numero_pedido: Mapped[str | None] = mapped_column(Unicode(50), default=None)
    referencia_adicional: Mapped[str | None] = mapped_column(Unicode(150), default=None)

    # Heredados de la OrdenCliente al preparar (spec: origen "Derivado").
    empresa_facturadora_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "empresa_facturadora.empresa_facturadora_id",
            name="fk_factura_cliente_empresa",
            ondelete="NO ACTION",
        )
    )
    anunciante_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "anunciante.anunciante_id", name="fk_factura_cliente_anunciante", ondelete="NO ACTION"
        )
    )
    agencia_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey("agencia.agencia_id", name="fk_factura_cliente_agencia", ondelete="NO ACTION"),
        default=None,
    )
    # ADR-236 (petición del usuario, reportado con captura): `agencia_id` NO alcanza para
    # saber si el receptor es el anunciante o la agencia — es solo una REFERENCIA
    # capturada en la orden, y puede estar lleno aunque la orden sea
    # `facturacion_directa_cliente = True` (igual que `_receptor_de()` ya distinguía).
    # Se persiste aquí el mismo booleano, calculado una sola vez al crear la factura,
    # para que F3 (que no conoce `OrdenCliente`) pueda filtrar por el receptor real.
    facturado_directo: Mapped[bool] = mapped_column(default=True)
    razon_social_facturacion: Mapped[str] = mapped_column(Unicode(200))
    rfc_facturacion: Mapped[str] = mapped_column(Unicode(13))
    direccion_facturacion: Mapped[str | None] = mapped_column(texto_largo(), default=None)
    # Clave SAT (catálogo c_UsoCFDI, `AGREGADOS.UsoCFDI` del layout del PAC). Se precarga
    # del `Anunciante.uso_cfdi_default` en el alta (solo si el receptor es el anunciante
    # directo — la Agencia no tiene default), pero SIEMPRE es editable por factura: quien
    # recibe el CFDI puede pedir un uso distinto al que sugiere el default.
    uso_cfdi: Mapped[str | None] = mapped_column(Unicode(5), default=None)

    descripcion_factura: Mapped[str] = mapped_column(texto_largo())
    observaciones_factura: Mapped[str | None] = mapped_column(texto_largo(), default=None)

    fecha_inicio_transmision: Mapped[date] = mapped_column(fecha_sql())
    fecha_fin_transmision: Mapped[date] = mapped_column(fecha_sql())
    fecha_factura: Mapped[date] = mapped_column(fecha_sql())
    fecha_entrega_factura: Mapped[date | None] = mapped_column(fecha_sql(), default=None)

    # Calculados en el SERVICIO (Tanda 2), nunca aceptados del cliente:
    # iva_factura = subtotal_factura * IVA_RATE; total_factura = subtotal + iva.
    subtotal_factura: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    iva_factura: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_factura: Mapped[Decimal] = mapped_column(Numeric(14, 2))

    cuenta_contable_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "cuenta_contable.cuenta_contable_id",
            name="fk_factura_cliente_cuenta",
            ondelete="NO ACTION",
        )
    )
    # Desviación aditiva 2: clave de `ConstantesSistema` (grupo MetodoPago), sin FK.
    metodo_pago_clave: Mapped[str] = mapped_column(Unicode(20))
    # Desviación aditiva 4 (bug real, ADR-065 bis): clave de `ConstantesSistema` (grupo
    # FormaPago), sin FK — antes NO se capturaba: `_datos_timbrado()` la resolvía sola
    # con `_constante_unica("FormaPago")`, que dejó de servir en cuanto el catálogo tuvo
    # más de una activa. Nullable porque las facturas viejas nunca la capturaron; las
    # nuevas la exigen (`FacturaClienteCreate`), igual que `metodo_pago_clave`.
    forma_pago_clave: Mapped[str | None] = mapped_column(Unicode(20), default=None)
    # ADR-223 (petición del usuario): 4 claves fiscales más que el timbrador exige y que
    # antes NO se capturaban por factura — mismo patrón sin FK que `metodo_pago_clave`/
    # `forma_pago_clave` (clave de `ConstantesSistema`, sugerida por el front, sin
    # relación formal). `clave_prod_serv`/`clave_unidad` reemplazan el mecanismo viejo
    # (`_constante_unica`, "solo si hay una activa en el catálogo") por captura real;
    # `moneda_sat` reemplaza el default fijo `"MXN"` que traía `DatosTimbrado.moneda`.
    # Nullable porque las facturas viejas nunca las capturaron; las nuevas las exigen
    # (`FacturaClienteCreate`).
    clave_prod_serv: Mapped[str | None] = mapped_column(Unicode(20), default=None)
    clave_unidad: Mapped[str | None] = mapped_column(Unicode(20), default=None)
    moneda_sat: Mapped[str | None] = mapped_column(Unicode(20), default=None)
    # `tipo_comprobante` (catálogo I/E/P) se captura y se guarda, pero TODAVÍA no se
    # conecta al archivo plano del timbrador: el layout trae hoy un código fijo ("33",
    # `_TIPO_DOCUMENTO` en `adapter_pac_v40.py`) observado en el ejemplo real solo para
    # "factura de ingreso" — no hay confirmado qué código usaría el PAC para Egreso/Pago,
    # así que inventar el mapeo podría producir un archivo fiscal mal armado para esos
    # casos (ver docs/modulos/f2-facturacion/f2-facturacion.md, "Pendientes/dudas").
    tipo_comprobante: Mapped[str | None] = mapped_column(Unicode(20), default=None)
    # Notas de Crédito (petición del usuario, con captura): solo aplican si
    # `tipo_comprobante == 'E'`. `tipo_relacion_sat` (catálogo c_TipoRelacion, p.ej. "01"
    # nota de crédito de los documentos relacionados, "03" devolución de mercancía) se
    # CAPTURA pero, igual que `tipo_comprobante`, todavía no se conecta al archivo plano
    # del timbrador (fuera de alcance de esta ronda — ver docs/modulos/f2-facturacion).
    motivo_nota_credito: Mapped[str | None] = mapped_column(Unicode(30), default=None)
    tipo_relacion_sat: Mapped[str | None] = mapped_column(Unicode(2), default=None)
    info_cuenta_pago: Mapped[str | None] = mapped_column(texto_largo(), default=None)
    # Desviación aditiva 1: texto libre nullable, sin catálogo LayoutFactura.
    layout_factura: Mapped[str | None] = mapped_column(Unicode(200), default=None)

    estado_facturacion: Mapped[str] = mapped_column(
        Unicode(30), default=EstadoFacturacion.PREPARADA.value
    )
    # NULL hasta timbrar; los llena la transición a `timbrada` (Tanda 2).
    folio_fiscal_sat: Mapped[str | None] = mapped_column(Unicode(50), default=None)
    fecha_timbrado: Mapped[date | None] = mapped_column(fecha_sql(), default=None)
    # Serie/número del certificado de sello digital (CSD) del PAC — dato que a veces
    # devuelve el timbrador junto al folio fiscal, sin normativa fija de formato (ADR-051).
    serie_timbrado: Mapped[str | None] = mapped_column(Unicode(50), default=None)
    # Guardan la CLAVE del almacenamiento (S3/local), no una ruta de disco, pese al
    # nombre heredado de la spec — mismo criterio que los `*_ref` de F1 (ADR-042).
    xml_path: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    pdf_path: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    # ADR-248 (petición del usuario, "NEW FEATURE"): solo IDENTIFICA que esta factura en
    # realidad se facturó en otro sistema (p.ej. OIR) — el monto para OIR sigue siendo el
    # que ya calculó ESTE sistema (subtotal_factura/iva_factura/total_factura arriba); el
    # archivo/folio que se carga aquí puede traer un monto distinto, y es justo lo que
    # este campo distingue. No cambia ningún cálculo ni ninguna otra parte del flujo.
    #
    # Reutilizado (petición del usuario, 2026-12-15) como el control automático/manual
    # del timbrado vía EGRID — reemplaza al check `timbrado_via_egrid` que se había
    # agregado el 2026-12-13 (se elimina esa columna, ver migración de este cambio; "no
    # crear campos nuevos, usar el que ya existe"). Semántica INVERTIDA respecto a aquel:
    # apagado (default) → automático vía EGRID; prendido → manual (archivo plano +
    # captura a mano del folio) — tiene sentido con el nombre: si la factura "se factura
    # en sistema externo", EGRID no debe tocarla. Editable solo mientras `preparada`
    # (antes se capturaba al "Registrar respuesta del timbrado"; ahora se decide ANTES
    # de timbrar, no al registrar la respuesta — ver `update()`/`timbrar_via_egrid()`).
    facturado_en_sistema_externo: Mapped[bool] = mapped_column(default=False)
    # Fix (petición del usuario): "Cancelar factura" ya no se rechaza si la orden
    # quedó `cobrada` — ahora revierte en cascada (igual que ADR-286 hizo con
    # "Cancelar pago") y exige motivo, igual que `PagoCliente.motivo_cancelacion`.
    motivo_cancelacion: Mapped[str | None] = mapped_column(Unicode(255), default=None)
    # Timbrado real vía EGRID (petición del usuario, 2026-12-05): el `descripcion`/
    # `motivo` exacto que EGRID regresó la última vez que rechazó un envío a timbrar o
    # una solicitud de cancelación — para mostrárselo al usuario tal cual, sin
    # inventar una traducción. `None` mientras no haya habido ningún rechazo.
    ultimo_error_timbrado: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    ultimo_error_cancelacion: Mapped[str | None] = mapped_column(Unicode(500), default=None)

    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("usuario.usuario_id", name="fk_factura_cliente_created_by", ondelete="NO ACTION")
    )
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)
    updated_at: Mapped[datetime | None] = mapped_column(
        datetime2(), default=None, onupdate=datetime.now
    )


class FacturaClienteRelacionada(Base):
    """Relación N:N entre facturas del mismo anunciante (ADR-062).

    Reemplaza el self-FK único que tenía la spec: la pantalla de "Nueva factura" necesita
    marcar VARIAS facturas relacionadas (control de sustituciones/canceladas del cliente),
    y CFDI 4.0 soporta varios `CfdiRelacionado` bajo un mismo `TipoRelacion` — el PAC recibe
    una fila por cada una (ver `_relacionados()` en el adaptador V40).
    """

    __tablename__ = "factura_cliente_relacionada"
    __table_args__ = (
        CheckConstraint(
            "factura_id <> relacionada_id", name="ck_factura_cliente_relacionada_distinta"
        ),
    )

    factura_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "factura_cliente.factura_id", name="fk_fc_relacionada_factura", ondelete="NO ACTION"
        ),
        primary_key=True,
    )
    relacionada_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "factura_cliente.factura_id",
            name="fk_fc_relacionada_relacionada",
            ondelete="NO ACTION",
        ),
        primary_key=True,
    )


class FacturaClienteOrden(Base):
    """Órdenes que cubre una factura al cliente — N:M (ADR-064).

    La spec BD v2 define `OrdenCliente → FacturaCliente` como 1:1 y lo resolvía con
    `factura_cliente.orden_id`. El equipo autorizó la desviación para poder emitir UNA
    factura que cubra VARIAS órdenes cerradas del mismo anunciante (facturación múltiple).

    Sin columna de monto, a diferencia de `FacturaAfiliadoOrden`: allá la factura del
    proveedor se REPARTE entre órdenes y hace falta saber cuánto toca a cada una; aquí
    cada orden aporta su subtotal íntegro, así que guardarlo sería duplicar un dato que ya
    vive en `orden_cliente.subtotal` y que podría quedar desincronizado.

    El índice sobre `orden_id` NO es decorativo: la bandeja "Listas para facturar" hace
    LEFT JOIN por esa columna contra todas las órdenes cerradas en cada carga.
    """

    __tablename__ = "factura_cliente_orden"
    __table_args__ = (Index("ix_factura_cliente_orden_orden", "orden_id"),)

    factura_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey(
            "factura_cliente.factura_id", name="fk_fc_orden_factura", ondelete="NO ACTION"
        ),
        primary_key=True,
    )
    orden_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("orden_cliente.orden_id", name="fk_fc_orden_orden", ondelete="NO ACTION"),
        primary_key=True,
    )


# ── Schemas de lectura (Tanda 1) ─────────────────────────────────────────────────
class OrdenDeFactura(BaseModel):
    """Una de las órdenes que cubre la factura (ADR-064).

    Trae ya resueltos folio, periodo y subtotal para que la sección "Órdenes de esta
    factura" del panel de detalle no dispare una consulta por renglón.
    """

    model_config = ConfigDict(from_attributes=True)

    orden_id: uuid.UUID
    folio_orden: str
    numero_orden_cliente: str
    fecha_inicio_campania: date
    fecha_fin_campania: date
    subtotal: Decimal


class FacturaClienteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    factura_id: uuid.UUID
    numero_factura: str
    numero_pedido: str | None = None
    referencia_adicional: str | None = None
    # Órdenes que cubre la factura (ADR-064). Ya NO son columnas de la tabla: las rellena
    # `_aplicar_ordenes` desde `factura_cliente_orden`, por eso nada de esto lo encuentra
    # `from_attributes`.
    ordenes: list[OrdenDeFactura] = Field(default_factory=list)
    # Escalares de la PRIMERA orden (por folio). Se conservan porque la lista y el panel
    # los muestran como identificador corto de la factura; con varias órdenes la UI
    # completa con "+N" a partir de `ordenes`.
    orden_id: uuid.UUID | None = None
    empresa_facturadora_id: uuid.UUID
    anunciante_id: uuid.UUID
    agencia_id: uuid.UUID | None = None
    facturado_directo: bool = True
    razon_social_facturacion: str
    rfc_facturacion: str
    direccion_facturacion: str | None = None
    uso_cfdi: str | None = None
    descripcion_factura: str
    observaciones_factura: str | None = None
    fecha_inicio_transmision: date
    fecha_fin_transmision: date
    fecha_factura: date
    fecha_entrega_factura: date | None = None
    subtotal_factura: Decimal
    iva_factura: Decimal
    total_factura: Decimal
    cuenta_contable_id: uuid.UUID
    metodo_pago_clave: str
    forma_pago_clave: str | None = None
    clave_prod_serv: str | None = None
    clave_unidad: str | None = None
    moneda_sat: str | None = None
    tipo_comprobante: str | None = None
    motivo_nota_credito: str | None = None
    tipo_relacion_sat: str | None = None
    info_cuenta_pago: str | None = None
    layout_factura: str | None = None
    estado_facturacion: str
    folio_fiscal_sat: str | None = None
    fecha_timbrado: date | None = None
    serie_timbrado: str | None = None
    xml_path: str | None = None
    pdf_path: str | None = None
    facturado_en_sistema_externo: bool = False
    motivo_cancelacion: str | None = None
    ultimo_error_timbrado: str | None = None
    ultimo_error_cancelacion: str | None = None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime | None = None
    #: Nombre de la empresa emisora, DENORMALIZADO para la lista (la pantalla aprobada lo
    #: muestra como columna). Lo resuelve el servicio en una sola consulta por página; no
    #: es una columna de la tabla ni una relación del ORM, para no arrastrar un N+1.
    empresa_facturadora: str | None = None
    #: Folio de la OrdenCliente asociada, DENORMALIZADO para el badge del header del
    #: detalle (ADR-055) — mismo criterio que `empresa_facturadora`: se resuelve en el
    #: servicio, en una sola consulta por página, no es columna ni relación del ORM.
    folio_orden: str | None = None
    #: IDs de las facturas relacionadas (ADR-062: N:N, no columna de esta tabla). Se
    #: resuelve en el servicio con el mismo patrón por lote que `empresa_facturadora`.
    facturas_relacionadas_ids: list[uuid.UUID] = Field(default_factory=list)


class FacturaClienteListParams(ListParams):
    """`ListParams` + filtros propios. Hereda `activo` pero NUNCA se expone como query
    param: `FacturaCliente` no tiene baja lógica (mismo criterio que F1, ADR-035). Se
    hereda solo por compatibilidad de tipo con `BaseRepository`/`BaseService`."""

    orden_id: uuid.UUID | None = None
    anunciante_id: uuid.UUID | None = None
    agencia_id: uuid.UUID | None = None
    empresa_facturadora_id: uuid.UUID | None = None
    estado_facturacion: str | None = None


# ══════════════════════════════════════════════════════════════════════════════
# Tanda 2 — escritura, máquina de estados y handoff con F1
# ══════════════════════════════════════════════════════════════════════════════

# Transiciones permitidas. Fuente única: el servicio NO decide con `if` sueltos.
# `cobrada` es alcanzable desde `entregada`, pero en F2 NADIE la dispara: es de F3
# (decisión confirmada — la transición existe, el disparador no).
TRANSICIONES: dict[str, set[str]] = {
    EstadoFacturacion.PREPARADA.value: {
        EstadoFacturacion.ENVIADA_A_TIMBRADO.value,
        EstadoFacturacion.CANCELADA.value,
    },
    EstadoFacturacion.ENVIADA_A_TIMBRADO.value: {
        EstadoFacturacion.TIMBRADA.value,
        EstadoFacturacion.CANCELADA.value,
    },
    EstadoFacturacion.TIMBRADA.value: {
        EstadoFacturacion.ENTREGADA.value,
        EstadoFacturacion.COBRADA.value,  # la dispara F3 (ver nota abajo), no F2
        EstadoFacturacion.PENDIENTE_CANCELADO_PAC.value,
        EstadoFacturacion.CANCELADA.value,
    },
    EstadoFacturacion.ENTREGADA.value: {
        EstadoFacturacion.COBRADA.value,  # la dispara F3, no F2
        EstadoFacturacion.PENDIENTE_CANCELADO_PAC.value,
        EstadoFacturacion.CANCELADA.value,
    },
    # EGRID confirma o rechaza la cancelación de forma asíncrona (ver el job del
    # scheduler): si confirma, avanza a `cancelada`; si rechaza ("Solicitud
    # Rechazada"), regresa al estado de origen — `entregada`/`timbrada`, distinguido
    # por `fecha_entrega_factura` (mismo criterio que ya usa `revertir_cobro`, no hace
    # falta una columna nueva para "recordarlo").
    EstadoFacturacion.PENDIENTE_CANCELADO_PAC.value: {
        EstadoFacturacion.CANCELADA.value,
        EstadoFacturacion.TIMBRADA.value,
        EstadoFacturacion.ENTREGADA.value,
    },
    EstadoFacturacion.COBRADA.value: set(),  # terminal
    EstadoFacturacion.CANCELADA.value: set(),  # terminal
}


@dataclass(frozen=True)
class ComisionComprometida:
    """Una `FacturaAgencia`/`FacturaVendedor`/`FacturaAfiliado` que ya avanzó más allá
    de `recibida` con base en que esta orden estaba `cobrada` — ver
    `comisiones_comprometidas_de_orden`."""

    tipo: str  # "agencia" | "vendedor" | "afiliado"
    factura_id: uuid.UUID
    estatus: str


def comisiones_comprometidas_de_orden(
    db: Session, orden_id: uuid.UUID
) -> list[ComisionComprometida]:
    """ADR-286: ¿ya se autorizó o pagó una comisión (agencia/vendedor/afiliado) con base
    en que esta `OrdenCliente` estaba `cobrada`? Es el reverso de la pregunta que ya hace
    `_validar_cobradas_antes_de_autorizar` en cada uno de los 3 módulos (ADR-264: esa
    valida que SÍ esté cobrada antes de autorizar el pago).

    Fix (petición del usuario): YA NO es un bloqueo — `PagoClienteService.cancelar`
    (cobranza) usa esta lista para CANCELAR EN CASCADA la(s) `Requisicion` `autorizada`
    ligada(s) a esas facturas (las `pagada` no se tocan, el dinero ya salió). Regresa
    `(tipo, factura_id, estatus)` de cada factura comprometida (antes solo regresaba la
    etiqueta humana); vacía si ninguna está comprometida.
    """
    from app.modules.facturacion.factura_afiliado import (
        EstatusFacturaProveedor,
        FacturaAfiliado,
        FacturaAfiliadoOrden,
    )
    from app.modules.facturacion.factura_agencia import FacturaAgencia, FacturaAgenciaOrden
    from app.modules.facturacion.factura_vendedor import FacturaVendedor, FacturaVendedorOrden
    from app.modules.ordenes.orden_estacion import OrdenEstacion

    comprometidas: list[ComisionComprometida] = []

    agencia = db.execute(
        select(FacturaAgencia.factura_agencia_id, FacturaAgencia.estatus_factura_agencia)
        .join(
            FacturaAgenciaOrden,
            FacturaAgenciaOrden.factura_agencia_id == FacturaAgencia.factura_agencia_id,
        )
        .where(
            FacturaAgenciaOrden.orden_id == orden_id,
            FacturaAgencia.estatus_factura_agencia != EstatusFacturaProveedor.RECIBIDA.value,
        )
    ).all()
    comprometidas.extend(
        ComisionComprometida("agencia", fid, estatus) for fid, estatus in agencia
    )

    vendedor = db.execute(
        select(FacturaVendedor.factura_vendedor_id, FacturaVendedor.estatus_factura_vendedor)
        .join(
            FacturaVendedorOrden,
            FacturaVendedorOrden.factura_vendedor_id == FacturaVendedor.factura_vendedor_id,
        )
        .where(
            FacturaVendedorOrden.orden_id == orden_id,
            FacturaVendedor.estatus_factura_vendedor != EstatusFacturaProveedor.RECIBIDA.value,
        )
    ).all()
    comprometidas.extend(
        ComisionComprometida("vendedor", fid, estatus) for fid, estatus in vendedor
    )

    afiliado = db.execute(
        select(FacturaAfiliado.factura_afiliado_id, FacturaAfiliado.estatus_factura_afiliado)
        .join(
            FacturaAfiliadoOrden,
            FacturaAfiliadoOrden.factura_afiliado_id == FacturaAfiliado.factura_afiliado_id,
        )
        .join(
            OrdenEstacion,
            OrdenEstacion.orden_estacion_id == FacturaAfiliadoOrden.orden_estacion_id,
        )
        .where(
            OrdenEstacion.orden_id == orden_id,
            FacturaAfiliado.estatus_factura_afiliado != EstatusFacturaProveedor.RECIBIDA.value,
        )
    ).all()
    comprometidas.extend(
        ComisionComprometida("afiliado", fid, estatus) for fid, estatus in afiliado
    )

    return comprometidas


class FacturaClienteCreate(BaseModel):
    """Lo que Facturación CAPTURA. Todo lo demás se hereda de la OrdenCliente o se
    calcula en el servicio: los campos derivados y calculados NO se aceptan del cliente
    (regla del `backend/CLAUDE.md`), por eso `extra="forbid"`."""

    model_config = ConfigDict(extra="forbid")

    # Órdenes que cubrirá la factura (ADR-064). Una sola = el flujo de siempre; varias =
    # facturación múltiple. El servicio exige que compartan emisora y receptor, porque un
    # CFDI tiene un único emisor y un único receptor. Notas de Crédito (petición del
    # usuario): esta lista va VACÍA — una NC no factura órdenes, se relaciona con otra
    # factura vía `facturas_relacionadas_ids` (validado en `_valida_nota_credito` abajo,
    # no con `Field(min_length=1)`: necesita ver `tipo_comprobante` a la vez).
    ordenes_ids: list[uuid.UUID] = Field(default_factory=list)
    numero_factura: str = Field(min_length=1, max_length=30)

    @field_validator("numero_factura")
    @classmethod
    def _valida_numero_factura(cls, v: str) -> str:
        return _normaliza_numero_factura(v)
    # Receptor: se DERIVA de la orden, pero la pantalla aprobada lo muestra editable
    # (etiqueta "EDITABLE" en el panel de detalle). Si vienen, mandan sobre lo derivado;
    # si no, el servicio los resuelve como siempre. Los IMPORTES no son negociables por
    # esta vía: `subtotal` se hereda y el IVA y el total se calculan.
    razon_social_facturacion: str | None = Field(default=None, max_length=200)
    rfc_facturacion: str | None = Field(default=None, max_length=13)
    direccion_facturacion: str | None = None
    # Clave SAT (c_UsoCFDI): si no se manda, el servicio la precarga del
    # `Anunciante.uso_cfdi_default` (solo si el receptor es el anunciante directo).
    uso_cfdi: str | None = Field(default=None, max_length=5)
    numero_pedido: str | None = Field(default=None, max_length=50)
    referencia_adicional: str | None = Field(default=None, max_length=150)
    #: N:N (ADR-062): facturas del mismo anunciante que esta factura marca como
    #: relacionadas (sustitución/control de canceladas). El servicio valida que existan.
    facturas_relacionadas_ids: list[uuid.UUID] = Field(default_factory=list)
    descripcion_factura: str = Field(min_length=1)
    observaciones_factura: str | None = None
    fecha_factura: date
    cuenta_contable_id: uuid.UUID
    # Clave de `ConstantesSistema` (grupo MetodoPago). Sin FK: el frontend sugiere desde
    # el catálogo, pero la base no valida la relación (desviación aditiva 2).
    metodo_pago_clave: str = Field(min_length=1, max_length=20)
    # Clave de `ConstantesSistema` (grupo FormaPago). Mismo patrón, sin FK (desviación
    # aditiva 4, bug real ADR-065 bis): antes se resolvía sola del catálogo, ahora se
    # captura como MetodoPago.
    forma_pago_clave: str = Field(min_length=1, max_length=20)
    # ADR-223: 4 claves fiscales más del catálogo `ConstantesSistema` (sin FK, mismo
    # patrón) — ver nota junto a las columnas en el modelo.
    clave_prod_serv: str = Field(min_length=1, max_length=20)
    clave_unidad: str = Field(min_length=1, max_length=20)
    moneda_sat: str = Field(min_length=1, max_length=20)
    tipo_comprobante: str = Field(min_length=1, max_length=20)
    info_cuenta_pago: str | None = None
    layout_factura: str | None = Field(default=None, max_length=200)
    # ── Notas de Crédito (petición del usuario, con captura) ──────────────────────
    # Solo se usan/exigen si `tipo_comprobante == "E"`; el servicio las ignora para
    # cualquier otro tipo.
    motivo_nota_credito: str | None = None
    tipo_relacion_sat: str | None = Field(default=None, max_length=2)
    #: Monto a acreditar, como MAGNITUD POSITIVA (UX natural: "cuánto se acredita") — el
    #: servicio lo niega antes de persistir (`subtotal_factura`/`iva_factura`/
    #: `total_factura` quedan negativos, pedido explícito del usuario "para efecto de
    #: reportes"). Reemplaza a `ordenes_ids` como fuente del subtotal solo para este tipo.
    monto_nota_credito: Decimal | None = Field(default=None, gt=0)
    #: IVA a acreditar, mismo criterio de signo que `monto_nota_credito` (magnitud
    #: positiva, el servicio la niega). OPCIONAL (petición del usuario: editable,
    #: precargado del IVA de la factura de origen) — si se omite, el servicio calcula
    #: el 16% del monto, igual que antes de esta captura.
    iva_nota_credito: Decimal | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _valida_nota_credito(self) -> FacturaClienteCreate:
        if self.tipo_comprobante == "E":
            if self.ordenes_ids:
                raise ValueError(
                    "Una Nota de Crédito no factura órdenes — deja 'ordenes_ids' vacío."
                )
            if len(dict.fromkeys(self.facturas_relacionadas_ids)) != 1:
                raise ValueError(
                    "Una Nota de Crédito debe relacionar exactamente 1 factura de origen "
                    "('facturas_relacionadas_ids')."
                )
            if not self.motivo_nota_credito:
                raise ValueError("Una Nota de Crédito exige 'motivo_nota_credito'.")
            if self.motivo_nota_credito not in set(MotivoNotaCredito):
                raise ValueError(
                    f"'motivo_nota_credito' debe ser uno de: "
                    f"{', '.join(m.value for m in MotivoNotaCredito)}."
                )
            if self.monto_nota_credito is None:
                raise ValueError("Una Nota de Crédito exige 'monto_nota_credito' (> 0).")
            if not self.numero_factura.startswith("NC-"):
                raise ValueError(
                    "El folio de una Nota de Crédito debe empezar con 'NC-' "
                    "(p.ej. 'NC-2026-11-0071')."
                )
        else:
            if not self.ordenes_ids:
                raise ValueError("Selecciona al menos una orden a facturar ('ordenes_ids').")
            if self.numero_factura.startswith("NC-"):
                raise ValueError(
                    "El folio 'NC-...' es exclusivo de Notas de Crédito "
                    "('tipo_comprobante' == 'E')."
                )
        return self


class FacturaClienteCancelarRequest(BaseModel):
    """Fix (petición del usuario, mismo criterio que `PagoClienteCancelarRequest` de
    ADR-286): motivo obligatorio al cancelar una factura — antes el endpoint no recibía
    body."""

    model_config = ConfigDict(extra="forbid")

    motivo: str = Field(min_length=3, max_length=255)


class FacturaClienteUpdate(BaseModel):
    """Edición de los campos capturables. Los heredados y los calculados no se tocan
    aquí: para cambiarlos habría que re-derivarlos de la OC, que es otra operación."""

    model_config = ConfigDict(extra="forbid")

    numero_factura: str | None = Field(default=None, min_length=1, max_length=30)
    numero_pedido: str | None = Field(default=None, max_length=50)
    referencia_adicional: str | None = Field(default=None, max_length=150)
    descripcion_factura: str | None = Field(default=None, min_length=1)
    observaciones_factura: str | None = None
    fecha_factura: date | None = None
    cuenta_contable_id: uuid.UUID | None = None
    metodo_pago_clave: str | None = Field(default=None, min_length=1, max_length=20)
    forma_pago_clave: str | None = Field(default=None, min_length=1, max_length=20)
    clave_prod_serv: str | None = Field(default=None, min_length=1, max_length=20)
    clave_unidad: str | None = Field(default=None, min_length=1, max_length=20)
    moneda_sat: str | None = Field(default=None, min_length=1, max_length=20)
    tipo_comprobante: str | None = Field(default=None, min_length=1, max_length=20)
    info_cuenta_pago: str | None = None
    layout_factura: str | None = Field(default=None, max_length=200)
    motivo_nota_credito: str | None = None
    tipo_relacion_sat: str | None = Field(default=None, max_length=2)
    # Timbrado real vía EGRID (petición del usuario, 2026-12-13, reusando
    # `facturado_en_sistema_externo` desde 2026-12-15 — ver el modelo, arriba): solo se
    # puede cambiar mientras la factura sigue `preparada` — el servicio lo valida en
    # `update()`.
    facturado_en_sistema_externo: bool | None = None

    @field_validator("numero_factura")
    @classmethod
    def _valida_numero_factura(cls, v: str | None) -> str | None:
        return _normaliza_numero_factura(v) if v is not None else None


class TimbrarIn(BaseModel):
    """Datos que DEVUELVE el timbrador externo. El sistema no los genera (ADR-002)."""

    model_config = ConfigDict(extra="forbid")

    folio_fiscal_sat: str = Field(min_length=1, max_length=50)
    fecha_timbrado: date
    serie_timbrado: str | None = Field(default=None, max_length=50)
    # Claves de almacenamiento devueltas por el endpoint de adjuntos (no rutas de disco).
    xml_path: str | None = Field(default=None, max_length=500)
    pdf_path: str | None = Field(default=None, max_length=500)

    @field_validator("folio_fiscal_sat")
    @classmethod
    def _valida_folio_fiscal_sat(cls, v: str) -> str:
        return _valida_folio_fiscal(v)


class EntregarIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fecha_entrega_factura: date | None = None


# ── Repositorio ───────────────────────────────────────────────────────────────
class FacturaClienteRepository(BaseRepository[FacturaCliente]):
    def _apply_filters(self, stmt: Any, params: ListParams) -> Any:
        # NO se llama a super()._apply_filters: la base filtra por `model.activo`, columna
        # que esta entidad no tiene.
        for campo in ("anunciante_id", "agencia_id", "empresa_facturadora_id"):
            valor = getattr(params, campo, None)
            if valor is not None:
                stmt = stmt.where(getattr(FacturaCliente, campo) == valor)
        # `orden_id` ya no es columna de esta tabla (ADR-064): se filtra por existencia en
        # la puente. `EXISTS` y no `JOIN` para no duplicar filas cuando la factura cubre
        # varias órdenes — con JOIN, una factura de 3 órdenes saldría 3 veces.
        orden_id = getattr(params, "orden_id", None)
        if orden_id is not None:
            stmt = stmt.where(
                select(FacturaClienteOrden.factura_id)
                .where(
                    FacturaClienteOrden.factura_id == FacturaCliente.factura_id,
                    FacturaClienteOrden.orden_id == orden_id,
                )
                .exists()
            )
        estado = getattr(params, "estado_facturacion", None)
        if estado is not None:
            stmt = stmt.where(FacturaCliente.estado_facturacion == estado)
        if params.q:
            # ADR-278 (petición del usuario, con captura): la búsqueda ahora también
            # encuentra una factura por el folio de CUALQUIERA de sus órdenes
            # relacionadas (antes solo buscaba en columnas de la propia factura).
            from app.modules.ordenes.orden_cliente import OrdenCliente

            q = params.q.strip()
            patron = f"%{q}%"
            condiciones = [
                FacturaCliente.numero_factura.ilike(patron),
                FacturaCliente.razon_social_facturacion.ilike(patron),
                FacturaCliente.folio_fiscal_sat.ilike(patron),
                select(FacturaClienteOrden.factura_id)
                .join(OrdenCliente, OrdenCliente.orden_id == FacturaClienteOrden.orden_id)
                .where(
                    FacturaClienteOrden.factura_id == FacturaCliente.factura_id,
                    OrdenCliente.folio_orden.ilike(patron),
                )
                .exists(),
            ]
            # El `ilike` de arriba ya cubre el caso normal (folio nuevo, o folio viejo
            # buscado tal cual está guardado). Lo que NO cubre: un folio VIEJO (con
            # ceros a la izquierda, ADR-275) buscado tal como se VE en pantalla, sin
            # ceros — para eso se resuelve en Python (bajo volumen, no amerita una
            # función SQL distinta por dialecto, ver `_folio_sin_padding`).
            q_lower = q.lower()
            # Pre-filtro barato antes de traer filas a Python: un folio VIEJO (ADR-237,
            # consecutivo padeado a 6 dígitos) con relleno de verdad SIEMPRE trae "00"
            # (el consecutivo nunca pasó de los cientos a la fecha de ADR-275, que
            # congeló el formato viejo) — descarta de entrada los folios nuevos, que
            # nunca necesitan esta normalización.
            folios_con_padding = self.db.execute(
                select(FacturaClienteOrden.factura_id, OrdenCliente.folio_orden)
                .join(OrdenCliente, OrdenCliente.orden_id == FacturaClienteOrden.orden_id)
                .where(OrdenCliente.folio_orden.contains("00"))
            ).all()
            ids_sin_padding_coinciden = {
                factura_id
                for factura_id, folio in folios_con_padding
                if q_lower in _folio_sin_padding(folio).lower()
            }
            if ids_sin_padding_coinciden:
                condiciones.append(FacturaCliente.factura_id.in_(ids_sin_padding_coinciden))
            stmt = stmt.where(or_(*condiciones))
        return stmt


# ── Servicio ──────────────────────────────────────────────────────────────────
class FacturaClienteService(
    BaseService[FacturaCliente, FacturaClienteCreate, FacturaClienteUpdate, FacturaClienteRead]
):
    """Captura, máquina de estados y handoff con F1.

    Las 4 transiciones son métodos dedicados (no un `PATCH estado` genérico), igual que
    en F1: cada una tiene su propia regla y su propio payload.
    """

    read_schema = FacturaClienteRead
    entidad = "FacturaCliente"

    def __init__(self, repo: FacturaClienteRepository) -> None:
        super().__init__(repo)
        self._repo = repo

    # ── Enriquecido de lectura ────────────────────────────────────────────────
    def _nombres_emisoras(self, facturas: list[FacturaClienteRead]) -> dict[uuid.UUID, str]:
        """Nombres de las empresas emisoras de una página, en UNA consulta."""
        from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora

        ids = {f.empresa_facturadora_id for f in facturas}
        if not ids:
            return {}
        filas = self._repo.db.execute(
            select(
                EmpresaFacturadora.empresa_facturadora_id, EmpresaFacturadora.nombre_empresa
            ).where(EmpresaFacturadora.empresa_facturadora_id.in_(ids))
        ).all()
        return {fila[0]: fila[1] for fila in filas}

    def _ordenes_de(
        self, facturas: list[FacturaClienteRead]
    ) -> dict[uuid.UUID, list[OrdenDeFactura]]:
        """Órdenes de cada factura, en UNA consulta (ADR-055, ADR-064).

        Antes esto resolvía el folio de LA orden desde `factura_cliente.orden_id`; ahora la
        relación es N:M y vive en `factura_cliente_orden`, así que devuelve una LISTA por
        factura. Ordenada por folio para que la salida sea estable entre llamadas y para
        que "la primera orden" signifique siempre lo mismo.
        """
        from app.modules.ordenes.orden_cliente import OrdenCliente

        ids = {f.factura_id for f in facturas}
        if not ids:
            return {}
        filas = self._repo.db.execute(
            select(
                FacturaClienteOrden.factura_id,
                OrdenCliente.orden_id,
                OrdenCliente.folio_orden,
                OrdenCliente.numero_orden_cliente,
                OrdenCliente.fecha_inicio_campania,
                OrdenCliente.fecha_fin_campania,
                OrdenCliente.subtotal,
            )
            .join(OrdenCliente, OrdenCliente.orden_id == FacturaClienteOrden.orden_id)
            .where(FacturaClienteOrden.factura_id.in_(ids))
            # ADR-275: ordenar por `created_at`, no por el folio como texto.
            .order_by(OrdenCliente.created_at)
        ).all()
        resultado: dict[uuid.UUID, list[OrdenDeFactura]] = {}
        for factura_id, *datos in filas:
            resultado.setdefault(factura_id, []).append(
                OrdenDeFactura(
                    orden_id=datos[0],
                    folio_orden=datos[1],
                    numero_orden_cliente=datos[2],
                    fecha_inicio_campania=datos[3],
                    fecha_fin_campania=datos[4],
                    subtotal=datos[5],
                )
            )
        return resultado

    def _ordenes_de_factura(self, factura_id: uuid.UUID) -> list[uuid.UUID]:
        """IDs de las órdenes que cubre una factura (ADR-064). Ordenado para que el
        handoff con F1 recorra siempre en el mismo orden y los errores sean reproducibles."""
        return list(
            self._repo.db.scalars(
                select(FacturaClienteOrden.orden_id)
                .where(FacturaClienteOrden.factura_id == factura_id)
                .order_by(FacturaClienteOrden.orden_id)
            ).all()
        )

    @staticmethod
    def _aplicar_ordenes(
        leida: FacturaClienteRead, ordenes: dict[uuid.UUID, list[OrdenDeFactura]]
    ) -> None:
        """Vuelca las órdenes de la factura sobre el schema de lectura.

        `orden_id`/`folio_orden` quedan como escalares de la PRIMERA orden: la lista y el
        encabezado del panel los usan como identificador corto. Con varias órdenes, la UI
        completa con "+N" leyendo `ordenes`.
        """
        de_esta = ordenes.get(leida.factura_id, [])
        leida.ordenes = de_esta
        leida.orden_id = de_esta[0].orden_id if de_esta else None
        leida.folio_orden = de_esta[0].folio_orden if de_esta else None

    def _relacionadas_de(
        self, facturas: list[FacturaClienteRead]
    ) -> dict[uuid.UUID, list[uuid.UUID]]:
        """IDs de facturas relacionadas de una página, en UNA consulta (ADR-062: N:N, no
        columna de esta tabla) — mismo patrón por lote que `_nombres_emisoras`."""
        ids = {f.factura_id for f in facturas}
        if not ids:
            return {}
        filas = self._repo.db.execute(
            select(
                FacturaClienteRelacionada.factura_id, FacturaClienteRelacionada.relacionada_id
            ).where(FacturaClienteRelacionada.factura_id.in_(ids))
        ).all()
        resultado: dict[uuid.UUID, list[uuid.UUID]] = {}
        for factura_id, relacionada_id in filas:
            resultado.setdefault(factura_id, []).append(relacionada_id)
        return resultado

    def _enriquecida(self, leida: FacturaClienteRead) -> FacturaClienteRead:
        """Enriquece UNA lectura (alta/transiciones) con el folio de su orden y sus
        facturas relacionadas — mismos datos que `list()`/`get()` resuelven en lote, aquí
        en una sola consulta cada uno porque es un solo registro. Sin esto, la respuesta
        de una transición (enviar a timbrado, timbrar, entregar, cancelar) mostraría
        `facturas_relacionadas_ids` vacío aunque la relación exista, hasta el próximo GET
        — mismo tipo de bug que `folio_orden` ya resolvía (ADR-055)."""
        self._aplicar_ordenes(leida, self._ordenes_de([leida]))
        leida.facturas_relacionadas_ids = self._relacionadas_de([leida]).get(
            leida.factura_id, []
        )
        return leida

    def list(self, params: ListParams) -> Page[FacturaClienteRead]:
        pagina = super().list(params)
        nombres = self._nombres_emisoras(pagina.items)
        ordenes = self._ordenes_de(pagina.items)
        relacionadas = self._relacionadas_de(pagina.items)
        for f in pagina.items:
            f.empresa_facturadora = nombres.get(f.empresa_facturadora_id)
            self._aplicar_ordenes(f, ordenes)
            f.facturas_relacionadas_ids = relacionadas.get(f.factura_id, [])
        return pagina

    def get(self, id_: Any) -> FacturaClienteRead:
        leida = super().get(id_)
        leida.empresa_facturadora = self._nombres_emisoras([leida]).get(
            leida.empresa_facturadora_id
        )
        return self._enriquecida(leida)

    # ── Captura ───────────────────────────────────────────────────────────────
    def _crear_nota_credito(
        self, data: FacturaClienteCreate, usuario: CurrentUser
    ) -> FacturaClienteRead:
        """Alta de una Nota de Crédito (petición del usuario, con captura) —
        `FacturaCliente` con `tipo_comprobante='E'`, sin órdenes propias: el receptor,
        la empresa emisora y el anunciante/agencia se HEREDAN de la factura de origen
        (`facturas_relacionadas_ids[0]`, ya validada como exactamente 1 por
        `FacturaClienteCreate._valida_nota_credito`). `metodo_pago_clave` se fija a
        `PUE` ignorando lo que mande el payload (siempre es de una sola exhibición);
        `forma_pago_clave` SÍ se captura (el frontend la precarga con la de origen como
        default, pero es editable — petición del usuario).
        Los montos se CAPTURAN como magnitud positiva (`monto_nota_credito`/
        `iva_nota_credito`) y se niegan aquí antes de persistir —
        `subtotal_factura`/`iva_factura`/`total_factura` quedan negativos (pedido
        explícito del usuario, "para efecto de reportes"). `iva_nota_credito` es
        OPCIONAL: si no se manda, se calcula igual que antes (16% del monto).

        Sin período de transmisión real (no hay orden): `fecha_inicio_transmision`/
        `fecha_fin_transmision` se fijan a `fecha_factura` — valor inerte, nunca se
        muestra para una NC (el frontend oculta esa sección cuando
        `tipo_comprobante == 'E'`), pero la columna sigue siendo NOT NULL.
        """
        from app.modules.catalogos.cuenta_contable import CuentaContable
        from app.modules.usuarios.lookup import resolver_usuario_id

        db = self._repo.db
        self._verificar_numero_factura_unico(data.numero_factura, excluir_id=None)

        origen = db.get(FacturaCliente, data.facturas_relacionadas_ids[0])
        if origen is None:
            raise DomainError(
                "La factura de origen de la Nota de Crédito no existe.",
                detalles={"factura_relacionada_id": str(data.facturas_relacionadas_ids[0])},
            )
        # ADR-297 (petición del usuario): "debe estar de Timbrada hacia adelante" — ya
        # no cualquier estado (antes se aceptaba hasta una factura `cancelada`).
        estados_nc_validos = (
            EstadoFacturacion.TIMBRADA.value,
            EstadoFacturacion.ENTREGADA.value,
            EstadoFacturacion.COBRADA.value,
        )
        if origen.estado_facturacion not in estados_nc_validos:
            raise DomainError(
                "La factura de origen debe estar timbrada (o más adelante: entregada, "
                "cobrada) para poder generarle una Nota de Crédito.",
                detalles={
                    "factura_relacionada_id": str(origen.factura_id),
                    "estado_facturacion": origen.estado_facturacion,
                },
            )
        if db.get(CuentaContable, data.cuenta_contable_id) is None:
            raise DomainError(
                "La cuenta contable indicada no existe.",
                detalles={"cuenta_contable_id": str(data.cuenta_contable_id)},
            )

        assert data.monto_nota_credito is not None  # ya validado en el schema
        subtotal = (-data.monto_nota_credito).quantize(CENTAVOS)
        iva = (
            (-data.iva_nota_credito).quantize(CENTAVOS)
            if data.iva_nota_credito is not None
            else (subtotal * IVA_RATE).quantize(CENTAVOS)
        )
        total = (subtotal + iva).quantize(CENTAVOS)

        capturado = data.model_dump(
            exclude={
                "razon_social_facturacion",
                "rfc_facturacion",
                "direccion_facturacion",
                "uso_cfdi",
                "facturas_relacionadas_ids",
                "ordenes_ids",
                "monto_nota_credito",
                "iva_nota_credito",
                "metodo_pago_clave",
                "forma_pago_clave",
            }
        )
        nuevo_id = uuid4()
        obj = FacturaCliente(
            factura_id=nuevo_id,
            **capturado,
            empresa_facturadora_id=origen.empresa_facturadora_id,
            anunciante_id=origen.anunciante_id,
            agencia_id=origen.agencia_id,
            facturado_directo=origen.facturado_directo,
            razon_social_facturacion=origen.razon_social_facturacion,
            rfc_facturacion=origen.rfc_facturacion,
            direccion_facturacion=origen.direccion_facturacion,
            uso_cfdi=data.uso_cfdi or "G02",
            # Método de pago SIEMPRE PUE (petición del usuario: no se captura, no se
            # puede modificar). Forma de pago: YA NO se fuerza a la de origen — el
            # usuario la puede cambiar en el formulario (precargada con la de origen
            # como default solo en el frontend); el schema ya la exige no vacía.
            metodo_pago_clave="PUE",
            forma_pago_clave=data.forma_pago_clave,
            fecha_inicio_transmision=data.fecha_factura,
            fecha_fin_transmision=data.fecha_factura,
            subtotal_factura=subtotal,
            iva_factura=iva,
            total_factura=total,
            estado_facturacion=EstadoFacturacion.PREPARADA.value,
            created_by=resolver_usuario_id(db, usuario.username),
        )
        db.add(obj)
        db.add(FacturaClienteRelacionada(factura_id=nuevo_id, relacionada_id=origen.factura_id))
        db.commit()
        db.refresh(obj)
        return self._enriquecida(self._to_read(obj))

    def create(self, data: FacturaClienteCreate, usuario: CurrentUser) -> FacturaClienteRead:
        """Alta de la factura a partir de una OrdenCliente CERRADA.

        Hereda de la OC todo lo que la spec marca como "Derivado" y calcula IVA y total:
        el cliente no puede mandar ninguno de esos campos (`extra="forbid"` en el schema).

        Notas de Crédito (petición del usuario, `tipo_comprobante == "E"`): invariantes
        completamente distintos (no hay orden de origen, el receptor/emisora se heredan
        de OTRA FACTURA, no de una OC) — se delega a `_crear_nota_credito` en vez de
        enredar un `if` más en este método ya largo.
        """
        if data.tipo_comprobante == "E":
            return self._crear_nota_credito(data, usuario)

        from app.modules.catalogos.agencia import Agencia
        from app.modules.catalogos.anunciante import Anunciante
        from app.modules.catalogos.cuenta_contable import CuentaContable
        from app.modules.ordenes.orden_cliente import EstatusOrden, OrdenCliente
        from app.modules.usuarios.lookup import resolver_usuario_id

        db = self._repo.db
        self._verificar_numero_factura_unico(data.numero_factura, excluir_id=None)

        # Se deduplica conservando el orden de captura; luego se ordena por folio para que
        # "la primera orden" (de la que se heredan los datos) sea siempre la misma
        # independientemente de en qué orden las haya marcado el usuario.
        ordenes_ids = list(dict.fromkeys(data.ordenes_ids))
        ordenes: list[OrdenCliente] = []
        for oid in ordenes_ids:
            oc_i = db.get(OrdenCliente, oid)
            if oc_i is None:
                raise DomainError(
                    "La OrdenCliente indicada no existe.", detalles={"orden_id": str(oid)}
                )
            ordenes.append(oc_i)
        ordenes.sort(key=lambda o: o.folio_orden)

        # PRECONDICIÓN de la ficha: solo se factura lo que F1 ya cerró. Se reportan TODAS
        # las que fallan, no solo la primera: con diez órdenes marcadas, corregirlas de una
        # en una sería exasperante.
        no_cerradas = [
            o for o in ordenes if o.estatus_orden != EstatusOrden.ORDEN_CERRADA.value
        ]
        if no_cerradas:
            raise DomainError(
                "Solo se puede facturar una OrdenCliente en 'orden_cerrada'.",
                detalles={
                    "ordenes": [
                        {"folio_orden": o.folio_orden, "estatus_orden": o.estatus_orden}
                        for o in no_cerradas
                    ]
                },
            )

        # Una OC no puede estar en DOS facturas vigentes. Hasta ADR-064 esto lo garantizaba
        # el índice único filtrado del esquema y este chequeo solo daba un 409 legible;
        # ahora la relación vive en una tabla puente y `estado_facturacion` está en la otra
        # tabla, así que un índice no puede expresarlo: este chequeo es la ÚNICA garantía.
        # Ignora las CANCELADAS por el mismo motivo de negocio de siempre: una OC cuya
        # factura se canceló vuelve a ser facturable (ADR-047).
        ocupadas = db.execute(
            select(FacturaClienteOrden.orden_id, FacturaCliente.numero_factura)
            .join(
                FacturaCliente,
                FacturaCliente.factura_id == FacturaClienteOrden.factura_id,
            )
            .where(
                FacturaClienteOrden.orden_id.in_(ordenes_ids),
                FacturaCliente.estado_facturacion != EstadoFacturacion.CANCELADA.value,
            )
        ).all()
        if ocupadas:
            folios = {o.orden_id: o.folio_orden for o in ordenes}
            raise ConflictError(
                "Alguna de las órdenes ya tiene una factura de cliente vigente.",
                detalles={
                    "ordenes": [
                        {"folio_orden": folios[oid], "numero_factura": numero}
                        for oid, numero in ocupadas
                    ]
                },
            )

        # ── Un CFDI tiene UN emisor y UN receptor ──
        # Dos órdenes del mismo anunciante pueden salir por emisoras distintas, o una
        # facturarse directo al cliente y otra vía agencia. Timbrar eso junto es imposible,
        # así que se rechaza aquí en vez de fallar al exportar el archivo del PAC.
        oc = ordenes[0]
        distintas_emisoras = {o.empresa_facturadora_id for o in ordenes}
        if len(distintas_emisoras) > 1:
            raise DomainError(
                "Todas las órdenes de una misma factura deben salir por la misma empresa "
                "facturadora: un CFDI tiene un solo emisor.",
                detalles={"ordenes": [o.folio_orden for o in ordenes]},
            )
        if len({o.anunciante_id for o in ordenes}) > 1:
            raise DomainError(
                "Todas las órdenes de una misma factura deben ser del mismo anunciante.",
                detalles={"ordenes": [o.folio_orden for o in ordenes]},
            )
        if len({_receptor_de(o) for o in ordenes}) > 1:
            raise DomainError(
                "Todas las órdenes de una misma factura deben tener el mismo receptor: "
                "no se pueden mezclar órdenes facturadas a la agencia con otras facturadas "
                "directo al anunciante.",
                detalles={"ordenes": [o.folio_orden for o in ordenes]},
            )
        if db.get(CuentaContable, data.cuenta_contable_id) is None:
            raise DomainError(
                "La cuenta contable indicada no existe.",
                detalles={"cuenta_contable_id": str(data.cuenta_contable_id)},
            )
        # N:N (ADR-062): cada id debe existir. Se deduplica aquí (no en el schema) porque
        # el orden de captura no importa y el combo del front ya evita repetidos.
        relacionadas_ids = list(dict.fromkeys(data.facturas_relacionadas_ids))
        for rid in relacionadas_ids:
            if db.get(FacturaCliente, rid) is None:
                raise DomainError(
                    "Una de las facturas relacionadas indicadas no existe.",
                    detalles={"factura_relacionada_id": str(rid)},
                )

        # Receptor: anunciante o agencia según `facturacion_directa_cliente` (spec).
        # `uso_cfdi_default` solo existe en Anunciante (ADR-065): si el receptor es la
        # Agencia, no hay de dónde sugerirlo y queda en None (se captura a mano).
        # ADR-236: mismo booleano que `_receptor_de()`, persistido en `facturado_directo`.
        facturado_directo = oc.facturacion_directa_cliente or oc.agencia_id is None
        if facturado_directo:
            anunciante = db.get(Anunciante, oc.anunciante_id)
            if anunciante is None:  # pragma: no cover — la FK de la OC lo garantiza
                raise DomainError("El anunciante de la orden no existe.")
            razon_social, rfc = anunciante.nombre_fiscal, anunciante.rfc_anunciante
            uso_cfdi_default = anunciante.uso_cfdi_default
        else:
            agencia = db.get(Agencia, oc.agencia_id)
            if agencia is None:  # pragma: no cover — la FK de la OC lo garantiza
                raise DomainError("La agencia de la orden no existe.")
            razon_social, rfc = agencia.nombre_agencia, agencia.rfc_agencia
            uso_cfdi_default = None

        # Suma de los SUBTOTALES (no de los totales): el IVA se recalcula sobre la suma,
        # que es lo que exigen los CHECK `ck_factura_cliente_iva_calculado` y
        # `ck_factura_cliente_total_suma`. Sumar totales ya con IVA los violaría.
        subtotal = sum(
            (Decimal(o.subtotal) for o in ordenes), Decimal("0")
        ).quantize(CENTAVOS)
        iva = (subtotal * IVA_RATE).quantize(CENTAVOS)
        # El periodo de transmisión de la factura ABARCA el de todas sus órdenes.
        periodo_inicio = min(o.fecha_inicio_campania for o in ordenes)
        periodo_fin = max(o.fecha_fin_campania for o in ordenes)

        capturado = data.model_dump(
            exclude={
                "razon_social_facturacion",
                "rfc_facturacion",
                "direccion_facturacion",
                "uso_cfdi",
                "facturas_relacionadas_ids",
                # Ya no son columnas: se persisten como filas de `factura_cliente_orden`.
                "ordenes_ids",
                # Notas de Crédito: solo tiene sentido con `tipo_comprobante == "E"`, que
                # ya se fue por `_crear_nota_credito` — aquí nunca son columnas de
                # `FacturaCliente` (el monto/IVA se derivan de las órdenes, no se capturan).
                "monto_nota_credito",
                "iva_nota_credito",
            }
        )
        nuevo_id = uuid4()
        obj = FacturaCliente(
            factura_id=nuevo_id,
            **capturado,
            # ── heredados de la OC (spec: origen "Derivado") ──
            empresa_facturadora_id=oc.empresa_facturadora_id,
            anunciante_id=oc.anunciante_id,
            agencia_id=oc.agencia_id,
            facturado_directo=facturado_directo,
            razon_social_facturacion=data.razon_social_facturacion or razon_social,
            uso_cfdi=data.uso_cfdi or uso_cfdi_default,
            rfc_facturacion=data.rfc_facturacion or rfc,
            direccion_facturacion=data.direccion_facturacion or oc.direccion_facturacion,
            fecha_inicio_transmision=periodo_inicio,
            fecha_fin_transmision=periodo_fin,
            # ── calculados ──
            subtotal_factura=subtotal,
            iva_factura=iva,
            total_factura=(subtotal + iva).quantize(CENTAVOS),
            estado_facturacion=EstadoFacturacion.PREPARADA.value,
            created_by=resolver_usuario_id(db, usuario.username),
        )
        db.add(obj)
        for o in ordenes:
            db.add(FacturaClienteOrden(factura_id=nuevo_id, orden_id=o.orden_id))
        for rid in relacionadas_ids:
            db.add(FacturaClienteRelacionada(factura_id=nuevo_id, relacionada_id=rid))
        db.commit()
        db.refresh(obj)
        return self._enriquecida(self._to_read(obj))

    def update(
        self, id_: Any, data: FacturaClienteUpdate, usuario: CurrentUser
    ) -> FacturaClienteRead:
        """Edición de los campos capturables. Bloqueada una vez timbrada: a partir de ahí
        el contenido ya salió al SAT y cambiarlo aquí lo desincronizaría."""
        obj = self._get_or_404(id_)
        if obj.estado_facturacion not in (
            EstadoFacturacion.PREPARADA.value,
            EstadoFacturacion.ENVIADA_A_TIMBRADO.value,
        ):
            raise ConflictError(
                "Una factura timbrada, entregada, cobrada o cancelada ya no se edita.",
                detalles={"estado_facturacion": obj.estado_facturacion},
            )
        if (
            data.facturado_en_sistema_externo is not None
            and obj.estado_facturacion != EstadoFacturacion.PREPARADA.value
        ):
            raise ConflictError(
                "El tipo de timbrado (EGRID o manual / 'Facturado en sistema externo') "
                "solo se puede cambiar mientras la factura está 'preparada'.",
                detalles={"estado_facturacion": obj.estado_facturacion},
            )
        if data.numero_factura is not None:
            self._verificar_numero_factura_unico(data.numero_factura, excluir_id=obj.factura_id)
        payload = data.model_dump(exclude_unset=True)
        return self._enriquecida(self._to_read(self._repo.update(obj, payload)))

    def _numero_factura_existe(
        self, numero_factura: str, *, excluir_id: uuid.UUID | None
    ) -> bool:
        """`numero_factura` ya llega normalizado a mayúsculas (validador del schema); el
        `func.upper(...)` aquí es solo para no dejar pasar un choque contra un registro
        VIEJO que se haya guardado en minúsculas antes de que existiera esta regla."""
        stmt = select(FacturaCliente.factura_id).where(
            func.upper(FacturaCliente.numero_factura) == numero_factura
        )
        if excluir_id is not None:
            stmt = stmt.where(FacturaCliente.factura_id != excluir_id)
        return self._repo.db.scalars(stmt).first() is not None

    def _verificar_numero_factura_unico(
        self, numero_factura: str, *, excluir_id: uuid.UUID | None
    ) -> None:
        if self._numero_factura_existe(numero_factura, excluir_id=excluir_id):
            raise ConflictError(
                f"Ya existe una factura con el número «{numero_factura}». "
                "Captura un número distinto.",
                detalles={"numero_factura": numero_factura},
            )

    def existe_numero_factura(
        self, numero_factura: str, *, excluir_id: uuid.UUID | None
    ) -> bool:
        """Para la validación EN VIVO del formulario (blur del campo, antes de guardar):
        mismo criterio de unicidad que `create()`/`update()`, pero solo informa — no
        lanza. Normaliza a mayúsculas aquí porque quien llama es un endpoint de lectura,
        no pasa por el validador de Pydantic de `FacturaClienteCreate`."""
        return self._numero_factura_existe(numero_factura.strip().upper(), excluir_id=excluir_id)

    def siguiente_numero_factura(self, tipo_comprobante: str) -> str:
        """Sugerencia para precargar «Número de factura» al abrir el formulario de alta
        (ADR-295, petición del usuario) — el campo SIGUE siendo editable, esto solo
        propone un punto de partida. Mismo criterio que `OrdenCliente._siguiente_folio()`
        (ADR-237/254/275): correlativo GLOBAL (nunca reinicia), sin padding, calculado
        escaneando los `numero_factura` ya existentes (cualquier estado, incluidas las
        canceladas — un número usado no se reutiliza aunque se cancele).

        `tipo_comprobante == "E"` (Nota de Crédito) propone `NC-<año-mes de HOY>-<n+1>`.
        Cualquier otro valor (Ingreso) propone `FSOIR-<n+1>` — los `FMEX-...` existentes
        se ignoran para este cálculo a propósito: esa serie la decide el usuario a mano
        si no quiere la sugerencia (petición explícita: "el que manda es FSOIR")."""
        existentes = self._repo.db.scalars(select(FacturaCliente.numero_factura)).all()
        maximo = 0
        patron = _NC_RE if tipo_comprobante == "E" else _FSOIR_RE
        for numero in existentes:
            m = patron.match(numero)
            if m:
                maximo = max(maximo, int(m.group(1)))
        if tipo_comprobante == "E":
            hoy = date.today()
            return f"NC-{hoy.year}-{hoy.month:02d}-{maximo + 1}"
        return f"FSOIR-{maximo + 1}"

    # ── Máquina de estados ────────────────────────────────────────────────────
    def _validar_transicion(self, obj: FacturaCliente, destino: str) -> bool:
        """`True` si hay que aplicarla; `False` si ya estaba ahí (idempotente).

        Transición no permitida → 409 `transicion_invalida`.
        """
        if obj.estado_facturacion == destino:
            return False
        if destino not in TRANSICIONES.get(obj.estado_facturacion, set()):
            raise StateTransitionError(
                f"No se puede pasar de '{obj.estado_facturacion}' a '{destino}'.",
                detalles={"estado_facturacion": obj.estado_facturacion, "destino": destino},
            )
        return True

    def _domicilio_de(self, entidad: Any) -> DomicilioFiscal | None:
        """Domicilio estructurado de un `Anunciante`/`EmpresaFacturadora` (ADR-059) o
        `Agencia` (ADR-175) — las 3 entidades exponen los mismos 10 atributos. `None`
        si el registro no lo tiene capturado así todavía (registro viejo, o el objeto
        no existe) — el llamador cae al texto libre legacy en ese caso."""
        if entidad is None:
            return None
        return DomicilioFiscal(
            calle=entidad.calle,
            numero_exterior=entidad.numero_exterior,
            numero_interior=entidad.numero_interior,
            colonia=entidad.colonia,
            localidad=entidad.localidad,
            referencia=entidad.referencia_domicilio,
            municipio=entidad.municipio,
            estado=entidad.estado,
            pais=entidad.pais or "MEX",
            codigo_postal=entidad.codigo_postal,
        )

    def _datos_timbrado(self, obj: FacturaCliente) -> DatosTimbrado:
        """Resuelve TODO lo que el layout necesita. La integracion no consulta la base."""
        from app.modules.catalogos.agencia import Agencia
        from app.modules.catalogos.anunciante import Anunciante, Marca
        from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora
        from app.modules.ordenes.orden_cliente import OrdenCliente

        db = self._repo.db
        emisor = db.get(EmpresaFacturadora, obj.empresa_facturadora_id)
        # TODAS las órdenes de la factura, ordenadas por folio. El receptor y los campos
        # de campaña se resuelven sobre este conjunto; el servicio ya garantizó en el alta
        # que comparten emisora y receptor, así que la primera es representativa de ambos.
        ordenes = [
            oc
            for oc in (
                db.get(OrdenCliente, oid) for oid in self._ordenes_de_factura(obj.factura_id)
            )
            if oc is not None
        ]
        ordenes.sort(key=lambda o: o.folio_orden)
        orden = ordenes[0] if ordenes else None

        # El receptor de ESTA factura puede ser el Anunciante (directo) o la Agencia —
        # mismo criterio que `create()` para elegir razón social/RFC. El domicilio
        # estructurado existe en las 3 entidades desde ADR-175 (Agencia; Anunciante/
        # EmpresaFacturadora ya lo tenían desde ADR-059) — si el receptor es un registro
        # viejo sin domicilio capturado así, `_domicilio_de` regresa `None` y se cae al
        # texto libre de `direccion_facturacion`, sin caso especial aquí.
        # `regimen_fiscal` sí existe en las 3 entidades: cada una captura el suyo, y aquí se
        # toma el de quien sea el receptor REAL de esta factura (bug real corregido: antes
        # salía de un catálogo global ambiguo, sin distinguir emisor/receptor).
        receptor_domicilio = None
        regimen_fiscal_receptor = None
        if orden is not None and (orden.facturacion_directa_cliente or orden.agencia_id is None):
            anunciante_receptor = db.get(Anunciante, obj.anunciante_id)
            receptor_domicilio = self._domicilio_de(anunciante_receptor)
            if anunciante_receptor is not None:
                regimen_fiscal_receptor = anunciante_receptor.regimen_fiscal
        elif obj.agencia_id is not None:
            agencia_receptora = db.get(Agencia, obj.agencia_id)
            receptor_domicilio = self._domicilio_de(agencia_receptora)
            if agencia_receptora is not None:
                regimen_fiscal_receptor = agencia_receptora.regimen_fiscal

        # Folios fiscales de las facturas relacionadas (ADR-062: N:N): al PAC van los UUID
        # de los CFDI previos, no nuestros identificadores internos. Una relacionada sin
        # timbrar todavía (folio_fiscal_sat NULL) se omite: no hay UUID que mandar.
        relacionadas_ids = [
            r.relacionada_id
            for r in db.scalars(
                select(FacturaClienteRelacionada).where(
                    FacturaClienteRelacionada.factura_id == obj.factura_id
                )
            ).all()
        ]
        folios_relacionados = tuple(
            f.folio_fiscal_sat
            for f in db.scalars(
                select(FacturaCliente).where(FacturaCliente.factura_id.in_(relacionadas_ids))
            ).all()
            if f.folio_fiscal_sat
        )

        # ADR-279 (petición del usuario): Marca/Agencia de cada orden, en UNA consulta
        # cada una (mismo patrón por lote que `_nombres_emisoras`) — para armar el
        # párrafo de concepto de `_concepto_orden()` sin una consulta por orden.
        marcas_ids = {oc.marca_id for oc in ordenes if oc.marca_id}
        nombres_marca = (
            {
                m.marca_id: m.nombre_marca
                for m in db.scalars(select(Marca).where(Marca.marca_id.in_(marcas_ids))).all()
            }
            if marcas_ids
            else {}
        )
        agencias_ids = {oc.agencia_id for oc in ordenes if oc.agencia_id}
        nombres_agencia = (
            {
                a.agencia_id: a.nombre_agencia
                for a in db.scalars(
                    select(Agencia).where(Agencia.agencia_id.in_(agencias_ids))
                ).all()
            }
            if agencias_ids
            else {}
        )

        return DatosTimbrado(
            numero_factura=obj.numero_factura,
            # El layout pide fecha Y hora; el modelo guarda solo la fecha de emision, asi
            # que se combina con la hora de creacion del registro.
            fecha_emision=datetime.combine(obj.fecha_factura, obj.created_at.time()),
            fecha_factura=obj.fecha_factura,
            periodo_inicio=obj.fecha_inicio_transmision,
            periodo_fin=obj.fecha_fin_transmision,
            descripcion=obj.descripcion_factura,
            observaciones=obj.observaciones_factura,
            subtotal=Decimal(obj.subtotal_factura),
            iva=Decimal(obj.iva_factura),
            total=Decimal(obj.total_factura),
            tasa_iva=IVA_RATE,
            # ADR-279 (petición del usuario, corrige un bug real): un renglón de
            # `Detalle` por cada Orden de Estación de las órdenes de esta factura — antes
            # era siempre un solo renglón consolidado para toda la factura.
            renglones=tuple(_renglones_detalle(db, ordenes)),
            emisor_nombre=emisor.nombre_empresa if emisor else "",
            emisor_rfc=emisor.rfc_empresa if emisor else "",
            emisor_direccion=emisor.direccion_empresa if emisor else None,
            emisor_domicilio=self._domicilio_de(emisor),
            receptor_nombre=obj.razon_social_facturacion,
            receptor_rfc=obj.rfc_facturacion,
            receptor_direccion=obj.direccion_facturacion,
            receptor_domicilio=receptor_domicilio,
            # `orden_folio`/`orden_numero_cliente` siguen consolidados (concatenados con
            # coma): son referencias cortas, van en campos de una sola línea.
            orden_folio=", ".join(o.folio_orden for o in ordenes) or None,
            orden_numero_cliente=", ".join(
                o.numero_orden_cliente for o in ordenes if o.numero_orden_cliente
            )
            or None,
            # ADR-279 (petición del usuario): un párrafo de concepto POR ORDEN (ya no
            # "el producto si todas coinciden, si no la descripción manual") — con varias
            # órdenes se apilan con salto de línea (`Personalizados` es clave-valor, no
            # de ancho fijo).
            orden_producto=(
                "\r\n".join(
                    _concepto_orden(
                        oc, nombres_marca.get(oc.marca_id), nombres_agencia.get(oc.agencia_id)
                    )
                    for oc in ordenes
                )
                or obj.descripcion_factura
            ),
            porcentaje_comision_agencia=(
                Decimal(orden.porcentaje_comision_agencia_snap)
                if orden and orden.porcentaje_comision_agencia_snap is not None
                else None
            ),
            info_cuenta_pago=obj.info_cuenta_pago,
            metodo_pago_clave=obj.metodo_pago_clave,
            forma_pago_clave=obj.forma_pago_clave,
            folios_fiscales_relacionados=folios_relacionados,
            tipo_comprobante=obj.tipo_comprobante,
            tipo_relacion_sat=obj.tipo_relacion_sat,
            # Serie: del propio número de factura, no de un catálogo (ADR-060 bis).
            serie=_serie_desde_numero(obj.numero_factura),
            # RegimenFiscal: cada entidad captura el suyo (columna propia), ya no un
            # catálogo global — ver comentario arriba, junto a `regimen_fiscal_receptor`.
            regimen_fiscal_emisor=emisor.regimen_fiscal if emisor else None,
            regimen_fiscal_receptor=regimen_fiscal_receptor,
            # UsoCFDI: columna propia de la factura (ADR-065), ya no un catálogo global.
            uso_cfdi=obj.uso_cfdi,
            # ADR-223: columnas propias de la factura, ya no `_constante_unica` (mismo
            # criterio que `uso_cfdi`/`forma_pago_clave`) — una vieja sin capturar cae a
            # `None` y se reporta en `campos_faltantes()`, no se adivina.
            clave_prod_serv=obj.clave_prod_serv,
            clave_unidad=obj.clave_unidad,
            # Moneda: columna propia (ADR-223); facturas viejas sin capturar caen al
            # default histórico "MXN" (nunca se reportaba como faltante, ver `port.py`).
            moneda=obj.moneda_sat or "MXN",
            # AGREGADOS.LugarExpedicion = CP de dónde se expide el CFDI (catálogo SAT
            # c_CodigoPostal) — el del domicilio fiscal del emisor (ADR-059), no una
            # constante nueva que capturar aparte.
            codigo_postal_expedicion=emisor.codigo_postal if emisor else None,
        )

    # `Sequence[str]` y no `list[str]`: dentro de esta clase el nombre `list` refiere al
    # MÉTODO `list` de arriba, no al tipo (mismo motivo que `BaseService.historial`).
    def archivo_plano(self, factura_id: uuid.UUID) -> tuple[bytes, str, Sequence[str]]:
        """Exporta la factura al layout del PAC via el PUERTO.

        Devuelve `(contenido, nombre_archivo, campos_faltantes)`. El archivo se genera
        AUNQUE falten campos -para poder revisarlo- pero con campos faltantes el PAC lo
        rechazaria: quien lo descarga tiene que enterarse, y por eso la lista viaja de
        vuelta hasta la pantalla.
        """
        obj = self._get_or_404(factura_id)
        if obj.estado_facturacion == EstadoFacturacion.CANCELADA.value:
            raise ConflictError("Una factura cancelada no se exporta a timbrado.")
        if obj.tipo_comprobante is not None and obj.tipo_comprobante not in ("I", "E"):
            # Notas de Crédito (`tipo_comprobante == 'E'`, petición del usuario
            # 2026-11-27) YA genera el archivo plano — ver `adapter_pac_v40.py`
            # (TipoRelacion real en "Documentos Relacionados"; `IdDoc.Tipo` se queda en
            # "33" como Ingreso, reportado como supuesto sin confirmar en
            # `campos_faltantes()`). Cualquier OTRO tipo de comprobante (p.ej. "P",
            # complemento de pago) sigue fuera de alcance.
            raise ConflictError(
                "Exportación a archivo plano no disponible todavía para este tipo de "
                "comprobante — regístralo manualmente con 'Registrar timbrado'.",
                detalles={"tipo_comprobante": obj.tipo_comprobante},
            )
        exportador = get_timbrado_export()
        datos = self._datos_timbrado(obj)
        return (
            exportador.exportar(datos),
            exportador.nombre_archivo(datos),
            exportador.campos_faltantes(datos),
        )

    def enviar_a_timbrado(self, factura_id: uuid.UUID, usuario: CurrentUser) -> FacturaClienteRead:
        """Flujo MANUAL (petición del usuario, 2026-12-13: reintroducido al lado de
        EGRID) — solo cambia el estado; el folio fiscal se captura después a mano con
        "Registrar respuesta del timbrado". No valida `facturado_en_sistema_externo` a
        propósito (a diferencia de `timbrar_via_egrid()`): la pantalla ya solo ofrece
        este botón con el check prendido, y bloquearlo aquí también rompería a quien
        llame este endpoint directo (como ya hacen varias pruebas de F2/F3 como atajo de
        fixture, sin pasar por el check) — el scheduler es quien de verdad necesita el
        filtro (no debe tratar de confirmar en EGRID algo que nunca se le mandó)."""
        obj = self._get_or_404(factura_id)
        if self._validar_transicion(obj, EstadoFacturacion.ENVIADA_A_TIMBRADO.value):
            obj.estado_facturacion = EstadoFacturacion.ENVIADA_A_TIMBRADO.value
            self._repo.db.commit()
            self._repo.db.refresh(obj)
        return self._enriquecida(self._to_read(obj))

    def timbrar_via_egrid(self, factura_id: uuid.UUID, usuario: CurrentUser) -> FacturaClienteRead:
        """Botón "Timbrar" (petición del usuario, 2026-12-05): reemplaza, de cara al
        usuario, tanto "Archivo plano" (descargar el V40 para subirlo a mano) como
        "Marcar enviada a timbrado" (solo cambiaba el estado) — ahora el sistema le
        manda los datos DIRECTO a EGRID (`sending`/`SendFileDB`).

        Si EGRID acepta el envío, la factura pasa a `enviada_a_timbrado` — el folio
        fiscal real todavía no llega aquí: lo trae el job del scheduler
        (`app/jobs/consultar_estatus_timbrado.py`), que consulta `searching` y llama a
        `timbrar()` (el método de abajo) tal cual, con el mismo handoff de siempre. Si
        EGRID rechaza, la factura se queda en `preparada` y el motivo exacto queda en
        `ultimo_error_timbrado`, para que el usuario lo vea y corrija lo que haga falta.
        """
        obj = self._get_or_404(factura_id)
        if obj.estado_facturacion != EstadoFacturacion.PREPARADA.value:
            # Ya se mandó (o la factura no está en un estado del que se pueda mandar):
            # idempotente, mismo criterio que `enviar_a_timbrado`/`timbrar`.
            return self._enriquecida(self._to_read(obj))
        if obj.facturado_en_sistema_externo:
            raise ConflictError(
                "Esta factura está marcada para timbrado manual ('Facturado en sistema "
                "externo') — usa 'Archivo plano' y 'Marcar enviada a timbrado', o "
                "desactiva el check para usar EGRID.",
            )

        datos = self._datos_timbrado(obj)
        resultado = get_timbrado_egrid().enviar(datos)
        if not resultado.ok:
            from app.core.integraciones_log import registrar_error_integracion
            from app.modules.usuarios.lookup import resolver_usuario_id

            obj.ultimo_error_timbrado = resultado.motivo
            registrar_error_integracion(
                db=self._repo.db,
                operacion="enviar",
                entidad_tipo="factura_cliente",
                entidad_id=obj.factura_id,
                documento=obj.numero_factura,
                mensaje=resultado.motivo or "Rechazado por EGRID, sin más detalle.",
                origen="interactivo",
                usuario_id=resolver_usuario_id(self._repo.db, usuario.username),
            )
            self._repo.db.commit()
            self._repo.db.refresh(obj)
            raise ConflictError(
                f"EGRID rechazó el envío a timbrado: {resultado.motivo}",
                detalles={"motivo": resultado.motivo},
            )

        obj.ultimo_error_timbrado = None
        obj.estado_facturacion = EstadoFacturacion.ENVIADA_A_TIMBRADO.value
        self._repo.db.commit()
        self._repo.db.refresh(obj)
        return self._enriquecida(self._to_read(obj))

    def timbrar(
        self, factura_id: uuid.UUID, input_: TimbrarIn, usuario: CurrentUser
    ) -> FacturaClienteRead:
        """Registra la respuesta del PAC y **promueve la OrdenCliente a `facturada`**.

        El handoff (ficha de F2): la OC pasa a `facturada` exactamente aquí — no con
        `preparada`/`enviada_a_timbrado`, ni esperando a `entregada`. Se invoca
        `OrdenClienteService.marcar_facturada`, que vive en F1 (dueño de esa máquina de
        estados), con la MISMA sesión y ANTES del commit: si la OC no admite la
        transición, la excepción aborta también el timbrado. Atómico por construcción.

        F3: en el MISMO punto se crea la `CobranzaFactura` (`CobranzaFacturaService.
        crear_para_factura`), mismo mecanismo — misma sesión, sin commit propio, dueño
        del agregado (F3) construyéndolo desde el evento que lo origina (F2 timbra).

        Notas de Crédito (petición del usuario, `tipo_comprobante == "E"`): NO se les
        crea su propia `CobranzaFactura` — en vez de eso, se APLICA como un
        `PagoCliente` sintético sobre la `CobranzaFactura` de la factura de ORIGEN
        (`PagoClienteService.aplicar_nota_credito`), reutilizando toda la máquina de
        `recalcular_tras_pago` (parcial/total/cascada a `cobrada`) sin tocarla.

        ADR-297 (petición del usuario): EXCEPCIÓN — si la factura de origen YA estaba
        `cobrada` en su totalidad (p.ej. una NC "de timbrada hacia adelante" contra una
        factura ya pagada), aplicarle igual el pago sintético la sobre-acreditaría
        (`importe_pendiente_cobro` quedaría negativo, sin aviso — bug real detectado al
        revisar este ADR). En su lugar se crea una `Requisicion` tipo `devolucion`
        (pago pendiente de OIR hacia el cliente) y la `CobranzaFactura` de origen NO se
        toca ("así se queda", pedido explícito del usuario).
        """
        from app.modules.cobranza.cobranza_factura import (
            CobranzaFactura,
            CobranzaFacturaRepository,
            CobranzaFacturaService,
            EstatusCobro,
            PagoCliente,
            PagoClienteRepository,
            PagoClienteService,
        )
        from app.modules.cobranza.requisicion import (
            Requisicion,
            RequisicionRepository,
            RequisicionService,
        )
        from app.modules.ordenes.orden_cliente import (
            OrdenCliente,
            OrdenClienteRepository,
            OrdenClienteService,
        )

        obj = self._get_or_404(factura_id)
        db = self._repo.db
        if not self._validar_transicion(obj, EstadoFacturacion.TIMBRADA.value):
            # ya timbrada: idempotente, no re-dispara el handoff
            return self._enriquecida(self._to_read(obj))

        obj.folio_fiscal_sat = input_.folio_fiscal_sat
        obj.fecha_timbrado = input_.fecha_timbrado
        obj.serie_timbrado = input_.serie_timbrado
        if input_.xml_path is not None:
            obj.xml_path = input_.xml_path
        if input_.pdf_path is not None:
            obj.pdf_path = input_.pdf_path
        obj.estado_facturacion = EstadoFacturacion.TIMBRADA.value
        # Bug real detectado en la ronda de pruebas QA (petición del usuario,
        # 2026-12-20): un rechazo previo (automático o por caída de EGRID) dejaba su
        # mensaje en `ultimo_error_timbrado` para siempre, aunque el timbrado luego se
        # confirmara exitoso — se limpia aquí, justo al confirmarse.
        obj.ultimo_error_timbrado = None

        if obj.tipo_comprobante == "E":
            origen = db.scalar(
                select(FacturaCliente)
                .join(
                    FacturaClienteRelacionada,
                    FacturaClienteRelacionada.relacionada_id == FacturaCliente.factura_id,
                )
                .where(FacturaClienteRelacionada.factura_id == obj.factura_id)
            )
            if origen is None:
                raise DomainError(
                    "La Nota de Crédito no tiene factura de origen asociada.",
                    detalles={"factura_id": str(obj.factura_id)},
                )
            cobranza_origen = db.scalar(
                select(CobranzaFactura).where(CobranzaFactura.factura_id == origen.factura_id)
            )
            if cobranza_origen is None:
                raise DomainError(
                    "La factura de origen todavía no tiene Cobranza — debe estar "
                    "timbrada antes de aplicar la Nota de Crédito.",
                    detalles={"factura_relacionada_id": str(origen.factura_id)},
                )
            if cobranza_origen.estatus_cobro == EstatusCobro.COBRADA.value:
                # ADR-297: ya estaba pagada — no se le aplica pago sintético (quedaría
                # sobre-acreditada), se crea la Requisición de Devolución en su lugar.
                RequisicionService(
                    RequisicionRepository(db, Requisicion)
                ).crear_devolucion_desde_nota_credito(
                    nc_factura_id=obj.factura_id,
                    razon_social_cliente=obj.razon_social_facturacion,
                    monto=abs(obj.total_factura),
                    usuario=usuario,
                )
            else:
                PagoClienteService(PagoClienteRepository(db, PagoCliente)).aplicar_nota_credito(
                    cobranza_id=cobranza_origen.cobranza_id,
                    monto=abs(obj.total_factura),
                    factura_egreso_id=obj.factura_id,
                    forma_pago_clave=origen.forma_pago_clave,
                    fecha_pago=obj.fecha_timbrado,
                    referencia=obj.numero_factura,
                    usuario=usuario,
                )
        else:
            # ── handoff con F1, misma sesión, antes del commit ──
            # Sobre TODAS las órdenes de la factura: hoy es una, pero el bucle ya es la
            # forma correcta y evita que la facturación múltiple deje órdenes sin
            # promover.
            servicio_oc = OrdenClienteService(OrdenClienteRepository(db, OrdenCliente))
            for orden_id in self._ordenes_de_factura(obj.factura_id):
                servicio_oc.marcar_facturada(orden_id)

            # ── handoff con F3, misma sesión, antes del commit ──
            CobranzaFacturaService(
                CobranzaFacturaRepository(db, CobranzaFactura)
            ).crear_para_factura(obj, usuario)

        db.commit()
        db.refresh(obj)
        return self._enriquecida(self._to_read(obj))

    def entregar(
        self, factura_id: uuid.UUID, input_: EntregarIn, usuario: CurrentUser
    ) -> FacturaClienteRead:
        obj = self._get_or_404(factura_id)
        if self._validar_transicion(obj, EstadoFacturacion.ENTREGADA.value):
            obj.estado_facturacion = EstadoFacturacion.ENTREGADA.value
            obj.fecha_entrega_factura = input_.fecha_entrega_factura or date.today()

            # F3: `CobranzaFactura.fecha_estimada_cobro` se calculó al TIMBRAR usando
            # `fecha_timbrado` como ancla PROVISIONAL, porque `fecha_entrega_factura`
            # (la que pide la spec) todavía no existía. Ahora que sí existe, se
            # recalcula con el ancla real — misma sesión, sin commit propio, mismo
            # patrón de handoff que ya usan `timbrar`/`cancelar`.
            from app.modules.cobranza.cobranza_factura import (
                CobranzaFactura,
                CobranzaFacturaRepository,
                CobranzaFacturaService,
            )

            CobranzaFacturaService(
                CobranzaFacturaRepository(self._repo.db, CobranzaFactura)
            ).refrescar_fecha_estimada(obj.factura_id)

            self._repo.db.commit()
            self._repo.db.refresh(obj)
        return self._enriquecida(self._to_read(obj))

    def marcar_cobrada(self, factura_id: uuid.UUID) -> None:
        """`timbrada`/`entregada` → `cobrada`. La DISPARA F3 cuando su
        `CobranzaFactura.estatus_cobro` llega a `cobrada` (pago total recibido).

        Cierra la cascada de 3 pasos `CobranzaFactura → FacturaCliente → OrdenCliente`
        que F2 ya anticipó desde que `TRANSICIONES` incluyó `ENTREGADA → COBRADA` con el
        comentario "la dispara F3, no F2". Se agrega también `TIMBRADA → COBRADA`: el
        cobro puede completarse ANTES de que alguien marque la factura como entregada en
        el sistema (son procesos de negocio independientes — cobranza no debería
        bloquearse esperando un clic administrativo de entrega), así que la cascada
        acepta el pago completo desde cualquiera de los dos estados no terminales.

        Promueve TODAS las órdenes de la factura con `OrdenClienteService.marcar_cobrada`
        (igual que `timbrar` hace con `marcar_facturada`), misma sesión, sin `commit`
        propio: el llamador es `CobranzaFacturaService.recalcular_tras_pago`, que comparte la
        transacción con la creación/borrado del `PagoCliente` que disparó el recálculo.

        Idempotente (si ya está `cobrada`, no hace nada). **Sin transición de vuelta**:
        a diferencia de `timbrar`/`cancelar`, esta cascada no tiene reversa — ver
        `CobranzaFacturaService` sobre por qué borrar un pago que la revertiría se
        rechaza en vez de deshacer la cascada.
        """
        from app.modules.ordenes.orden_cliente import (
            OrdenCliente,
            OrdenClienteRepository,
            OrdenClienteService,
        )

        obj = self._get_or_404(factura_id)
        db = self._repo.db
        if not self._validar_transicion(obj, EstadoFacturacion.COBRADA.value):
            return  # ya cobrada: idempotente
        obj.estado_facturacion = EstadoFacturacion.COBRADA.value

        servicio_oc = OrdenClienteService(OrdenClienteRepository(db, OrdenCliente))
        for orden_id in self._ordenes_de_factura(obj.factura_id):
            servicio_oc.marcar_cobrada(orden_id)

    def revertir_cobro(self, factura_id: uuid.UUID) -> None:
        """`cobrada → entregada`/`timbrada`. Gemelo hacia atrás de `marcar_cobrada`
        (ADR-286) — la DISPARA F3 (`CobranzaFacturaService.recalcular_tras_pago`) cuando
        se cancela el `PagoCliente` que había completado el cobro.

        El estado anterior a `cobrada` (`timbrada` o `entregada`) no se guarda en ningún
        campo propio — se infiere de `fecha_entrega_factura`: si ya se capturó una vez
        (vía `entregar()`), nunca se vuelve a limpiar, así que su sola presencia dice que
        la factura SÍ llegó a `entregada` antes de cobrarse.

        **No pasa por `_validar_transicion`** — `TRANSICIONES[COBRADA] = set()` la marca
        terminal A PROPÓSITO para el camino hacia ADELANTE (nadie debe poder "avanzar"
        desde `cobrada`); esta es la excepción deliberada de ADR-286 para el camino hacia
        ATRÁS, igual que `revertir_facturacion` tampoco usa esa tabla.

        Mismo contrato que sus pares: **no hace `commit`** (el llamador comparte sesión)
        y **no valida comisiones por su cuenta** — eso ya lo hizo, para TODAS las
        órdenes del pago, el punto de entrada único (`PagoClienteService.cancelar`,
        ANTES de tocar cualquier fila).
        """
        from app.modules.ordenes.orden_cliente import (
            OrdenCliente,
            OrdenClienteRepository,
            OrdenClienteService,
        )

        obj = self._get_or_404(factura_id)
        db = self._repo.db
        if obj.estado_facturacion != EstadoFacturacion.COBRADA.value:
            return  # nunca llegó a cobrada (o ya se revirtió): nada que hacer
        obj.estado_facturacion = (
            EstadoFacturacion.ENTREGADA.value
            if obj.fecha_entrega_factura
            else EstadoFacturacion.TIMBRADA.value
        )

        servicio_oc = OrdenClienteService(OrdenClienteRepository(db, OrdenCliente))
        for orden_id in self._ordenes_de_factura(obj.factura_id):
            servicio_oc.revertir_cobro(orden_id)

    def cancelar(
        self, factura_id: uuid.UUID, usuario: CurrentUser, motivo: str
    ) -> FacturaClienteRead:
        """Punto de entrada único de "Cancelar factura". Decide, según el estado
        actual, si la cascada se ejecuta de inmediato o si primero hay que
        preguntarle a EGRID (petición del usuario, 2026-12-05).

        - `preparada`/`enviada_a_timbrado` (nunca se timbró en el SAT): cancelación
          LOCAL e instantánea — `_cancelar_efectivo` directo, igual que siempre.
        - `timbrada`/`entregada` **y** `facturado_en_sistema_externo = False` (se
          timbró vía EGRID): hay que avisarle al PAC primero — ver
          `_cancelar_via_egrid`. La cancelación en el SAT es asíncrona; puede
          completarse de inmediato (EGRID ya la tenía cancelada) o quedar pendiente de
          que el scheduler confirme.
        - `timbrada`/`entregada` **y** `facturado_en_sistema_externo = True` (se
          timbró en un sistema externo — el flujo manual de siempre, el folio nunca
          pasó por `sending`): cancelación LOCAL e instantánea, igual que antes de
          EGRID — preguntarle a EGRID por un CFDI que nunca le mandamos no tiene
          sentido (petición del usuario, 2026-12-17).
        - `cancelada`/`pendiente_cancelado_pac`: idempotente, no se repite nada (en el
          segundo caso ya se le preguntó a EGRID y se está esperando al scheduler).
        - `cobrada` (terminal): lo bloquea `_cancelar_efectivo` tal como siempre.
        """
        if not motivo.strip():
            raise DomainError("El motivo de cancelación no puede estar vacío.")

        obj = self._get_or_404(factura_id)
        if obj.estado_facturacion in (
            EstadoFacturacion.CANCELADA.value,
            EstadoFacturacion.PENDIENTE_CANCELADO_PAC.value,
        ):
            return self._enriquecida(self._to_read(obj))
        if (
            obj.estado_facturacion
            in (
                EstadoFacturacion.TIMBRADA.value,
                EstadoFacturacion.ENTREGADA.value,
            )
            and not obj.facturado_en_sistema_externo
        ):
            return self._cancelar_via_egrid(obj, usuario, motivo)
        return self._cancelar_efectivo(obj, usuario, motivo)

    def _cancelar_via_egrid(
        self, obj: FacturaCliente, usuario: CurrentUser, motivo: str
    ) -> FacturaClienteRead:
        """Le pide a EGRID que cancele el CFDI ya timbrado (`CancelarCFDI`) antes de
        tocar nada local — decisión confirmada con el usuario, 2026-12-05: cancelar
        algo que el SAT ya tiene timbrado deja de ser instantáneo.

        Claves documentadas (`API CANCELACIONES_V2.pdf`): 201/202 = el SAT ya lo tenía
        cancelado → se completa la cascada local de una vez, no hay nada más que
        esperar. 211/214 = aceptado/en proceso → la factura pasa a
        `pendiente_cancelado_pac` y el `motivo` se guarda YA (lo necesita
        `_cancelar_efectivo` cuando el job del scheduler confirme); la cascada
        NO se dispara todavía. Cualquier otra clave = EGRID rechazó la solicitud, se
        reporta tal cual y la factura no cambia de estado.
        """
        from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora

        db = self._repo.db
        emisor = db.get(EmpresaFacturadora, obj.empresa_facturadora_id)
        datos = DatosCancelacionCfdi(
            rfc_emisor=emisor.rfc_empresa if emisor else "",
            rfc_receptor=obj.rfc_facturacion,
            total_cfdi=f"{obj.total_factura:.2f}",
            uuid=obj.folio_fiscal_sat or "",
            # Catálogo SAT c_TipoCancelacion — "02" (comprobante emitido con errores,
            # SIN relación) es el único caso que el modelo distingue hoy: no hay un
            # campo que capture si la cancelación sustituye a otro CFDI.
            tipo_de_cancelacion="02",
        )
        resultado = get_timbrado_egrid().cancelar(datos)
        if resultado.clave in ("201", "202"):
            return self._cancelar_efectivo(obj, usuario, motivo)
        if resultado.clave in ("211", "214"):
            obj.motivo_cancelacion = motivo
            obj.ultimo_error_cancelacion = None
            obj.estado_facturacion = EstadoFacturacion.PENDIENTE_CANCELADO_PAC.value
            db.commit()
            db.refresh(obj)
            return self._enriquecida(self._to_read(obj))

        # Petición del usuario (2026-12-17): un rechazo LÓGICO (el servicio contestó,
        # solo que con una clave distinta a "aceptado") debe mostrar el código Y la
        # descripción tal cual los regresa EGRID — p.ej. "205: Folio Fiscal No
        # Existente" — no solo la descripción a secas (antes se perdía el código, que
        # es justo lo que permite identificar la causa exacta en la documentación del
        # PAC). Mensaje técnico de RED (servicio caído/sin responder) es un caso
        # aparte, ver `_motivo_error_red()` en `adapter_real.py` — ese no trae clave.
        mensaje = (
            f"{resultado.clave}: {resultado.descripcion}"
            if resultado.clave
            else (resultado.descripcion or "Rechazado por EGRID, sin más detalle.")
        )
        obj.ultimo_error_cancelacion = mensaje
        from app.core.integraciones_log import registrar_error_integracion
        from app.modules.usuarios.lookup import resolver_usuario_id

        registrar_error_integracion(
            db=db,
            operacion="cancelar",
            entidad_tipo="factura_cliente",
            entidad_id=obj.factura_id,
            documento=obj.numero_factura,
            mensaje=mensaje,
            detalle_tecnico=resultado.descripcion,
            origen="interactivo",
            usuario_id=resolver_usuario_id(db, usuario.username),
        )
        db.commit()
        db.refresh(obj)
        raise ConflictError(
            f"EGRID rechazó la cancelación: {mensaje}",
            detalles={"clave": resultado.clave, "descripcion": resultado.descripcion},
        )

    def _cancelar_efectivo(
        self, obj: FacturaCliente, usuario: CurrentUser, motivo: str
    ) -> FacturaClienteRead:
        """La cascada completa de cancelación (ADR-047/292/297), **revirtiendo el
        handoff**. La invocan tanto `cancelar()` (directo, o tras confirmar con EGRID)
        como el job del scheduler cuando EGRID confirma una cancelación que había
        quedado `pendiente_cancelado_pac` — mismo cuerpo, sin duplicar la cascada.

        Si la OrdenCliente quedó en `facturada`, vuelve a `orden_cerrada` y puede
        facturarse de nuevo (el índice único es filtrado: ignora las canceladas).

        Fix (petición del usuario, mismo criterio que ADR-286 abrió "Cancelar pago"):
        cancelar la factura YA NO se rechaza si la orden llegó a `cobrada` — la
        reversa completa (incluida la de los pagos del cliente y, en cascada, las
        `Requisicion` de proveedor `autorizada`) se dispara ANTES, en
        `CobranzaFacturaService.eliminar_o_rechazar`, así que para cuando se llega
        aquí la orden ya bajó de `cobrada`.

        La reversión se invoca ANTES del commit y con la misma sesión, igual que el
        handoff hacia adelante: cancelar la factura y revertir la orden son atómicos.

        F3 (ADR-292): `CobranzaFacturaService.eliminar_o_rechazar` cancela en cascada
        cualquier pago recibido (ya no rechaza) y borra la `CobranzaFactura` si queda
        sin ningún `PagoCliente` (ni activo ni cancelado) que referenciarla.

        Notas de Crédito (petición del usuario, `tipo_comprobante == "E"`): nunca tienen
        su propia `CobranzaFactura` (`eliminar_o_rechazar` no encontraría nada), así que
        en vez de eso se revierte el `PagoCliente` sintético que `timbrar()` le aplicó a
        la factura de ORIGEN (`PagoClienteService.revertir_nota_credito`) — reutiliza
        completo el mecanismo de ADR-292 (ya no bloquea por comisiones comprometidas,
        las cancela/revierte en cascada). No-op si la NC nunca llegó a timbrarse (nada
        que revertir).

        ADR-297 (petición del usuario): si en vez de un pago sintético se le creó una
        Requisición `devolucion` (factura de origen ya cobrada al timbrar, ver
        `timbrar()`), se cancela esa Requisición en cascada — salvo que ya esté
        `pagada` (ya se le devolvió el dinero al cliente: no se toca, mismo criterio
        que las comisiones de proveedor ya pagadas en el resto de este mecanismo).
        """
        from app.modules.cobranza.cobranza_factura import (
            CobranzaFactura,
            CobranzaFacturaRepository,
            CobranzaFacturaService,
            PagoCliente,
            PagoClienteRepository,
            PagoClienteService,
        )
        from app.modules.cobranza.requisicion import (
            EstatusRequisicion,
            Requisicion,
            RequisicionRepository,
            RequisicionService,
            TipoRequisicion,
            TransicionRequisicionIn,
        )
        from app.modules.ordenes.orden_cliente import (
            OrdenCliente,
            OrdenClienteRepository,
            OrdenClienteService,
        )

        db = self._repo.db
        if not self._validar_transicion(obj, EstadoFacturacion.CANCELADA.value):
            # ya cancelada, o un estado terminal (`cobrada`) que no admite cancelar:
            # idempotente, no re-revierte.
            return self._enriquecida(self._to_read(obj))

        if obj.tipo_comprobante == "E":
            # Nota de crédito: no tiene su propia CobranzaFactura, revierte el pago
            # sintético aplicado sobre la factura de origen (ver docstring arriba) —
            # no-op si lo que se le aplicó fue una Requisición de Devolución en vez de
            # un pago (ADR-297).
            PagoClienteService(PagoClienteRepository(db, PagoCliente)).revertir_nota_credito(
                obj.factura_id, usuario, obj.numero_factura
            )
            devolucion = db.scalar(
                select(Requisicion).where(
                    Requisicion.factura_cliente_id == obj.factura_id,
                    Requisicion.tipo_requisicion == TipoRequisicion.DEVOLUCION.value,
                )
            )
            if devolucion is not None and devolucion.estatus_requisicion in (
                EstatusRequisicion.PENDIENTE.value,
                EstatusRequisicion.AUTORIZADA.value,
            ):
                RequisicionService(RequisicionRepository(db, Requisicion))._transicionar_sin_commit(
                    devolucion.requisicion_id,
                    EstatusRequisicion.CANCELADA.value,
                    TransicionRequisicionIn(
                        estatus=EstatusRequisicion.CANCELADA.value,
                        motivo=f"Nota de crédito {obj.numero_factura} cancelada.",
                    ),
                    usuario,
                )
        else:
            # ── F3: cascada o limpieza de la CobranzaFactura, ANTES de tocar nada más ──
            CobranzaFacturaService(
                CobranzaFacturaRepository(db, CobranzaFactura)
            ).eliminar_o_rechazar(obj.factura_id, usuario, motivo)

        obj.estado_facturacion = EstadoFacturacion.CANCELADA.value
        obj.motivo_cancelacion = motivo

        # ── reversión del handoff, misma transacción ──
        # Si CUALQUIERA de las órdenes está en `cobrada`, `revertir_facturacion` lanza 400
        # y la cancelación entera no ocurre: nunca quedan órdenes revertidas a medias.
        # Para una NC esto es un no-op (`_ordenes_de_factura` regresa vacío: no hay
        # ninguna `FacturaClienteOrden` propia).
        servicio_oc = OrdenClienteService(OrdenClienteRepository(db, OrdenCliente))
        for orden_id in self._ordenes_de_factura(obj.factura_id):
            servicio_oc.revertir_facturacion(orden_id)

        db.commit()
        db.refresh(obj)
        return self._enriquecida(self._to_read(obj))


# ── Dependencia + router ──────────────────────────────────────────────────────
def get_factura_cliente_service(db: Session = Depends(get_db)) -> FacturaClienteService:
    # ADR-202 (petición del usuario): la bandeja "Facturas al cliente" se ordena por
    # Fecha y No. factura, AMBAS descendentes — antes no tenía `default_order_by`
    # propio y caía al fallback de `BaseRepository` (orden por `factura_id`, un UUID sin
    # significado cronológico). `numero_factura` como segundo criterio desempata las
    # facturas de una misma fecha (p.ej. una factura múltiple capturada junto con otras
    # ese mismo día).
    return FacturaClienteService(
        FacturaClienteRepository(
            db,
            FacturaCliente,
            default_order_by=[
                FacturaCliente.fecha_factura.desc(),
                FacturaCliente.numero_factura.desc(),
            ],
        )
    )


router_clientes = APIRouter(prefix="/clientes", tags=["facturacion:clientes"])


@router_clientes.get("", response_model=Page[FacturaClienteRead])
def listar_facturas_cliente(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    q: str | None = Query(
        None, description="Busca en número de factura, razón social y folio fiscal"
    ),
    orden_id: uuid.UUID | None = Query(None),
    anunciante_id: uuid.UUID | None = Query(None),
    agencia_id: uuid.UUID | None = Query(None),
    empresa_facturadora_id: uuid.UUID | None = Query(None),
    estado_facturacion: str | None = Query(None),
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:leer")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> Page[FacturaClienteRead]:
    return svc.list(
        FacturaClienteListParams(
            page=page,
            size=size,
            q=q,
            orden_id=orden_id,
            anunciante_id=anunciante_id,
            agencia_id=agencia_id,
            empresa_facturadora_id=empresa_facturadora_id,
            estado_facturacion=estado_facturacion,
        )
    )


class ExisteNumeroFacturaRead(BaseModel):
    existe: bool


class SiguienteNumeroFacturaRead(BaseModel):
    numero_factura: str


# Ruta ESTÁTICA antes que la dinámica `/{item_id}`: si no, FastAPI intentaría parsear
# "existe-numero-factura" como UUID y respondería 422 en vez de encontrar esta ruta
# (mismo criterio que `/conteos` en ConstantesSistema, F0-05).
@router_clientes.get("/existe-numero-factura", response_model=ExisteNumeroFacturaRead)
def existe_numero_factura(
    numero_factura: str = Query(..., min_length=1, max_length=30),
    excluir_id: uuid.UUID | None = Query(
        None, description="Factura a excluir de la búsqueda (al editar la suya propia)"
    ),
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:leer")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> ExisteNumeroFacturaRead:
    """Validación EN VIVO para el formulario de alta: se llama al perder el foco del
    campo «Número de factura» (una vez que el formato ya es válido), para avisar de un
    duplicado ANTES de intentar guardar todo el formulario."""
    return ExisteNumeroFacturaRead(
        existe=svc.existe_numero_factura(numero_factura, excluir_id=excluir_id)
    )


# Misma razón que la ruta anterior: estática antes que `/{item_id}`.
@router_clientes.get(
    "/siguiente-numero-factura", response_model=SiguienteNumeroFacturaRead
)
def siguiente_numero_factura(
    tipo_comprobante: str = Query(
        "I", description="'E' para Nota de Crédito (NC-...); cualquier otro valor propone FSOIR-..."
    ),
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:leer")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> SiguienteNumeroFacturaRead:
    """Sugerencia (ADR-295, petición del usuario) para precargar «Número de factura» al
    abrir el formulario de alta — el campo se queda editable, esto no reserva nada."""
    return SiguienteNumeroFacturaRead(
        numero_factura=svc.siguiente_numero_factura(tipo_comprobante)
    )


class LecturaTimbreRead(BaseModel):
    ok: bool
    motivo: str | None = None
    folio_fiscal_sat: str | None = None
    fecha_timbrado: date | None = None
    serie_timbrado: str | None = None


_SOLO_XML: frozenset[str] = frozenset({"xml"})


# Misma razón que las 2 rutas anteriores: estática, y además de método/ruta propios
# (POST, no choca con el `GET /{item_id}` de ningún modo).
@router_clientes.post("/cfdi-timbrado/leer", response_model=LecturaTimbreRead)
def leer_cfdi_timbrado(
    archivo: UploadFile = File(...),
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:editar")),
) -> LecturaTimbreRead:
    """Lee UUID/FechaTimbrado/NoCertificadoSAT del XML YA TIMBRADO que regresa el PAC
    (ADR-296, petición del usuario) — para precargar «Registrar respuesta del
    timbrado» (Factura, Nota de Crédito). Distinto de `POST /cfdi/leer` (ese lee
    Subtotal/IVA de una factura de PROVEEDOR, no el Timbre Fiscal Digital)."""
    contenido, _, _ = leer_adjunto(
        archivo, max_bytes=settings.s3_max_pdf_bytes, extensiones_permitidas=_SOLO_XML
    )
    resultado = parsear_timbre_fiscal(contenido)
    return LecturaTimbreRead(
        ok=resultado.ok,
        motivo=resultado.motivo,
        folio_fiscal_sat=resultado.folio_fiscal_sat,
        fecha_timbrado=resultado.fecha_timbrado,
        serie_timbrado=resultado.no_certificado_sat,
    )


@router_clientes.get("/{item_id}", response_model=FacturaClienteRead)
def obtener_factura_cliente(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:leer")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> FacturaClienteRead:
    return svc.get(item_id)


# ── Escritura + transiciones (Tanda 2) ────────────────────────────────────────
@router_clientes.post("", response_model=FacturaClienteRead, status_code=201)
def crear_factura_cliente(
    payload: FacturaClienteCreate,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:crear")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> FacturaClienteRead:
    """400 `error_dominio` si la OrdenCliente no está en `orden_cerrada`;
    409 `conflicto` si esa orden ya tiene factura (1:1)."""
    return svc.create(payload, usuario)


@router_clientes.put("/{item_id}", response_model=FacturaClienteRead)
def actualizar_factura_cliente(
    item_id: uuid.UUID,
    payload: FacturaClienteUpdate,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:editar")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> FacturaClienteRead:
    return svc.update(item_id, payload, usuario)


@router_clientes.get("/{item_id}/archivo-plano")
def descargar_archivo_plano(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:leer")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> Response:
    """Exporta la factura al layout real del PAC (V40).

    Devuelve además la cabecera `X-Campos-Faltantes` con los campos que el PAC exige y que
    el modelo todavía no puede llenar (régimen fiscal, ClaveProdServ, UsoCFDI, domicilios
    desglosados…). Si viene vacía, el archivo está completo.
    """
    contenido, nombre, faltantes = svc.archivo_plano(item_id)
    cabeceras = {
        "Content-Disposition": f'attachment; filename="{nombre}"',
        # La pantalla lee esta cabecera para advertir ANTES de que alguien envíe el
        # archivo. `Access-Control-Expose-Headers` es indispensable: sin ella el navegador
        # no deja que el frontend vea cabeceras propias en una respuesta con CORS.
        "X-Campos-Faltantes": "; ".join(faltantes),
        "Access-Control-Expose-Headers": "Content-Disposition, X-Campos-Faltantes",
    }
    return Response(
        content=contenido,
        media_type=f"text/plain; charset={settings.timbrado_encoding}",
        headers=cabeceras,
    )


@router_clientes.post("/{item_id}/enviar-a-timbrado", response_model=FacturaClienteRead)
def enviar_a_timbrado(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:editar")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> FacturaClienteRead:
    return svc.enviar_a_timbrado(item_id, usuario)


@router_clientes.post("/{item_id}/timbrar-egrid", response_model=FacturaClienteRead)
def timbrar_via_egrid(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:editar")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> FacturaClienteRead:
    """Botón "Timbrar" (petición del usuario, 2026-12-05): manda la factura directo a
    EGRID en vez de solo preparar el archivo plano para subirlo a mano. 409
    `conflicto` si EGRID rechaza el envío (el motivo exacto va en el detalle)."""
    return svc.timbrar_via_egrid(item_id, usuario)


@router_clientes.post("/{item_id}/timbrar", response_model=FacturaClienteRead)
def timbrar_factura(
    item_id: uuid.UUID,
    payload: TimbrarIn,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:editar")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> FacturaClienteRead:
    """Registra la respuesta del PAC. **Promueve la OrdenCliente a `facturada`** en la
    misma transacción (handoff con F1)."""
    return svc.timbrar(item_id, payload, usuario)


@router_clientes.post("/{item_id}/entregar", response_model=FacturaClienteRead)
def entregar_factura(
    item_id: uuid.UUID,
    payload: EntregarIn,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:editar")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> FacturaClienteRead:
    return svc.entregar(item_id, payload, usuario)


@router_clientes.post("/{item_id}/cancelar", response_model=FacturaClienteRead)
def cancelar_factura(
    item_id: uuid.UUID,
    payload: FacturaClienteCancelarRequest,
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:editar")),
    svc: FacturaClienteService = Depends(get_factura_cliente_service),
) -> FacturaClienteRead:
    return svc.cancelar(item_id, usuario, payload.motivo)


# ══════════════════════════════════════════════════════════════════════════════
# Bandeja "Listas para facturar" (pantalla aprobada `Fase_2_-_Facturacion.html`)
# ══════════════════════════════════════════════════════════════════════════════
# Órdenes en `orden_cerrada` que TODAVÍA no tienen FacturaCliente. Es el atajo operativo
# del día a día de Facturación: saber qué falta por facturar sin ir a rebuscar en la
# bandeja de Órdenes (F1).
#
# Vive en F2 y no en `ordenes`, aunque la entidad principal sea `OrdenCliente`: la
# pregunta que responde ("¿a qué le falta factura?") es de Facturación, y el criterio que
# la define (la AUSENCIA de una fila en `factura_cliente`) es un concepto de F2. `ordenes`
# no se toca: solo se LEE su modelo, sin importar nada de su servicio ni de su router.
#
# Cuelga de su propio prefijo y no de `/clientes/...` a propósito: `/clientes/{item_id}`
# ya está registrado antes en este archivo y capturaría cualquier segmento literal,
# devolviendo un 422 al intentar leerlo como UUID.


class AnuncianteFacturable(BaseModel):
    """Opción del combo de facturación múltiple: anunciante + cuántas órdenes tiene listas."""

    model_config = ConfigDict(from_attributes=True)

    anunciante_id: uuid.UUID
    anunciante: str
    ordenes: int


class AgenciaFacturable(BaseModel):
    """Opción del combo de facturación múltiple POR AGENCIA (ADR-201): agencia + cuántas
    órdenes "vía agencia" (no directas) tiene listas. Espejo de `AnuncianteFacturable`."""

    model_config = ConfigDict(from_attributes=True)

    agencia_id: uuid.UUID
    agencia: str
    ordenes: int


class OrdenPorFacturarRead(BaseModel):
    """Los datos que la tarjeta de la bandeja necesita, ya resueltos.

    Se devuelven los NOMBRES (anunciante, agencia, vendedor) y no solo sus IDs para que
    la pantalla no tenga que hacer tres consultas de catálogo por tarjeta.
    """

    model_config = ConfigDict(from_attributes=True)

    orden_id: uuid.UUID
    folio_orden: str
    numero_orden_cliente: str
    anunciante_id: uuid.UUID
    anunciante: str
    #: `None` = trato directo con el anunciante, sin agencia de por medio.
    agencia: str | None = None
    vendedor: str | None = None
    producto: str | None = None
    #: ADR-280 (petición del usuario): para la sugerencia de Concepto del formulario de
    #: alta, que ahora replica la misma plantilla que `_concepto_orden()` del archivo
    #: plano — necesita el nombre de la Marca, no solo su id.
    marca: str | None = None
    fecha_inicio_campania: date
    fecha_fin_campania: date
    subtotal: Decimal
    total: Decimal
    # ── Lo que el alta necesita para PRE-CARGAR el formulario (pantalla aprobada) ──
    empresa_emisora: str | None = None
    #: Tarifa pactada por spot (ADR-224, petición del usuario) — el "costo del spot" para
    #: la sugerencia de Concepto. Se expone tal cual (no se deriva de subtotal/total_spots:
    #: con bonificables, ADR-067, esa división ya no da la tarifa real pactada).
    precio_unitario: Decimal | None = None
    total_spots: int | None = None
    duracion_spot: str | None = None
    #: A quién se factura: agencia si la hay y no es facturación directa (misma regla que
    #: aplica el servicio al crear). Se resuelve aquí para que el formulario no la repita.
    facturacion_directa_cliente: bool = False
    receptor_razon_social: str | None = None
    receptor_rfc: str | None = None
    receptor_direccion: str | None = None
    #: Sugerencia de `AGREGADOS.UsoCFDI` (el formulario la precarga, editable). Solo
    #: existe en `Anunciante`: si el receptor es la Agencia, no hay de dónde sugerirla.
    receptor_uso_cfdi_default: str | None = None
    #: Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): la nota
    #: capturada en el Cierre de F1 — se muestra en "Concepto y observaciones",
    #: no editable (la captura/edita F1, no Facturación).
    notas_facturacion: str | None = None
    #: Checkbox del Cierre — si viene en `True`, el formulario precarga
    #: "Por conducto de <agencia>" en `observaciones_adicionales`.
    facturacion_por_conducto_agencia: bool = False


class OrdenesPorFacturarRepository:
    """Repositorio propio: la consulta cruza `orden_cliente` con `factura_cliente` y tres
    catálogos, así que no encaja en `BaseRepository` (que opera sobre un solo modelo)."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def listar(
        self,
        page: int,
        size: int,
        q: str | None,
        anunciante_id: uuid.UUID | None = None,
        agencia_id: uuid.UUID | None = None,
    ) -> tuple[list[Any], int]:
        from app.modules.catalogos.agencia import Agencia
        from app.modules.catalogos.anunciante import Anunciante, Marca
        from app.modules.catalogos.empresa_facturadora import EmpresaFacturadora
        from app.modules.catalogos.vendedor import Vendedor
        from app.modules.ordenes.orden_cliente import EstatusOrden, OrdenCliente

        base = (
            select(
                OrdenCliente.orden_id,
                OrdenCliente.folio_orden,
                OrdenCliente.numero_orden_cliente,
                OrdenCliente.anunciante_id,
                Anunciante.nombre_comercial.label("anunciante"),
                Agencia.nombre_agencia.label("agencia"),
                Vendedor.nombre_vendedor.label("vendedor"),
                OrdenCliente.producto,
                Marca.nombre_marca.label("marca"),
                OrdenCliente.fecha_inicio_campania,
                OrdenCliente.fecha_fin_campania,
                OrdenCliente.subtotal,
                OrdenCliente.total,
                EmpresaFacturadora.nombre_empresa.label("empresa_emisora"),
                OrdenCliente.precio_unitario,
                OrdenCliente.total_spots,
                OrdenCliente.duracion_spot,
                OrdenCliente.facturacion_directa_cliente,
                OrdenCliente.direccion_facturacion.label("receptor_direccion"),
                # Receptor: agencia si la hay y no es facturación directa. `case` en vez de
                # resolverlo en Python para que salga en la MISMA consulta.
                case(
                    (
                        (OrdenCliente.facturacion_directa_cliente == True)  # noqa: E712 — BIT
                        | (OrdenCliente.agencia_id.is_(None)),
                        Anunciante.nombre_fiscal,
                    ),
                    else_=Agencia.nombre_agencia,
                ).label("receptor_razon_social"),
                case(
                    (
                        (OrdenCliente.facturacion_directa_cliente == True)  # noqa: E712 — BIT
                        | (OrdenCliente.agencia_id.is_(None)),
                        Anunciante.rfc_anunciante,
                    ),
                    else_=Agencia.rfc_agencia,
                ).label("receptor_rfc"),
                # Sin `else_`: si el receptor es la Agencia, no hay default que sugerir
                # (columna propia solo en Anunciante) — sale NULL, no un valor equivocado.
                case(
                    (
                        (OrdenCliente.facturacion_directa_cliente == True)  # noqa: E712 — BIT
                        | (OrdenCliente.agencia_id.is_(None)),
                        Anunciante.uso_cfdi_default,
                    ),
                ).label("receptor_uso_cfdi_default"),
                OrdenCliente.notas_facturacion,
                OrdenCliente.facturacion_por_conducto_agencia,
            )
            .join(Anunciante, Anunciante.anunciante_id == OrdenCliente.anunciante_id)
            .join(
                EmpresaFacturadora,
                EmpresaFacturadora.empresa_facturadora_id == OrdenCliente.empresa_facturadora_id,
            )
            .outerjoin(Agencia, Agencia.agencia_id == OrdenCliente.agencia_id)
            .outerjoin(Vendedor, Vendedor.vendedor_id == OrdenCliente.vendedor_principal_id)
            .outerjoin(Marca, Marca.marca_id == OrdenCliente.marca_id)
            # El corazón de la bandeja: "cerrada y sin factura VIGENTE".
            # Se expresa con NOT EXISTS y no con LEFT JOIN + IS NULL. Con la relación N:M
            # (ADR-064) el LEFT JOIN encadenado produce UNA FILA POR FACTURA de la orden,
            # y las canceladas no casan con la condición del segundo join: una OC ya
            # facturada que además tuviera dos facturas canceladas reaparecía en la bandeja
            # —dos veces— pese a tener su factura vigente. NOT EXISTS pregunta por la
            # existencia, no multiplica filas, y conserva la regla de ADR-047: las
            # canceladas NO cuentan, así que una OC cuya factura se canceló vuelve a la
            # bandeja.
            .where(
                OrdenCliente.estatus_orden == EstatusOrden.ORDEN_CERRADA.value,
                ~_tiene_factura_vigente(OrdenCliente.orden_id),
            )
        )
        if anunciante_id is not None:
            # ADR-201 (petición del usuario): una factura múltiple no puede mezclar
            # receptores (ya lo valida `_receptor_de` al crear) — la bandeja de "por
            # Anunciante" ahora descarta de raíz las órdenes "vía agencia" de ese
            # anunciante, en vez de dejar que el usuario las marque y se entere del
            # choque hasta que el alta las rechace. Mismo criterio que `_receptor_de`.
            base = base.where(
                OrdenCliente.anunciante_id == anunciante_id,
                (OrdenCliente.facturacion_directa_cliente == True)  # noqa: E712 — BIT en SQL Server (ADR-014)
                | (OrdenCliente.agencia_id.is_(None)),
            )
        if agencia_id is not None:
            # Espejo: "por Agencia" solo trae las órdenes que de verdad se facturan a ESA
            # agencia (nunca las de trato directo, aunque compartan agencia_id capturada
            # como referencia).
            base = base.where(
                OrdenCliente.agencia_id == agencia_id,
                OrdenCliente.facturacion_directa_cliente == False,  # noqa: E712 — BIT en SQL Server (ADR-014)
            )
        if q:
            patron = f"%{q.strip()}%"
            base = base.where(
                OrdenCliente.folio_orden.ilike(patron)
                | OrdenCliente.numero_orden_cliente.ilike(patron)
                | Anunciante.nombre_comercial.ilike(patron)
            )

        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        filas = self.db.execute(
            # ADR-275: ordenar por `created_at`, no por el folio como texto.
            base.order_by(OrdenCliente.created_at).offset((page - 1) * size).limit(size)
        ).all()
        return list(filas), int(total)


    def anunciantes_facturables(self, minimo: int) -> list[Any]:
        """Anunciantes con al menos `minimo` órdenes DISPONIBLES para facturar DIRECTO
        (no vía agencia — ADR-201).

        "Disponibles" y no "cerradas" a secas: si contara las ya facturadas, el combo
        ofrecería anunciantes cuya bandeja sale vacía al seleccionarlos. Reproduce por eso
        las mismas condiciones que `listar()`, incluido el filtro de receptor directo: una
        orden "vía agencia" de este anunciante no cuenta aquí ni aparece al elegirlo (va en
        `agencias_facturables`, agrupada por agencia).
        """
        from app.modules.catalogos.anunciante import Anunciante
        from app.modules.ordenes.orden_cliente import EstatusOrden, OrdenCliente

        stmt = (
            select(
                OrdenCliente.anunciante_id,
                Anunciante.nombre_comercial.label("anunciante"),
                func.count().label("ordenes"),
            )
            .join(Anunciante, Anunciante.anunciante_id == OrdenCliente.anunciante_id)
            .where(
                OrdenCliente.estatus_orden == EstatusOrden.ORDEN_CERRADA.value,
                ~_tiene_factura_vigente(OrdenCliente.orden_id),
                (OrdenCliente.facturacion_directa_cliente == True)  # noqa: E712 — BIT en SQL Server (ADR-014)
                | (OrdenCliente.agencia_id.is_(None)),
            )
            .group_by(OrdenCliente.anunciante_id, Anunciante.nombre_comercial)
            .having(func.count() >= minimo)
            .order_by(Anunciante.nombre_comercial)
        )
        return list(self.db.execute(stmt).all())

    def agencias_facturables(self, minimo: int) -> list[Any]:
        """Agencias con al menos `minimo` órdenes "vía agencia" DISPONIBLES para facturar
        (ADR-201) — espejo de `anunciantes_facturables`, invertido: aquí NO cuentan las
        órdenes de trato directo, aunque la orden tenga una agencia capturada como
        referencia (`facturacion_directa_cliente = True` las excluye igual)."""
        from app.modules.catalogos.agencia import Agencia
        from app.modules.ordenes.orden_cliente import EstatusOrden, OrdenCliente

        stmt = (
            select(
                OrdenCliente.agencia_id,
                Agencia.nombre_agencia.label("agencia"),
                func.count().label("ordenes"),
            )
            .join(Agencia, Agencia.agencia_id == OrdenCliente.agencia_id)
            .where(
                OrdenCliente.estatus_orden == EstatusOrden.ORDEN_CERRADA.value,
                ~_tiene_factura_vigente(OrdenCliente.orden_id),
                OrdenCliente.facturacion_directa_cliente == False,  # noqa: E712 — BIT en SQL Server (ADR-014)
            )
            .group_by(OrdenCliente.agencia_id, Agencia.nombre_agencia)
            .having(func.count() >= minimo)
            .order_by(Agencia.nombre_agencia)
        )
        return list(self.db.execute(stmt).all())


class OrdenesPorFacturarService:
    """Solo lectura. No muta nada: el alta de la factura sigue siendo `POST /clientes`."""

    def __init__(self, repo: OrdenesPorFacturarRepository) -> None:
        self._repo = repo

    def listar(
        self,
        page: int,
        size: int,
        q: str | None,
        anunciante_id: uuid.UUID | None = None,
        agencia_id: uuid.UUID | None = None,
    ) -> Page[OrdenPorFacturarRead]:
        filas, total = self._repo.listar(page, size, q, anunciante_id, agencia_id)
        return Page[OrdenPorFacturarRead](
            items=[OrdenPorFacturarRead.model_validate(f._mapping) for f in filas],
            total=total,
            page=page,
            size=size,
            pages=ceil(total / size) if size else 0,
        )


    def anunciantes_facturables(self, minimo: int) -> list[AnuncianteFacturable]:
        return [
            AnuncianteFacturable.model_validate(f._mapping)
            for f in self._repo.anunciantes_facturables(minimo)
        ]

    def agencias_facturables(self, minimo: int) -> list[AgenciaFacturable]:
        return [
            AgenciaFacturable.model_validate(f._mapping)
            for f in self._repo.agencias_facturables(minimo)
        ]


def get_ordenes_por_facturar_service(
    db: Session = Depends(get_db),
) -> OrdenesPorFacturarService:
    return OrdenesPorFacturarService(OrdenesPorFacturarRepository(db))


router_por_facturar = APIRouter(
    prefix="/ordenes-por-facturar", tags=["facturacion:por-facturar"]
)


@router_por_facturar.get("", response_model=Page[OrdenPorFacturarRead])
def listar_ordenes_por_facturar(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None, description="Busca en folio, número de orden y anunciante"),
    anunciante_id: uuid.UUID | None = Query(
        None,
        description="Solo las órdenes DIRECTAS de este anunciante (múltiple por anunciante)",
    ),
    agencia_id: uuid.UUID | None = Query(
        None,
        description="Solo las órdenes VÍA AGENCIA de esta agencia (múltiple por agencia)",
    ),
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:leer")),
    svc: OrdenesPorFacturarService = Depends(get_ordenes_por_facturar_service),
) -> Page[OrdenPorFacturarRead]:
    """Órdenes en `orden_cerrada` que aún no tienen `FacturaCliente`.

    El `total` de la respuesta SIN filtros es el contador que la pantalla muestra en el
    sidebar; con `anunciante_id`/`agencia_id` es la bandeja acotada de la facturación
    múltiple (mutuamente excluyentes: una factura múltiple no puede mezclar receptores,
    ADR-201).
    """
    return svc.listar(page, size, q, anunciante_id, agencia_id)


@router_por_facturar.get("/anunciantes", response_model=list[AnuncianteFacturable])
def listar_anunciantes_facturables(
    minimo: int = Query(2, ge=1, description="Mínimo de órdenes disponibles para aparecer"),
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:leer")),
    svc: OrdenesPorFacturarService = Depends(get_ordenes_por_facturar_service),
) -> list[AnuncianteFacturable]:
    """Llena el combo de facturación múltiple POR ANUNCIANTE.

    Por defecto solo los anunciantes con **2 o más** órdenes DIRECTAS disponibles (ADR-201
    — las "vía agencia" de este anunciante no cuentan, van en `/agencias`): con una sola no
    hay nada que agrupar y ofrecerlo sería una vía muerta. Sin paginar a propósito — es un
    combo con búsqueda en el cliente, no una lista.
    """
    return svc.anunciantes_facturables(minimo)


@router_por_facturar.get("/agencias", response_model=list[AgenciaFacturable])
def listar_agencias_facturables(
    minimo: int = Query(2, ge=1, description="Mínimo de órdenes disponibles para aparecer"),
    usuario: CurrentUser = Depends(requiere_permiso("facturacion:leer")),
    svc: OrdenesPorFacturarService = Depends(get_ordenes_por_facturar_service),
) -> list[AgenciaFacturable]:
    """Llena el combo de facturación múltiple POR AGENCIA (ADR-201) — espejo de
    `/anunciantes`: solo agencias con **2 o más** órdenes "vía agencia" disponibles.
    """
    return svc.agencias_facturables(minimo)

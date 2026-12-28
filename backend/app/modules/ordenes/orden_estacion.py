"""OrdenEstacion (F1) — asignación operativa a una estación, derivada de una OrdenCliente.

La spec BD v2 modela `fecha_transmision`/`hora_inicio`/`hora_fin`/`spots_solicitados`/
`spots_asignados`/`spots_faltantes` como campos PLANOS de OrdenEstacion (una fila = un
día). La spec misma autoriza la alternativa que usamos aquí:

    "Si la orden cubre un rango de fechas, se puede crear una OrdenEstacion por fecha
     o AGRUPAR POR RANGO."

Agrupamos por rango (ADR-030): esos 6 campos se mueven a la tabla hija
`OrdenEstacionDia` (una fila por día), y con ellos se agregan TRES capas de captura que
el prototipo aprobado sí distingue y la spec no (aprobado explícitamente):

    2.1 asignado   → OrdenEstacionDia.spots_asignados (spec, NOT NULL)
    2.2 programado → OrdenEstacionDia.spots_programados (NUEVO, nullable: NULL = todavía
                     no confirmado por el afiliado; al confirmarse se llena con el valor
                     EFECTIVO de ese día, no con un delta)
    2.3 verificado → Verificacion.spots_verificados (spec, una fila por día/reporte)

`spots_faltantes` (Calculado en la spec, a nivel OrdenEstacion) deja de ser una columna
persistida: ahora es un agregado sobre los días de la OE (`SUM(spots_solicitados) -
SUM(spots_asignados)`), lo calcula el servicio al leer, igual que `importe_estacion` y
todo lo que de él depende.

`testigos_url`/`testigos_ubicacion_alterna`/`notas_transmision`/`reporte_programados_ref`/
`reporte_reales_ref` tampoco están en la spec (ADR-030): se capturan UNA VEZ por lote al
avanzar 2.1→2.2 o 2.2→2.3 (no por día), por eso viven en OrdenEstacion, no en
OrdenEstacionDia — coherente con cómo ya los captura la demo de frontend.

`OrdenEstacion.estatus` es un ciclo de vida PROPIO e independiente del de OrdenCliente
(spec, confirmado): cada OE cierra por su cuenta cuando SUS días quedan reconciliados;
`OrdenCliente.estatus_orden = orden_cerrada` es una transición aparte, gatillada cuando
TODAS las OE de esa OC ya están en `cerrada` (se valida en el servicio, no aquí).

**ADR-102 (petición del usuario) — Fase 2 del rediseño "Asignar estaciones": tarifa del
catálogo sugerida + auditada:**
- Nueva columna `producto_tarifa` (`ProductoTarifa` del catálogo Tarifa —
  `spot│mencion│control_remoto│patrocinio`, ADR-097): se elige POR ESTACIÓN. NO reusa la
  columna `producto` ya existente en esta tabla: ese campo es la "Campaña" (texto libre
  heredado de `OrdenCliente.producto`), un concepto distinto sin relación con el producto
  de tarifa.
- **`duracion_spot` (ADR-106, corrección de alcance):** originalmente (ADR-102) se
  heredaba SIN cambio de `OrdenCliente.duracion_spot` — decisión revertida a petición
  del usuario tras revisar el flujo en vivo: ahora se captura POR ESTACIÓN, igual que
  `producto_tarifa` (secuencia del formulario: Estación → Producto → Duración → Tarifa).
  La columna ya existía en `OrdenEstacion` (mismo CHECK `20s│30s│60s` del catálogo); el
  cambio es de origen del dato, no de esquema — `OrdenEstacionCreate`/`Update` la aceptan
  como entrada en vez de que el servicio la copie de la OC.
- Al crear/editar, el servicio busca la tarifa ACTIVA que coincide en
  estación+duración (capturada en la OE)+producto — mismo criterio "sin duplicado
  activo" de `TarifaPlaza` (ADR-097/ADR-158: `tipo_senal` se retiró de `TarifaPlaza`
  por ser redundante con `Estacion.tipo_senal`, que ya determinaba `estacion_id`) — y
  la usa como SUGERENCIA (el frontend la pre-carga en `precio_spot`, editable).
- **Auditoría condicional, NO el mecanismo de "parámetro sensible" de campo (ADR-016):**
  a diferencia de `TarifaPlaza.tarifa_bruta`/`descuento_pct` (que sí exigen
  `field_permissions.verificar`, hoy solo Admin), aquí el "capturista" normal es Ventas —
  igual que `OrdenCliente.actualizar_comisiones`, que por la misma razón tampoco usa el
  placeholder genérico. Se audita en `LogCambioParametro` (`entidad="OrdenEstacion"`,
  `campo="precio_spot"`) **solo si** el `precio_spot` final no coincide con la tarifa
  encontrada — sin candado de permiso: Ventas sigue capturando/editando libre, con
  `motivo_cambio_tarifa` (transitorio, no persiste) obligatorio únicamente en ese caso. Si
  no hay ninguna tarifa activa para la combinación, no hay nada contra qué comparar y no
  se audita nada (mismo comportamiento 100% libre de antes de esta fase).

**ADR-169 (petición del usuario) — Producto/Duración conectados al catálogo "Producto
Duración":** `producto_tarifa` y `duracion_spot` dejan de ser los CHECK/enum cerrados
(`ProductoTarifa`/`DuracionSpot`) y pasan a texto libre — se eligen del catálogo
`DuracionSpotCatalogo` (F0-06), mismo patrón ya usado en Tarifa (ADR-166) y OrdenCliente
(ADR-167/168). `producto_tarifa` sigue siendo obligatorio al crear (como ya lo era);
`duracion_spot` se vuelve NULLABLE (antes CHECK NOT NULL `20s|30s|60s`) — si el producto
elegido no tiene ninguna duración real en el catálogo (p.ej. Mención, solo "sin
resultado"), queda sin capturar y NO bloquea nada: el usuario sigue pudiendo teclear
`precio_spot` a mano y llenar el resto del formulario, igual que ya permitía
OrdenCliente. `_tarifa_sugerida()` simplemente no encuentra nada que sugerir cuando
`duracion_spot` es `None` (mismo criterio que ya tenía para `producto_tarifa is None`) —
la lógica de sugerencia de tarifa activa para (estación, duración, producto) NO cambia
cuando SÍ hay ambos valores: sigue siendo una comparación de texto exacta contra
`TarifaPlaza`, que desde ADR-166 también es texto libre.

**ADR-103 (petición del usuario) — Fase 3 del rediseño: "Material a Transmitir"
(audios):** tabla hija nueva `OrdenEstacionAudio` (uno o más archivos de audio por OE,
subidos vía endpoints DEDICADOS `POST`/`GET`/`DELETE .../{id}/audios`, NO por el
`create()`/`update()` genérico — a diferencia de `reporte_programados_ref` que es una
sola referencia que se reemplaza, aquí hay una lista con altas/bajas independientes).
Regla de asignación por defecto: el audio `orden=0` (el primero subido) es el que usa
CUALQUIER día que no tenga su propio override; `OrdenEstacionDia.orden_estacion_audio_id`
(nullable) guarda esa excepción puntual, asignada con `PUT .../dias/{dia_id}/audio` —
otro endpoint dedicado, para no acoplarlo al reemplazo completo de `dias`. Tope de
tamaño PROPIO (`S3_MAX_AUDIO_BYTES`, 15 MB) — no comparte constante con los adjuntos de
documentos (ADR-042) para no afectarlos. ADR-266 (petición del usuario, con captura):
`agregar_audio()` dejó de validar contra la lista blanca `EXTENSIONES_AUDIO_ORDENES`
(mp3/wav/ogg) — ahora acepta cualquier formato salvo ejecutables/scripts
(`leer_adjunto_libre`/`EXTENSIONES_PELIGROSAS`, ver
`app/integrations/almacenamiento/documentos.py`). `EXTENSIONES_AUDIO_ORDENES` sigue
viva para `agregar_evidencia()` ("Evidencias de lo Transmitido"/Capturar Reales, ADR-119
abajo), que NO cambió.
"""

from __future__ import annotations

import csv
import io
import unicodedata
import uuid
from collections.abc import Sequence
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_validator
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    Unicode,
    UniqueConstraint,
    delete,
    func,
    select,
)
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core import audit
from app.core.config import settings
from app.core.db import Base, datetime2, fecha_sql, get_db, hora_sql, texto_largo
from app.core.errors import DomainError, NotFoundError, StateTransitionError
from app.core.security import CurrentUser, requiere_permiso
from app.integrations.almacenamiento import get_almacenamiento
from app.integrations.almacenamiento.documentos import (
    EXTENSIONES_AUDIO_ORDENES,
    EXTENSIONES_LAYOUT_REALES,
    EXTENSIONES_PELIGROSAS,
    EXTENSIONES_PELIGROSAS_O_AUDIO,
    content_type_de_extension,
    leer_adjunto,
    leer_adjunto_libre,
)
from app.integrations.almacenamiento.port import AlmacenamientoPort
from app.modules.catalogos.estacion import Estacion
from app.modules.catalogos.tarifa import TarifaPlaza, TarifaRepository
from app.modules.usuarios.lookup import resolver_usuario_id
from app.shared.base_repository import BaseRepository
from app.shared.base_service import BaseService
from app.shared.schemas import ListParams, Page

CENTAVOS = Decimal("0.01")
IVA_RATE = Decimal(str(settings.iva_rate))

# ADR-222 (petición del usuario, REVIERTE ADR-101): "no debe exceder el monto de la orden
# de servicio y si lo excede, a la hora de guardar no debe dejar guardarlo — que mande el
# mensaje para que lo corrijan". ADR-101 había quitado este candado para permitir que
# `precio_spot` superara la tarifa de venta (margen OIR negativo); el bug reportado
# 2026-10-30 (una tarifa desproporcionada desbordaba la columna
# `porcentaje_participacion_oir`, NUMERIC(5,2), y tronaba como "Network Error" sin
# mensaje) expuso que el negocio en realidad nunca quiso permitir esto — el candado
# original vuelve, con un mensaje de validación claro en vez de dejarlo reventar en BD.
#
# Feature "Tarifa de Cliente por Estación" (petición del usuario, 2026-12-21): la tarifa
# de venta (al cliente) ya no vive en `OrdenCliente.precio_unitario` — ahora cada OE
# captura la suya propia (`precio_unitario_cliente`). El candado conserva el mismo
# propósito de negocio (el costo a la estación no puede superar lo que se le cobra al
# cliente por ESA MISMA estación), solo cambia de dónde lee el segundo valor.
def _validar_costo_no_excede_venta(precio_spot: Decimal, precio_unitario_cliente: Decimal) -> None:
    if precio_spot > precio_unitario_cliente:
        raise DomainError(
            "La tarifa de costo no puede exceder la tarifa de venta de esta orden estación.",
            detalles={
                "precio_spot": str(precio_spot),
                "precio_unitario_cliente": str(precio_unitario_cliente),
            },
        )


class EstatusOrdenEstacion(StrEnum):
    BORRADOR = "borrador"
    ASIGNADA = "asignada"
    EN_TRANSMISION = "en_transmision"
    EN_REVISION = "en_revision"
    CERRADA = "cerrada"
    CANCELADA = "cancelada"


# Estados "congelados" para edición (mismo criterio que `FROZEN_STATES_OC` en
# orden_cliente.py): desde 'en_transmision' en adelante ya existen `Verificacion` ligadas
# a los días exactos de esta OE (spec: una por día) — permitir tocar tarifa/días ahí
# arriesgaría dejarlas huérfanas o desalineadas. Antes de eso, la OE no ha dejado ningún
# rastro fuera de sí misma todavía, así que corregirla es seguro.
FROZEN_STATES_OE: frozenset[str] = frozenset(
    {
        EstatusOrdenEstacion.EN_TRANSMISION.value,
        EstatusOrdenEstacion.EN_REVISION.value,
        EstatusOrdenEstacion.CERRADA.value,
        EstatusOrdenEstacion.CANCELADA.value,
    }
)


# ── Modelo ──────────────────────────────────────────────────────────────────────
class OrdenEstacion(Base):
    __tablename__ = "orden_estacion"
    __table_args__ = (
        CheckConstraint(
            "estatus IN ('borrador', 'asignada', 'en_transmision', 'en_revision', "
            "'cerrada', 'cancelada')",
            name="ck_orden_estacion_estatus",
        ),
        # ADR-101 había quitado el candado que impedía que `precio_spot` superara
        # `OrdenCliente.precio_unitario` (margen OIR negativo permitido). ADR-222
        # (petición del usuario, revierte ADR-101) lo vuelve a exigir, pero como
        # validación de SERVICIO (`_validar_tarifa_no_excede_oc`, con mensaje claro),
        # no como CHECK — la columna en sí sigue sin CHECK de signo negativo (dejarlo
        # únicamente como CHECK haría tronar un error crudo de BD en vez de un
        # `DomainError` legible, que fue justo el bug original). El tope superior de 100%
        # sigue aplicando aquí (matemáticamente ya no puede superarse con
        # `precio_spot >= 0` y ADR-222, pero se deja el CHECK como red de seguridad).
        CheckConstraint(
            "porcentaje_participacion_oir <= 100",
            name="ck_orden_estacion_pct_oir",
        ),
        # Auditoría de migración a RDS: las 8 columnas de dinero de OrdenEstacion no
        # tenían CHECK — omisión de la misma pasada que sí cubrió orden_cliente e
        # incidencia. `precio_spot`/`importe_estacion` y el lado "emisora" nunca son
        # legítimamente negativos; el lado "oir" tampoco debería serlo en la práctica
        # desde ADR-222, pero no lleva CHECK de signo (ver nota de arriba: el candado
        # vive en el servicio, no en el esquema).
        CheckConstraint("precio_spot >= 0", name="ck_orden_estacion_precio_spot"),
        # ADR-068: spots que se asignan/transmiten igual que cualquier otro pero no se
        # cobran a la estación — análogo a `cantidad_spots_bonificables` de OrdenCliente
        # (ADR-067), pero a nivel de esta OI. No hay CHECK "<= spots asignados": ese total
        # no es una columna propia (se agrega sobre `OrdenEstacionDia`, tabla hija), así
        # que esa validación vive en el servicio, no en una constraint de una sola tabla.
        CheckConstraint(
            "cantidad_spots_bonificables >= 0", name="ck_orden_estacion_spots_bonificables"
        ),
        # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): la tarifa de
        # VENTA (al cliente) y sus bonificables, antes únicos a nivel OrdenCliente, ahora
        # se capturan por estación — mismas reglas que ya tenían en OrdenCliente.
        CheckConstraint(
            "precio_unitario_cliente >= 0", name="ck_orden_estacion_precio_unitario_cliente"
        ),
        CheckConstraint(
            "cantidad_spots_bonificables_cliente >= 0",
            name="ck_orden_estacion_spots_bonificables_cliente",
        ),
        CheckConstraint("subtotal_venta >= 0", name="ck_orden_estacion_subtotal_venta"),
        CheckConstraint("iva_venta >= 0", name="ck_orden_estacion_iva_venta"),
        CheckConstraint("total_venta >= 0", name="ck_orden_estacion_total_venta"),
        CheckConstraint("importe_estacion >= 0", name="ck_orden_estacion_importe_estacion"),
        CheckConstraint("importe_emisora >= 0", name="ck_orden_estacion_importe_emisora"),
        CheckConstraint("iva_emisora >= 0", name="ck_orden_estacion_iva_emisora"),
        CheckConstraint("total_emisora >= 0", name="ck_orden_estacion_total_emisora"),
        # 3 invariantes de suma exacta (Tanda 4c). Verificado en el servicio
        # (`create()`, más abajo): `importe_emisora = importe_estacion - importe_oir`
        # es una RESTA pura entre dos `Decimal` ya `.quantize(CENTAVOS)`, no un segundo
        # cálculo redondeado por separado — por construcción hoy nunca puede descuadrar
        # por un centavo, así que el CHECK no corre riesgo de falso positivo. Mismo
        # razonamiento para `total_oir`/`total_emisora`: son la suma de dos montos que
        # YA se redondearon antes de sumarse, no una tercera cantidad con su propio
        # redondeo independiente. NO se agrega un CHECK que compare `importe_estacion`
        # contra la suma de `OrdenEstacionDia` (tabla hija): eso no es expresable en una
        # constraint de una sola tabla.
        #
        # `ROUND(x, 2)` en ambos lados, no comparación directa (Tanda 4c, hallazgo de
        # la re-siembra): en SQLite, `NUMERIC` se almacena como float64 — sumar dos
        # floats ya redondeados puede diferir por 1 ULP del float64 del total
        # almacenado por separado (probado con `oe8` de `seed_dev.py`: 44478.00 +
        # 7116.48 = 51594.48 exacto en Decimal, pero 51594.479999999996 en float64,
        # que no calza bit a bit con el 51594.48 guardado). SQL Server no tiene este
        # problema (`NUMERIC(14,2)` ahí es de punto fijo real, no float), así que
        # `ROUND` es un no-op inofensivo en el destino real y solo neutraliza el ruido
        # de float64 en SQLite. Verificado que `ROUND` NO enmascara una violación real:
        # una diferencia de 1 centavo completo sigue siendo rechazada.
        CheckConstraint(
            "ROUND(importe_oir + importe_emisora, 2) = ROUND(importe_estacion, 2)",
            name="ck_orden_estacion_margen_oir_emisora",
        ),
        CheckConstraint(
            "ROUND(total_oir, 2) = ROUND(importe_oir + iva_oir, 2)",
            name="ck_orden_estacion_total_oir_suma",
        ),
        CheckConstraint(
            "ROUND(total_emisora, 2) = ROUND(importe_emisora + iva_emisora, 2)",
            name="ck_orden_estacion_total_emisora_suma",
        ),
    )

    orden_estacion_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    folio_orden_estacion: Mapped[str] = mapped_column(Unicode(25), unique=True, index=True)
    orden_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "orden_cliente.orden_id", name="fk_orden_estacion_orden_cliente", ondelete="NO ACTION"
        ),
        index=True,
    )
    numero_orden_estacion: Mapped[str | None] = mapped_column(Unicode(50), default=None)

    contrato_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contrato.contrato_id", name="fk_orden_estacion_contrato", ondelete="NO ACTION"),
        default=None,
    )
    # Derivado: heredado de OrdenCliente.anunciante_id al crear la OE.
    anunciante_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "anunciante.anunciante_id", name="fk_orden_estacion_anunciante", ondelete="NO ACTION"
        ),
        index=True,
    )
    vendedor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("vendedor.vendedor_id", name="fk_orden_estacion_vendedor", ondelete="NO ACTION"),
        index=True,
    )
    # Derivado: heredado de OrdenCliente.agencia_id al crear la OE.
    agencia_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agencia.agencia_id", name="fk_orden_estacion_agencia", ondelete="NO ACTION"),
        default=None,
    )
    categoria_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "categoria.categoria_id", name="fk_orden_estacion_categoria", ondelete="NO ACTION"
        ),
        default=None,
    )
    producto: Mapped[str | None] = mapped_column(Unicode(200), default=None)
    # ADR-102/169: producto elegido por estación, del catálogo Producto Duración (F0-06)
    # desde ADR-169 — NO confundir con `producto` de arriba ("Campaña", texto libre
    # heredado de la OC). Nullable: filas sembradas antes de ADR-102 no lo tienen.
    producto_tarifa: Mapped[str | None] = mapped_column(Unicode(60), default=None)

    estacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("estacion.estacion_id", name="fk_orden_estacion_estacion", ondelete="NO ACTION"),
        index=True,
    )
    # Derivado: heredado de Estacion.plaza_id al crear la OE (mismo patrón que ADR-005).
    plaza_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("plaza.plaza_id", name="fk_orden_estacion_plaza", ondelete="NO ACTION"),
        index=True,
    )

    # ADR-106: capturada POR ESTACIÓN (ya no heredada de OrdenCliente.duracion_spot —
    # ver docstring del módulo). ADR-169: texto libre y NULLABLE (antes CHECK NOT NULL
    # 20s|30s|60s) — se elige del catálogo Producto Duración (F0-06), igual que Tarifa
    # (ADR-166) y OrdenCliente (ADR-167); si el producto no tiene duración real en el
    # catálogo, queda `None` y NO bloquea nada (mismo criterio que OrdenCliente).
    duracion_spot: Mapped[str | None] = mapped_column(Unicode(60), default=None)
    # precio_spot = COSTO (lo que se le paga a la emisora/afiliado). NO confundir con
    # `precio_unitario_cliente` de abajo (VENTA, lo que se le cobra al cliente) — feature
    # "Tarifa de Cliente por Estación" (petición del usuario, 2026-12-21): antes esa
    # tarifa de venta era una sola para toda la OrdenCliente (`precio_unitario`); ahora
    # cada estación negocia la suya, así que se captura aquí, por OE.
    precio_spot: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # Spots bonificables de esta OI (ADR-067/ADR-068): se transmiten y cuentan para el
    # balance de spots de la OC igual que cualquier otro, pero no se cobran a la
    # estación. Reducen `importe_estacion` (ver fórmula abajo), no `spots_asignados`.
    cantidad_spots_bonificables: Mapped[int] = mapped_column(default=0)
    # Calculado (spec) — agregado sobre OrdenEstacionDia, lo persiste el servicio.
    importe_estacion: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    # ── Tarifa de VENTA (al cliente) por estación — ver comentario de `precio_spot` ──
    precio_unitario_cliente: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # Spots bonificables AL CLIENTE de esta OE (mismo criterio que
    # `OrdenCliente.cantidad_spots_bonificables` tenía antes de este cambio): se
    # transmiten y asignan igual que cualquier spot, solo dejan de cobrarse al cliente.
    # NO es el mismo concepto que `cantidad_spots_bonificables` de arriba (ese es el
    # bonificable A LA ESTACIÓN/afiliado, ADR-068).
    cantidad_spots_bonificables_cliente: Mapped[int] = mapped_column(default=0)
    # Calculados: spots_facturables_cliente = spots_asignados - cantidad_spots_bonificables_cliente;
    # subtotal_venta = spots_facturables_cliente * precio_unitario_cliente;
    # iva_venta = subtotal_venta * IVA_RATE; total_venta = subtotal_venta + iva_venta.
    # Persistidos por el servicio (mismo patrón que `OrdenCliente.subtotal/iva/total`
    # tenía antes de este cambio).
    subtotal_venta: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    iva_venta: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_venta: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    porcentaje_participacion_oir: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    # Calculados (spec): importe_oir = importe_estacion * pct_oir / 100; iva_oir = importe_oir
    # * IVA_RATE; total_oir = importe_oir + iva_oir. importe_emisora = importe_estacion -
    # importe_oir; iva_emisora/total_emisora análogos. Todos persistidos por el servicio.
    importe_oir: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    iva_oir: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_oir: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    importe_emisora: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    iva_emisora: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total_emisora: Mapped[Decimal] = mapped_column(Numeric(14, 2))

    # Indexado: filtro real de `OrdenEstacionRepository._apply_filters` (pantallas de
    # lista) — mismo criterio que `OrdenCliente.estatus_orden`.
    estatus: Mapped[str] = mapped_column(
        Unicode(20), default=EstatusOrdenEstacion.BORRADOR.value, index=True
    )
    observaciones_estacion: Mapped[str | None] = mapped_column(texto_largo(), default=None)

    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("usuario.usuario_id", name="fk_orden_estacion_created_by", ondelete="NO ACTION")
    )
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)
    updated_at: Mapped[datetime | None] = mapped_column(
        datetime2(), default=None, onupdate=datetime.now
    )

    # ── Extensión aditiva: captura por lote de 2.2/2.3 (ADR-030) ─────────────────
    testigos_url: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    testigos_ubicacion_alterna: Mapped[str | None] = mapped_column(Unicode(300), default=None)
    notas_transmision: Mapped[str | None] = mapped_column(texto_largo(), default=None)
    reporte_programados_ref: Mapped[str | None] = mapped_column(Unicode(500), default=None)
    reporte_reales_ref: Mapped[str | None] = mapped_column(Unicode(500), default=None)


# ── Material a Transmitir: audios (ADR-103) ──────────────────────────────────────
class OrdenEstacionAudio(Base):
    """Un archivo de audio subido para esta OE ("Material a Transmitir"). `orden` (0,
    1, 2...) fija el orden de subida — el `orden=0` es el DEFAULT que usa cualquier día
    sin override propio (ver `OrdenEstacionDia.orden_estacion_audio_id`); si solo hay
    un audio, ese es el de todos los días. Altas/bajas van por endpoints DEDICADOS
    (`POST`/`DELETE /ordenes/estaciones/{id}/audios`), no por el `update()` genérico de
    la OE — a diferencia de `reporte_programados_ref`/`reporte_reales_ref` (una
    referencia que se reemplaza), aquí hay una LISTA con altas/bajas independientes;
    reemplazarla completa en cada EDICIÓN (como sí hace `dias`) invalidaría los
    `orden_estacion_audio_id` que ya hubiera asignados por día.

    ADR-109 (petición del usuario): SÍ se puede sembrar una lista inicial en `create()`
    — desde `OrdenEstacionCreate.audios`, refs ya subidos a S3 en la captura (antes de
    que la OE existiera) vía `POST /ordenes/material-staging`. Esto NO contradice el
    razonamiento de arriba: al crear no hay ningún override por día todavía que se
    pueda invalidar (esos solo existen para una OE que YA tenía días con overrides
    asignados, imposible antes de que la OE misma exista)."""

    __tablename__ = "orden_estacion_audio"
    __table_args__ = (
        UniqueConstraint(
            "orden_estacion_id", "orden", name="uq_orden_estacion_audio_oe_orden"
        ),
    )

    orden_estacion_audio_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    # Sin `index=True`: redundante con `uq_orden_estacion_audio_oe_orden` (columna
    # líder) — mismo criterio que `OrdenEstacionDia.orden_estacion_id`, abajo.
    orden_estacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "orden_estacion.orden_estacion_id",
            name="fk_orden_estacion_audio_orden_estacion",
            ondelete="NO ACTION",
        )
    )
    ref: Mapped[str] = mapped_column(Unicode(500))
    nombre_archivo: Mapped[str] = mapped_column(Unicode(150))
    orden: Mapped[int] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)


# ── Evidencias de lo Transmitido: audios (ADR-119) ────────────────────────────────
class OrdenEstacionEvidencia(Base):
    """Un archivo de audio subido como evidencia de lo REALMENTE transmitido — captura
    libre en "Capturar Reales" (2.2→2.3), sin relación con `OrdenEstacionAudio`
    ("Material a Transmitir", lo que se IBA a transmitir, capturado antes/durante). Sin
    concepto de "default" ni override por día (a diferencia de `OrdenEstacionAudio`): es
    una lista plana, sin `orden`, ordenada por `created_at`.

    ADR-119 (petición del usuario): reemplaza a `OrdenEstacion.testigos_url`/
    `testigos_ubicacion_alterna` en la pantalla de captura — esas 2 columnas NO se
    eliminan (se preserva cualquier dato ya capturado en RDS), simplemente dejan de
    leerse/escribirse en el flujo normal (`OrdenEstacionRealesIn` ya no las acepta)."""

    __tablename__ = "orden_estacion_evidencia"

    orden_estacion_evidencia_id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid4
    )
    orden_estacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "orden_estacion.orden_estacion_id",
            name="fk_orden_estacion_evidencia_orden_estacion",
            ondelete="NO ACTION",
        ),
        index=True,
    )
    ref: Mapped[str] = mapped_column(Unicode(500))
    nombre_archivo: Mapped[str] = mapped_column(Unicode(150))
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)


class OrdenEstacionFormatoReal(Base):
    """Un archivo de "Formato de Horarios Reales" — captura libre en "Capturar Reales"
    (2.2→2.3), lista plana como `OrdenEstacionEvidencia` (sin `orden`, ordenada por
    `created_at`), pero acepta CUALQUIER formato (PDF, Excel, TXT, audio...) salvo
    ejecutables/scripts (ADR-123, lista negra — ver `leer_adjunto_libre`)."""

    __tablename__ = "orden_estacion_formato_real"

    orden_estacion_formato_real_id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid4
    )
    orden_estacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "orden_estacion.orden_estacion_id",
            name="fk_orden_estacion_formato_real_orden_estacion",
            ondelete="NO ACTION",
        ),
        index=True,
    )
    ref: Mapped[str] = mapped_column(Unicode(500))
    nombre_archivo: Mapped[str] = mapped_column(Unicode(150))
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)


class OrdenEstacionLayoutReal(Base):
    """"Carga de Órdenes Reales Desde Layout" (ADR-146/ADR-147/ADR-154, petición del
    usuario): archivos de layout que alimentan la tabla de reales. Misma lista PLANA que
    `OrdenEstacionFormatoReal`, pero lista BLANCA de extensiones (`EXTENSIONES_LAYOUT_REALES`:
    SOLO csv, ADR-154) en vez de negra — es una carga con un formato esperado, no
    "cualquier archivo"."""

    __tablename__ = "orden_estacion_layout_real"

    orden_estacion_layout_real_id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid4
    )
    orden_estacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "orden_estacion.orden_estacion_id",
            name="fk_orden_estacion_layout_real_orden_estacion",
            ondelete="NO ACTION",
        ),
        index=True,
    )
    ref: Mapped[str] = mapped_column(Unicode(500))
    nombre_archivo: Mapped[str] = mapped_column(Unicode(150))
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)


class OrdenEstacionFormatoRealCliente(Base):
    """"Formato de Horarios Reales Enviado al Cliente" (ADR-146, petición del usuario):
    junto a "Carga de Órdenes Reales Desde Layout" en "Capturar Reales". Misma lista
    PLANA que `OrdenEstacionFormatoReal`, lista NEGRA igual de amplia (cualquier formato
    salvo ejecutables/scripts) PERO además excluye audio
    (`EXTENSIONES_PELIGROSAS_O_AUDIO`) — a diferencia de "Formato de Horarios Reales",
    que sí admite audio."""

    __tablename__ = "orden_estacion_formato_real_cliente"

    orden_estacion_formato_real_cliente_id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid4
    )
    orden_estacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "orden_estacion.orden_estacion_id",
            name="fk_orden_estacion_formato_real_cliente_orden_estacion",
            ondelete="NO ACTION",
        ),
        index=True,
    )
    ref: Mapped[str] = mapped_column(Unicode(500))
    nombre_archivo: Mapped[str] = mapped_column(Unicode(150))
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)


# ── Periodo de transmisión por día (ADR-030) ─────────────────────────────────────
class OrdenEstacionDia(Base):
    __tablename__ = "orden_estacion_dia"
    __table_args__ = (
        # `> 0`, no `>= 0` (auditoría de migración a RDS, Tanda 4c): mismo argumento que
        # `ck_orden_cliente_total_spots` (`total_spots > 0`) — un día con cero spots
        # solicitados no tiene razón de existir como fila; el prototipo de frontend ya
        # exigía `spots_diarios > 0` por día (`PeriodoTransmisionGrid.tsx`).
        CheckConstraint("spots_solicitados > 0", name="ck_orden_estacion_dia_spots_solicitados"),
        CheckConstraint("spots_asignados >= 0", name="ck_orden_estacion_dia_spots_asignados"),
        # Respaldado por el texto literal de la spec ("Puede ser menor o igual a los
        # solicitados") — auditoría de migración a RDS, Tanda 4. NO se agrega el
        # equivalente para spots_programados <= spots_asignados: ni la spec ni el
        # prototipo de frontend respaldan ese tope (spots_programados es un override
        # libre del afiliado, sin restricción documentada en ningún lado), y
        # spots_verificados NUNCA lleva tope — "excedente" es un tipo de incidencia
        # válido, la realidad sí puede superar lo programado.
        CheckConstraint(
            "spots_asignados <= spots_solicitados", name="ck_orden_estacion_dia_asignados_max"
        ),
        CheckConstraint(
            "spots_programados IS NULL OR spots_programados >= 0",
            name="ck_orden_estacion_dia_spots_programados",
        ),
        # ADR-108/ADR-112: desde que "Horario de transmisión" es un solo valor (no un
        # rango), el frontend manda siempre `hora_inicio == hora_fin` — relajado de `>`
        # a `>=` (antes de ADR-108 sí era un rango de verdad, con `hora_fin` estrictamente
        # posterior).
        CheckConstraint("hora_fin >= hora_inicio", name="ck_orden_estacion_dia_horas"),
        # Auditoría de migración a RDS, Tanda 4: un duplicado de (OE, fecha, hora de
        # inicio) rompería en silencio las sumas de balance/importe, que agregan sobre
        # estas filas. Se incluye `hora_inicio` (no solo OE+fecha) porque el prototipo
        # de frontend sí permite legítimamente dos franjas horarias distintas el mismo
        # día para la misma OE.
        UniqueConstraint(
            "orden_estacion_id",
            "fecha_transmision",
            "hora_inicio",
            name="uq_orden_estacion_dia_oe_fecha_hora",
        ),
    )

    orden_estacion_dia_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    # Sin `index=True`: sería redundante con `uq_orden_estacion_dia_oe_fecha_hora`
    # (columna líder), mismo patrón que `orden_cliente_vobo_item.orden_id` — auditoría
    # de migración a RDS.
    orden_estacion_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "orden_estacion.orden_estacion_id",
            name="fk_orden_estacion_dia_orden_estacion",
            ondelete="NO ACTION",
        )
    )
    # Sin `index=True`: verificado que ningún endpoint filtra por `fecha_transmision`
    # sola — `listar_dias()` siempre filtra por `orden_estacion_id` primero (mismo
    # criterio ya aplicado a las fechas de campaña de `orden_cliente`, que tampoco se
    # indexaron por la misma razón). Auditoría de migración a RDS.
    fecha_transmision: Mapped[date] = mapped_column(fecha_sql())
    hora_inicio: Mapped[time] = mapped_column(hora_sql())  # 2.1 asignado
    hora_fin: Mapped[time] = mapped_column(hora_sql())  # 2.1 asignado
    spots_solicitados: Mapped[int] = mapped_column()
    spots_asignados: Mapped[int] = mapped_column()  # 2.1 asignado
    # 2.2 programado: NULL hasta que el afiliado confirma; al confirmar se llena con el
    # valor EFECTIVO de ese día (no un delta) — puede ser igual a spots_asignados.
    spots_programados: Mapped[int | None] = mapped_column(default=None)
    # ADR-103: NULL = este día usa el audio DEFAULT (`orden=0` de `OrdenEstacionAudio`,
    # o el único que haya); con valor = este día transmite un audio distinto — "solo
    # las excepciones", mismo criterio que `spots_programados`/`OrdenEstacionRealesIn`.
    orden_estacion_audio_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "orden_estacion_audio.orden_estacion_audio_id",
            name="fk_orden_estacion_dia_audio",
            ondelete="NO ACTION",
        ),
        default=None,
    )
    # ADR-104 (petición del usuario) — "Cancelar transmisión": un día puntual se puede
    # cancelar en CUALQUIER momento (sin importar el sub-estado de la OE). `True` implica
    # que ya existe una `Verificacion` con `spots_verificados=0` para este día (creada al
    # cancelar) y una `Incidencia` tipo `spot_no_emitido` — este día queda EXCLUIDO de las
    # sumas que recalculan los importes de la OE y el balance de spots de la OC.
    cancelada: Mapped[bool] = mapped_column(default=False)

    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)
    updated_at: Mapped[datetime | None] = mapped_column(
        datetime2(), default=None, onupdate=datetime.now
    )


# ── Schemas de lectura (Tanda 3 — API de lectura; Create/Update llegan en Tanda 5) ────
class OrdenEstacionRead(BaseModel):
    """Espejo de las columnas reales de `OrdenEstacion` (sin `CatalogoReadBase`: no tiene
    `activo`, usa la máquina de estados propia `estatus`, independiente de la OC)."""

    model_config = ConfigDict(from_attributes=True)

    orden_estacion_id: uuid.UUID
    folio_orden_estacion: str
    orden_id: uuid.UUID
    numero_orden_estacion: str | None = None
    contrato_id: uuid.UUID | None = None
    anunciante_id: uuid.UUID
    vendedor_id: uuid.UUID
    agencia_id: uuid.UUID | None = None
    categoria_id: uuid.UUID | None = None
    producto: str | None = None
    producto_tarifa: str | None = None
    estacion_id: uuid.UUID
    plaza_id: uuid.UUID
    duracion_spot: str | None = None
    precio_spot: Decimal
    cantidad_spots_bonificables: int
    importe_estacion: Decimal
    precio_unitario_cliente: Decimal
    cantidad_spots_bonificables_cliente: int
    subtotal_venta: Decimal
    iva_venta: Decimal
    total_venta: Decimal
    porcentaje_participacion_oir: Decimal
    importe_oir: Decimal
    iva_oir: Decimal
    total_oir: Decimal
    importe_emisora: Decimal
    iva_emisora: Decimal
    total_emisora: Decimal
    estatus: EstatusOrdenEstacion
    observaciones_estacion: str | None = None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime | None = None
    testigos_url: str | None = None
    testigos_ubicacion_alterna: str | None = None
    notas_transmision: str | None = None
    reporte_programados_ref: str | None = None
    reporte_reales_ref: str | None = None

    @field_serializer(
        "precio_spot",
        "importe_estacion",
        "precio_unitario_cliente",
        "subtotal_venta",
        "iva_venta",
        "total_venta",
        "porcentaje_participacion_oir",
        "importe_oir",
        "iva_oir",
        "total_oir",
        "importe_emisora",
        "iva_emisora",
        "total_emisora",
    )
    def _serializa_decimal(self, valor: Decimal) -> str:
        return str(valor)


class OrdenEstacionDiaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    orden_estacion_dia_id: uuid.UUID
    orden_estacion_id: uuid.UUID
    fecha_transmision: date
    hora_inicio: time
    hora_fin: time
    spots_solicitados: int
    spots_asignados: int
    spots_programados: int | None = None
    # ADR-103: NULL = usa el audio DEFAULT de "Material a Transmitir" (ver
    # OrdenEstacionAudioRead.orden == 0, o el único que haya).
    orden_estacion_audio_id: uuid.UUID | None = None
    # ADR-104: `True` = este día ya se canceló (ver `OrdenEstacionService.cancelar_dia`).
    cancelada: bool
    created_at: datetime
    updated_at: datetime | None = None


class OrdenEstacionAudioRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    orden_estacion_audio_id: uuid.UUID
    orden_estacion_id: uuid.UUID
    nombre_archivo: str
    orden: int
    created_at: datetime
    # ADR-210 (petición del usuario): se expone la referencia de almacenamiento (S3) para
    # que el frontend pueda "clonar" el Material a Transmitir de una OE a otra pasándola
    # de vuelta como `audios_staging` al crear — sin descargar/re-subir el archivo. No es
    # un dato sensible: ya viaja al cliente desde `POST /ordenes/material-staging` (el
    # propio alta de un audio nuevo) y el permiso de la ruta sigue siendo `ordenes:leer`.
    ref: str


class OrdenEstacionEvidenciaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    orden_estacion_evidencia_id: uuid.UUID
    orden_estacion_id: uuid.UUID
    nombre_archivo: str
    created_at: datetime


class OrdenEstacionFormatoRealRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    orden_estacion_formato_real_id: uuid.UUID
    orden_estacion_id: uuid.UUID
    nombre_archivo: str
    created_at: datetime


class OrdenEstacionLayoutRealRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    orden_estacion_layout_real_id: uuid.UUID
    orden_estacion_id: uuid.UUID
    nombre_archivo: str
    created_at: datetime


class LayoutRealAplicadoRead(BaseModel):
    """ADR-147/ADR-149/ADR-174b/ADR-247: una fecha del CSV que sí hizo match con un día
    real de esta OE — el frontend usa esto para reemplazar el override de "reales" de
    ese día. `spots` ya viene SUMADO si 2+ filas del archivo compartían la misma
    fecha+hora (petición del usuario). `hora_inicio` sigue siendo la hora PROGRAMADA de
    este día (su identidad, sin cambio); `hora_real` trae la hora que de verdad reportó
    el archivo para este día (SIEMPRE que haya match — ADR-247, antes solo si diferían;
    el frontend decide ahí mismo, comparando contra la ventana `hora_inicio`/`hora_fin`
    programada de ese día, si vale la pena marcarla como "fuera de horario" — ya no se
    audita automáticamente como Incidencia, ver `avanzar_reales`). `None` solo para un
    día programado que el archivo no mencionó en absoluto (faltante, `spots=0`)."""

    orden_estacion_dia_id: uuid.UUID
    fecha_transmision: date
    hora_inicio: time
    spots: int
    hora_real: time | None = None


class LayoutRealNuevoRead(BaseModel):
    """ADR-149 (petición del usuario): una fecha+hora del CSV que NO existe entre los
    días de esta OE — se ofrece como día NUEVO a crear si el usuario avanza a 2.3 (ver
    `OrdenEstacionDiaNuevoIn`). `spots` ya viene sumado si 2+ filas proponían la misma
    fecha+hora nueva. Nada se crea todavía: esto es solo la propuesta."""

    fecha_transmision: date
    hora_inicio: time
    spots: int


class LayoutRealErrorRead(BaseModel):
    """ADR-147: una fila del CSV que NO se pudo aplicar (estación distinta, valor
    inválido, o una fecha+hora nueva cuya suma de spots da 0 — no se puede crear un día
    nuevo sin spots) — se ignora esa fila sola, no todo el archivo."""

    fila: int
    motivo: str


class OrdenEstacionLayoutRealSubidoRead(BaseModel):
    """ADR-147/ADR-149: respuesta de `POST .../layout-reales` — el archivo se guarda
    SIEMPRE (igual que antes); si es `.csv` además se parsea: `aplicados` son fecha+hora
    que coinciden con un día YA existente (reemplazan su override de reales),
    `nuevos` son fecha+hora que NO existen (se ofrecen para crear como día nuevo al
    avanzar a 2.3), `errores` son las filas que no se pudieron usar, sin tumbar el
    resto. Para xlsx/xls/txt, los 3 quedan vacíos — no hay parseo definido para esos
    formatos todavía."""

    archivo: OrdenEstacionLayoutRealRead
    aplicados: list[LayoutRealAplicadoRead]
    nuevos: list[LayoutRealNuevoRead]
    errores: list[LayoutRealErrorRead]


class OrdenEstacionFormatoRealClienteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    orden_estacion_formato_real_cliente_id: uuid.UUID
    orden_estacion_id: uuid.UUID
    nombre_archivo: str
    created_at: datetime


class OrdenEstacionListParams(ListParams):
    """`ListParams` + filtros propios. Hereda `activo`, pero NUNCA se expone como query
    param: `OrdenEstacion` no tiene baja lógica, usa `estatus` (ciclo propio). Se hereda
    solo por compatibilidad de tipo con `BaseRepository`/`BaseService`. Razonamiento
    completo — incluyendo el hueco real de que `cancelada` hoy no es alcanzable por
    ningún endpoint — en ADR-035 (docs/arquitectura.md)."""

    orden_id: uuid.UUID | None = None  # OE de una OC (panel de detalle de OrdenCliente)
    estacion_id: uuid.UUID | None = None
    plaza_id: uuid.UUID | None = None
    anunciante_id: uuid.UUID | None = None
    estatus: EstatusOrdenEstacion | None = None
    # ADR-285 (petición del usuario, con captura): paginación real de "Órdenes de
    # Transmisión"/"Verificaciones" — antes el frontend traía el 100% y filtraba en
    # memoria. `tiene_incidencias` es el filtro que le faltaba al backend para que la
    # pantalla de Verificaciones (pills "Con incidencias"/"Sin incidencias") deje de
    # necesitar el arreglo completo.
    tiene_incidencias: bool | None = None


# ── Schemas de escritura (Tanda 5) ────────────────────────────────────────────────
class OrdenEstacionDiaCreate(BaseModel):
    fecha_transmision: date
    hora_inicio: time
    hora_fin: time
    spots_asignados: int = Field(ge=0)
    # "Solicitado" vs "asignado" (spec: pueden diferir); si se omite, se asume que se
    # asignó exactamente lo solicitado (mismo criterio que `seed_dev.py`, Tanda 2).
    # `gt=0`, no `ge=0` (Tanda 4c): espejo del nuevo `ck_orden_estacion_dia_spots_solicitados`
    # — un valor explícito de 0 debe rechazarse aquí con un 422 claro, no llegar a
    # reventar el CHECK de la base con un 500.
    spots_solicitados: int | None = Field(default=None, gt=0)
    # ADR-111: referencia (`ref`) a uno de los `OrdenEstacionCreate.audios` de ESTA misma
    # solicitud — sustituye el default (`audios[0]`) para este día puntual. Solo tiene
    # sentido en el alta (los audios ni siquiera tienen `orden_estacion_audio_id` real
    # todavía); `None` = usa el default.
    audio_staging_ref: str | None = Field(default=None, max_length=500)
    # ADR-133 (petición del usuario): referencia a un audio YA REAL de esta misma OE
    # (`OrdenEstacionAudio.orden_estacion_audio_id`) — a diferencia de `audio_staging_ref`
    # (solo tiene sentido en el alta, cuando los audios ni siquiera existen todavía), este
    # campo es para `update()`: al reemplazar `dias` completos (editar antes de
    # transmitir), cada fila puede traer su propia sustitución de material, incluidas las
    # filas NUEVAS agregadas con "+ Agregar día" en la propia edición. `None` = usa el
    # default (`audios[0]`).
    orden_estacion_audio_id: uuid.UUID | None = Field(default=None)

    @model_validator(mode="after")
    def _valida_horas(self) -> OrdenEstacionDiaCreate:
        # ADR-108: "Horario de transmisión" pasó de ser un rango a un solo valor — el
        # frontend manda SIEMPRE `hora_inicio == hora_fin` (mismo campo, dos columnas del
        # modelo sin cambio de esquema). Antes de ADR-108 se exigía estrictamente mayor
        # (un rango de verdad); ahora solo se rechaza si `hora_fin` queda ANTES.
        if self.hora_fin < self.hora_inicio:
            raise ValueError("hora_fin no puede ser anterior a hora_inicio.")
        # `spots_solicitados` omitido cae a `spots_asignados` (ver comentario del campo
        # arriba) — si ese fallback también fuera 0, la fila violaría
        # `ck_orden_estacion_dia_spots_solicitados` (`> 0`) al llegar a la base. Se
        # atrapa aquí para un 422 claro en vez de un 500 del CHECK (Tanda 4c).
        if self.spots_solicitados is None and self.spots_asignados == 0:
            raise ValueError(
                "spots_asignados no puede ser 0 cuando no se especifica spots_solicitados "
                "(el día quedaría con 0 spots solicitados)."
            )
        return self


class OrdenEstacionAudioStagedIn(BaseModel):
    """ADR-109: un audio YA subido a S3 (vía `POST /ordenes/material-staging`, ANTES de
    que exista esta OE) — `ref` es la clave que devolvió esa subida. Al crear la OE, el
    servicio crea la fila `OrdenEstacionAudio` real con este `ref`/`nombre_archivo`, en
    el orden en que vienen en la lista (el primero = `orden=0` = default)."""

    ref: str = Field(min_length=1, max_length=500)
    nombre_archivo: str = Field(min_length=1, max_length=150)


class OrdenEstacionCreate(BaseModel):
    orden_id: uuid.UUID
    estacion_id: uuid.UUID
    # ADR-169: texto libre, del catálogo Producto Duración — `producto_tarifa` sigue
    # obligatorio al crear (mismo criterio que `OrdenCliente`, ADR-168); `duracion_spot`
    # es opcional (puede quedar sin capturar si el producto no tiene duración real).
    producto_tarifa: str = Field(min_length=1, max_length=60)
    # ADR-106: capturada por estación (ya no heredada de OrdenCliente.duracion_spot).
    duracion_spot: str | None = Field(default=None, max_length=60)
    precio_spot: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    # ADR-068: se valida contra los spots asignados de esta OI en el servicio (esa suma
    # no se conoce a nivel de schema, depende de `dias`).
    cantidad_spots_bonificables: int = Field(default=0, ge=0)
    # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): antes vivía una
    # sola vez en `OrdenCliente.precio_unitario`/`cantidad_spots_bonificables` — ahora se
    # captura por estación, mismo criterio que `precio_spot`/`cantidad_spots_bonificables`
    # de arriba (el lado costo).
    precio_unitario_cliente: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    cantidad_spots_bonificables_cliente: int = Field(default=0, ge=0)
    observaciones_estacion: str | None = Field(default=None, max_length=2000)
    dias: list[OrdenEstacionDiaCreate] = Field(min_length=1)
    # ADR-102: transitorio (NO es columna) — requerido SOLO si `precio_spot` no coincide
    # con la tarifa activa encontrada para (estación, tipo_señal, duración, producto_tarifa).
    motivo_cambio_tarifa: str | None = Field(default=None, max_length=500)
    # ADR-109: "Material a Transmitir" elegido DURANTE la captura (antes de que exista un
    # id real) — ver `OrdenEstacionAudioStagedIn`. Opcional: se puede seguir subiendo
    # material DESPUÉS por el endpoint dedicado de siempre (`POST .../audios`).
    audios: list[OrdenEstacionAudioStagedIn] = Field(default_factory=list)
    # ADR-121: "Reporte del afiliado" ya no se captura en un paso 2.2 separado (que se
    # salta) — se puede adjuntar desde el alta, o corregir después en `update()` mientras
    # la OE siga en 'asignada' (editable). Mismo campo/columna que usaba
    # `OrdenEstacionProgramadosIn`, sin cambio de esquema.
    reporte_programados_ref: str | None = Field(default=None, max_length=500)


class OrdenEstacionUpdate(BaseModel):
    """Corrección de una OE que TODAVÍA no empezó a transmitir (`FROZEN_STATES_OE`).
    Mismos campos que `OrdenEstacionCreate` salvo `orden_id`/`estacion_id` (no se
    reasigna la OE a otra OC ni a otra estación por esta vía — sería, en la práctica,
    otra OE distinta). Todos opcionales: se manda solo lo que se corrige."""

    model_config = ConfigDict(extra="forbid")

    producto_tarifa: str | None = Field(default=None, max_length=60)
    duracion_spot: str | None = Field(default=None, max_length=60)
    precio_spot: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    cantidad_spots_bonificables: int | None = Field(default=None, ge=0)
    precio_unitario_cliente: Decimal | None = Field(
        default=None, gt=0, max_digits=12, decimal_places=2
    )
    cantidad_spots_bonificables_cliente: int | None = Field(default=None, ge=0)
    observaciones_estacion: str | None = Field(default=None, max_length=2000)
    dias: list[OrdenEstacionDiaCreate] | None = Field(default=None, min_length=1)
    motivo_cambio_tarifa: str | None = Field(default=None, max_length=500)
    reporte_programados_ref: str | None = Field(default=None, max_length=500)


class OrdenEstacionDiaAudioIn(BaseModel):
    """ADR-103: asigna (o quita, con `null`) el audio de un día PUNTUAL — independiente
    de `dias`/`OrdenEstacionUpdate` a propósito (ver docstring de `OrdenEstacionAudio`:
    un reemplazo completo de `dias` invalidaría estos overrides)."""

    orden_estacion_audio_id: uuid.UUID | None = None


class OrdenEstacionDiaCancelarIn(BaseModel):
    """ADR-104: cancela un día puntual — en CUALQUIER momento, sin importar el
    sub-estado de la OE. `motivo` es obligatorio y queda en la `Incidencia` generada."""

    motivo: str = Field(min_length=1, max_length=500)


class OrdenEstacionDiaProgramadoIn(BaseModel):
    # ADR-127 (corrige un bug real): antes identificaba el día por `fecha_transmision` —
    # se rompía en cuanto una OE tenía 2+ `OrdenEstacionDia` en la MISMA fecha (varios
    # horarios/spots el mismo día, algo que el modelo ya permitía —
    # `uq_orden_estacion_dia_oe_fecha_hora` incluye `hora_inicio`, no solo la fecha—): el
    # dict de overrides por fecha pisaba unas filas con otras. El id del día es la única
    # llave que identifica una fila sin ambigüedad.
    orden_estacion_dia_id: uuid.UUID
    spots_programados: int = Field(ge=0)


class OrdenEstacionProgramadosIn(BaseModel):
    """Solo las EXCEPCIONES (los días que confirmaron un valor distinto al asignado) —
    mismo formato disperso que ya manda `ProgramadosForm` del frontend. Los días no
    listados quedan `spots_programados = spots_asignados` (confirmados tal cual)."""

    dias: list[OrdenEstacionDiaProgramadoIn] = Field(default_factory=list)
    reporte_programados_ref: str | None = Field(default=None, max_length=500)


class OrdenEstacionDiaRealIn(BaseModel):
    # ADR-127: ver el comentario de `OrdenEstacionDiaProgramadoIn` — mismo fix, mismo
    # motivo (varios spots/horarios por fecha).
    orden_estacion_dia_id: uuid.UUID
    spots_verificados: int = Field(ge=0)
    # Pendientes 1812 (petición del usuario, 2026-12-21): "Versión del material" — qué
    # audio de verdad se transmitió este día (`None` = no se capturó explícitamente,
    # se asume el mismo programado). Debe pertenecer a la misma OE (se valida en el
    # servicio, igual que `asignar_audio_dia`).
    orden_estacion_audio_id_real: uuid.UUID | None = Field(default=None)
    # Pendientes 1812 (petición del usuario, 2026-12-23): permite mover de fecha un día
    # YA programado al capturar Reales (antes de cerrar la OE) — `None` = sin cambio de
    # fecha. Se audita en `LogCambioParametro` igual que `precio_spot` vs. la tarifa de
    # catálogo (mismo mecanismo, ver `_auditar_precio_spot_si_difiere`), nunca silencioso.
    fecha_transmision_real: date | None = Field(default=None)
    # Pendientes 1812 (petición del usuario, corrige un bug real: el campo "Horario" de
    # un día existente en "Capturar Reales" se veía editable pero NUNCA se mandaba al
    # backend — el PDF #3 seguía mostrando el horario programado, nunca lo capturado).
    # `None` = sin cambio de horario. Mismo criterio que `fecha_transmision_real`: audita
    # en `LogCambioParametro`, valida que no choque con otro día de la misma OE.
    hora_transmision_real: time | None = Field(default=None)


class OrdenEstacionDiaNuevoIn(BaseModel):
    """ADR-149 (petición del usuario): un día que NO existía en esta OE antes de avanzar
    a 2.3 — lo trae "Carga de Órdenes Reales Desde Layout" cuando el archivo trae más
    registros para una fecha de los que había programados, o una fecha que no estaba
    programada en absoluto (ADR-174b: el emparejamiento ahora es por fecha, no por
    fecha+hora exacta — ver `_parsear_layout_reales_csv`).

    ADR-174b (petición del usuario, reemplaza el criterio de ADR-149 para este caso):
    nace con `spots_solicitados = spots_asignados = spots`, pero `spots_programados = 0`
    (nada estaba programado para este registro extra) — por construcción SIEMPRE genera
    su `Incidencia` de excedente/bonificación por el total de sus spots, con el mismo
    mecanismo genérico que cualquier otro día (sin caso especial)."""

    fecha_transmision: date
    hora_inicio: time
    spots: int = Field(gt=0)


class OrdenEstacionRealesIn(BaseModel):
    """Solo las EXCEPCIONES respecto al programado EFECTIVO — mismo formato disperso que
    ya manda `RealesForm`. TODOS los días reciben una fila `Verificacion` (spec: una por
    día); los no listados aquí se verifican con el mismo valor programado (sin cambio,
    sin incidencia).

    ADR-119 (petición del usuario): ya NO acepta `testigos_url`/
    `testigos_ubicacion_alterna` — la pantalla de captura los reemplazó por "Evidencias
    de lo Transmitido" (`OrdenEstacionEvidencia`, endpoints dedicados, mismo patrón que
    "Material a Transmitir"). Las 2 columnas siguen existiendo en `OrdenEstacion`
    (se preserva cualquier dato ya capturado en RDS) — simplemente ya no se escriben
    desde este flujo."""

    dias: list[OrdenEstacionDiaRealIn] = Field(default_factory=list)
    # ADR-149: días propuestos por "Carga de Órdenes Reales Desde Layout" que no existían
    # antes — se crean aquí mismo, al avanzar (nunca antes: nada se persiste solo por
    # subir el layout).
    dias_nuevos: list[OrdenEstacionDiaNuevoIn] = Field(default_factory=list)
    notas_transmision: str | None = Field(default=None, max_length=2000)
    reporte_reales_ref: str | None = Field(default=None, max_length=500)


# ── Repositorio ───────────────────────────────────────────────────────────────
class OrdenEstacionRepository(BaseRepository[OrdenEstacion]):
    def _apply_filters(self, stmt: Any, params: ListParams) -> Any:
        # NO se llama a super()._apply_filters: la base filtra por `model.activo`, columna
        # que OrdenEstacion no tiene (usa `estatus`, ciclo de vida propio — ver docstring).
        q = (getattr(params, "q", None) or "").strip()
        if q:
            # ADR-285: antes solo comparaba folio/número de la propia OE — el frontend
            # también buscaba por nombre de estación, nombre de afiliado y folio de la
            # OC de origen, pero lo hacía en memoria sobre el arreglo completo. Se arma
            # con LEFT JOIN (1:N desde OrdenEstacion, sin riesgo de duplicar filas:
            # Estacion/Afiliado/OrdenCliente son cada una N:1 desde aquí).
            from app.modules.catalogos.afiliado import Afiliado
            from app.modules.ordenes.orden_cliente import OrdenCliente

            patron = f"%{q}%"
            stmt = (
                stmt.outerjoin(Estacion, Estacion.estacion_id == OrdenEstacion.estacion_id)
                .outerjoin(Afiliado, Afiliado.afiliado_id == Estacion.afiliado_id)
                .outerjoin(OrdenCliente, OrdenCliente.orden_id == OrdenEstacion.orden_id)
                .where(
                    OrdenEstacion.folio_orden_estacion.ilike(patron)
                    | OrdenEstacion.numero_orden_estacion.ilike(patron)
                    | Estacion.nombre_estacion.ilike(patron)
                    | Afiliado.nombre_afiliado.ilike(patron)
                    | OrdenCliente.folio_orden.ilike(patron)
                )
            )
        estatus = getattr(params, "estatus", None)
        if estatus is not None:
            stmt = stmt.where(OrdenEstacion.estatus == EstatusOrdenEstacion(estatus).value)
        for campo in ("orden_id", "estacion_id", "plaza_id", "anunciante_id"):
            valor = getattr(params, campo, None)
            if valor is not None:
                stmt = stmt.where(getattr(OrdenEstacion, campo) == valor)
        tiene_incidencias = getattr(params, "tiene_incidencias", None)
        if tiene_incidencias is not None:
            from app.modules.ordenes.incidencia import Incidencia

            existe = (
                select(Incidencia.incidencia_id)
                .where(Incidencia.orden_estacion_id == OrdenEstacion.orden_estacion_id)
                .exists()
            )
            stmt = stmt.where(existe if tiene_incidencias else ~existe)
        return stmt

    def listar_dias(self, orden_estacion_id: uuid.UUID) -> Sequence[OrdenEstacionDia]:
        stmt = (
            select(OrdenEstacionDia)
            .where(OrdenEstacionDia.orden_estacion_id == orden_estacion_id)
            .order_by(OrdenEstacionDia.fecha_transmision)
        )
        return self.db.scalars(stmt).all()

    def listar_audios(self, orden_estacion_id: uuid.UUID) -> Sequence[OrdenEstacionAudio]:
        stmt = (
            select(OrdenEstacionAudio)
            .where(OrdenEstacionAudio.orden_estacion_id == orden_estacion_id)
            .order_by(OrdenEstacionAudio.orden)
        )
        return self.db.scalars(stmt).all()

    def listar_evidencias(self, orden_estacion_id: uuid.UUID) -> Sequence[OrdenEstacionEvidencia]:
        stmt = (
            select(OrdenEstacionEvidencia)
            .where(OrdenEstacionEvidencia.orden_estacion_id == orden_estacion_id)
            .order_by(OrdenEstacionEvidencia.created_at)
        )
        return self.db.scalars(stmt).all()

    def listar_formatos_reales(
        self, orden_estacion_id: uuid.UUID
    ) -> Sequence[OrdenEstacionFormatoReal]:
        stmt = (
            select(OrdenEstacionFormatoReal)
            .where(OrdenEstacionFormatoReal.orden_estacion_id == orden_estacion_id)
            .order_by(OrdenEstacionFormatoReal.created_at)
        )
        return self.db.scalars(stmt).all()

    def listar_layout_reales(
        self, orden_estacion_id: uuid.UUID
    ) -> Sequence[OrdenEstacionLayoutReal]:
        stmt = (
            select(OrdenEstacionLayoutReal)
            .where(OrdenEstacionLayoutReal.orden_estacion_id == orden_estacion_id)
            .order_by(OrdenEstacionLayoutReal.created_at)
        )
        return self.db.scalars(stmt).all()

    def listar_formatos_reales_cliente(
        self, orden_estacion_id: uuid.UUID
    ) -> Sequence[OrdenEstacionFormatoRealCliente]:
        stmt = (
            select(OrdenEstacionFormatoRealCliente)
            .where(OrdenEstacionFormatoRealCliente.orden_estacion_id == orden_estacion_id)
            .order_by(OrdenEstacionFormatoRealCliente.created_at)
        )
        return self.db.scalars(stmt).all()


def _normalizar_texto_layout(valor: str) -> str:
    """Normaliza para comparar sin distinguir mayúsculas/minúsculas, acentos ni espacios
    extra — ADR-147: el usuario puede escribir el nombre de la estación con variaciones
    menores (p.ej. "Radio Disney" vs "radio disney") y no debe rechazarse por eso."""
    sin_acentos = unicodedata.normalize("NFKD", valor).encode("ascii", "ignore").decode("ascii")
    return " ".join(sin_acentos.strip().lower().split())


def _parsear_layout_reales_csv(
    contenido: bytes,
    dias: Sequence[OrdenEstacionDia],
    nombre_estacion: str,
) -> tuple[list[LayoutRealAplicadoRead], list[LayoutRealNuevoRead], list[LayoutRealErrorRead]]:
    """ADR-147/ADR-149 (petición del usuario): parsea un layout CSV de "Carga de Órdenes
    Reales Desde Layout" — columnas `Estacion, Fecha, Hora, Spots` (Spots opcional,
    default 1).

    Cada fila se valida por separado:
    - `Estacion` debe coincidir (normalizado) con la estación de esta OE — control para
      que el usuario no cargue por error el layout de otra estación.
    - `Fecha`/`Hora` deben venir bien formateadas; `Spots` opcional (vacío = 1), entero
      ≥ 0 si se captura.

    Las filas que SÍ pasan esa validación se agrupan por fecha+hora exactas y sus
    `Spots` se SUMAN dentro de cada grupo (petición del usuario: 2+ filas con la misma
    fecha+hora no "pisan" la anterior, se acumulan) — esto no cambia.

    ADR-174b (petición del usuario, reemplaza el criterio de ADR-147/149/157 de
    emparejar por fecha+hora EXACTA): el emparejamiento contra los días YA programados
    de esta OE ahora es por FECHA solamente, cronológico. Por cada fecha (unión de las
    fechas programadas y las del archivo):
    - Los días programados de esa fecha (no cancelados, ordenados por hora) se
      emparejan 1 a 1, EN ORDEN, con los grupos (hora, spots) de esa fecha en el
      archivo (también ordenados por hora) — el 1º programado con el 1º del archivo, el
      2º con el 2º, etc. (confirmado con el usuario, `AskUserQuestion`: "por orden
      cronológico").
    - Un par cuya hora coincide se comporta exactamente como antes (`aplicados`, con la
      suma de spots de ese grupo).
    - `hora_real` siempre trae la hora que de verdad reportó el archivo para ese par
      (ADR-247, antes solo si diferían de la programada) — el día programado sigue
      siendo el mismo registro (mismo `orden_estacion_dia_id`, su `hora_inicio`
      programada no cambia). Ya NO se audita ningún "cambio de horario" como
      `Incidencia` automática al avanzar (ADR-247, petición del usuario: comparar contra
      una hora programada única era, en la práctica, comparar contra una PROYECCIÓN —
      cuando un día tiene varios spots programados a la misma `hora_inicio`, no horarios
      reales distintos por spot — así que la señal no era confiable). El frontend
      decide, con la ventana `hora_inicio`/`hora_fin` programada de ese día, si vale la
      pena marcarlo como "fuera de horario" — solo visual, nunca bloquea el avance.
    - Programados de esa fecha que sobran (el archivo trajo menos registros para esa
      fecha de los que había programados) → `aplicados` con `spots=0` (mismo mecanismo
      de "faltante" que ya existía, ver ADR-157 abajo).
    - Grupos del archivo que sobran (trajo MÁS registros para esa fecha de los que había
      programados, o una fecha que no tenía NINGÚN día programado) → `nuevos`, igual que
      antes salvo que ahora SIEMPRE generan su incidencia de bonificación al crearse
      (ver `OrdenEstacionDiaNuevoIn`) — confirmado con el usuario.

    Una fila inválida (estación distinta, valor no parseable) se IGNORA y se reporta en
    `errores` — nunca tumba el resto del archivo. Devuelve `([], [], [error único])` si
    el archivo no se puede leer como CSV o le faltan encabezados — ahí sí no hay nada
    que procesar.

    ADR-157 (petición del usuario): además de lo anterior, CONCILIA contra lo ya
    programado — un día programado sin ningún grupo del archivo en su fecha (ver
    "sobran" arriba) se agrega también a `aplicados`, con `spots=0` (se trata
    exactamente como si el usuario lo hubiera editado a mano a 0 — mismo mecanismo de
    incidencia que cualquier otro override, sin caso especial en `avanzar_reales`).
    """
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], [], [
            LayoutRealErrorRead(fila=0, motivo="El archivo no es un CSV de texto válido (UTF-8).")
        ]

    lector = csv.DictReader(io.StringIO(texto))
    if not lector.fieldnames:
        return [], [], [LayoutRealErrorRead(fila=0, motivo="El archivo está vacío.")]

    columnas = {_normalizar_texto_layout(c): c for c in lector.fieldnames if c}
    faltantes = {"estacion", "fecha", "hora"} - set(columnas)
    if faltantes:
        return [], [], [
            LayoutRealErrorRead(
                fila=0,
                motivo=(
                    "Encabezados esperados: Estacion, Fecha, Hora, Spots (opcional). "
                    f"Falta(n): {', '.join(sorted(faltantes))}."
                ),
            )
        ]

    nombre_estacion_norm = _normalizar_texto_layout(nombre_estacion)

    # (fecha, hora) -> suma de spots de todas las filas válidas de ese grupo, más la
    # primera fila que aportó (para poder señalar algo útil si termina en error).
    grupos: dict[tuple[date, time], int] = {}
    primera_fila_de: dict[tuple[date, time], int] = {}
    errores: list[LayoutRealErrorRead] = []

    for i, fila in enumerate(lector, start=2):  # fila 1 = encabezado
        estacion_valor = (fila.get(columnas["estacion"]) or "").strip()
        fecha_valor = (fila.get(columnas["fecha"]) or "").strip()
        hora_valor = (fila.get(columnas["hora"]) or "").strip()
        spots_valor = (fila.get(columnas.get("spots", "")) or "").strip()

        if _normalizar_texto_layout(estacion_valor) != nombre_estacion_norm:
            errores.append(
                LayoutRealErrorRead(
                    fila=i,
                    motivo=(
                        f"La estación '{estacion_valor}' no coincide con la de esta "
                        f"orden ('{nombre_estacion}')."
                    ),
                )
            )
            continue

        try:
            fecha = date.fromisoformat(fecha_valor)
        except ValueError:
            errores.append(
                LayoutRealErrorRead(
                    fila=i, motivo=f"Fecha inválida: '{fecha_valor}' (usa AAAA-MM-DD)."
                )
            )
            continue

        try:
            hora = time.fromisoformat(hora_valor)
        except ValueError:
            errores.append(
                LayoutRealErrorRead(fila=i, motivo=f"Hora inválida: '{hora_valor}' (usa HH:MM).")
            )
            continue

        if spots_valor == "":
            spots = 1
        else:
            try:
                spots = int(spots_valor)
                if spots < 0:
                    raise ValueError
            except ValueError:
                errores.append(
                    LayoutRealErrorRead(
                        fila=i, motivo=f"Spots inválido: '{spots_valor}' (usa un entero ≥ 0)."
                    )
                )
                continue

        clave = (fecha, hora)
        grupos[clave] = grupos.get(clave, 0) + spots
        primera_fila_de.setdefault(clave, i)

    # ADR-174b: el emparejamiento ya no es por (fecha, hora) exacta — se reagrupa cada
    # grupo válido del archivo por FECHA solamente, y por separado los días YA
    # programados (no cancelados) también por fecha, ambos ordenados por hora, para
    # emparejarlos cronológicamente dentro de cada fecha.
    reales_por_fecha: dict[date, list[time]] = {}
    for fecha, hora in grupos:
        reales_por_fecha.setdefault(fecha, []).append(hora)
    for horas in reales_por_fecha.values():
        horas.sort()

    programados_por_fecha: dict[date, list[OrdenEstacionDia]] = {}
    for dia in dias:
        if dia.cancelada:
            continue
        programados_por_fecha.setdefault(dia.fecha_transmision, []).append(dia)
    for dias_de_fecha in programados_por_fecha.values():
        dias_de_fecha.sort(key=lambda d: d.hora_inicio)

    aplicados: list[LayoutRealAplicadoRead] = []
    nuevos: list[LayoutRealNuevoRead] = []
    todas_las_fechas = set(reales_por_fecha) | set(programados_por_fecha)
    for fecha in todas_las_fechas:
        programados = programados_por_fecha.get(fecha, [])
        horas_reales = reales_por_fecha.get(fecha, [])
        n = min(len(programados), len(horas_reales))

        # Emparejados cronológicamente (1º con 1º, 2º con 2º...) — confirmado con el
        # usuario (`AskUserQuestion`, "por orden cronológico").
        for i in range(n):
            dia = programados[i]
            hora_real = horas_reales[i]
            spots_total = grupos[(fecha, hora_real)]
            aplicados.append(
                LayoutRealAplicadoRead(
                    orden_estacion_dia_id=dia.orden_estacion_dia_id,
                    fecha_transmision=dia.fecha_transmision,
                    hora_inicio=dia.hora_inicio,
                    spots=spots_total,
                    hora_real=hora_real,
                )
            )

        # Programados de esta fecha que sobran (el archivo trajo MENOS registros para
        # esta fecha de los que había programados) → faltante, spots=0 (ADR-157).
        for dia in programados[n:]:
            aplicados.append(
                LayoutRealAplicadoRead(
                    orden_estacion_dia_id=dia.orden_estacion_dia_id,
                    fecha_transmision=dia.fecha_transmision,
                    hora_inicio=dia.hora_inicio,
                    spots=0,
                )
            )

        # Grupos del archivo que sobran (trajo MÁS registros para esta fecha de los que
        # había programados, o la fecha no tenía NINGÚN día programado) → propuesta de
        # día nuevo — ADR-174b: siempre genera su incidencia de bonificación al crearse.
        for hora_real in horas_reales[n:]:
            spots_total = grupos[(fecha, hora_real)]
            if spots_total > 0:
                nuevos.append(
                    LayoutRealNuevoRead(
                        fecha_transmision=fecha, hora_inicio=hora_real, spots=spots_total
                    )
                )
            else:
                errores.append(
                    LayoutRealErrorRead(
                        fila=primera_fila_de[(fecha, hora_real)],
                        motivo=(
                            f"{fecha} {hora_real.strftime('%H:%M')} no tiene con qué emparejarse "
                            "y no se puede crear como día nuevo con 0 spots."
                        ),
                    )
                )

    aplicados.sort(key=lambda a: (a.fecha_transmision, a.hora_inicio))
    nuevos.sort(key=lambda n: (n.fecha_transmision, n.hora_inicio))

    return aplicados, nuevos, errores


# ── Servicio ──────────────────────────────────────────────────────────────────
class OrdenEstacionService(
    BaseService[OrdenEstacion, OrdenEstacionCreate, OrdenEstacionUpdate, OrdenEstacionRead]
):
    """`create` asigna una estación a una OrdenCliente (Ventas). Las transiciones
    2.1→2.2→2.3 (`avanzar_programados`/`avanzar_reales`) son métodos dedicados, no
    `update` genérico: cada una tiene su propia forma de entrada y efectos (generación
    de `Verificacion`/`Incidencia`, cascada de estatus a la OC). `update()` sí existe,
    pero acotado a corregir errores de captura ANTES de transmitir (`FROZEN_STATES_OE`)
    — no es un canal para editar libremente en cualquier momento."""

    read_schema = OrdenEstacionRead
    entidad = "OrdenEstacion"

    def __init__(self, repo: OrdenEstacionRepository) -> None:
        super().__init__(repo)
        self._repo = repo

    def dias(self, orden_estacion_id: uuid.UUID) -> Sequence[OrdenEstacionDiaRead]:
        self._get_or_404(orden_estacion_id)
        return [
            OrdenEstacionDiaRead.model_validate(d)
            for d in self._repo.listar_dias(orden_estacion_id)
        ]

    # ── ADR-103: Material a Transmitir (audios) ──────────────────────────────────────
    def audios(self, orden_estacion_id: uuid.UUID) -> Sequence[OrdenEstacionAudioRead]:
        self._get_or_404(orden_estacion_id)
        return [
            OrdenEstacionAudioRead.model_validate(a)
            for a in self._repo.listar_audios(orden_estacion_id)
        ]

    def agregar_audio(
        self,
        orden_estacion_id: uuid.UUID,
        archivo: UploadFile,
        usuario: CurrentUser,
        almacenamiento: AlmacenamientoPort,
    ) -> OrdenEstacionAudioRead:
        db = self._repo.db
        self._get_or_404(orden_estacion_id)

        # ADR-266 (petición del usuario, con captura): "Material a Transmitir" deja de
        # ser lista BLANCA de audio — ahora lista NEGRA (`leer_adjunto_libre`, igual
        # criterio que "Formato de Horarios Reales"): acepta cualquier formato salvo
        # ejecutables/scripts, con chequeo de firma de ejecutable de Windows sin
        # importar la extensión declarada. `agregar_evidencia()` (Capturar Reales) NO
        # cambió — sigue con la lista blanca `EXTENSIONES_AUDIO_ORDENES`.
        contenido, nombre_sano, extension = leer_adjunto_libre(
            archivo,
            max_bytes=settings.s3_max_audio_bytes,
            extensiones_bloqueadas=EXTENSIONES_PELIGROSAS,
        )
        siguiente_orden = (
            db.scalar(
                select(func.coalesce(func.max(OrdenEstacionAudio.orden), -1)).where(
                    OrdenEstacionAudio.orden_estacion_id == orden_estacion_id
                )
            )
            + 1
        )
        clave = almacenamiento.subir(
            prefijo=f"orden_estacion/audios/{orden_estacion_id}/",
            nombre_archivo=f"{uuid4().hex}_{nombre_sano}",
            contenido=contenido,
            content_type=content_type_de_extension(extension),
        )
        obj = OrdenEstacionAudio(
            orden_estacion_audio_id=uuid4(),
            orden_estacion_id=orden_estacion_id,
            ref=clave,
            nombre_archivo=nombre_sano,
            orden=siguiente_orden,
        )
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return OrdenEstacionAudioRead.model_validate(obj)

    def _get_audio_or_404(
        self, db: Session, orden_estacion_id: uuid.UUID, audio_id: uuid.UUID
    ) -> OrdenEstacionAudio:
        obj = db.get(OrdenEstacionAudio, audio_id)
        if obj is None or obj.orden_estacion_id != orden_estacion_id:
            raise NotFoundError(
                "Audio no encontrado para esta orden estación.",
                detalles={"orden_estacion_audio_id": str(audio_id)},
            )
        return obj

    def obtener_audio(
        self, orden_estacion_id: uuid.UUID, audio_id: uuid.UUID
    ) -> OrdenEstacionAudio:
        """Fila cruda (no el schema `Read`): el router la usa para descargar de S3 con
        su `ref`/`nombre_archivo` reales."""
        self._get_or_404(orden_estacion_id)
        return self._get_audio_or_404(self._repo.db, orden_estacion_id, audio_id)

    def eliminar_audio(
        self, orden_estacion_id: uuid.UUID, audio_id: uuid.UUID, usuario: CurrentUser
    ) -> None:
        """El objeto en S3 NO se borra (mismo trade-off aceptado que el resto de los
        adjuntos de Órdenes, ADR-042: "subir uno nuevo simplemente reemplaza la
        referencia", aquí "borrar la fila simplemente deja de referenciarlo"). Los días
        que apuntaban a este audio quedan sin override (vuelven al default)."""
        db = self._repo.db
        self._get_or_404(orden_estacion_id)
        obj = self._get_audio_or_404(db, orden_estacion_id, audio_id)

        db.execute(
            OrdenEstacionDia.__table__.update()
            .where(OrdenEstacionDia.orden_estacion_audio_id == audio_id)
            .values(orden_estacion_audio_id=None)
        )
        orden_eliminado = obj.orden
        db.delete(obj)
        # `flush()` explícito: el DELETE de arriba debe llegar a la base ANTES del
        # UPDATE crudo de abajo — si dos filas compitieran momentáneamente por el mismo
        # `orden` (la que se está borrando y la que se está corriendo hacia atrás),
        # `uq_orden_estacion_audio_oe_orden` lo rechazaría con IntegrityError.
        db.flush()
        # Renumera los que quedan detrás para que "el primero" (orden=0) nunca quede
        # vacío si justo ese era el que se borró — el nuevo orden=0 pasa a ser el
        # default automáticamente.
        db.execute(
            OrdenEstacionAudio.__table__.update()
            .where(
                OrdenEstacionAudio.orden_estacion_id == orden_estacion_id,
                OrdenEstacionAudio.orden > orden_eliminado,
            )
            .values(orden=OrdenEstacionAudio.orden - 1)
        )
        db.commit()

    def asignar_audio_dia(
        self,
        orden_estacion_id: uuid.UUID,
        dia_id: uuid.UUID,
        data: OrdenEstacionDiaAudioIn,
        usuario: CurrentUser,
    ) -> OrdenEstacionDiaRead:
        db = self._repo.db
        self._get_or_404(orden_estacion_id)
        dia = db.get(OrdenEstacionDia, dia_id)
        if dia is None or dia.orden_estacion_id != orden_estacion_id:
            raise NotFoundError(
                "Día no encontrado para esta orden estación.",
                detalles={"orden_estacion_dia_id": str(dia_id)},
            )
        if data.orden_estacion_audio_id is not None:
            self._get_audio_or_404(db, orden_estacion_id, data.orden_estacion_audio_id)

        dia.orden_estacion_audio_id = data.orden_estacion_audio_id
        db.commit()
        db.refresh(dia)
        return OrdenEstacionDiaRead.model_validate(dia)

    # ── ADR-119: Evidencias de lo Transmitido (audios, "Capturar Reales") ────────────
    def evidencias(self, orden_estacion_id: uuid.UUID) -> Sequence[OrdenEstacionEvidenciaRead]:
        self._get_or_404(orden_estacion_id)
        return [
            OrdenEstacionEvidenciaRead.model_validate(e)
            for e in self._repo.listar_evidencias(orden_estacion_id)
        ]

    def agregar_evidencia(
        self,
        orden_estacion_id: uuid.UUID,
        archivo: UploadFile,
        usuario: CurrentUser,
        almacenamiento: AlmacenamientoPort,
    ) -> OrdenEstacionEvidenciaRead:
        db = self._repo.db
        self._get_or_404(orden_estacion_id)

        contenido, nombre_sano, extension = leer_adjunto(
            archivo,
            max_bytes=settings.s3_max_audio_bytes,
            extensiones_permitidas=EXTENSIONES_AUDIO_ORDENES,
        )
        clave = almacenamiento.subir(
            prefijo=f"orden_estacion/evidencias/{orden_estacion_id}/",
            nombre_archivo=f"{uuid4().hex}_{nombre_sano}",
            contenido=contenido,
            content_type=content_type_de_extension(extension),
        )
        obj = OrdenEstacionEvidencia(
            orden_estacion_evidencia_id=uuid4(),
            orden_estacion_id=orden_estacion_id,
            ref=clave,
            nombre_archivo=nombre_sano,
        )
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return OrdenEstacionEvidenciaRead.model_validate(obj)

    def _get_evidencia_or_404(
        self, db: Session, orden_estacion_id: uuid.UUID, evidencia_id: uuid.UUID
    ) -> OrdenEstacionEvidencia:
        obj = db.get(OrdenEstacionEvidencia, evidencia_id)
        if obj is None or obj.orden_estacion_id != orden_estacion_id:
            raise NotFoundError(
                "Evidencia no encontrada para esta orden estación.",
                detalles={"orden_estacion_evidencia_id": str(evidencia_id)},
            )
        return obj

    def obtener_evidencia(
        self, orden_estacion_id: uuid.UUID, evidencia_id: uuid.UUID
    ) -> OrdenEstacionEvidencia:
        """Fila cruda (no el schema `Read`): el router la usa para descargar de S3 con
        su `ref`/`nombre_archivo` reales."""
        self._get_or_404(orden_estacion_id)
        return self._get_evidencia_or_404(self._repo.db, orden_estacion_id, evidencia_id)

    def eliminar_evidencia(
        self, orden_estacion_id: uuid.UUID, evidencia_id: uuid.UUID, usuario: CurrentUser
    ) -> None:
        """El objeto en S3 NO se borra (mismo trade-off aceptado que el resto de los
        adjuntos de Órdenes, ADR-042). Sin `orden`/default que renumerar (a diferencia de
        `eliminar_audio`): es una lista plana, borrar una fila no afecta a las demás."""
        db = self._repo.db
        self._get_or_404(orden_estacion_id)
        obj = self._get_evidencia_or_404(db, orden_estacion_id, evidencia_id)
        db.delete(obj)
        db.commit()

    # ── ADR-123: Formato de Horarios Reales (cualquier formato, "Capturar Reales") ──
    def formatos_reales(
        self, orden_estacion_id: uuid.UUID
    ) -> Sequence[OrdenEstacionFormatoRealRead]:
        self._get_or_404(orden_estacion_id)
        return [
            OrdenEstacionFormatoRealRead.model_validate(f)
            for f in self._repo.listar_formatos_reales(orden_estacion_id)
        ]

    def agregar_formato_real(
        self,
        orden_estacion_id: uuid.UUID,
        archivo: UploadFile,
        usuario: CurrentUser,
        almacenamiento: AlmacenamientoPort,
    ) -> OrdenEstacionFormatoRealRead:
        db = self._repo.db
        self._get_or_404(orden_estacion_id)

        contenido, nombre_sano, extension = leer_adjunto_libre(
            archivo, max_bytes=settings.s3_max_formato_real_bytes
        )
        clave = almacenamiento.subir(
            prefijo=f"orden_estacion/formatos_reales/{orden_estacion_id}/",
            nombre_archivo=f"{uuid4().hex}_{nombre_sano}",
            contenido=contenido,
            content_type=content_type_de_extension(extension),
        )
        obj = OrdenEstacionFormatoReal(
            orden_estacion_formato_real_id=uuid4(),
            orden_estacion_id=orden_estacion_id,
            ref=clave,
            nombre_archivo=nombre_sano,
        )
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return OrdenEstacionFormatoRealRead.model_validate(obj)

    def _get_formato_real_or_404(
        self, db: Session, orden_estacion_id: uuid.UUID, formato_real_id: uuid.UUID
    ) -> OrdenEstacionFormatoReal:
        obj = db.get(OrdenEstacionFormatoReal, formato_real_id)
        if obj is None or obj.orden_estacion_id != orden_estacion_id:
            raise NotFoundError(
                "Formato de horarios reales no encontrado para esta orden estación.",
                detalles={"orden_estacion_formato_real_id": str(formato_real_id)},
            )
        return obj

    def obtener_formato_real(
        self, orden_estacion_id: uuid.UUID, formato_real_id: uuid.UUID
    ) -> OrdenEstacionFormatoReal:
        """Fila cruda (no el schema `Read`): el router la usa para descargar de S3 con
        su `ref`/`nombre_archivo` reales."""
        self._get_or_404(orden_estacion_id)
        return self._get_formato_real_or_404(self._repo.db, orden_estacion_id, formato_real_id)

    def eliminar_formato_real(
        self, orden_estacion_id: uuid.UUID, formato_real_id: uuid.UUID, usuario: CurrentUser
    ) -> None:
        """El objeto en S3 NO se borra (mismo trade-off aceptado que el resto de los
        adjuntos de Órdenes, ADR-042). Lista plana: borrar una fila no afecta a las demás."""
        db = self._repo.db
        self._get_or_404(orden_estacion_id)
        obj = self._get_formato_real_or_404(db, orden_estacion_id, formato_real_id)
        db.delete(obj)
        db.commit()

    # ── ADR-146: Carga de Órdenes Reales Desde Layout (lista blanca, "Capturar Reales") ──
    def layout_reales(
        self, orden_estacion_id: uuid.UUID
    ) -> Sequence[OrdenEstacionLayoutRealRead]:
        self._get_or_404(orden_estacion_id)
        return [
            OrdenEstacionLayoutRealRead.model_validate(f)
            for f in self._repo.listar_layout_reales(orden_estacion_id)
        ]

    def agregar_layout_real(
        self,
        orden_estacion_id: uuid.UUID,
        archivo: UploadFile,
        usuario: CurrentUser,
        almacenamiento: AlmacenamientoPort,
    ) -> OrdenEstacionLayoutRealSubidoRead:
        db = self._repo.db
        oe = self._get_or_404(orden_estacion_id)

        contenido, nombre_sano, extension = leer_adjunto(
            archivo,
            max_bytes=settings.s3_max_layout_reales_bytes,
            extensiones_permitidas=EXTENSIONES_LAYOUT_REALES,
        )
        clave = almacenamiento.subir(
            prefijo=f"orden_estacion/layout_reales/{orden_estacion_id}/",
            nombre_archivo=f"{uuid4().hex}_{nombre_sano}",
            contenido=contenido,
            content_type=content_type_de_extension(extension),
        )
        obj = OrdenEstacionLayoutReal(
            orden_estacion_layout_real_id=uuid4(),
            orden_estacion_id=orden_estacion_id,
            ref=clave,
            nombre_archivo=nombre_sano,
        )
        db.add(obj)
        db.commit()
        db.refresh(obj)

        # ADR-147: solo el csv tiene un formato de layout definido para parsear —
        # xlsx/xls/txt se siguen guardando (arriba) pero sin intentar aplicar nada.
        aplicados: list[LayoutRealAplicadoRead] = []
        nuevos: list[LayoutRealNuevoRead] = []
        errores: list[LayoutRealErrorRead] = []
        if extension == "csv":
            estacion = db.get(Estacion, oe.estacion_id)
            dias = self._repo.listar_dias(orden_estacion_id)
            aplicados, nuevos, errores = _parsear_layout_reales_csv(
                contenido, dias, estacion.nombre_estacion if estacion else ""
            )

        return OrdenEstacionLayoutRealSubidoRead(
            archivo=OrdenEstacionLayoutRealRead.model_validate(obj),
            aplicados=aplicados,
            nuevos=nuevos,
            errores=errores,
        )

    def _get_layout_real_or_404(
        self, db: Session, orden_estacion_id: uuid.UUID, layout_real_id: uuid.UUID
    ) -> OrdenEstacionLayoutReal:
        obj = db.get(OrdenEstacionLayoutReal, layout_real_id)
        if obj is None or obj.orden_estacion_id != orden_estacion_id:
            raise NotFoundError(
                "Layout de reales no encontrado para esta orden estación.",
                detalles={"orden_estacion_layout_real_id": str(layout_real_id)},
            )
        return obj

    def obtener_layout_real(
        self, orden_estacion_id: uuid.UUID, layout_real_id: uuid.UUID
    ) -> OrdenEstacionLayoutReal:
        """Fila cruda (no el schema `Read`): el router la usa para descargar de S3 con
        su `ref`/`nombre_archivo` reales."""
        self._get_or_404(orden_estacion_id)
        return self._get_layout_real_or_404(self._repo.db, orden_estacion_id, layout_real_id)

    def eliminar_layout_real(
        self, orden_estacion_id: uuid.UUID, layout_real_id: uuid.UUID, usuario: CurrentUser
    ) -> None:
        """El objeto en S3 NO se borra (mismo trade-off aceptado que el resto de los
        adjuntos de Órdenes, ADR-042). Lista plana: borrar una fila no afecta a las demás."""
        db = self._repo.db
        self._get_or_404(orden_estacion_id)
        obj = self._get_layout_real_or_404(db, orden_estacion_id, layout_real_id)
        db.delete(obj)
        db.commit()

    # ── ADR-146: Formato de Horarios Reales Enviado al Cliente (lista negra + audio) ──
    def formatos_reales_cliente(
        self, orden_estacion_id: uuid.UUID
    ) -> Sequence[OrdenEstacionFormatoRealClienteRead]:
        self._get_or_404(orden_estacion_id)
        return [
            OrdenEstacionFormatoRealClienteRead.model_validate(f)
            for f in self._repo.listar_formatos_reales_cliente(orden_estacion_id)
        ]

    def agregar_formato_real_cliente(
        self,
        orden_estacion_id: uuid.UUID,
        archivo: UploadFile,
        usuario: CurrentUser,
        almacenamiento: AlmacenamientoPort,
    ) -> OrdenEstacionFormatoRealClienteRead:
        db = self._repo.db
        self._get_or_404(orden_estacion_id)

        contenido, nombre_sano, extension = leer_adjunto_libre(
            archivo,
            max_bytes=settings.s3_max_formato_real_cliente_bytes,
            extensiones_bloqueadas=EXTENSIONES_PELIGROSAS_O_AUDIO,
        )
        clave = almacenamiento.subir(
            prefijo=f"orden_estacion/formatos_reales_cliente/{orden_estacion_id}/",
            nombre_archivo=f"{uuid4().hex}_{nombre_sano}",
            contenido=contenido,
            content_type=content_type_de_extension(extension),
        )
        obj = OrdenEstacionFormatoRealCliente(
            orden_estacion_formato_real_cliente_id=uuid4(),
            orden_estacion_id=orden_estacion_id,
            ref=clave,
            nombre_archivo=nombre_sano,
        )
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return OrdenEstacionFormatoRealClienteRead.model_validate(obj)

    def _get_formato_real_cliente_or_404(
        self, db: Session, orden_estacion_id: uuid.UUID, formato_real_cliente_id: uuid.UUID
    ) -> OrdenEstacionFormatoRealCliente:
        obj = db.get(OrdenEstacionFormatoRealCliente, formato_real_cliente_id)
        if obj is None or obj.orden_estacion_id != orden_estacion_id:
            raise NotFoundError(
                "Formato de horarios reales para el cliente no encontrado para esta "
                "orden estación.",
                detalles={"orden_estacion_formato_real_cliente_id": str(formato_real_cliente_id)},
            )
        return obj

    def obtener_formato_real_cliente(
        self, orden_estacion_id: uuid.UUID, formato_real_cliente_id: uuid.UUID
    ) -> OrdenEstacionFormatoRealCliente:
        """Fila cruda (no el schema `Read`): el router la usa para descargar de S3 con
        su `ref`/`nombre_archivo` reales."""
        self._get_or_404(orden_estacion_id)
        return self._get_formato_real_cliente_or_404(
            self._repo.db, orden_estacion_id, formato_real_cliente_id
        )

    def eliminar_formato_real_cliente(
        self, orden_estacion_id: uuid.UUID, formato_real_cliente_id: uuid.UUID, usuario: CurrentUser
    ) -> None:
        """El objeto en S3 NO se borra (mismo trade-off aceptado que el resto de los
        adjuntos de Órdenes, ADR-042). Lista plana: borrar una fila no afecta a las demás."""
        db = self._repo.db
        self._get_or_404(orden_estacion_id)
        obj = self._get_formato_real_cliente_or_404(db, orden_estacion_id, formato_real_cliente_id)
        db.delete(obj)
        db.commit()

    # ── ADR-104: "Cancelar transmisión" de un día puntual ────────────────────────────
    def cancelar_dia(
        self,
        orden_estacion_id: uuid.UUID,
        dia_id: uuid.UUID,
        data: OrdenEstacionDiaCancelarIn,
        usuario: CurrentUser,
    ) -> OrdenEstacionRead:
        """En CUALQUIER momento (sin candado de `estatus`, decisión explícita del
        usuario). Reutiliza el mecanismo YA existente de Verificacion+Incidencia
        (`avanzar_reales`): crea una `Verificacion` con `spots_verificados=0` para este
        día — por eso un día que YA tiene Verificacion (cancelado antes, o ya pasó por el
        flujo normal 2.2→2.3) no se puede volver a cancelar
        (`uq_verificacion_orden_estacion_dia` lo impediría de todos modos). Genera una
        `Incidencia` tipo `spot_no_emitido` (spec: prevista para alta manual, hasta ahora
        sin ningún flujo que la generara) y recalcula los importes de la OE excluyendo
        este día — libera su cupo del balance de spots de la OC."""
        from app.modules.ordenes.incidencia import Incidencia, ResolucionIncidencia, TipoIncidencia
        from app.modules.ordenes.orden_cliente import OrdenCliente
        from app.modules.ordenes.verificacion import Verificacion

        db = self._repo.db
        obj = self._get_or_404(orden_estacion_id)
        dia = db.get(OrdenEstacionDia, dia_id)
        if dia is None or dia.orden_estacion_id != orden_estacion_id:
            raise NotFoundError(
                "Día no encontrado para esta orden estación.",
                detalles={"orden_estacion_dia_id": str(dia_id)},
            )
        if dia.cancelada:
            raise StateTransitionError(
                "Este día ya está cancelado.", detalles={"orden_estacion_dia_id": str(dia_id)}
            )
        ya_verificado = db.scalar(
            select(Verificacion.verificacion_id).where(
                Verificacion.orden_estacion_dia_id == dia_id
            )
        )
        if ya_verificado is not None:
            raise StateTransitionError(
                "Este día ya tiene una verificación registrada — no se puede cancelar.",
                detalles={"orden_estacion_dia_id": str(dia_id)},
            )

        oc = db.get(OrdenCliente, obj.orden_id)
        if oc is None:  # pragma: no cover — la FK de la OE lo garantiza
            raise DomainError("La OrdenCliente de esta orden estación no existe.")

        usuario_id = resolver_usuario_id(db, usuario.username)
        programado_efectivo = (
            dia.spots_programados if dia.spots_programados is not None else dia.spots_asignados
        )

        verificacion = Verificacion(
            verificacion_id=uuid4(),
            orden_estacion_dia_id=dia.orden_estacion_dia_id,
            spots_verificados=0,
            fecha_verificacion=date.today(),
            notas_verificacion=f"Transmisión cancelada: {data.motivo}",
            reconciliada=True,
            created_by=usuario_id,
        )
        db.add(verificacion)
        # Mismo motivo que `avanzar_reales`: sin `relationship()` entre Verificacion e
        # Incidencia, hace falta un flush explícito para que la FK de la Incidencia
        # encuentre la Verificacion ya insertada dentro de la misma transacción.
        db.flush()

        diferencia = 0 - programado_efectivo
        db.add(
            Incidencia(
                incidencia_id=uuid4(),
                verificacion_id=verificacion.verificacion_id,
                orden_estacion_id=obj.orden_estacion_id,
                tipo_incidencia=TipoIncidencia.SPOT_NO_EMITIDO.value,
                spots_ordenados=programado_efectivo,
                spots_ejecutados=0,
                diferencia_spots=diferencia,
                descripcion_incidencia=data.motivo,
                fecha_incidencia=dia.fecha_transmision,
                resolucion=ResolucionIncidencia.PENDIENTE.value,
                monto_ajuste=(Decimal(diferencia) * obj.precio_spot).quantize(CENTAVOS),
            )
        )

        dia.cancelada = True
        db.flush()

        nuevos = (
            db.scalar(
                select(func.coalesce(func.sum(OrdenEstacionDia.spots_asignados), 0)).where(
                    OrdenEstacionDia.orden_estacion_id == orden_estacion_id,
                    OrdenEstacionDia.cancelada == False,  # noqa: E712
                )
            )
            or 0
        )
        if obj.cantidad_spots_bonificables > nuevos:
            raise DomainError(
                "No se puede cancelar: los spots bonificables ya capturados exceden los "
                "spots restantes tras la cancelación. Ajusta los spots bonificables primero.",
                detalles={
                    "spots_restantes": nuevos,
                    "cantidad_spots_bonificables": obj.cantidad_spots_bonificables,
                },
            )

        # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): el % OIR se
        # calcula contra la tarifa de venta de ESTA MISMA OE, ya no contra
        # `oc.precio_unitario`.
        pct_oir = Decimal("0")
        if obj.precio_unitario_cliente > 0:
            pct_oir = (
                (obj.precio_unitario_cliente - obj.precio_spot)
                / obj.precio_unitario_cliente
                * Decimal(100)
            ).quantize(Decimal("0.1"))
        spots_facturables = nuevos - obj.cantidad_spots_bonificables
        importe_estacion = (Decimal(spots_facturables) * obj.precio_spot).quantize(CENTAVOS)
        importe_oir = (importe_estacion * pct_oir / Decimal(100)).quantize(CENTAVOS)
        iva_oir = (importe_oir * IVA_RATE).quantize(CENTAVOS)
        importe_emisora = importe_estacion - importe_oir
        iva_emisora = (importe_emisora * IVA_RATE).quantize(CENTAVOS)

        # Lado VENTA: cancelar un día también libera cupo del lado cliente.
        spots_facturables_cliente = nuevos - obj.cantidad_spots_bonificables_cliente
        subtotal_venta = (
            Decimal(spots_facturables_cliente) * obj.precio_unitario_cliente
        ).quantize(CENTAVOS)
        iva_venta = (subtotal_venta * IVA_RATE).quantize(CENTAVOS)
        total_venta = subtotal_venta + iva_venta

        obj.importe_estacion = importe_estacion
        obj.porcentaje_participacion_oir = pct_oir
        obj.importe_oir = importe_oir
        obj.iva_oir = iva_oir
        obj.total_oir = importe_oir + iva_oir
        obj.importe_emisora = importe_emisora
        obj.iva_emisora = iva_emisora
        obj.total_emisora = importe_emisora + iva_emisora
        obj.subtotal_venta = subtotal_venta
        obj.iva_venta = iva_venta
        obj.total_venta = total_venta

        from app.modules.ordenes.orden_cliente import recalcular_rollup_oc

        recalcular_rollup_oc(db, oc.orden_id)

        db.commit()
        db.refresh(obj)
        return self._to_read(obj)

    # ── ADR-102: tarifa sugerida del catálogo + auditoría condicional ────────────────
    def _tarifa_sugerida(
        self,
        db: Session,
        *,
        anunciante_id: uuid.UUID,
        estacion: Estacion,
        duracion_spot: str | None,
        producto_tarifa: str | None,
    ) -> TarifaPlaza | None:
        """Tarifa ACTIVA para (ANUNCIANTE + estación + duración + producto, ADR-177),
        o `None` si no hay ninguna capturada — en ese caso no hay nada contra qué
        comparar/auditar. ADR-169: `duracion_spot` puede venir `None` (producto sin
        duración real en el catálogo) — sin duración no hay nada que buscar."""
        if producto_tarifa is None or duracion_spot is None:
            return None
        tarifa_repo = TarifaRepository(db, TarifaPlaza)
        return tarifa_repo.existe_duplicado_activo(
            anunciante_id=anunciante_id,
            estacion_id=estacion.estacion_id,
            duracion_spot=duracion_spot,
            producto=producto_tarifa,
        )

    def _auditar_precio_spot_si_difiere(
        self,
        db: Session,
        *,
        orden_estacion_id: uuid.UUID,
        tarifa: TarifaPlaza | None,
        precio_spot: Decimal,
        precio_spot_anterior: Decimal | None,
        motivo: str | None,
        usuario: CurrentUser,
    ) -> None:
        """`precio_spot` sigue siendo de captura libre (Ventas) — a diferencia del
        parámetro sensible de `TarifaPlaza` (ADR-099, solo Admin), aquí NO hay candado de
        permiso. Se audita en `LogCambioParametro` solo cuando el valor final no coincide
        con la tarifa sugerida, exigiendo `motivo_cambio_tarifa` en ese caso — mismo
        criterio (sin `field_permissions`) que `OrdenClienteService.actualizar_comisiones`.

        ADR-162: `precio_spot_anterior` (el valor YA persistido antes de este `update`,
        `None` en `create`) evita re-pedir motivo y re-auditar en cada edición: si el
        precio no cambió respecto a lo ya guardado, la divergencia con el catálogo ya se
        auditó antes — no es un cambio nuevo."""
        if precio_spot_anterior is not None and precio_spot == precio_spot_anterior:
            return
        if tarifa is None or precio_spot == tarifa.tarifa_neta:
            return
        if not (motivo and motivo.strip()):
            raise DomainError(
                "Se requiere 'motivo_cambio_tarifa': el precio por spot no coincide con "
                "la tarifa sugerida del catálogo.",
                detalles={
                    "tarifa_sugerida": str(tarifa.tarifa_neta),
                    "precio_spot": str(precio_spot),
                },
            )
        audit.log_cambio_parametro(
            db=db,
            entidad=self.entidad,
            entidad_id=orden_estacion_id,
            campo="precio_spot",
            anterior=tarifa.tarifa_neta,
            nuevo=precio_spot,
            usuario=usuario,
            motivo=motivo,
        )

    # ── alta ──────────────────────────────────────────────────────────────────────
    def create(self, data: OrdenEstacionCreate, usuario: CurrentUser) -> OrdenEstacionRead:
        # Import diferido: evita el ciclo orden_cliente.py ↔ orden_estacion.py (mismo
        # patrón que `OrdenClienteService.cerrar`).
        from app.modules.ordenes.orden_cliente import EstatusOrden, OrdenCliente

        db = self._repo.db
        oc = db.get(OrdenCliente, data.orden_id)
        if oc is None:
            raise NotFoundError(
                "OrdenCliente no encontrada.", detalles={"orden_id": str(data.orden_id)}
            )
        if oc.estatus_orden not in (
            EstatusOrden.CAPTURADA.value,
            EstatusOrden.EN_TRANSMISION.value,
            # `en_verificacion` se alcanza automáticamente en cuanto la ÚLTIMA OE que
            # existe EN ESE MOMENTO cierra (avanzar_reales) — no cuando de verdad ya no
            # queda ningún spot de la OC por asignar. Si esa primera OE no agotó el
            # total_spots de la OC, hay que poder seguir agregando OE para lo que falta;
            # bloquearlo aquí dejaría spots comprados sin ninguna forma de asignarlos.
            # Sigue bloqueado desde `orden_cerrada` en adelante (facturada/cobrada/
            # cancelada): ahí sí es un estado asentado, no un efecto colateral de cuántas
            # OE se crearon antes.
            EstatusOrden.EN_VERIFICACION.value,
        ):
            raise StateTransitionError(
                "Solo se pueden asignar estaciones a una orden en 'capturada', "
                "'en_transmision' o 'en_verificacion'.",
                detalles={"estatus_orden": oc.estatus_orden},
            )
        estacion = db.get(Estacion, data.estacion_id)
        if estacion is None:
            raise NotFoundError("Estacion no encontrada.", detalles={"id": str(data.estacion_id)})

        refs_staging = {a.ref for a in data.audios}
        for dia in data.dias:
            if not (oc.fecha_inicio_campania <= dia.fecha_transmision <= oc.fecha_fin_campania):
                raise DomainError(
                    "Hay días fuera del rango de campaña de la orden.",
                    detalles={
                        "fecha": str(dia.fecha_transmision),
                        "campania": [str(oc.fecha_inicio_campania), str(oc.fecha_fin_campania)],
                    },
                )
            if dia.audio_staging_ref is not None and dia.audio_staging_ref not in refs_staging:
                raise DomainError(
                    "audio_staging_ref no corresponde a ninguno de los audios de esta solicitud.",
                    detalles={"audio_staging_ref": dia.audio_staging_ref},
                )

        # `hermanas_ids` se sigue necesitando para la letra del folio (más abajo), aunque
        # ya no para un tope de spots contra `oc.total_spots` (ver comentario de abajo).
        hermanas_ids = db.scalars(
            select(OrdenEstacion.orden_estacion_id).where(OrdenEstacion.orden_id == oc.orden_id)
        ).all()
        nuevos = sum(d.spots_asignados for d in data.dias)
        # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): `OrdenCliente.
        # total_spots` deja de ser un objetivo CAPTURADO contra el cual topar (ahora es un
        # rollup, ver `recalcular_rollup_oc` en orden_cliente.py) — ya no hay candado de
        # "excede el total de spots de la orden" que validar aquí.
        # ADR-068: los bonificables cuentan como asignados (spec: se transmiten igual) —
        # solo dejan de cobrarse, más abajo.
        if data.cantidad_spots_bonificables > nuevos:
            raise DomainError(
                "Los spots bonificables no pueden exceder los spots asignados de esta "
                "orden estación.",
                detalles={
                    "spots_asignados": nuevos,
                    "cantidad_spots_bonificables": data.cantidad_spots_bonificables,
                },
            )
        if data.cantidad_spots_bonificables_cliente > nuevos:
            raise DomainError(
                "Los spots bonificables al cliente no pueden exceder los spots "
                "asignados de esta orden estación.",
                detalles={
                    "spots_asignados": nuevos,
                    "cantidad_spots_bonificables_cliente": data.cantidad_spots_bonificables_cliente,
                },
            )

        # ADR-222: `precio_spot` (costo) no puede exceder la tarifa de venta de esta OE.
        _validar_costo_no_excede_venta(data.precio_spot, data.precio_unitario_cliente)

        # % de participación OIR: CALCULADO = (precio_unitario_cliente − precio_spot) /
        # precio_unitario_cliente × 100. Antes se calculaba contra `OrdenCliente.
        # precio_unitario` (una sola tarifa para toda la orden); ahora la tarifa de venta
        # es por estación, así que se calcula contra la de ESTA MISMA OE.
        pct_oir = Decimal("0")
        if data.precio_unitario_cliente > 0:
            pct_oir = (
                (data.precio_unitario_cliente - data.precio_spot)
                / data.precio_unitario_cliente
                * Decimal(100)
            ).quantize(Decimal("0.1"))

        spots_facturables = nuevos - data.cantidad_spots_bonificables
        importe_estacion = (Decimal(spots_facturables) * data.precio_spot).quantize(CENTAVOS)
        importe_oir = (importe_estacion * pct_oir / Decimal(100)).quantize(CENTAVOS)
        iva_oir = (importe_oir * IVA_RATE).quantize(CENTAVOS)
        importe_emisora = importe_estacion - importe_oir
        iva_emisora = (importe_emisora * IVA_RATE).quantize(CENTAVOS)

        # Lado VENTA (al cliente) — misma fórmula que `OrdenClienteService._calcular_montos`
        # tenía antes de este cambio, ahora por estación.
        spots_facturables_cliente = nuevos - data.cantidad_spots_bonificables_cliente
        subtotal_venta = (
            Decimal(spots_facturables_cliente) * data.precio_unitario_cliente
        ).quantize(CENTAVOS)
        iva_venta = (subtotal_venta * IVA_RATE).quantize(CENTAVOS)
        total_venta = subtotal_venta + iva_venta

        letra = chr(65 + len(hermanas_ids))
        # ADR-237 (petición del usuario): el folio de la OE siempre deriva del folio REAL
        # de su OC padre, que puede ser viejo (`OC-AAAA-####`, no se regenera) o nuevo
        # (`OS-AAAA-MM-######`) — por eso el prefijo se decide según cuál tenga, no se
        # asume siempre el nuevo.
        if oc.folio_orden.startswith("OS-"):
            folio = oc.folio_orden.replace("OS-", "OT-", 1) + letra
        else:
            folio = oc.folio_orden.replace("OC-", "OE-", 1) + letra

        # ADR-102: tarifa sugerida del catálogo para esta combinación — auditoría
        # condicional (sin candado de permiso) si `precio_spot` no coincide.
        orden_estacion_id = uuid4()
        tarifa = self._tarifa_sugerida(
            db,
            anunciante_id=oc.anunciante_id,
            estacion=estacion,
            duracion_spot=data.duracion_spot,
            producto_tarifa=data.producto_tarifa,
        )
        self._auditar_precio_spot_si_difiere(
            db,
            orden_estacion_id=orden_estacion_id,
            tarifa=tarifa,
            precio_spot=data.precio_spot,
            precio_spot_anterior=None,
            motivo=data.motivo_cambio_tarifa,
            usuario=usuario,
        )

        obj = OrdenEstacion(
            orden_estacion_id=orden_estacion_id,
            folio_orden_estacion=folio,
            orden_id=oc.orden_id,
            contrato_id=oc.contrato_id,
            anunciante_id=oc.anunciante_id,
            vendedor_id=oc.vendedor_principal_id,
            agencia_id=oc.agencia_id,
            categoria_id=oc.categoria_id,
            producto=oc.producto,
            producto_tarifa=data.producto_tarifa,
            estacion_id=estacion.estacion_id,
            plaza_id=estacion.plaza_id,
            duracion_spot=data.duracion_spot,
            precio_spot=data.precio_spot,
            cantidad_spots_bonificables=data.cantidad_spots_bonificables,
            importe_estacion=importe_estacion,
            precio_unitario_cliente=data.precio_unitario_cliente,
            cantidad_spots_bonificables_cliente=data.cantidad_spots_bonificables_cliente,
            subtotal_venta=subtotal_venta,
            iva_venta=iva_venta,
            total_venta=total_venta,
            porcentaje_participacion_oir=pct_oir,
            importe_oir=importe_oir,
            iva_oir=iva_oir,
            total_oir=importe_oir + iva_oir,
            importe_emisora=importe_emisora,
            iva_emisora=iva_emisora,
            total_emisora=importe_emisora + iva_emisora,
            estatus=EstatusOrdenEstacion.ASIGNADA.value,
            observaciones_estacion=data.observaciones_estacion,
            reporte_programados_ref=data.reporte_programados_ref,
            created_by=resolver_usuario_id(db, usuario.username),
        )
        db.add(obj)

        # ADR-109: material a transmitir sembrado durante la captura (ya subido a S3
        # vía /material-staging, antes de que esta OE existiera) — se crean las filas
        # reales en el mismo orden en que llegaron (el primero = orden=0 = default).
        # Se crean ANTES que los días (ADR-111) para poder resolver
        # `audio_staging_ref` → `orden_estacion_audio_id` real al armar cada día.
        ref_a_audio_id: dict[str, uuid.UUID] = {}
        for indice, audio in enumerate(data.audios):
            audio_id = uuid4()
            ref_a_audio_id[audio.ref] = audio_id
            db.add(
                OrdenEstacionAudio(
                    orden_estacion_audio_id=audio_id,
                    orden_estacion_id=obj.orden_estacion_id,
                    ref=audio.ref,
                    nombre_archivo=audio.nombre_archivo,
                    orden=indice,
                )
            )
        # `flush()` explícito: sin `relationship()` declarada entre ambos modelos, el
        # unit-of-work no garantiza que el INSERT de `orden_estacion_audio` preceda al
        # de `orden_estacion_dia` (que la referencia por FK) dentro del mismo flush.
        db.flush()

        for dia in data.dias:
            db.add(
                OrdenEstacionDia(
                    orden_estacion_dia_id=uuid4(),
                    orden_estacion_id=obj.orden_estacion_id,
                    fecha_transmision=dia.fecha_transmision,
                    hora_inicio=dia.hora_inicio,
                    hora_fin=dia.hora_fin,
                    spots_solicitados=(
                        dia.spots_solicitados
                        if dia.spots_solicitados is not None
                        else dia.spots_asignados
                    ),
                    spots_asignados=dia.spots_asignados,
                    orden_estacion_audio_id=(
                        ref_a_audio_id.get(dia.audio_staging_ref)
                        if dia.audio_staging_ref
                        else None
                    ),
                )
            )
        if oc.estatus_orden == EstatusOrden.CAPTURADA.value:
            oc.estatus_orden = EstatusOrden.EN_TRANSMISION.value

        # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): `OrdenCliente`
        # ya no captura tarifa/spots — se recalcula como rollup de sus OE no canceladas.
        from app.modules.ordenes.orden_cliente import recalcular_rollup_oc

        recalcular_rollup_oc(db, oc.orden_id)

        db.commit()
        db.refresh(obj)
        return self._to_read(obj)

    # ── edición (corrección de errores de captura, antes de transmitir) ────────────
    def update(
        self, orden_estacion_id: uuid.UUID, data: OrdenEstacionUpdate, usuario: CurrentUser
    ) -> OrdenEstacionRead:
        """Revalida TODO lo que ya valida `create()` (días dentro de la campaña, balance
        de spots de la OC) y recalcula % OIR e importes — en la práctica es lo mismo que
        un alta nueva, porque hasta 'asignada' la OE no ha dejado ningún rastro fuera de
        sí misma. 409 si ya está en `FROZEN_STATES_OE`."""
        from app.modules.ordenes.orden_cliente import OrdenCliente

        db = self._repo.db
        obj = self._get_or_404(orden_estacion_id)
        if obj.estatus in FROZEN_STATES_OE:
            raise StateTransitionError(
                f"No se puede editar una orden estación en estado '{obj.estatus}'.",
                detalles={"estatus": obj.estatus},
            )
        oc = db.get(OrdenCliente, obj.orden_id)
        if oc is None:  # pragma: no cover — la FK de la OE lo garantiza
            raise DomainError("La OrdenCliente de esta orden estación no existe.")

        campos = data.model_fields_set
        precio_spot = data.precio_spot if "precio_spot" in campos else obj.precio_spot

        dias_nuevos = data.dias if "dias" in campos else None
        # ADR-104: un día cancelado tiene una Verificacion/Incidencia enganchada — no se
        # puede borrar/recrear (violaría la FK). El reemplazo completo de `dias` de abajo
        # los deja INTACTOS: se filtran tanto de lo que se borra como de lo que llega en
        # el payload (el frontend puede seguir mandándolos de vuelta sin que se dupliquen).
        # ADR-130 (corrige un bug real): la llave era solo `fecha_transmision` — con 2+
        # spots de la MISMA fecha (ADR-127, distintos `hora_inicio`), cancelar UNO solo
        # filtraba TODOS los de esa fecha del payload entrante, y el DELETE de abajo (que
        # sí borra por fila, `cancelada == False`) se los llevaba sin que el INSERT los
        # recreara — "cancelar un spot" borraba de facto los demás spots del mismo día.
        # `(fecha, hora_inicio)` es la llave real de cada fila (mismo criterio que
        # `uq_orden_estacion_dia_oe_fecha_hora`).
        horarios_cancelados = {
            (d.fecha_transmision, d.hora_inicio)
            for d in self._repo.listar_dias(obj.orden_estacion_id)
            if d.cancelada
        }
        if dias_nuevos is not None:
            dias_nuevos = [
                d
                for d in dias_nuevos
                if (d.fecha_transmision, d.hora_inicio) not in horarios_cancelados
            ]
            for dia in dias_nuevos:
                if not (oc.fecha_inicio_campania <= dia.fecha_transmision <= oc.fecha_fin_campania):
                    raise DomainError(
                        "Hay días fuera del rango de campaña de la orden.",
                        detalles={
                            "fecha": str(dia.fecha_transmision),
                            "campania": [str(oc.fecha_inicio_campania), str(oc.fecha_fin_campania)],
                        },
                    )
                # ADR-133: valida que el audio referenciado sea de ESTA OE antes de tocar
                # la base — mismo candado que `asignar_audio_dia` (404 si no).
                if dia.orden_estacion_audio_id is not None:
                    self._get_audio_or_404(db, obj.orden_estacion_id, dia.orden_estacion_audio_id)
            nuevos = sum(d.spots_asignados for d in dias_nuevos)
        else:
            nuevos = (
                db.scalar(
                    select(func.coalesce(func.sum(OrdenEstacionDia.spots_asignados), 0)).where(
                        OrdenEstacionDia.orden_estacion_id == obj.orden_estacion_id,
                        # ADR-104: un día cancelado ya no cuenta para los importes de
                        # esta misma OE.
                        OrdenEstacionDia.cancelada == False,  # noqa: E712
                    )
                )
                or 0
            )

        # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): ya no hay
        # tope de spots contra `oc.total_spots` (ahora es un rollup) — ver mismo cambio
        # en `create()`.

        cantidad_spots_bonificables = (
            data.cantidad_spots_bonificables
            if "cantidad_spots_bonificables" in campos
            else obj.cantidad_spots_bonificables
        )
        if cantidad_spots_bonificables > nuevos:
            raise DomainError(
                "Los spots bonificables no pueden exceder los spots asignados de esta "
                "orden estación.",
                detalles={
                    "spots_asignados": nuevos,
                    "cantidad_spots_bonificables": cantidad_spots_bonificables,
                },
            )

        precio_unitario_cliente = (
            data.precio_unitario_cliente
            if "precio_unitario_cliente" in campos
            else obj.precio_unitario_cliente
        )
        cantidad_spots_bonificables_cliente = (
            data.cantidad_spots_bonificables_cliente
            if "cantidad_spots_bonificables_cliente" in campos
            else obj.cantidad_spots_bonificables_cliente
        )
        if cantidad_spots_bonificables_cliente > nuevos:
            raise DomainError(
                "Los spots bonificables al cliente no pueden exceder los spots "
                "asignados de esta orden estación.",
                detalles={
                    "spots_asignados": nuevos,
                    "cantidad_spots_bonificables_cliente": cantidad_spots_bonificables_cliente,
                },
            )

        # ADR-222: idem alta — `precio_spot` (costo) no puede exceder la tarifa de venta
        # de esta misma OE.
        _validar_costo_no_excede_venta(precio_spot, precio_unitario_cliente)

        pct_oir = Decimal("0")
        if precio_unitario_cliente > 0:
            pct_oir = (
                (precio_unitario_cliente - precio_spot) / precio_unitario_cliente * Decimal(100)
            ).quantize(Decimal("0.1"))
        spots_facturables = nuevos - cantidad_spots_bonificables
        importe_estacion = (Decimal(spots_facturables) * precio_spot).quantize(CENTAVOS)
        importe_oir = (importe_estacion * pct_oir / Decimal(100)).quantize(CENTAVOS)
        iva_oir = (importe_oir * IVA_RATE).quantize(CENTAVOS)
        importe_emisora = importe_estacion - importe_oir
        iva_emisora = (importe_emisora * IVA_RATE).quantize(CENTAVOS)

        spots_facturables_cliente = nuevos - cantidad_spots_bonificables_cliente
        subtotal_venta = (
            Decimal(spots_facturables_cliente) * precio_unitario_cliente
        ).quantize(CENTAVOS)
        iva_venta = (subtotal_venta * IVA_RATE).quantize(CENTAVOS)
        total_venta = subtotal_venta + iva_venta

        # ADR-102: tarifa sugerida del catálogo — auditoría condicional (sin candado de
        # permiso) si el `precio_spot` efectivo no coincide. ADR-162: se le pasa también
        # el `precio_spot` YA persistido (antes de sobrescribirlo abajo) para no volver a
        # pedir motivo/auditar si no cambió desde el último guardado.
        producto_tarifa = (
            data.producto_tarifa if "producto_tarifa" in campos else obj.producto_tarifa
        )
        duracion_spot = data.duracion_spot if "duracion_spot" in campos else obj.duracion_spot
        estacion = db.get(Estacion, obj.estacion_id)
        tarifa = self._tarifa_sugerida(
            db,
            anunciante_id=obj.anunciante_id,
            estacion=estacion,
            duracion_spot=duracion_spot,
            producto_tarifa=producto_tarifa,
        )
        self._auditar_precio_spot_si_difiere(
            db,
            orden_estacion_id=obj.orden_estacion_id,
            tarifa=tarifa,
            precio_spot=precio_spot,
            precio_spot_anterior=obj.precio_spot,
            motivo=data.motivo_cambio_tarifa,
            usuario=usuario,
        )

        obj.producto_tarifa = producto_tarifa
        obj.duracion_spot = duracion_spot
        obj.precio_spot = precio_spot
        obj.cantidad_spots_bonificables = cantidad_spots_bonificables
        obj.importe_estacion = importe_estacion
        obj.precio_unitario_cliente = precio_unitario_cliente
        obj.cantidad_spots_bonificables_cliente = cantidad_spots_bonificables_cliente
        obj.subtotal_venta = subtotal_venta
        obj.iva_venta = iva_venta
        obj.total_venta = total_venta
        obj.porcentaje_participacion_oir = pct_oir
        obj.importe_oir = importe_oir
        obj.iva_oir = iva_oir
        obj.total_oir = importe_oir + iva_oir
        obj.importe_emisora = importe_emisora
        obj.iva_emisora = iva_emisora
        obj.total_emisora = importe_emisora + iva_emisora
        if "observaciones_estacion" in campos:
            obj.observaciones_estacion = data.observaciones_estacion
        if "reporte_programados_ref" in campos:
            obj.reporte_programados_ref = data.reporte_programados_ref

        if dias_nuevos is not None:
            # Reemplazo completo (mismo criterio que el combo de días al dar de alta):
            # más simple y menos propenso a error que un diff campo por campo contra lo
            # que ya existía, y a estas alturas (antes de transmitir) no hay nada que
            # referencie un `orden_estacion_dia_id` en particular todavía — EXCEPTO los
            # días ya CANCELADOS (ADR-104), que sí tienen una Verificacion enganchada y
            # se excluyen tanto del borrado como de la inserción (ver arriba).
            db.execute(
                delete(OrdenEstacionDia).where(
                    OrdenEstacionDia.orden_estacion_id == obj.orden_estacion_id,
                    OrdenEstacionDia.cancelada == False,  # noqa: E712
                )
            )
            for dia in dias_nuevos:
                db.add(
                    OrdenEstacionDia(
                        orden_estacion_dia_id=uuid4(),
                        orden_estacion_id=obj.orden_estacion_id,
                        fecha_transmision=dia.fecha_transmision,
                        hora_inicio=dia.hora_inicio,
                        hora_fin=dia.hora_fin,
                        spots_solicitados=(
                            dia.spots_solicitados
                            if dia.spots_solicitados is not None
                            else dia.spots_asignados
                        ),
                        spots_asignados=dia.spots_asignados,
                        orden_estacion_audio_id=dia.orden_estacion_audio_id,
                    )
                )

        from app.modules.ordenes.orden_cliente import recalcular_rollup_oc

        recalcular_rollup_oc(db, oc.orden_id)

        db.commit()
        db.refresh(obj)
        return self._to_read(obj)

    # ── 2.1 → 2.2 ─────────────────────────────────────────────────────────────────
    def avanzar_programados(
        self, orden_estacion_id: uuid.UUID, input_: OrdenEstacionProgramadosIn, usuario: CurrentUser
    ) -> OrdenEstacionRead:
        obj = self._get_or_404(orden_estacion_id)
        if obj.estatus != EstatusOrdenEstacion.ASIGNADA.value:
            raise StateTransitionError(
                "Solo se puede avanzar a programados desde 'asignada'.",
                detalles={"estatus": obj.estatus},
            )
        db = self._repo.db
        overrides = {d.orden_estacion_dia_id: d.spots_programados for d in input_.dias}
        dias = self._repo.listar_dias(orden_estacion_id)
        for dia in dias:
            dia.spots_programados = overrides.get(dia.orden_estacion_dia_id, dia.spots_asignados)
        obj.reporte_programados_ref = input_.reporte_programados_ref
        obj.estatus = EstatusOrdenEstacion.EN_TRANSMISION.value
        db.commit()
        db.refresh(obj)
        return self._to_read(obj)

    # ── 2.2 → 2.3 (genera Verificacion + Incidencia automática) ────────────────────
    def avanzar_reales(
        self, orden_estacion_id: uuid.UUID, input_: OrdenEstacionRealesIn, usuario: CurrentUser
    ) -> OrdenEstacionRead:
        # Imports diferidos: evitan los ciclos orden_estacion.py ↔ verificacion.py /
        # incidencia.py / orden_cliente.py (mismo patrón que `OrdenClienteService.cerrar`).
        from app.modules.ordenes.incidencia import Incidencia, ResolucionIncidencia, TipoIncidencia
        from app.modules.ordenes.orden_cliente import FROZEN_STATES_OC, EstatusOrden, OrdenCliente
        from app.modules.ordenes.verificacion import Verificacion

        obj = self._get_or_404(orden_estacion_id)
        db = self._repo.db
        oc = db.get(OrdenCliente, obj.orden_id)
        if oc is None:
            raise NotFoundError(
                "OrdenCliente no encontrada.", detalles={"orden_id": str(obj.orden_id)}
            )
        # ADR-121: "Capturar Programados" (2.2) ya no es un paso manual obligatorio — los
        # datos que capturaba (spots_programados, reporte del afiliado) ya se capturan
        # desde el alta/edición de la OE. Reales ahora se puede avanzar directo desde
        # 'asignada' (flujo nuevo) — 'en_transmision' se conserva como precondición válida
        # por compatibilidad con cualquier OE que sí haya pasado por el endpoint manual
        # de siempre (`avanzar_programados`, que sigue existiendo sin cambios).
        #
        # Pendientes 1812 (petición del usuario, 2026-12-23): 'cerrada' deja de ser
        # terminal — mientras la OrdenCliente padre NO esté cerrada (`FROZEN_STATES_OC`,
        # el mismo corte que ya usa el resto del módulo para congelar edición), se puede
        # volver a entrar a "Capturar Reales" y reavanzar: el bucle de abajo ACTUALIZA la
        # Verificacion/Incidencia que ya existía por día en vez de insertar una segunda
        # (violaría `uq_verificacion_orden_estacion_dia`). Resuelve el hueco anotado en el
        # docstring de `verificacion.py` ("¿se permite editar una Verificacion ya usada
        # para cerrar una OE?"): sí, mientras la orden siga abierta.
        if obj.estatus == EstatusOrdenEstacion.CERRADA.value:
            if oc.estatus_orden in FROZEN_STATES_OC:
                raise StateTransitionError(
                    "La orden ya está cerrada; ya no se puede editar la captura de "
                    "Reales de esta estación.",
                    detalles={"estatus_orden": oc.estatus_orden},
                )
        elif obj.estatus not in (
            EstatusOrdenEstacion.ASIGNADA.value,
            EstatusOrdenEstacion.EN_TRANSMISION.value,
        ):
            raise StateTransitionError(
                "Solo se puede avanzar a reales desde 'asignada' o 'en_transmision'.",
                detalles={"estatus": obj.estatus},
            )
        overrides = {d.orden_estacion_dia_id: d.spots_verificados for d in input_.dias}
        # Pendientes 1812 (petición del usuario, 2026-12-21): "Versión del material" —
        # valida que cada audio real referenciado pertenezca a esta misma OE (mismo
        # criterio que `asignar_audio_dia`), ANTES de crear ninguna Verificacion.
        material_real = {
            d.orden_estacion_dia_id: d.orden_estacion_audio_id_real
            for d in input_.dias
            if d.orden_estacion_audio_id_real is not None
        }
        for audio_id in material_real.values():
            self._get_audio_or_404(db, orden_estacion_id, audio_id)
        dias = list(self._repo.listar_dias(orden_estacion_id))
        usuario_id = resolver_usuario_id(db, usuario.username)
        hoy = date.today()

        # Pendientes 1812 (petición del usuario, 2026-12-23): mover de fecha y/o de
        # horario un día YA programado — solo aplica a días EXISTENTES (`dias` todavía
        # no trae los `dias_nuevos`, que no tienen valor "anterior" de qué auditar). Se
        # valida el rango de campaña (solo aplica a la fecha) igual que cualquier fecha
        # de la orden, y cada cambio deja su propio rastro en `LogCambioParametro`
        # (mismo mecanismo que `precio_spot`). El choque contra
        # `uq_orden_estacion_dia_oe_fecha_hora` se valida con la combinación FINAL
        # (fecha nueva si cambió, si no la que ya tenía + horario nuevo si cambió, si no
        # el que ya tenía) — moverlos junto en la misma captura es válido aunque cada
        # uno por separado chocara con el otro.
        fecha_real = {
            d.orden_estacion_dia_id: d.fecha_transmision_real
            for d in input_.dias
            if d.fecha_transmision_real is not None
        }
        hora_real = {
            d.orden_estacion_dia_id: d.hora_transmision_real
            for d in input_.dias
            if d.hora_transmision_real is not None
        }
        if fecha_real or hora_real:
            for dia in dias:
                nueva_fecha = fecha_real.get(dia.orden_estacion_dia_id, dia.fecha_transmision)
                nueva_hora = hora_real.get(dia.orden_estacion_dia_id, dia.hora_inicio)
                if nueva_fecha == dia.fecha_transmision and nueva_hora == dia.hora_inicio:
                    continue
                if not (
                    oc.fecha_inicio_campania <= nueva_fecha <= oc.fecha_fin_campania
                ):
                    raise DomainError(
                        "La nueva fecha de un día capturado en Reales cae fuera del "
                        "rango de campaña de la orden.",
                        detalles={
                            "fecha": str(nueva_fecha),
                            "campania": [
                                str(oc.fecha_inicio_campania),
                                str(oc.fecha_fin_campania),
                            ],
                        },
                    )
                # Mover un día a una fecha+horario que YA ocupa otro día de esta misma
                # OE violaría `uq_orden_estacion_dia_oe_fecha_hora` — antes tronaba como
                # IntegrityError/500 sin validar primero (mismo criterio que ya usa el
                # bloque de `dias_nuevos`, "ya_existe", unas líneas abajo).
                choque = db.scalar(
                    select(OrdenEstacionDia).where(
                        OrdenEstacionDia.orden_estacion_id == orden_estacion_id,
                        OrdenEstacionDia.orden_estacion_dia_id != dia.orden_estacion_dia_id,
                        OrdenEstacionDia.fecha_transmision == nueva_fecha,
                        OrdenEstacionDia.hora_inicio == nueva_hora,
                    )
                )
                if choque is not None:
                    raise DomainError(
                        "Ya existe otro día en esta orden con esa fecha y horario — "
                        "elige otra fecha u horario.",
                        detalles={"fecha": str(nueva_fecha), "hora": str(nueva_hora)},
                    )
                if nueva_fecha != dia.fecha_transmision:
                    audit.log_cambio_parametro(
                        db=db,
                        entidad=self.entidad,
                        entidad_id=orden_estacion_id,
                        campo="fecha_transmision_real",
                        anterior=dia.fecha_transmision,
                        nuevo=nueva_fecha,
                        usuario=usuario,
                    )
                    dia.fecha_transmision = nueva_fecha
                if nueva_hora != dia.hora_inicio:
                    audit.log_cambio_parametro(
                        db=db,
                        entidad=self.entidad,
                        entidad_id=orden_estacion_id,
                        campo="hora_transmision_real",
                        anterior=dia.hora_inicio,
                        nuevo=nueva_hora,
                        usuario=usuario,
                    )
                    # ADR-196: "Capturar Reales" trata cada renglón como UN solo punto en
                    # el tiempo (ya no un rango) — mover el horario mueve ambos extremos
                    # al mismo valor, igual que ya asume el override local del frontend
                    # (`hora_inicio`/`hora_termino` iguales al editar esta misma fila).
                    dia.hora_inicio = nueva_hora
                    dia.hora_fin = nueva_hora

        # ADR-149/ADR-174b: crea primero los días NUEVOS del layout (si los hay) — ANTES
        # del bucle de abajo, para que ESE MISMO bucle (que genera Verificacion/
        # Incidencia) los trate exactamente igual que cualquier día ya asignado. Se
        # agrega su propio `spots` a `overrides`; ADR-174b (reemplaza el criterio de
        # ADR-149): `spots_programados` se fija explícitamente en 0 (nada estaba
        # programado para este registro extra) en vez de dejarlo `None` — el bucle de
        # abajo calcula `programado_efectivo = spots_programados` = 0, así que
        # `diferencia = verificado(spots) - 0 = spots` SIEMPRE genera su `Incidencia` de
        # excedente/bonificación (confirmado con el usuario), sin ningún caso especial.
        if input_.dias_nuevos:
            for dia_nuevo in input_.dias_nuevos:
                if not (
                    oc.fecha_inicio_campania
                    <= dia_nuevo.fecha_transmision
                    <= oc.fecha_fin_campania
                ):
                    raise DomainError(
                        "Hay días nuevos del layout fuera del rango de campaña de la orden.",
                        detalles={
                            "fecha": str(dia_nuevo.fecha_transmision),
                            "campania": [
                                str(oc.fecha_inicio_campania),
                                str(oc.fecha_fin_campania),
                            ],
                        },
                    )
                ya_existe = db.scalar(
                    select(OrdenEstacionDia).where(
                        OrdenEstacionDia.orden_estacion_id == orden_estacion_id,
                        OrdenEstacionDia.fecha_transmision == dia_nuevo.fecha_transmision,
                        OrdenEstacionDia.hora_inicio == dia_nuevo.hora_inicio,
                    )
                )
                if ya_existe is not None:
                    raise DomainError(
                        "Ya existe un día con esa fecha y hora en esta orden — no se "
                        "puede crear como nuevo.",
                        detalles={
                            "fecha": str(dia_nuevo.fecha_transmision),
                            "hora": str(dia_nuevo.hora_inicio),
                        },
                    )

            # Tarifa de Cliente por Estación (petición del usuario, 2026-12-21): este
            # candado comparaba contra `OrdenCliente.total_spots` como presupuesto
            # CAPTURADO de la orden completa (ADR-253) — ese presupuesto ya no existe
            # (ahora `total_spots` es un rollup de lo que de verdad se asignó, no un
            # tope independiente contra qué comparar), así que se retira junto con los
            # otros candados equivalentes de `create()`/`update()`.

            for dia_nuevo in input_.dias_nuevos:
                creado = OrdenEstacionDia(
                    orden_estacion_dia_id=uuid4(),
                    orden_estacion_id=orden_estacion_id,
                    fecha_transmision=dia_nuevo.fecha_transmision,
                    hora_inicio=dia_nuevo.hora_inicio,
                    hora_fin=dia_nuevo.hora_inicio,
                    spots_solicitados=dia_nuevo.spots,
                    spots_asignados=dia_nuevo.spots,
                    spots_programados=0,
                )
                db.add(creado)
                db.flush()
                overrides[creado.orden_estacion_dia_id] = dia_nuevo.spots
                dias.append(creado)

        # Pendientes 1812 (petición del usuario, 2026-12-23): reabrir una OE 'cerrada'
        # vuelve a pasar por este mismo bucle — se cargan de una sola vez las
        # Verificacion que ya existan por día para ACTUALIZARLAS en vez de insertar una
        # segunda (violaría `uq_verificacion_orden_estacion_dia`).
        dia_ids_activos = [d.orden_estacion_dia_id for d in dias if not d.cancelada]
        verificaciones_existentes = {
            v.orden_estacion_dia_id: v
            for v in db.scalars(
                select(Verificacion).where(Verificacion.orden_estacion_dia_id.in_(dia_ids_activos))
            )
        }

        for dia in dias:
            # ADR-104: un día cancelado ya tiene su propia Verificacion (creada al
            # cancelar) — `uq_verificacion_orden_estacion_dia` rechazaría una segunda.
            if dia.cancelada:
                continue
            programado_efectivo = (
                dia.spots_programados if dia.spots_programados is not None else dia.spots_asignados
            )
            verificado = overrides.get(dia.orden_estacion_dia_id, programado_efectivo)
            verificacion_existente = verificaciones_existentes.get(dia.orden_estacion_dia_id)

            # Pendientes 1812 (petición del usuario, 2026-12-23): "Diferencia en
            # material" ya se mostraba en el frontend (comparando contra lo
            # programado) — aquí queda su rastro en la bitácora, mismo mecanismo que
            # `fecha_transmision_real` arriba. Solo se audita cuando de verdad cambia
            # (un día sin `material_real` capturado se asume igual al programado, no
            # es un "cambio"). Al reabrir, el "anterior" es la última VERSIÓN REAL ya
            # capturada (si hay una) — no el programado, que ya quedó atrás en la
            # primera captura.
            material_base = (
                verificacion_existente.orden_estacion_audio_id_real
                if verificacion_existente is not None
                and verificacion_existente.orden_estacion_audio_id_real is not None
                else dia.orden_estacion_audio_id
            )
            material_nuevo = material_real.get(dia.orden_estacion_dia_id)
            if material_nuevo is not None and material_nuevo != (material_base or None):
                audio_anterior = (
                    db.get(OrdenEstacionAudio, material_base) if material_base else None
                )
                audio_nuevo = db.get(OrdenEstacionAudio, material_nuevo)
                anterior_nombre = (
                    audio_anterior.nombre_archivo if audio_anterior else "— Sin material —"
                )
                audit.log_cambio_parametro(
                    db=db,
                    entidad=self.entidad,
                    entidad_id=orden_estacion_id,
                    campo="material_transmitido_real",
                    anterior=anterior_nombre,
                    nuevo=audio_nuevo.nombre_archivo if audio_nuevo else "—",
                    usuario=usuario,
                )

            notas_dia = input_.notas_transmision if dia.orden_estacion_dia_id in overrides else None
            if verificacion_existente is not None:
                verificacion_existente.spots_verificados = verificado
                verificacion_existente.fecha_verificacion = hoy
                verificacion_existente.notas_verificacion = notas_dia
                verificacion_existente.orden_estacion_audio_id_real = material_real.get(
                    dia.orden_estacion_dia_id
                )
                verificacion = verificacion_existente
            else:
                verificacion = Verificacion(
                    verificacion_id=uuid4(),
                    orden_estacion_dia_id=dia.orden_estacion_dia_id,
                    spots_verificados=verificado,
                    fecha_verificacion=hoy,
                    notas_verificacion=notas_dia,
                    reconciliada=True,
                    orden_estacion_audio_id_real=material_real.get(dia.orden_estacion_dia_id),
                    created_by=usuario_id,
                )
                db.add(verificacion)
            # Sin `relationship()` entre Verificacion e Incidencia (este módulo no las usa),
            # el unit-of-work de SQLAlchemy no conoce la dependencia entre ambas tablas y
            # puede intentar insertar la Incidencia ANTES que su Verificacion en el mismo
            # flush → viola fk_incidencia_verificacion. flush() fuerza el INSERT de
            # Verificacion primero, dentro de la misma transacción (no hace commit).
            db.flush()

            diferencia = verificado - programado_efectivo
            incidencia_existente = (
                db.scalar(
                    select(Incidencia).where(
                        Incidencia.verificacion_id == verificacion.verificacion_id
                    )
                )
                if verificacion_existente is not None
                else None
            )
            if diferencia == 0:
                # Ya no hay diferencia que justifique una Incidencia (p.ej. se corrigió
                # el spots_verificados al reabrir) — se quita la que había quedado.
                if incidencia_existente is not None:
                    db.delete(incidencia_existente)
                continue
            if incidencia_existente is not None:
                # `resolucion` NO se toca: si CxC/CxP ya la resolvió, esa resolución se
                # conserva aunque cambien los números de spots al reabrir.
                incidencia_existente.tipo_incidencia = (
                    TipoIncidencia.FALTANTE.value
                    if diferencia < 0
                    else TipoIncidencia.EXCEDENTE.value
                )
                incidencia_existente.spots_ordenados = programado_efectivo
                incidencia_existente.spots_ejecutados = verificado
                incidencia_existente.diferencia_spots = diferencia
                incidencia_existente.descripcion_incidencia = input_.notas_transmision
                incidencia_existente.fecha_incidencia = dia.fecha_transmision
                incidencia_existente.monto_ajuste = (
                    Decimal(diferencia) * obj.precio_spot
                ).quantize(CENTAVOS)
            else:
                db.add(
                    Incidencia(
                        incidencia_id=uuid4(),
                        verificacion_id=verificacion.verificacion_id,
                        orden_estacion_id=obj.orden_estacion_id,
                        tipo_incidencia=(
                            TipoIncidencia.FALTANTE.value
                            if diferencia < 0
                            else TipoIncidencia.EXCEDENTE.value
                        ),
                        spots_ordenados=programado_efectivo,
                        spots_ejecutados=verificado,
                        diferencia_spots=diferencia,
                        descripcion_incidencia=input_.notas_transmision,
                        fecha_incidencia=dia.fecha_transmision,
                        resolucion=ResolucionIncidencia.PENDIENTE.value,
                        monto_ajuste=(Decimal(diferencia) * obj.precio_spot).quantize(CENTAVOS),
                    )
                )

        obj.notas_transmision = input_.notas_transmision
        obj.reporte_reales_ref = input_.reporte_reales_ref
        obj.estatus = EstatusOrdenEstacion.CERRADA.value

        hermanas = db.scalars(
            select(OrdenEstacion).where(OrdenEstacion.orden_id == obj.orden_id)
        ).all()
        if all(
            h.estatus == EstatusOrdenEstacion.CERRADA.value
            for h in hermanas
            if h.orden_estacion_id != obj.orden_estacion_id
        ):
            if oc.estatus_orden == EstatusOrden.EN_TRANSMISION.value:
                oc.estatus_orden = EstatusOrden.EN_VERIFICACION.value

        if input_.dias_nuevos:
            from app.modules.ordenes.orden_cliente import recalcular_rollup_oc

            recalcular_rollup_oc(db, obj.orden_id)

        db.commit()
        db.refresh(obj)
        return self._to_read(obj)


# ── Dependencia + router ──────────────────────────────────────────────────────
def get_orden_estacion_service(db: Session = Depends(get_db)) -> OrdenEstacionService:
    repo = OrdenEstacionRepository(
        db,
        OrdenEstacion,
        search_columns=[OrdenEstacion.folio_orden_estacion],
        # ADR-275: mismo motivo que en OrdenCliente — ordenar por folio como texto se
        # rompe en cuanto conviven folios con y sin ceros a la izquierda.
        # ADR-285: DESCENDENTE — más reciente primero, mismo motivo que en OrdenCliente
        # (antes lo resolvía un `.sort()` adicional en `OrdenEstacionListPage.tsx`).
        default_order_by=[OrdenEstacion.created_at.desc(), OrdenEstacion.folio_orden_estacion],
    )
    return OrdenEstacionService(repo)


router_estaciones = APIRouter(prefix="/estaciones", tags=["ordenes:estaciones"])


@router_estaciones.get("", response_model=Page[OrdenEstacionRead])
def listar_ordenes_estacion(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    q: str | None = Query(
        None,
        description=(
            "Búsqueda por folio/número de la OE, nombre de estación, nombre de "
            "afiliado o folio de la OrdenCliente de origen"
        ),
    ),
    orden_id: uuid.UUID | None = Query(None, description="Acota a las OE de una OrdenCliente"),
    estacion_id: uuid.UUID | None = Query(None),
    plaza_id: uuid.UUID | None = Query(None),
    anunciante_id: uuid.UUID | None = Query(None),
    estatus: EstatusOrdenEstacion | None = Query(None, description="Filtro por estatus"),
    tiene_incidencias: bool | None = Query(
        None, description="Filtra por si la OE tiene (o no) alguna Incidencia registrada"
    ),
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> Page[OrdenEstacionRead]:
    return svc.list(
        OrdenEstacionListParams(
            page=page,
            size=size,
            q=q,
            orden_id=orden_id,
            estacion_id=estacion_id,
            plaza_id=plaza_id,
            anunciante_id=anunciante_id,
            estatus=estatus,
            tiene_incidencias=tiene_incidencias,
        )
    )


@router_estaciones.get("/{item_id}", response_model=OrdenEstacionRead)
def obtener_orden_estacion(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> OrdenEstacionRead:
    return svc.get(item_id)


@router_estaciones.get("/{item_id}/dias", response_model=list[OrdenEstacionDiaRead])
def listar_dias_orden_estacion(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> Sequence[OrdenEstacionDiaRead]:
    """Periodo de transmisión día a día (ADR-030) de una OrdenEstacion, ordenado por fecha."""
    return svc.dias(item_id)


@router_estaciones.get(
    "/{item_id}/historial-tarifa", response_model=list[audit.LogCambioParametroRead]
)
def historial_tarifa_orden_estacion(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> Sequence[audit.LogCambioParametroRead]:
    """Historial de veces que `precio_spot` se apartó de la tarifa sugerida del catálogo
    (ADR-102) — mismo endpoint/formato que `GET /catalogos/tarifas/{id}/historial`."""
    return svc.historial(item_id)


# ── Material a Transmitir: audios (ADR-103) ──────────────────────────────────────
@router_estaciones.get("/{item_id}/audios", response_model=list[OrdenEstacionAudioRead])
def listar_audios_orden_estacion(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> Sequence[OrdenEstacionAudioRead]:
    """Audios subidos para esta OE, ordenados (`orden=0` es el default)."""
    return svc.audios(item_id)


@router_estaciones.post("/{item_id}/audios", response_model=OrdenEstacionAudioRead, status_code=201)
def agregar_audio_orden_estacion(
    item_id: uuid.UUID,
    archivo: UploadFile = File(...),
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> OrdenEstacionAudioRead:
    """Sube un audio de "Material a Transmitir" (mp3/wav/ogg, ≤ `S3_MAX_AUDIO_BYTES`) y
    lo agrega a la lista de esta OE — 404 si la OE no existe. El primero subido
    (`orden=0`) es el default para los días sin override propio (ADR-103)."""
    return svc.agregar_audio(item_id, archivo, usuario, almacenamiento)


@router_estaciones.get("/{item_id}/audios/{audio_id}/archivo")
def descargar_audio_orden_estacion(
    item_id: uuid.UUID,
    audio_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> Response:
    audio = svc.obtener_audio(item_id, audio_id)
    contenido = almacenamiento.obtener(audio.ref)
    extension = audio.nombre_archivo.rsplit(".", 1)[-1] if "." in audio.nombre_archivo else ""
    return Response(
        content=contenido,
        media_type=content_type_de_extension(extension),
        headers={"Content-Disposition": f'attachment; filename="{audio.nombre_archivo}"'},
    )


@router_estaciones.delete("/{item_id}/audios/{audio_id}", status_code=204)
def eliminar_audio_orden_estacion(
    item_id: uuid.UUID,
    audio_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> None:
    """Quita un audio de la lista (el objeto en S3 no se borra, ver docstring del
    servicio). Cualquier día que lo tuviera asignado vuelve al audio default."""
    svc.eliminar_audio(item_id, audio_id, usuario)


@router_estaciones.put("/{item_id}/dias/{dia_id}/audio", response_model=OrdenEstacionDiaRead)
def asignar_audio_dia_orden_estacion(
    item_id: uuid.UUID,
    dia_id: uuid.UUID,
    payload: OrdenEstacionDiaAudioIn,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> OrdenEstacionDiaRead:
    """Asigna (o quita, con `orden_estacion_audio_id: null`) el audio de UN día puntual
    — independiente de `dias`/`PUT /{item_id}` (ver docstring de `OrdenEstacionAudio`)."""
    return svc.asignar_audio_dia(item_id, dia_id, payload, usuario)


@router_estaciones.get(
    "/{item_id}/evidencias", response_model=list[OrdenEstacionEvidenciaRead]
)
def listar_evidencias_orden_estacion(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> Sequence[OrdenEstacionEvidenciaRead]:
    """Evidencias de lo REALMENTE transmitido para esta OE (ADR-119) — lista plana, sin
    orden ni default (a diferencia de "Material a Transmitir")."""
    return svc.evidencias(item_id)


@router_estaciones.post(
    "/{item_id}/evidencias", response_model=OrdenEstacionEvidenciaRead, status_code=201
)
def agregar_evidencia_orden_estacion(
    item_id: uuid.UUID,
    archivo: UploadFile = File(...),
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> OrdenEstacionEvidenciaRead:
    """Sube una evidencia de lo transmitido (mp3/wav/ogg, ≤ `S3_MAX_AUDIO_BYTES`) y la
    agrega a la lista de esta OE — 404 si la OE no existe."""
    return svc.agregar_evidencia(item_id, archivo, usuario, almacenamiento)


@router_estaciones.get("/{item_id}/evidencias/{evidencia_id}/archivo")
def descargar_evidencia_orden_estacion(
    item_id: uuid.UUID,
    evidencia_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> Response:
    evidencia = svc.obtener_evidencia(item_id, evidencia_id)
    contenido = almacenamiento.obtener(evidencia.ref)
    extension = (
        evidencia.nombre_archivo.rsplit(".", 1)[-1] if "." in evidencia.nombre_archivo else ""
    )
    return Response(
        content=contenido,
        media_type=content_type_de_extension(extension),
        headers={"Content-Disposition": f'attachment; filename="{evidencia.nombre_archivo}"'},
    )


@router_estaciones.delete("/{item_id}/evidencias/{evidencia_id}", status_code=204)
def eliminar_evidencia_orden_estacion(
    item_id: uuid.UUID,
    evidencia_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> None:
    """Quita una evidencia de la lista (el objeto en S3 no se borra, ver docstring del
    servicio)."""
    svc.eliminar_evidencia(item_id, evidencia_id, usuario)


@router_estaciones.get(
    "/{item_id}/formatos-reales", response_model=list[OrdenEstacionFormatoRealRead]
)
def listar_formatos_reales_orden_estacion(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> Sequence[OrdenEstacionFormatoRealRead]:
    """"Formato de Horarios Reales" de esta OE (ADR-123) — lista plana, cualquier
    formato salvo ejecutables/scripts."""
    return svc.formatos_reales(item_id)


@router_estaciones.post(
    "/{item_id}/formatos-reales", response_model=OrdenEstacionFormatoRealRead, status_code=201
)
def agregar_formato_real_orden_estacion(
    item_id: uuid.UUID,
    archivo: UploadFile = File(...),
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> OrdenEstacionFormatoRealRead:
    """Sube un archivo de "Formato de Horarios Reales" (cualquier formato salvo
    ejecutables/scripts, ≤ `S3_MAX_FORMATO_REAL_BYTES`) y lo agrega a la lista de esta
    OE — 404 si la OE no existe."""
    return svc.agregar_formato_real(item_id, archivo, usuario, almacenamiento)


@router_estaciones.get("/{item_id}/formatos-reales/{formato_real_id}/archivo")
def descargar_formato_real_orden_estacion(
    item_id: uuid.UUID,
    formato_real_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> Response:
    formato_real = svc.obtener_formato_real(item_id, formato_real_id)
    contenido = almacenamiento.obtener(formato_real.ref)
    extension = (
        formato_real.nombre_archivo.rsplit(".", 1)[-1]
        if "." in formato_real.nombre_archivo
        else ""
    )
    return Response(
        content=contenido,
        media_type=content_type_de_extension(extension),
        headers={
            "Content-Disposition": f'attachment; filename="{formato_real.nombre_archivo}"'
        },
    )


@router_estaciones.delete("/{item_id}/formatos-reales/{formato_real_id}", status_code=204)
def eliminar_formato_real_orden_estacion(
    item_id: uuid.UUID,
    formato_real_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> None:
    """Quita un archivo de la lista (el objeto en S3 no se borra, ver docstring del
    servicio)."""
    svc.eliminar_formato_real(item_id, formato_real_id, usuario)


@router_estaciones.get(
    "/{item_id}/layout-reales", response_model=list[OrdenEstacionLayoutRealRead]
)
def listar_layout_reales_orden_estacion(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> Sequence[OrdenEstacionLayoutRealRead]:
    """"Carga de Órdenes Reales Desde Layout" de esta OE (ADR-146) — lista plana, solo
    csv/xlsx/xls/txt."""
    return svc.layout_reales(item_id)


@router_estaciones.post(
    "/{item_id}/layout-reales", response_model=OrdenEstacionLayoutRealSubidoRead, status_code=201
)
def agregar_layout_real_orden_estacion(
    item_id: uuid.UUID,
    archivo: UploadFile = File(...),
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> OrdenEstacionLayoutRealSubidoRead:
    """Sube un archivo de layout (csv/xlsx/xls/txt, ≤ `S3_MAX_LAYOUT_REALES_BYTES`) y lo
    agrega a la lista de esta OE — 404 si la OE no existe. ADR-147: si es `.csv`,
    además lo parsea (columnas Estacion/Fecha/Hora/Spots) e intenta aplicar cada fila
    contra los días reales de esta OE — `aplicados` trae los que hicieron match
    (`orden_estacion_dia_id` + `spots`), `errores` las filas que se ignoraron (estación
    distinta, fecha/hora sin match, valor inválido) sin tumbar el resto del archivo.
    xlsx/xls/txt solo se guardan, sin parsear (`aplicados`/`errores` vacíos)."""
    return svc.agregar_layout_real(item_id, archivo, usuario, almacenamiento)


@router_estaciones.get("/{item_id}/layout-reales/{layout_real_id}/archivo")
def descargar_layout_real_orden_estacion(
    item_id: uuid.UUID,
    layout_real_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> Response:
    layout_real = svc.obtener_layout_real(item_id, layout_real_id)
    contenido = almacenamiento.obtener(layout_real.ref)
    extension = (
        layout_real.nombre_archivo.rsplit(".", 1)[-1]
        if "." in layout_real.nombre_archivo
        else ""
    )
    return Response(
        content=contenido,
        media_type=content_type_de_extension(extension),
        headers={
            "Content-Disposition": f'attachment; filename="{layout_real.nombre_archivo}"'
        },
    )


@router_estaciones.delete("/{item_id}/layout-reales/{layout_real_id}", status_code=204)
def eliminar_layout_real_orden_estacion(
    item_id: uuid.UUID,
    layout_real_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> None:
    """Quita un archivo de la lista (el objeto en S3 no se borra, ver docstring del
    servicio)."""
    svc.eliminar_layout_real(item_id, layout_real_id, usuario)


@router_estaciones.get(
    "/{item_id}/formatos-reales-cliente",
    response_model=list[OrdenEstacionFormatoRealClienteRead],
)
def listar_formatos_reales_cliente_orden_estacion(
    item_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> Sequence[OrdenEstacionFormatoRealClienteRead]:
    """"Formato de Horarios Reales Enviado al Cliente" de esta OE (ADR-146) — lista
    plana, cualquier formato salvo ejecutables/scripts/audio."""
    return svc.formatos_reales_cliente(item_id)


@router_estaciones.post(
    "/{item_id}/formatos-reales-cliente",
    response_model=OrdenEstacionFormatoRealClienteRead,
    status_code=201,
)
def agregar_formato_real_cliente_orden_estacion(
    item_id: uuid.UUID,
    archivo: UploadFile = File(...),
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> OrdenEstacionFormatoRealClienteRead:
    """Sube un archivo de "Formato de Horarios Reales Enviado al Cliente" (cualquier
    formato salvo ejecutables/scripts/audio, ≤ `S3_MAX_FORMATO_REAL_CLIENTE_BYTES`) y lo
    agrega a la lista de esta OE — 404 si la OE no existe."""
    return svc.agregar_formato_real_cliente(item_id, archivo, usuario, almacenamiento)


@router_estaciones.get("/{item_id}/formatos-reales-cliente/{formato_real_cliente_id}/archivo")
def descargar_formato_real_cliente_orden_estacion(
    item_id: uuid.UUID,
    formato_real_cliente_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:leer")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
    almacenamiento: AlmacenamientoPort = Depends(get_almacenamiento),
) -> Response:
    formato_real_cliente = svc.obtener_formato_real_cliente(item_id, formato_real_cliente_id)
    contenido = almacenamiento.obtener(formato_real_cliente.ref)
    extension = (
        formato_real_cliente.nombre_archivo.rsplit(".", 1)[-1]
        if "." in formato_real_cliente.nombre_archivo
        else ""
    )
    return Response(
        content=contenido,
        media_type=content_type_de_extension(extension),
        headers={
            "Content-Disposition": f'attachment; filename="{formato_real_cliente.nombre_archivo}"'
        },
    )


@router_estaciones.delete(
    "/{item_id}/formatos-reales-cliente/{formato_real_cliente_id}", status_code=204
)
def eliminar_formato_real_cliente_orden_estacion(
    item_id: uuid.UUID,
    formato_real_cliente_id: uuid.UUID,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> None:
    """Quita un archivo de la lista (el objeto en S3 no se borra, ver docstring del
    servicio)."""
    svc.eliminar_formato_real_cliente(item_id, formato_real_cliente_id, usuario)


@router_estaciones.post(
    "/{item_id}/dias/{dia_id}/cancelar", response_model=OrdenEstacionRead
)
def cancelar_dia_orden_estacion(
    item_id: uuid.UUID,
    dia_id: uuid.UUID,
    payload: OrdenEstacionDiaCancelarIn,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> OrdenEstacionRead:
    """"Cancelar transmisión" de un día puntual (ADR-104) — en cualquier momento, sin
    importar el sub-estado de la OE. Body: `{motivo}` (obligatorio). Genera una
    `Verificacion` (0 spots) + `Incidencia` (`spot_no_emitido`) para ese día y recalcula
    los importes de la OE excluyéndolo. 409 si el día ya está cancelado o ya tiene una
    verificación registrada (ya pasó por el flujo normal 2.2→2.3)."""
    return svc.cancelar_dia(item_id, dia_id, payload, usuario)


# ── Escritura (Tanda 5) ────────────────────────────────────────────────────────
@router_estaciones.post("", response_model=OrdenEstacionRead, status_code=201)
def crear_orden_estacion(
    payload: OrdenEstacionCreate,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:crear")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> OrdenEstacionRead:
    """Asigna una estación a una OrdenCliente (Ventas). Hereda de la OC (anunciante,
    vendedor, agencia, categoría, producto, contrato, duración de spot) y de la Estación
    (plaza); calcula % de participación OIR e importes. **ADR-222** (revierte ADR-101):
    `precio_spot` NO puede exceder la tarifa cliente de la OC — 400 claro si lo excede.
    **ADR-102:**
    si `precio_spot` no coincide con la tarifa activa del catálogo para
    (estación, tipo_señal, duración, `producto_tarifa`), exige `motivo_cambio_tarifa` y lo
    audita — sin bloquear la captura. 400 si excede el balance de spots de la orden."""
    return svc.create(payload, usuario)


@router_estaciones.put("/{item_id}", response_model=OrdenEstacionRead)
def editar_orden_estacion(
    item_id: uuid.UUID,
    payload: OrdenEstacionUpdate,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> OrdenEstacionRead:
    """Corrige tarifa/días/observaciones de una OE en 'borrador' o 'asignada' (antes de
    transmitir). Revalida como si fuera un alta nueva: días dentro de la campaña, balance
    de spots, tarifa del catálogo (ADR-102, ver `crear_orden_estacion`). 409 si ya avanzó
    a 'en_transmision' o después (`FROZEN_STATES_OE`)."""
    return svc.update(item_id, payload, usuario)


@router_estaciones.post("/{item_id}/programados", response_model=OrdenEstacionRead)
def avanzar_programados_orden_estacion(
    item_id: uuid.UUID,
    payload: OrdenEstacionProgramadosIn,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> OrdenEstacionRead:
    """2.1 → 2.2: confirma spots programados por día (solo excepciones; el resto queda
    igual a lo asignado). 409 si la OE no está en 'asignada'."""
    return svc.avanzar_programados(item_id, payload, usuario)


@router_estaciones.post("/{item_id}/reales", response_model=OrdenEstacionRead)
def avanzar_reales_orden_estacion(
    item_id: uuid.UUID,
    payload: OrdenEstacionRealesIn,
    usuario: CurrentUser = Depends(requiere_permiso("ordenes:editar")),
    svc: OrdenEstacionService = Depends(get_orden_estacion_service),
) -> OrdenEstacionRead:
    """2.2 → 2.3: registra lo realmente transmitido (solo excepciones). Genera una
    `Verificacion` por CADA día (spec) y una `Incidencia` automática por cada día con
    diferencia. 409 si la OE no está en 'en_transmision'. Si todas las OE de la OC
    quedan 'cerrada', la OC pasa a 'en_verificacion'.

    ADR-149: `dias_nuevos` (opcional) crea días que NO existían antes — vienen de
    "Carga de Órdenes Reales Desde Layout" cuando una fila del CSV no hace match con
    ningún día ya asignado. Nacen con `spots_solicitados = spots_asignados =
    spots_verificados`, así que nunca generan Incidencia por sí solos. 400
    (`error_dominio`) si exceden el balance de spots de la orden, si la fecha cae fuera
    de la campaña, o si ya existe un día con esa fecha+hora."""
    return svc.avanzar_reales(item_id, payload, usuario)

"""Bitácora de errores de integración con sistemas externos (petición del usuario,
2026-12-20): hasta ahora, un rechazo de EGRID (servicio caído o rechazo de negocio) solo
quedaba en el campo `ultimo_error_timbrado`/`ultimo_error_cancelacion` del propio
documento (que además se limpia en cuanto el timbrado se confirma, ver fix del mismo
día) o, si lo detectaba un job, en `JobEjecucion.error` (sin pantalla propia). No había
ningún registro DURADERO y consultable de "qué error pasó, cuándo, en qué documento,
disparado por quién o por qué job".

Solo persistencia por ahora (SIN pantalla): se consulta directo en base de datos.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Index, Unicode, Uuid
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.db import Base, datetime2, texto_largo

_ORIGENES_SQL = "'interactivo', 'job'"


class LogErrorIntegracion(Base):
    """Una fila por cada error real reportado por una integración externa (hoy: EGRID),
    ya sea que lo haya detectado una acción del usuario (botón Timbrar/Cancelar) o un
    job del scheduler. `mensaje` es el mismo texto que el usuario ve en su documento;
    `detalle_tecnico` es solo para diagnóstico (nunca se muestra en la UI)."""

    __tablename__ = "log_error_integracion"
    __table_args__ = (
        CheckConstraint(f"origen IN ({_ORIGENES_SQL})", name="ck_log_error_integracion_origen"),
        Index("ix_log_error_integracion_entidad", "entidad_tipo", "entidad_id"),
    )

    log_error_integracion_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    sistema: Mapped[str] = mapped_column(Unicode(50))
    operacion: Mapped[str] = mapped_column(Unicode(50))
    entidad_tipo: Mapped[str] = mapped_column(Unicode(50))
    entidad_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), default=None)
    documento: Mapped[str | None] = mapped_column(Unicode(50), default=None)
    mensaje: Mapped[str] = mapped_column(Unicode(500))
    detalle_tecnico: Mapped[str | None] = mapped_column(texto_largo(), default=None)
    origen: Mapped[str] = mapped_column(Unicode(20))
    job_nombre: Mapped[str | None] = mapped_column(Unicode(100), default=None)
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey(
            "usuario.usuario_id", name="fk_log_error_integracion_usuario", ondelete="NO ACTION"
        ),
        default=None,
    )
    created_at: Mapped[datetime] = mapped_column(datetime2(), default=datetime.now)


def registrar_error_integracion(
    *,
    db: Session,
    operacion: str,
    entidad_tipo: str,
    entidad_id: Any,
    documento: str | None,
    mensaje: str,
    detalle_tecnico: str | None = None,
    origen: str,
    job_nombre: str | None = None,
    usuario_id: uuid.UUID | None = None,
    sistema: str = "egrid",
) -> None:
    """Agrega una entrada a la bitácora de errores de integración.

    Igual que `log_cambio_parametro`: solo se agrega a la sesión, el `commit` lo hace
    el llamador dentro de la misma transacción en la que ya guarda el error en el
    documento (`ultimo_error_timbrado`/`ultimo_error_cancelacion`).
    """
    db.add(
        LogErrorIntegracion(
            sistema=sistema,
            operacion=operacion,
            entidad_tipo=entidad_tipo,
            entidad_id=entidad_id,
            documento=documento,
            mensaje=mensaje,
            detalle_tecnico=detalle_tecnico,
            origen=origen,
            job_nombre=job_nombre,
            usuario_id=usuario_id,
        )
    )

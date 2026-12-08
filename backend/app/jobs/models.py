"""`job_lock` (candado anti-duplicado) y `job_ejecucion` (bitácora) — infraestructura
del scheduler de jobs (petición del usuario, 2026-12-05), no una entidad de negocio de
la especificación BD v2. Auditoría mínima exigida por CLAUDE.md §6 para cualquier
proceso automático: quién corrió, cuándo, cuántos registros, con qué error.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Integer, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, datetime2, texto_largo


class JobLock(Base):
    """Candado por nombre de job — ver `app/jobs/lock.py`. `vence_en` evita que un
    proceso muerto sin liberar el candado bloquee el job para siempre."""

    __tablename__ = "job_lock"

    job_nombre: Mapped[str] = mapped_column(Unicode(100), primary_key=True)
    tomado_en: Mapped[datetime] = mapped_column(datetime2())
    vence_en: Mapped[datetime] = mapped_column(datetime2())


class JobEjecucion(Base):
    """Una corrida de un job — una fila por invocación del CLI, éxito o no."""

    __tablename__ = "job_ejecucion"

    job_ejecucion_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    job_nombre: Mapped[str] = mapped_column(Unicode(100), index=True)
    inicio: Mapped[datetime] = mapped_column(datetime2())
    fin: Mapped[datetime | None] = mapped_column(datetime2(), default=None)
    procesados: Mapped[int] = mapped_column(Integer(), default=0)
    fallidos: Mapped[int] = mapped_column(Integer(), default=0)
    error: Mapped[str | None] = mapped_column(texto_largo(), default=None)

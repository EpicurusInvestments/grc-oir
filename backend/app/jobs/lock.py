"""Candado anti-duplicado por nombre de job (petición del usuario, 2026-12-05):
evita que dos corridas del mismo job se pisen si el scheduler externo las dispara
encimadas (reintento, dos workers, etc.).

Tabla `job_lock` en vez de `sp_getapplock` (específico de SQL Server, no existe en
SQLite — este proyecto desarrolla contra SQLite, ADR-028): portable entre los dos
dialectos, mismo criterio que el resto del esquema.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.jobs.models import JobLock

#: Cuánto dura el candado antes de considerarse abandonado (p.ej. el proceso murió sin
#: liberarlo). Generoso a propósito: mejor esperar de más que dejar correr el mismo job
#: dos veces en paralelo sobre las mismas facturas.
DURACION_LOCK = timedelta(minutes=30)


class JobOcupadoError(RuntimeError):
    """Otro proceso ya tiene el candado de este job y todavía no vence."""


@contextmanager
def candado_job(db: Session, job_nombre: str) -> Iterator[None]:
    """Toma el candado de `job_nombre`, lo libera siempre al salir (éxito o error).

    Un candado vencido (proceso anterior murió sin liberarlo) se reemplaza, no se
    respeta — por eso `DURACION_LOCK` existe: sin expiración, un worker caído dejaría
    el job bloqueado para siempre.
    """
    ahora = datetime.now()
    existente = db.get(JobLock, job_nombre)
    if existente is not None:
        if existente.vence_en > ahora:
            raise JobOcupadoError(
                f"El job '{job_nombre}' ya está corriendo (candado vence {existente.vence_en})."
            )
        db.delete(existente)
        db.flush()

    db.add(JobLock(job_nombre=job_nombre, tomado_en=ahora, vence_en=ahora + DURACION_LOCK))
    try:
        db.commit()
    except IntegrityError:
        # Otro proceso tomó el candado entre el `get` y este `commit` (carrera real,
        # no solo teórica: dos invocaciones del CLI casi simultáneas).
        db.rollback()
        raise JobOcupadoError(f"El job '{job_nombre}' ya está corriendo (otro proceso).") from None

    try:
        yield
    finally:
        db.query(JobLock).filter(JobLock.job_nombre == job_nombre).delete()
        db.commit()

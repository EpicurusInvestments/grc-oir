"""Scheduler de jobs (petición del usuario, 2026-12-05) — consulta de estatus de
timbrado/cancelación vía EGRID.

Corren FUERA del proceso de FastAPI/uvicorn a propósito: `BackgroundTasks` no
sobrevive un restart y no es programable; `APScheduler` EN el proceso de la API
dispararía doble con 2+ réplicas/workers. En vez de eso, cada job es una función
`ejecutar(db)` normal (reutiliza `router → service → repository`, nunca SQL crudo) que
invoca un CLI (`python -m app.jobs.run <nombre_job>`) — en desarrollo local lo corre
`run_scheduler.py` dentro del contenedor `worker` de `docker-compose.yml`; en
producción, un scheduler EXTERNO (EventBridge/ECS, fuera de alcance de esta rama)
invocaría el mismo CLI.
"""

from __future__ import annotations

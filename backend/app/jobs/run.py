"""CLI del scheduler de jobs: `python -m app.jobs.run <nombre_job>` (petición del
usuario, 2026-12-05).

Corre FUERA del proceso de FastAPI/uvicorn a propósito: `BackgroundTasks` no
sobrevive un restart y no es programable; `APScheduler` EN el proceso de la API
dispara doble con 2+ réplicas/workers. En desarrollo local lo invoca
`run_scheduler.py` (contenedor `worker` de `docker-compose.yml`); en producción, un
scheduler EXTERNO (EventBridge/ECS, fuera de alcance de esta rama) llamaría este
mismo CLI directo.
"""

from __future__ import annotations

import sys
from datetime import datetime

# Bug real (detectado al correr este CLI de verdad, no solo bajo pytest): un job solo
# importa los modelos que toca directamente (p.ej. `FacturaCliente`/`EmpresaFacturadora`),
# pero `FacturaClienteService.timbrar()` resuelve relaciones hacia MUCHOS otros modelos
# (`CuentaContable`, `CobranzaFactura`, `OrdenCliente`, `Requisicion`...). SQLAlchemy
# resuelve esas FKs por NOMBRE de tabla la primera vez que se usa el mapper, y si esa
# clase nunca se importó en el proceso, truena con "could not find table ...". Bajo
# pytest nunca se ve: la suite ya importó casi todos los modelos antes de llegar a
# cualquier prueba. Aquí, en el proceso standalone del CLI, no hay nadie más que lo haga
# — se importa `app.main` SOLO por su efecto de registrar todos los modelos (vía sus
# routers), nunca se usa su `app` de FastAPI ni abre conexión (el engine es perezoso).
import app.main  # noqa: F401
from app.core.db import get_sessionmaker
from app.jobs import (
    consultar_estatus_cancelacion,
    consultar_estatus_timbrado,
    consultar_estatus_timbrado_complemento_pago,
)
from app.jobs.lock import JobOcupadoError, candado_job
from app.jobs.models import JobEjecucion

_JOBS = {
    consultar_estatus_timbrado.NOMBRE: consultar_estatus_timbrado.ejecutar,
    consultar_estatus_cancelacion.NOMBRE: consultar_estatus_cancelacion.ejecutar,
    consultar_estatus_timbrado_complemento_pago.NOMBRE: (
        consultar_estatus_timbrado_complemento_pago.ejecutar
    ),
}

#: Tope de `JobEjecucion.error` — informativo, no hace falta guardar un traceback
#: completo en la bitácora.
_MAX_ERROR_CHARS = 4000


def ejecutar_job(nombre: str) -> int:
    """Corre un job por nombre con candado + bitácora. Regresa el código de salida del
    CLI (0 = éxito, 1 = ocupado o el job falló, 2 = nombre desconocido) — nunca deja
    escapar una excepción: un bug en un job no debe tumbar el loop del scheduler."""
    if nombre not in _JOBS:
        print(f"Job desconocido: {nombre!r}. Disponibles: {', '.join(_JOBS)}", file=sys.stderr)
        return 2

    db = get_sessionmaker()()
    try:
        try:
            with candado_job(db, nombre):
                bitacora = JobEjecucion(job_nombre=nombre, inicio=datetime.now())
                db.add(bitacora)
                db.commit()
                try:
                    resultado = _JOBS[nombre](db)
                    bitacora.procesados = resultado.procesados
                    bitacora.fallidos = resultado.fallidos
                    bitacora.error = "; ".join(resultado.errores)[:_MAX_ERROR_CHARS] or None
                    exito = resultado.fallidos == 0
                except Exception as exc:  # noqa: BLE001
                    bitacora.error = str(exc)[:_MAX_ERROR_CHARS]
                    exito = False
                finally:
                    bitacora.fin = datetime.now()
                    db.commit()
        except JobOcupadoError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    finally:
        db.close()
    return 0 if exito else 1


def main() -> None:
    if len(sys.argv) != 2:
        print("Uso: python -m app.jobs.run <nombre_job>", file=sys.stderr)
        raise SystemExit(2)
    raise SystemExit(ejecutar_job(sys.argv[1]))


if __name__ == "__main__":
    main()

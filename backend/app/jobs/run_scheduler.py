"""Loop de desarrollo local SOLAMENTE (`docker-compose.yml`'s servicio `worker`):
corre los 3 jobs de EGRID cada `settings.jobs_intervalo_segundos`.

En producción, un scheduler EXTERNO (EventBridge/ECS, fuera de alcance de esta rama)
invoca `python -m app.jobs.run <nombre_job>` directo, con su propio cronograma — este
loop NO se usa ahí.
"""

from __future__ import annotations

import time

from app.core.config import settings
from app.jobs import (
    consultar_estatus_cancelacion,
    consultar_estatus_timbrado,
    consultar_estatus_timbrado_complemento_pago,
)
from app.jobs.run import ejecutar_job

_JOBS_EN_ORDEN = (
    consultar_estatus_timbrado.NOMBRE,
    consultar_estatus_cancelacion.NOMBRE,
    consultar_estatus_timbrado_complemento_pago.NOMBRE,
)


def main() -> None:
    intervalo = settings.jobs_intervalo_segundos
    print(f"[worker] corriendo {_JOBS_EN_ORDEN} cada {intervalo}s", flush=True)
    while True:
        for nombre in _JOBS_EN_ORDEN:
            ejecutar_job(nombre)
        time.sleep(intervalo)


if __name__ == "__main__":
    main()

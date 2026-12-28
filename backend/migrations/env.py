"""Entorno de Alembic.

La URL de conexión se toma de `settings.sqlalchemy_url` (construida desde el `.env`),
nunca del `alembic.ini`, para no versionar credenciales.

`target_metadata = Base.metadata` para que `--autogenerate` detecte los modelos. En
F0-00 todavía no hay entidades; desde F0-01 se importan aquí los modelos para que sus
tablas entren al metadata.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

# Importar los modelos para que Base.metadata conozca sus tablas (autogenerate).
# F0-01: operativos · F0-02: tarifa · F0-03: comerciales + bitácora
# F0-04: facturación/finanzas + Usuario · F1: ordenes · F5-00: Usuario.password_hash
from app.core import (
    audit,  # noqa: F401  (modelo LogCambioParametro)
    integraciones_log,  # noqa: F401  (modelo LogErrorIntegracion)
)
from app.core.config import settings
from app.core.db import Base
from app.modules.catalogos import (  # noqa: F401
    afiliado,
    agencia,
    anunciante,
    categoria,
    codigo_postal,
    constantes_sistema,
    contrato,
    cuenta_contable,
    empresa_facturadora,
    estacion,
    plaza,
    tarifa,
    vendedor,
)
from app.modules.cobranza import (  # noqa: F401  (F3 — Cobranza y Pagos)
    cobranza_factura,
    movimiento_bancario,
    requisicion,
)
from app.modules.facturacion import (  # noqa: F401  (F2 — Facturación)
    costo_adicional,
    factura_afiliado,
    factura_agencia,
    factura_cliente,
    factura_vendedor,
)
from app.modules.ordenes import (  # noqa: F401  (F1 — ver ADR-028 y siguientes)
    incidencia,
    orden_cliente,
    orden_estacion,
    verificacion,
)
from app.modules.usuarios import models as usuarios_models  # noqa: F401
from sqlalchemy import create_engine, pool

config = context.config

# La URL NO se pasa por `config.set_main_option`: contiene el odbc_connect URL-encodeado
# (con '%'), y configparser lo interpretaría como sintaxis de interpolación y fallaría.
# Se usa `settings.sqlalchemy_url` directamente al crear el engine / configurar el contexto.

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.sqlalchemy_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(settings.sqlalchemy_url, poolclass=pool.NullPool, future=True)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

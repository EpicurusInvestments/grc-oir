"""Fixtures de pruebas.

Usamos SQLite en memoria (StaticPool, una conexión compartida) para ejercitar la base
genérica de catálogos sin depender de SQL Server / red. La app real apunta a RDS; aquí
solo validamos la mecánica (paginación, filtros, baja lógica, RBAC).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import config
from app.core.db import Base, get_db
from app.core.errors import register_error_handlers
from app.shared.base_repository import BaseRepository
from app.shared.crud_router import build_crud_router
from app.tests._demo import (
    CatalogoDemo,
    DemoCreate,
    DemoRead,
    DemoService,
    DemoUpdate,
)


@pytest.fixture(autouse=True)
def _reset_egrid_mock():  # type: ignore[no-untyped-def]
    """`TimbradoExportEgridMock` simula el estatus asíncrono de EGRID con 2 dict a
    nivel de MÓDULO, respaldados en un archivo (ver su docstring: el archivo existe
    para que el estado sobreviva entre invocaciones SEPARADAS del CLI de jobs — un
    bug real, detectado al correr `python -m app.jobs.run` de verdad en vez de solo
    bajo pytest: cada corrida es un proceso nuevo, y sin el archivo la cancelación
    nunca avanzaba de "en proceso" a "cancelado"). Varias pruebas reutilizan el MISMO
    `folio_fiscal_sat` fijo (p.ej. "A1B2C3D4-..." en los fixtures de F2) — sin este
    reset (memoria Y archivo), una prueba anterior que ya canceló ese folio deja al
    mock pensando que "ya se había pedido", y la siguiente prueba recibe la clave 202
    en vez de la 211 (bug real, detectado al correr la suite completa: dependía del
    orden de las pruebas)."""
    from app.integrations.egrid import adapter_mock

    adapter_mock._resetear_estado()
    yield
    adapter_mock._resetear_estado()


@pytest.fixture(autouse=True)
def _auth_por_headers(monkeypatch):  # type: ignore[no-untyped-def]
    """Proveedor de autenticación por defecto en las pruebas: `dev_headers`.

    F5-00 cambió el default de la aplicación a `local` (login real, para las demos). Las
    pruebas de F0 se escribieron contra los headers X-Dev-User/X-Dev-Area, y siguen siendo
    la forma más barata de ejercitar el RBAC sin emitir tokens: se fija aquí para que NO
    haya que tocarlas. Las pruebas de F5-00 sobrescriben este valor cuando necesitan el
    proveedor `local` (monkeypatch es por-prueba, así que no se pisan entre sí).
    """
    monkeypatch.setattr(config.settings, "auth_provider", "dev_headers")
    monkeypatch.setattr(config.settings, "app_env", "development")
    # Bug real (detectado al probar manualmente vía Postman Mock Server, 2026-12-09):
    # `Settings` lee el `.env` real del repo, y alguien pudo haber dejado
    # `EGRID_MODO=real` ahí para probar el adaptador real a mano. Sin este override,
    # la suite completa saldría por RED DE VERDAD en cada prueba de EGRID — lento, y
    # con resultados falsos, porque un Mock Server externo no reproduce el estado
    # "1a vez en proceso, 2a vez confirmado" que varias pruebas dan por hecho (eso sí
    # lo simula `TimbradoExportEgridMock`). Las pruebas de EGRID NUNCA deben depender
    # de lo que haya en el `.env` de la máquina de quien las corre.
    monkeypatch.setattr(config.settings, "egrid_modo", "mock")


@pytest.fixture
def engine():  # type: ignore[no-untyped-def]
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # En F0-00 Base.metadata solo contiene la entidad de juguete (no hay modelos reales).
    Base.metadata.create_all(eng)
    try:
        yield eng
    finally:
        Base.metadata.drop_all(eng)


@pytest.fixture
def session_local(engine):  # type: ignore[no-untyped-def]
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def db_session(session_local) -> Iterator[Session]:  # type: ignore[no-untyped-def]
    session = session_local()
    try:
        yield session
    finally:
        session.close()


def _demo_repo(db: Session) -> BaseRepository[CatalogoDemo]:
    return BaseRepository(db, CatalogoDemo, search_columns=[CatalogoDemo.nombre])


@pytest.fixture
def demo_service(db_session: Session) -> DemoService:
    return DemoService(_demo_repo(db_session))


@pytest.fixture
def app(session_local) -> FastAPI:  # type: ignore[no-untyped-def]
    application = FastAPI()
    register_error_handlers(application)

    def get_demo_service(db: Session = Depends(get_db)) -> DemoService:
        return DemoService(_demo_repo(db))

    application.include_router(
        build_crud_router(
            prefix="/demo",
            tags=["demo"],
            permiso_base="catalogos",
            read_schema=DemoRead,
            create_schema=DemoCreate,
            update_schema=DemoUpdate,
            get_service=get_demo_service,
        ),
        prefix="/api/v1",
    )

    def override_get_db() -> Iterator[Session]:
        session = session_local()
        try:
            yield session
        finally:
            session.close()

    application.dependency_overrides[get_db] = override_get_db
    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)

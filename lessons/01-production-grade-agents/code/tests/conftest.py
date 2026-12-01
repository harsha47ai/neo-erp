import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from neo_erp.agent.runner import AgentRunner
from neo_erp.config import Settings
from neo_erp.db import init_db, make_engine, set_engine
from neo_erp.seed import seed


@pytest.fixture
def engine():
    engine = make_engine("sqlite://")  # fresh in-memory database per test
    init_db(engine)
    with Session(engine) as session:
        seed(session)
    set_engine(engine)
    yield engine
    set_engine(None)


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


@pytest.fixture
def settings():
    # Ignore any local .env so tests never call a real model.
    return Settings(_env_file=None, llm_provider="mock", retry_base_delay_seconds=0.01)


@pytest.fixture
def make_runner(engine, settings):
    def _make(llm, **kwargs) -> AgentRunner:
        return AgentRunner(
            session_factory=lambda: Session(engine),
            llm=llm,
            settings=settings,
            sleep=lambda _: None,  # no real waiting during retry tests
            **kwargs,
        )

    return _make


@pytest.fixture
def client(engine, settings, make_runner):
    from neo_erp.agent.mock_llm import DemoOrderDeskLLM
    from neo_erp.api.agent import get_runner
    from neo_erp.main import create_app

    app = create_app()
    app.dependency_overrides[get_runner] = lambda: make_runner(DemoOrderDeskLLM())
    with TestClient(app) as c:
        yield c

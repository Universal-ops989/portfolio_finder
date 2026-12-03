import os

os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ["BRAVE_API_KEY"] = ""
os.environ["SERPER_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient

from app import database


@pytest.fixture()
def db_url(tmp_path):
    url = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    database.configure(url)
    database.run_migrations()
    yield url
    database.get_engine().dispose()


@pytest.fixture()
def db(db_url):
    session = database.new_session()
    yield session
    session.close()


@pytest.fixture()
def client(db_url):
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client

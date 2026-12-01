"""Shared test setup: secrets go to the file fallback, never to this machine's keychain."""
import pytest


@pytest.fixture(autouse=True)
def _secret_file(monkeypatch):
    from snowlit import secret_store
    monkeypatch.setenv("SNOWLIT_SECRET_STORE", "file")
    secret_store._reset()
    yield
    secret_store._reset()

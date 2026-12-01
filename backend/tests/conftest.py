"""Shared test setup: secrets go to the file fallback, never to this machine's keychain; messages in Korean."""
import pytest


@pytest.fixture(autouse=True)
def _secret_file(monkeypatch):
    from snowlit import i18n, secret_store
    i18n.set_language("ko")
    monkeypatch.setenv("SNOWLIT_SECRET_STORE", "file")
    secret_store._reset()
    yield
    secret_store._reset()

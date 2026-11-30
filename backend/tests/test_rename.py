"""The app was called Folio until 0.1.0: settings, sign-ins, env vars and the extension's header carry over."""
import json
import os
import stat

from snowlit import config


def test_old_config_folder_is_copied_once(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for k in ("SNOWLIT_CONFIG", "FOLIO_CONFIG"):
        monkeypatch.delenv(k, raising=False)
    old = tmp_path / ".config" / "folio"
    (old / "auth").mkdir(parents=True)
    (old / "config.json").write_text(json.dumps({"library_dir": "~/FolioLibrary", "bib_preset": "compact"}))
    (old / "auth" / "chatgpt.json").write_text("{}")
    os.chmod(old / "auth" / "chatgpt.json", 0o600)
    path = config.config_path()
    assert path == tmp_path / ".config" / "snowlit" / "config.json"
    c = config.load()
    assert c["library_dir"] == "~/FolioLibrary" and c["bib_preset"] == "compact"  # the user's library stays put
    token = tmp_path / ".config" / "snowlit" / "auth" / "chatgpt.json"
    assert token.exists() and stat.S_IMODE(os.stat(token).st_mode) == 0o600
    assert (old / "config.json").exists()  # the old folder is left alone
    (old / "config.json").write_text(json.dumps({"bib_preset": "extended"}))
    assert config.load()["bib_preset"] == "compact"  # copied once, never again


def test_new_install_without_old_config(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for k in ("SNOWLIT_CONFIG", "FOLIO_CONFIG", "SNOWLIT_LIBRARY", "FOLIO_LIBRARY"):
        monkeypatch.delenv(k, raising=False)
    assert config.load()["library_dir"] == "~/SnowlitLibrary"
    assert not (tmp_path / ".config" / "snowlit").exists()  # nothing written just by reading


def test_old_env_names_still_work(tmp_path, monkeypatch):
    for k in ("SNOWLIT_CONFIG", "SNOWLIT_LIBRARY", "SNOWLIT_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FOLIO_CONFIG", str(tmp_path / "c.json"))
    monkeypatch.setenv("FOLIO_LIBRARY", str(tmp_path / "lib"))
    monkeypatch.setenv("FOLIO_TOKEN", "t0k")
    c = config.load()
    assert config.config_path() == tmp_path / "c.json" and c["library_dir"] == str(tmp_path / "lib")
    assert c["server"]["token"] == "t0k"
    monkeypatch.setenv("SNOWLIT_TOKEN", "new")
    assert config.load()["server"]["token"] == "new"  # the new name wins


def test_pre_rename_extension_header_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("SNOWLIT_CONFIG", str(tmp_path / "cfg.json"))
    monkeypatch.setenv("SNOWLIT_LIBRARY", str(tmp_path / "lib"))
    monkeypatch.setenv("SNOWLIT_TOKEN", "s3cret")
    from fastapi.testclient import TestClient
    from snowlit import server
    server._state.clear()
    tc = TestClient(server.app, base_url="http://homeserver.lan")
    assert tc.get("/api/health", headers={"x-folio-token": "s3cret"}).status_code == 200
    assert tc.get("/api/health", headers={"x-snowlit-token": "s3cret"}).status_code == 200
    server._state.clear()

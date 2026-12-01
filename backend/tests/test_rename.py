"""The app was called Folio until 0.1.0: settings, sign-ins, env vars and the extension's header carry over."""
import json
import os
import stat

from snowlit import config


def test_old_config_folder_is_copied_once(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # what ~ means on Windows
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    for k in ("SNOWLIT_CONFIG", "FOLIO_CONFIG", "SNOWLIT_LIBRARY", "FOLIO_LIBRARY"):
        monkeypatch.delenv(k, raising=False)
    old = tmp_path / ".config" / "folio"
    (old / "auth").mkdir(parents=True)
    (old / "config.json").write_text(json.dumps({"library_dir": "~/FolioLibrary", "bib_preset": "compact"}), encoding="utf-8")
    (old / "auth" / "chatgpt.json").write_text("{}", encoding="utf-8")
    os.chmod(old / "auth" / "chatgpt.json", 0o600)
    path = config.config_path()
    assert path == config.config_dir() / "config.json"
    c = config.load()
    assert c["library_dir"] == "~/FolioLibrary" and c["bib_preset"] == "compact"  # the user's library stays put
    token = config.config_dir() / "auth" / "chatgpt.json"
    assert token.exists()
    if os.name != "nt":  # no mode bits on Windows
        assert stat.S_IMODE(os.stat(token).st_mode) == 0o600
    assert (old / "config.json").exists()  # the old folder is left alone
    (old / "config.json").write_text(json.dumps({"bib_preset": "extended"}), encoding="utf-8")
    assert config.load()["bib_preset"] == "compact"  # copied once, never again


def test_new_install_without_old_config(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # what ~ means on Windows
    for k in ("SNOWLIT_CONFIG", "FOLIO_CONFIG", "SNOWLIT_LIBRARY", "FOLIO_LIBRARY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert config.load()["library_dir"] == "~/SnowlitLibrary"
    assert not config.config_dir().exists()  # nothing written just by reading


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

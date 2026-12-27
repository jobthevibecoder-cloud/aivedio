from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import app.launch_kaggle as launcher


def test_launcher_creates_v3_public_endpoint_without_legacy_schemes(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "read_credentials", lambda: {
        "nvidia_api_key": "test-nvidia-key",
        "ngrok_authtoken": "test-ngrok-token",
    })
    monkeypatch.setenv("VIDEO_PRODUCER_HOME", str(tmp_path))
    monkeypatch.setenv("PORT", "8123")

    captured = {}

    # Simulate a previous Kaggle launch that left an authtoken in ngrok.yml.
    (tmp_path / "ngrok.yml").write_text("version: 3\\nauthtoken: stale-token\\n", encoding="utf-8")

    def fake_set_auth_token(token, pyngrok_config):
        captured["auth_token"] = token
        captured["config"] = pyngrok_config
        assert not Path(pyngrok_config.config_path).exists()
        Path(pyngrok_config.config_path).write_text("version: 3\\nauthtoken: test-ngrok-token\\n", encoding="utf-8")

    def fake_connect(**kwargs):
        captured["connect"] = kwargs
        return SimpleNamespace(public_url="https://producer-test.ngrok.app")

    monkeypatch.setattr(launcher, "ngrok", SimpleNamespace(
        set_auth_token=fake_set_auth_token,
        connect=fake_connect,
    ))
    monkeypatch.setattr(launcher, "uvicorn", SimpleNamespace(run=lambda *args, **kwargs: None))

    launcher.main()

    config = captured["config"]
    assert captured["auth_token"] == "test-ngrok-token"
    assert config.config_version == "3"
    assert config.config_path == str(tmp_path / "ngrok.yml")
    assert (Path(config.config_path).stat().st_mode & 0o777) == 0o600

    connect_options = captured["connect"]
    assert connect_options["upstream"] == {"url": "http://127.0.0.1:8123"}
    assert connect_options["bindings"] == ["public"]
    assert connect_options["pyngrok_config"] is config
    assert "bind_tls" not in connect_options
    assert "schemes" not in connect_options
    assert os.environ["VIDEO_PRODUCER_ALLOWED_HOST"] == "producer-test.ngrok.app"

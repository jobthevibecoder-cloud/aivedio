from __future__ import annotations

import json
import os
import secrets as token_secrets
import stat
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from pyngrok import conf, ngrok


def runtime_home() -> Path:
    return Path(os.getenv(
        "VIDEO_PRODUCER_HOME",
        "/kaggle/working/.video_producer" if Path("/kaggle/working").exists() else str(Path.home() / ".video_producer")
    ))


def read_credentials():
    saved = {}
    try:
        saved = json.loads((runtime_home() / "secrets.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    return {
        "nvidia_api_key": os.getenv("NVIDIA_API_KEY", "") or saved.get("nvidia_api_key", ""),
        "ngrok_authtoken": os.getenv("NGROK_AUTHTOKEN", "") or saved.get("ngrok_authtoken", ""),
    }


def main():
    values = read_credentials()
    if not values["nvidia_api_key"]:
        raise SystemExit("NVIDIA API key missing. Re-run the notebook and enter it at the hidden prompt.")
    if not values["ngrok_authtoken"]:
        raise SystemExit("ngrok token missing. Re-run the notebook and enter it at the hidden prompt.")

    # Keep the ngrok config beside the runtime secrets, isolated from stale user-level configs.
    home = runtime_home()
    home.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(home, stat.S_IRWXU)
    except OSError:
        pass
    ngrok_config = conf.PyngrokConfig(
        config_path=str(home / "ngrok.yml"),
        config_version="3",
    )

    # A fresh password protects the public ngrok tunnel from unauthorised visitors.
    workspace_password = token_secrets.token_urlsafe(18)
    os.environ["VIDEO_PRODUCER_PASSWORD"] = workspace_password

    # pyngrok/ngrok refuses to add an authtoken when one is already present.
    # This app owns an isolated runtime config, so recreate it on every launch;
    # the source token remains in the permission-restricted secrets.json file.
    Path(ngrok_config.config_path).unlink(missing_ok=True)
    ngrok.set_auth_token(values["ngrok_authtoken"], pyngrok_config=ngrok_config)
    try:
        os.chmod(ngrok_config.config_path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass

    port = int(os.getenv("PORT", "8000"))
    # pyngrok's v3 endpoint API expects an upstream and bindings. The legacy
    # bind_tls option is translated to "schemes", which v3 endpoints reject.
    tunnel = ngrok.connect(
        upstream={"url": f"http://127.0.0.1:{port}"},
        bindings=["public"],
        pyngrok_config=ngrok_config,
    )
    public_url = tunnel.public_url
    os.environ["VIDEO_PRODUCER_ALLOWED_HOST"] = urlsplit(public_url).hostname or ""

    print("\n" + "=" * 68)
    print("AI VIDEO PRODUCER STUDIO IS READY")
    print("WORKSPACE URL: " + public_url)
    print("LOGIN USER: producer")
    print("LOGIN PASSWORD: " + workspace_password)
    print("Keep this notebook cell running while you use the studio.")
    print("Do not share the URL or password. They grant access to this live runtime.")
    print("=" * 68 + "\n", flush=True)

    uvicorn.run("app.main:app", host="0.0.0.0", port=port, log_level="info")


if __name__ == "__main__":
    main()

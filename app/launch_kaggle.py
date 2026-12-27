from __future__ import annotations

import json
import os
import secrets as token_secrets
from pathlib import Path

import uvicorn
from pyngrok import ngrok


def read_credentials():
    home = Path(os.getenv(
        "VIDEO_PRODUCER_HOME",
        "/kaggle/working/.video_producer" if Path("/kaggle/working").exists() else str(Path.home() / ".video_producer")
    ))
    saved = {}
    try:
        saved = json.loads((home / "secrets.json").read_text(encoding="utf-8"))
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

    # A fresh password protects the public ngrok tunnel from unauthorised visitors.
    workspace_password = token_secrets.token_urlsafe(18)
    os.environ["VIDEO_PRODUCER_PASSWORD"] = workspace_password

    ngrok.set_auth_token(values["ngrok_authtoken"])
    port = int(os.getenv("PORT", "8000"))
    tunnel = ngrok.connect(port, bind_tls=True)
    public_url = tunnel.public_url.replace("http://", "https://", 1)
    from urllib.parse import urlsplit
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

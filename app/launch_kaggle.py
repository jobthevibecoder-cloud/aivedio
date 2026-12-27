from __future__ import annotations

import os
import uvicorn
from pyngrok import ngrok

from .main import secrets

def main():
    values = secrets()
    if not values["nvidia_api_key"]:
        raise SystemExit("NVIDIA API key missing. Re-run the notebook and enter it at the hidden prompt.")
    if not values["ngrok_authtoken"]:
        raise SystemExit("ngrok token missing. Re-run the notebook and enter it at the hidden prompt.")
    ngrok.set_auth_token(values["ngrok_authtoken"])
    port = int(os.getenv("PORT", "8000"))
    tunnel = ngrok.connect(port, bind_tls=True)
    url = tunnel.public_url.replace("http://", "https://", 1)
    print("\\n" + "=" * 66)
    print("AI VIDEO PRODUCER STUDIO READY")
    print("Open this URL in your browser:")
    print(url)
    print("Keep this notebook cell running. Do not share this tunnel URL.")
    print("=" * 66 + "\\n", flush=True)
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, log_level="info")

if __name__ == "__main__":
    main()

"""One origin for the game, OpenAPI and API. No access logs or secret output."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from sqlalchemy.engine import make_url

from app.bootstrap import bootstrap
from app.demo import demo


def start() -> None:
    os.environ["CORS_ORIGINS"] = ""
    if os.getenv("ENVIRONMENT") == "production":
        url = make_url(os.environ["DATABASE_URL"])
        if not (url.host or "").endswith(".neon.tech") or "-pooler." in url.host:
            raise ValueError("A direct Neon endpoint is required")
        if url.query.get("sslmode") not in {"require", "verify-full"}:
            raise ValueError("TLS is required")
        os.environ["PGSSLMODE"] = url.query["sslmode"]
    with TemporaryDirectory() as work:
        bootstrap(Path(work))
    hosted = os.getenv("RENDER") == "true" or bool(os.getenv("RAILWAY_SERVICE_ID"))
    uvicorn.run(demo(), host="0.0.0.0" if hosted else "127.0.0.1",
                port=int(os.getenv("PORT", "8000")), access_log=False,
                server_header=False, log_level="warning")


if __name__ == "__main__":
    try:
        start()
    except Exception as error:
        raise SystemExit(f"Startup failed ({type(error).__name__})") from None

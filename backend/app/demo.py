"""One local origin for a prebuilt UI and the API, independent of Docker."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.main import create_app

dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def demo() -> FastAPI:
    if not (dist / "index.html").is_file():
        raise RuntimeError("Run npm ci and npm run build in frontend first.")
    app = create_app()
    app.mount("/", StaticFiles(directory=dist, html=True), name="shop")
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(demo(), host="127.0.0.1", port=15175, access_log=False)

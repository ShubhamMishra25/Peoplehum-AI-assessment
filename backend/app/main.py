from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse

from backend.app.config import get_settings

ROOT_DIR = Path(__file__).resolve().parents[2]
FRONTEND_DIR = ROOT_DIR / "frontend"

app = FastAPI(title="AI Game Master", version="0.1.0")


@app.get("/api/health")
def health() -> dict[str, bool]:
    """Readiness check required by the evaluation harness."""
    return {"ok": True}


@app.get("/")
def index() -> FileResponse:
    """Serve the web UI entrypoint."""
    return FileResponse(FRONTEND_DIR / "index.html")


if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=settings.port, reload=True)

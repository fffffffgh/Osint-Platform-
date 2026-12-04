
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import settings
from backend.api.health import router as health_router
from backend.api.cases import router as cases_router
from backend.api.scopes import router as scopes_router
from backend.api.projects import router as projects_router

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Local OSINT investigation platform",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)


app.mount(
    "/static",
    StaticFiles(directory=FRONTEND_DIR),
    name="static",
)


app.include_router(health_router, prefix="/api")
app.include_router(cases_router, prefix="/api")
app.include_router(scopes_router, prefix="/api")
app.include_router(projects_router, prefix="/api")

@app.get("/", include_in_schema=False)
async def dashboard():
    return FileResponse(FRONTEND_DIR / "index.html")

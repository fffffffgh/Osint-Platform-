
from fastapi import APIRouter

router = APIRouter(tags=["System"])


@router.get("/health")
async def health_check():
    return {
        "status": "ok",
        "application": "OSINT Platform",
        "version": "0.1.0",
        "message": "Backend is running",
    }

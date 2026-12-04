"""1. App/router structure (same place as routers/health.py in the HAIC project) - a router without a prefix"""
from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}

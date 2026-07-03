from fastapi import APIRouter, Depends
from datetime import datetime

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "peoples-priorities",
        "timestamp": datetime.utcnow().isoformat(),
    }


@router.get("/")
async def root():
    return {
        "service": "People's Priorities API",
        "version": "0.1.0",
        "docs": "/docs",
    }

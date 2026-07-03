from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, status
from typing import Optional
import json
import logging

from ..database.supabase_client import get_supabase
from ..database.models import PostCreate, PostResponse, UserInfo
from ..middleware.auth import get_current_user, get_optional_user
from ..services.storage_service import get_storage_service
from ..services.queue_service import get_queue_service
from ..config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["submissions"])
settings = get_settings()


@router.post("/submissions", status_code=status.HTTP_202_ACCEPTED)
async def create_submission(
    description: str = Form(...),
    title: Optional[str] = Form(None),
    ward: Optional[str] = Form(None),
    latitude: Optional[float] = Form(None),
    longitude: Optional[float] = Form(None),
    language: str = Form("en"),
    media: Optional[UploadFile] = File(None),
    user: UserInfo = Depends(get_current_user),
    supabase=Depends(get_supabase),
    storage=Depends(get_storage_service),
    queue=Depends(get_queue_service),
):
    if not description.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Description is required",
        )

    if not user.constituency_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User must have a constituency assigned",
        )

    media_urls = []

    if media and media.filename:
        allowed_types = {
            "image/jpeg", "image/png", "image/webp", "image/gif",
            "video/mp4", "video/webm",
            "audio/mpeg", "audio/wav", "audio/ogg", "audio/webm",
        }
        if media.content_type and media.content_type not in allowed_types:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported media type: {media.content_type}. Allowed: images, videos, audio",
            )

        max_size = 10 * 1024 * 1024
        content = await media.read()
        if len(content) > max_size:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File too large. Maximum size is 10MB",
            )

        try:
            url = await storage.upload(
                file_bytes=content,
                content_type=media.content_type or "application/octet-stream",
                filename=media.filename,
            )
            media_urls.append(url)
        except Exception as e:
            logger.error(f"Failed to upload media: {e}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to upload media file",
            )

    try:
        post_data = {
            "user_id": user.id,
            "constituency_id": user.constituency_id,
            "title": title,
            "description": description,
            "ward": ward or user.ward,
            "language": language,
            "latitude": latitude,
            "longitude": longitude,
            "media_urls": json.dumps(media_urls),
            "status": "pending",
        }

        result = supabase.table("posts").insert(post_data).execute()

        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create submission",
            )

        post_id = result.data[0]["id"]

        await queue.publish({
            "post_id": post_id,
            "has_media": bool(media_urls),
            "language": language,
            "constituency_id": user.constituency_id,
        })

        logger.info(f"Submission created: {post_id} for constituency {user.constituency_id}")

        return {
            "post_id": post_id,
            "status": "pending",
            "message": "Submission received. Processing will complete shortly.",
        }

    except Exception as e:
        logger.error(f"Failed to create submission: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process submission",
        )


@router.get("/submissions", response_model=list[dict])
async def list_submissions(
    page: int = 1,
    per_page: int = 20,
    user: UserInfo = Depends(get_current_user),
    supabase=Depends(get_supabase),
):
    offset = (page - 1) * per_page

    query = supabase.table("posts") \
        .select("*") \
        .eq("constituency_id", user.constituency_id) \
        .order("created_at", desc=True) \
        .range(offset, offset + per_page - 1)

    if user.role == "citizen":
        query = query.eq("user_id", user.id)

    result = query.execute()
    return result.data


@router.get("/submissions/{post_id}")
async def get_submission(
    post_id: str,
    user: UserInfo = Depends(get_current_user),
    supabase=Depends(get_supabase),
):
    query = supabase.table("posts") \
        .select("*, post_enrichments(*)") \
        .eq("id", post_id) \
        .eq("constituency_id", user.constituency_id)

    if user.role == "citizen":
        query = query.eq("user_id", user.id)

    result = query.execute()

    if not result.data:
        raise HTTPException(status_code=404, detail="Submission not found")

    return result.data[0]

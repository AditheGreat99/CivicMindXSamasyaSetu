from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from supabase import create_client
from ..config import get_settings
from ..database.models import UserInfo
import logging

logger = logging.getLogger(__name__)
security = HTTPBearer(auto_error=False)

settings = get_settings()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> UserInfo:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization header",
        )

    token = credentials.credentials

    try:
        if not settings.supabase_url or not settings.supabase_anon_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Auth not configured",
            )

        client = create_client(settings.supabase_url, settings.supabase_anon_key)
        user_data = client.auth.get_user(token)

        if not user_data or not user_data.user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
            )

        user = user_data.user

        user_info = UserInfo(
            id=user.id,
            role=user.user_metadata.get("role", "citizen"),
            constituency_id=user.user_metadata.get("constituency_id"),
            ward=user.user_metadata.get("ward"),
            phone=user.phone,
        )

        return user_info

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Auth error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed",
        )


async def require_official(
    user: UserInfo = Depends(get_current_user),
) -> UserInfo:
    if user.role not in ("official", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requires official or admin role",
        )
    return user


async def require_admin(
    user: UserInfo = Depends(get_current_user),
) -> UserInfo:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requires admin role",
        )
    return user


async def get_optional_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> UserInfo | None:
    if not credentials:
        return None
    try:
        return await get_current_user(credentials)
    except HTTPException:
        return None

from pydantic import BaseModel, Field
from typing import Optional, Any
from datetime import datetime
from uuid import UUID


class PostCreate(BaseModel):
    title: Optional[str] = None
    description: str
    ward: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    language: str = "en"


class PostResponse(BaseModel):
    id: UUID
    user_id: UUID
    constituency_id: str
    title: Optional[str]
    description: str
    ward: Optional[str]
    language: str
    media_urls: list[str]
    status: str
    created_at: datetime
    updated_at: datetime


class PostEnrichment(BaseModel):
    id: UUID
    post_id: UUID
    category: Optional[str]
    subcategory: Optional[str]
    sentiment: Optional[str]
    sentiment_score: Optional[float]
    urgency: Optional[str]
    urgency_score: Optional[float]
    transcription: Optional[str]
    translated_text: Optional[str]
    created_at: datetime


class IssueCluster(BaseModel):
    id: UUID
    constituency_id: str
    title: Optional[str]
    category: Optional[str]
    ward: Optional[str]
    post_count: int
    priority_score: float
    priority_tier: str
    status: str
    created_at: datetime
    updated_at: datetime


class UserInfo(BaseModel):
    id: str
    role: str = "citizen"
    constituency_id: Optional[str] = None
    ward: Optional[str] = None
    phone: Optional[str] = None


class ErrorResponse(BaseModel):
    detail: str
    code: Optional[str] = None

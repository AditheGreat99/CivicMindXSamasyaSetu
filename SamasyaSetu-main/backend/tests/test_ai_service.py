import json
from unittest.mock import MagicMock, AsyncMock
import pytest

from app.services.ai_service import AIService, CLASSIFICATION_PROMPT


@pytest.fixture
def ai_service():
    return AIService(api_key="test-key")


@pytest.mark.asyncio
async def test_classify_returns_expected_fields(ai_service, monkeypatch):
    mock_result = MagicMock()
    mock_result.text = json.dumps({
        "category": "roads",
        "subcategory": "pothole",
        "sentiment": "negative",
        "sentiment_score": 0.2,
        "urgency": "high",
        "urgency_score": 0.8,
        "summary": "Pothole needs repair",
        "tags": ["roads", "pothole", "danger"],
    })
    ai_service.client.models.generate_content = MagicMock(return_value=mock_result)
    result = await ai_service.classify("There is a large pothole on the main road", "en")
    assert result["category"] == "roads"
    assert result["sentiment"] == "negative"
    assert result["urgency"] == "high"
    assert result["subcategory"] == "pothole"


@pytest.mark.asyncio
async def test_classify_error_returns_fallback(ai_service, monkeypatch):
    ai_service.client.models.generate_content = MagicMock(
        side_effect=Exception("API error")
    )
    result = await ai_service.classify("test", "en")
    assert result == {
        "category": "other",
        "subcategory": "unclassified",
        "sentiment": "neutral",
        "sentiment_score": 0.5,
        "urgency": "low",
        "urgency_score": 0.0,
        "summary": "",
        "tags": [],
    }


@pytest.mark.asyncio
async def test_classify_handles_non_json(ai_service, monkeypatch):
    mock_bad = MagicMock()
    mock_bad.text = "not json at all"
    ai_service.client.models.generate_content = MagicMock(return_value=mock_bad)
    result = await ai_service.classify("test", "en")
    assert result["category"] == "other"


@pytest.mark.asyncio
async def test_embedding_returns_768_dims(ai_service, monkeypatch):
    mock_emb = MagicMock()
    mock_emb.values = [0.1 * i for i in range(768)]
    mock_result = MagicMock()
    mock_result.embeddings = [mock_emb]
    ai_service.client.models.embed_content = MagicMock(return_value=mock_result)
    emb = await ai_service.generate_embedding("test text")
    assert len(emb) == 768
    assert all(isinstance(v, float) for v in emb)
    assert emb[0] == 0.0
    assert emb[1] == 0.1


@pytest.mark.asyncio
async def test_embedding_error_returns_zeros(ai_service, monkeypatch):
    ai_service.client.models.embed_content = MagicMock(
        side_effect=Exception("Embedding error")
    )
    emb = await ai_service.generate_embedding("test")
    assert len(emb) == 768
    assert emb == [0.0] * 768


def test_classification_prompt_contains_categories():
    categories = [
        "infrastructure", "water", "sanitation", "electricity",
        "roads", "healthcare", "education", "public_safety",
        "environment", "housing", "transportation", "agriculture",
        "digital_services", "other",
    ]
    for cat in categories:
        assert cat in CLASSIFICATION_PROMPT, f"{cat} missing from prompt"

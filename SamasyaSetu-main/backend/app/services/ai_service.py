import json
import logging
from typing import Any
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

CLASSIFICATION_PROMPT = """You are a civic issue classifier for Indian constituency development planning.
Analyze the citizen's feedback and return a JSON object with these fields:
- category: one of ["infrastructure", "water", "sanitation", "electricity", "roads", "healthcare", "education", "public_safety", "environment", "housing", "transportation", "agriculture", "digital_services", "other"]
- subcategory: a more specific 2-4 word phrase describing the issue
- sentiment: one of ["positive", "neutral", "negative", "angry"]
- sentiment_score: float 0.0 to 1.0 (0=very negative, 1=very positive)
- urgency: one of ["low", "medium", "high", "critical"]
- urgency_score: float 0.0 to 1.0 (0=not urgent, 1=extremely urgent)
- summary: one sentence summary in English (max 20 words)
- tags: array of 2-4 relevant tags (single words)

Consider Indian urban/rural context. "Critical" urgency = immediate safety hazard or health emergency.
"High" = severe disruption to daily life. "Medium" = important but manageable. "Low" = cosmetic or minor."""  # noqa: E501


class AIService:
    def __init__(self, api_key: str):
        self.client = genai.Client(api_key=api_key)
        self.class_model = "models/gemini-2.5-flash"
        self.embed_model = "models/gemini-embedding-001"

    async def classify(self, text: str, language: str = "en") -> dict[str, Any]:
        contents = f"[Language: {language}]\nCitizen Feedback: {text}"
        try:
            response = self.client.models.generate_content(
                model=self.class_model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=CLASSIFICATION_PROMPT,
                    temperature=0.2,
                    response_mime_type="application/json",
                ),
            )
            result = json.loads(response.text)
            logger.info(
                "Classification: category=%s sentiment=%s urgency=%s",
                result.get("category"),
                result.get("sentiment"),
                result.get("urgency"),
            )
            return result
        except Exception as e:
            logger.error("Classification failed: %s", e)
            return {
                "category": "other",
                "subcategory": "unclassified",
                "sentiment": "neutral",
                "sentiment_score": 0.5,
                "urgency": "low",
                "urgency_score": 0.0,
                "summary": "",
                "tags": [],
            }

    async def generate_embedding(self, text: str) -> list[float]:
        try:
            result = self.client.models.embed_content(
                model=self.embed_model,
                contents=text,
                config=types.EmbedContentConfig(output_dimensionality=768),
            )
            return result.embeddings[0].values
        except Exception as e:
            logger.error("Embedding generation failed: %s", e)
            return [0.0] * 768

"""
app/services/ollama.py

Async Ollama API client for document type identification and field extraction.

Uses Ollama's JSON mode (format="json") to constrain output to valid JSON.
Two-step process:
  1. identify_document_type()  — classifies the document
  2. extract_fields()          — extracts structured fields using the type-specific schema

Both calls include retry logic for malformed JSON responses.
"""

import json
import logging
import time
from typing import Any

import httpx

from app.config import settings
from app.core.exceptions import OllamaConnectionError, ExtractionError
from app.schemas.extraction import get_schema_for_type, get_required_fields

logger = logging.getLogger(__name__)

# ── Prompts ───────────────────────────────────────────────────────────────────

_IDENTIFY_SYSTEM = """You are a document classification assistant.
Analyze the provided document text and identify its type.
Respond with ONLY a JSON object in this exact format:
{"document_type": "<type>", "confidence": <0.0-1.0>, "reasoning": "<brief reason>"}
Valid document_type values: invoice, resume, purchase_order, contract, receipt, unknown
"""

_EXTRACT_SYSTEM = """You are a precise document data extraction assistant.
Extract the requested fields from the provided document text.
Rules:
- Return ONLY valid JSON matching the schema provided.
- If a field is not found in the document, use null.
- For dates, use YYYY-MM-DD format when possible.
- For amounts, return numbers only (no currency symbols).
- Do not invent or guess values — only extract what is explicitly stated.
"""


# ── Client ────────────────────────────────────────────────────────────────────

class OllamaClient:
    """
    Async HTTP client for the Ollama REST API.
    Uses httpx.AsyncClient for non-blocking calls.
    """

    def __init__(self):
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.model = settings.ollama_model
        self.timeout = settings.ollama_timeout_seconds

    async def _chat(
        self,
        system_prompt: str,
        user_message: str,
        json_mode: bool = True,
    ) -> dict[str, Any]:
        """
        Make a single /api/chat request to Ollama.
        Returns the parsed JSON content of the assistant's response.
        Raises OllamaConnectionError if Ollama is unreachable.
        """
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            "stream": False,
            "options": {
                "temperature": 0.0,   # deterministic output for extraction
                "num_predict": 2048,
            },
        }
        if json_mode:
            payload["format"] = "json"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
                content = data["message"]["content"]
                return json.loads(content)

        except httpx.ConnectError:
            raise OllamaConnectionError()
        except httpx.TimeoutException:
            raise ExtractionError(
                f"Ollama did not respond within {self.timeout}s. "
                "Try a smaller model (e.g. phi3:mini)."
            )
        except httpx.HTTPStatusError as exc:
            raise ExtractionError(f"Ollama HTTP error: {exc.response.status_code}")
        except json.JSONDecodeError as exc:
            raise ExtractionError(f"Ollama returned invalid JSON: {exc}")

    async def identify_document_type(self, text: str) -> dict[str, Any]:
        """
        Step 1: Ask Ollama to classify the document.

        Returns:
            {"document_type": str, "confidence": float, "reasoning": str}
        """
        # Truncate text to avoid exceeding context window
        truncated = text[:4000] if len(text) > 4000 else text
        user_msg = f"Classify this document:\n\n{truncated}"

        for attempt in range(settings.max_extraction_retries):
            try:
                result = await self._chat(_IDENTIFY_SYSTEM, user_msg)
                doc_type = result.get("document_type", "unknown").lower()
                # Normalise aliases
                if doc_type not in (
                    "invoice", "resume", "purchase_order", "contract", "receipt", "unknown"
                ):
                    doc_type = "unknown"
                return {
                    "document_type": doc_type,
                    "confidence": float(result.get("confidence", 0.5)),
                    "reasoning": result.get("reasoning", ""),
                }
            except ExtractionError as exc:
                if attempt == settings.max_extraction_retries - 1:
                    raise
                logger.warning(
                    "Document type identification attempt %d failed: %s", attempt + 1, exc
                )

        return {"document_type": "unknown", "confidence": 0.0, "reasoning": ""}

    async def extract_fields(
        self, text: str, document_type: str
    ) -> dict[str, Any]:
        """
        Step 2: Extract structured fields from the document text.

        Args:
            text:          The raw text extracted by OCR/pypdf.
            document_type: One of: invoice, resume, purchase_order, contract,
                           receipt, unknown.

        Returns:
            Dict of extracted fields (matches the document's Pydantic schema).
        """
        schema_class = get_schema_for_type(document_type)
        schema_json = json.dumps(schema_class.model_json_schema(), indent=2)

        truncated = text[:6000] if len(text) > 6000 else text
        user_msg = (
            f"Extract fields from this {document_type} document.\n\n"
            f"Required JSON schema:\n{schema_json}\n\n"
            f"Document text:\n{truncated}"
        )

        for attempt in range(settings.max_extraction_retries):
            try:
                result = await self._chat(_EXTRACT_SYSTEM, user_msg)
                return result
            except ExtractionError as exc:
                if attempt == settings.max_extraction_retries - 1:
                    raise
                logger.warning(
                    "Field extraction attempt %d failed: %s", attempt + 1, exc
                )

        return {}


# ── Health check ──────────────────────────────────────────────────────────────

async def check_ollama_health() -> dict[str, Any]:
    """
    Check whether Ollama is reachable and the configured model is available.
    Used by the /health/ollama endpoint.
    """
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(
                f"{settings.ollama_base_url.rstrip('/')}/api/tags"
            )
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
            model_available = any(
                settings.ollama_model in m for m in models
            )
            return {
                "status": "healthy",
                "available_models": models,
                "configured_model": settings.ollama_model,
                "model_available": model_available,
            }
    except httpx.ConnectError:
        return {
            "status": "unavailable",
            "error": "Cannot connect to Ollama",
            "configured_model": settings.ollama_model,
        }
    except Exception as exc:
        return {
            "status": "error",
            "error": str(exc),
        }


# ── Module-level singleton ────────────────────────────────────────────────────
ollama_client = OllamaClient()

"""
app/services/validator.py

Validates Ollama's raw extraction output against the document-type Pydantic schema.
Computes a confidence score based on how many required fields were successfully extracted.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from app.schemas.extraction import get_schema_for_type, get_required_fields
from app.config import settings

logger = logging.getLogger(__name__)


# ── Result dataclass ──────────────────────────────────────────────────────────

class ValidationResult:
    """
    Result of validating and scoring an extraction.

    Attributes:
        is_valid:         True if Pydantic validation passed.
        validated_data:   Cleaned, coerced data dict (None if validation failed).
        validation_errors: List of human-readable error strings.
        confidence_score: Float 0.0–1.0 reflecting extraction quality.
        requires_review:  True if confidence < threshold or validation failed.
        field_scores:     Per-field presence scores (1.0 present, 0.0 missing).
    """

    def __init__(
        self,
        is_valid: bool,
        validated_data: dict[str, Any] | None,
        validation_errors: list[str],
        confidence_score: float,
        field_scores: dict[str, float],
    ):
        self.is_valid = is_valid
        self.validated_data = validated_data
        self.validation_errors = validation_errors
        self.confidence_score = confidence_score
        self.field_scores = field_scores
        self.requires_review = (
            not is_valid
            or confidence_score < settings.confidence_threshold
        )

    def __repr__(self) -> str:
        return (
            f"<ValidationResult valid={self.is_valid} "
            f"confidence={self.confidence_score:.2f} "
            f"requires_review={self.requires_review}>"
        )


def validate_and_score(
    raw_data: dict[str, Any],
    document_type: str,
) -> ValidationResult:
    """
    Validate raw LLM output against the document schema and compute a score.

    Args:
        raw_data:      The dict returned by OllamaClient.extract_fields().
        document_type: Document type string (e.g. "invoice").

    Returns:
        ValidationResult with score, errors, and review flag.
    """
    schema_class = get_schema_for_type(document_type)
    required_fields = get_required_fields(document_type)

    # ── Step 1: Pydantic validation ───────────────────────────────────────────
    validation_errors: list[str] = []
    validated_data: dict[str, Any] | None = None
    is_valid = False

    try:
        parsed = schema_class.model_validate(raw_data)
        validated_data = parsed.model_dump()
        is_valid = True
    except ValidationError as exc:
        for err in exc.errors():
            field = " → ".join(str(loc) for loc in err["loc"])
            validation_errors.append(f"{field}: {err['msg']}")
        logger.info(
            "Validation errors for %s document: %s",
            document_type,
            validation_errors,
        )
        # Still store the raw data even if validation fails
        validated_data = raw_data

    # ── Step 2: Per-field presence scoring ───────────────────────────────────
    # Score = fraction of required fields that are non-null and non-empty
    field_scores: dict[str, float] = {}
    data_to_score = validated_data or raw_data

    for field in required_fields:
        value = data_to_score.get(field)
        if value is None:
            field_scores[field] = 0.0
        elif isinstance(value, str) and not value.strip():
            field_scores[field] = 0.0
        elif isinstance(value, list) and len(value) == 0:
            field_scores[field] = 0.5  # list present but empty → partial
        else:
            field_scores[field] = 1.0

    # ── Step 3: Overall confidence score ─────────────────────────────────────
    if required_fields:
        base_score = sum(field_scores.values()) / len(required_fields)
    else:
        # Unknown document type — score based on how many fields are non-null
        all_values = list((data_to_score or {}).values())
        non_null = sum(1 for v in all_values if v is not None)
        base_score = (non_null / max(len(all_values), 1)) * 0.6  # cap at 0.6

    # Penalise if validation errors found
    if validation_errors:
        penalty = min(0.15 * len(validation_errors), 0.3)
        confidence_score = max(0.0, base_score - penalty)
    else:
        confidence_score = base_score

    return ValidationResult(
        is_valid=is_valid,
        validated_data=validated_data,
        validation_errors=validation_errors,
        confidence_score=round(confidence_score, 4),
        field_scores=field_scores,
    )

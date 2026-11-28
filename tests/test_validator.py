"""
tests/test_validator.py

Unit tests for the validation and confidence scoring engine.
"""

import pytest

from app.services.validator import validate_and_score


class TestInvoiceValidation:
    """Test validate_and_score with invoice-type documents."""

    def test_complete_invoice(self):
        """A fully populated invoice should score 1.0 and not require review."""
        raw = {
            "invoice_number": "INV-2024-001",
            "vendor_name": "Acme Corp",
            "total_amount": 1234.56,
            "invoice_date": "2024-01-15",
            "line_items": [
                {"description": "Widget A", "quantity": 10, "unit_price": 123.45}
            ],
            "due_date": "2024-02-15",
        }
        result = validate_and_score(raw, "invoice")
        assert result.confidence_score == 1.0
        assert result.requires_review is False
        assert result.validation_errors == []

    def test_incomplete_invoice(self):
        """An invoice with only some fields should score below threshold."""
        raw = {
            "invoice_number": "INV-002",
            # missing vendor_name, total_amount, etc.
        }
        result = validate_and_score(raw, "invoice")
        assert result.confidence_score < 0.80
        assert result.requires_review is True

    def test_empty_invoice(self):
        """An empty dict should score very low."""
        result = validate_and_score({}, "invoice")
        assert result.confidence_score < 0.5
        assert result.requires_review is True


class TestResumeValidation:
    """Test validate_and_score with resume-type documents."""

    def test_complete_resume(self):
        """A fully populated resume should score 1.0."""
        raw = {
            "full_name": "Jane Doe",
            "email": "jane@example.com",
            "phone": "+1-555-0100",
            "skills": ["Python", "FastAPI"],
            "work_experience": [
                {"company": "TechCo", "title": "Engineer", "duration": "2 years"}
            ],
            "education": [
                {"institution": "MIT", "degree": "BS CS", "year": "2020"}
            ],
        }
        result = validate_and_score(raw, "resume")
        assert result.confidence_score == 1.0
        assert result.requires_review is False


class TestUnknownDocumentType:
    """Test validate_and_score with unknown document types."""

    def test_unknown_type_returns_data_as_is(self):
        """Unknown types should still return validated data."""
        raw = {"some_field": "some_value"}
        result = validate_and_score(raw, "unknown")
        assert result.validated_data is not None
        assert result.confidence_score >= 0.0

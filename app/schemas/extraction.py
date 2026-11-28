"""
app/schemas/extraction.py

Pydantic v2 schemas that define the structured output expected from Ollama
for each document type. These serve two purposes:
  1. Build the JSON schema sent to Ollama (so it knows what fields to extract).
  2. Validate Ollama's response before storing it.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


# ── Shared sub-schemas ────────────────────────────────────────────────────────

class LineItem(BaseModel):
    """A single line item in an invoice or purchase order."""
    description: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    total: float | None = None


class WorkExperience(BaseModel):
    """One entry in a resume's work history."""
    company: str | None = None
    title: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    description: str | None = None


class Education(BaseModel):
    """One education entry in a resume."""
    institution: str | None = None
    degree: str | None = None
    field_of_study: str | None = None
    graduation_year: str | None = None


# ── Document-type extraction schemas ──────────────────────────────────────────

class InvoiceExtraction(BaseModel):
    """Expected fields for an invoice document."""

    vendor_name: str | None = Field(None, description="Name of the vendor or supplier")
    vendor_address: str | None = Field(None, description="Vendor's full address")
    invoice_number: str | None = Field(None, description="Unique invoice identifier")
    invoice_date: str | None = Field(None, description="Invoice issue date (YYYY-MM-DD if possible)")
    due_date: str | None = Field(None, description="Payment due date")
    bill_to_name: str | None = Field(None, description="Name of the buyer/customer")
    bill_to_address: str | None = Field(None, description="Buyer's billing address")
    subtotal: float | None = Field(None, description="Subtotal before tax")
    tax_amount: float | None = Field(None, description="Tax or VAT amount")
    total_amount: float | None = Field(None, description="Total amount due")
    currency: str | None = Field(None, description="Currency code (e.g. USD, EUR, INR)")
    payment_terms: str | None = Field(None, description="Payment terms (e.g. Net 30)")
    line_items: list[LineItem] = Field(default_factory=list)

    # Required fields for validation — missing any lowers confidence score
    _required_fields: list[str] = ["vendor_name", "invoice_number", "total_amount"]


class ResumeExtraction(BaseModel):
    """Expected fields for a resume / CV document."""

    full_name: str | None = Field(None, description="Candidate's full name")
    email: str | None = Field(None, description="Email address")
    phone: str | None = Field(None, description="Phone number")
    location: str | None = Field(None, description="City, country")
    linkedin: str | None = Field(None, description="LinkedIn profile URL")
    summary: str | None = Field(None, description="Professional summary or objective")
    skills: list[str] = Field(default_factory=list, description="List of technical/professional skills")
    experience: list[WorkExperience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)

    _required_fields: list[str] = ["full_name", "email", "skills"]


class PurchaseOrderExtraction(BaseModel):
    """Expected fields for a purchase order document."""

    po_number: str | None = Field(None, description="Purchase order number")
    po_date: str | None = Field(None, description="Date the PO was issued")
    buyer_name: str | None = Field(None, description="Buyer organisation name")
    buyer_address: str | None = Field(None, description="Buyer's address")
    supplier_name: str | None = Field(None, description="Supplier/vendor name")
    supplier_address: str | None = Field(None, description="Supplier's address")
    delivery_date: str | None = Field(None, description="Expected delivery date")
    delivery_address: str | None = Field(None, description="Delivery location")
    total_amount: float | None = Field(None, description="Total PO value")
    currency: str | None = Field(None, description="Currency code")
    payment_terms: str | None = Field(None, description="Payment terms")
    line_items: list[LineItem] = Field(default_factory=list)

    _required_fields: list[str] = ["po_number", "buyer_name", "total_amount"]


class ContractExtraction(BaseModel):
    """Expected fields for a contract document."""

    contract_title: str | None = Field(None, description="Title or name of the contract")
    parties: list[str] = Field(default_factory=list, description="Names of all parties involved")
    effective_date: str | None = Field(None, description="Contract start date")
    expiry_date: str | None = Field(None, description="Contract end/expiry date")
    contract_value: float | None = Field(None, description="Monetary value if stated")
    currency: str | None = Field(None, description="Currency code")
    governing_law: str | None = Field(None, description="Jurisdiction/governing law")
    key_obligations: list[str] = Field(default_factory=list, description="Main obligations listed")
    termination_clause: str | None = Field(None, description="Summary of termination conditions")

    _required_fields: list[str] = ["contract_title", "parties", "effective_date"]


class ReceiptExtraction(BaseModel):
    """Expected fields for a receipt document."""

    merchant_name: str | None = Field(None, description="Store or merchant name")
    merchant_address: str | None = Field(None, description="Store address")
    receipt_date: str | None = Field(None, description="Date of purchase")
    receipt_number: str | None = Field(None, description="Receipt or transaction number")
    subtotal: float | None = Field(None, description="Subtotal before tax")
    tax_amount: float | None = Field(None, description="Tax amount")
    total_amount: float | None = Field(None, description="Total amount paid")
    currency: str | None = Field(None, description="Currency code")
    payment_method: str | None = Field(None, description="Cash, card, UPI, etc.")
    items: list[LineItem] = Field(default_factory=list)

    _required_fields: list[str] = ["merchant_name", "total_amount", "receipt_date"]


class UnknownDocumentExtraction(BaseModel):
    """
    Fallback schema when document type cannot be determined.
    Captures whatever the LLM finds.
    """
    document_description: str | None = None
    key_entities: list[str] = Field(default_factory=list)
    dates_found: list[str] = Field(default_factory=list)
    amounts_found: list[str] = Field(default_factory=list)
    raw_summary: str | None = None

    _required_fields: list[str] = []


# ── Registry: document type → schema class ───────────────────────────────────

EXTRACTION_SCHEMA_MAP: dict[str, type[BaseModel]] = {
    "invoice":        InvoiceExtraction,
    "resume":         ResumeExtraction,
    "purchase_order": PurchaseOrderExtraction,
    "contract":       ContractExtraction,
    "receipt":        ReceiptExtraction,
    "unknown":        UnknownDocumentExtraction,
}

REQUIRED_FIELDS_MAP: dict[str, list[str]] = {
    "invoice":        ["vendor_name", "invoice_number", "total_amount"],
    "resume":         ["full_name", "email", "skills"],
    "purchase_order": ["po_number", "buyer_name", "total_amount"],
    "contract":       ["contract_title", "parties", "effective_date"],
    "receipt":        ["merchant_name", "total_amount", "receipt_date"],
    "unknown":        [],
}


def get_schema_for_type(document_type: str) -> type[BaseModel]:
    """Return the extraction Pydantic schema for a given document type string."""
    return EXTRACTION_SCHEMA_MAP.get(document_type, UnknownDocumentExtraction)


def get_required_fields(document_type: str) -> list[str]:
    """Return the list of required field names for confidence scoring."""
    return REQUIRED_FIELDS_MAP.get(document_type, [])

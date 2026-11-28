# Sample Documents

This directory contains sample documents for testing DocuFlow AI's extraction pipeline.

## Files

| File | Type | Description |
|------|------|-------------|
| `invoice_sample.pdf` | Invoice | A sample invoice with vendor, line items, and totals |
| `resume_sample.pdf` | Resume | A sample resume with work experience and skills |

## Usage

### Via API (curl)
```bash
# Upload a sample invoice
curl -X POST http://localhost:8000/documents/upload \
  -H "Authorization: Bearer <your-token>" \
  -F "file=@samples/invoice_sample.pdf"

# Upload a sample resume
curl -X POST http://localhost:8000/documents/upload \
  -H "Authorization: Bearer <your-token>" \
  -F "file=@samples/resume_sample.pdf"
```

### Via Swagger UI
1. Open http://localhost:8000/docs
2. Authenticate via the **Authorize** button (login first at `/auth/login`)
3. Navigate to **POST /documents/upload**
4. Click **Try it out**, select a file, and **Execute**

## Generating Your Own Test PDFs

```python
from reportlab.pdfgen import canvas

c = canvas.Canvas("my_invoice.pdf")
c.drawString(72, 750, "Invoice #INV-2024-001")
c.drawString(72, 730, "Vendor: Acme Corp")
c.drawString(72, 710, "Total: $1,234.56")
c.save()
```

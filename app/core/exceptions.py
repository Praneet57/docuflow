"""
app/core/exceptions.py

Custom exception classes and FastAPI exception handlers.
Register handlers in main.py with app.add_exception_handler().
"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


# ── Custom exceptions ─────────────────────────────────────────────────────────

class DocuFlowException(Exception):
    """Base exception for all DocuFlow errors."""
    def __init__(self, message: str, status_code: int = 500):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class FileTooLargeError(DocuFlowException):
    def __init__(self, max_mb: int):
        super().__init__(
            f"File exceeds the maximum allowed size of {max_mb} MB.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )


class UnsupportedFileTypeError(DocuFlowException):
    def __init__(self, mime_type: str):
        super().__init__(
            f"File type '{mime_type}' is not supported. "
            "Accepted types: PDF, DOCX, JPG, PNG.",
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )


class DuplicateDocumentError(DocuFlowException):
    def __init__(self, existing_id: str):
        super().__init__(
            f"This document was already uploaded. Existing document ID: {existing_id}.",
            status_code=status.HTTP_409_CONFLICT,
        )


class DocumentNotFoundError(DocuFlowException):
    def __init__(self, document_id: str):
        super().__init__(
            f"Document '{document_id}' not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ExtractionError(DocuFlowException):
    def __init__(self, reason: str):
        super().__init__(
            f"AI extraction failed: {reason}",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )


class OllamaConnectionError(DocuFlowException):
    def __init__(self):
        super().__init__(
            "Cannot connect to Ollama. Make sure Ollama is running and a model is pulled.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


# ── Exception handlers ────────────────────────────────────────────────────────

def register_exception_handlers(app: FastAPI) -> None:
    """
    Register all custom exception handlers on the FastAPI app.
    Call this in main.py after creating the app instance.
    """

    @app.exception_handler(DocuFlowException)
    async def docuflow_exception_handler(
        request: Request, exc: DocuFlowException
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": type(exc).__name__,
                "message": exc.message,
                "path": str(request.url.path),
            },
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "InternalServerError",
                "message": "An unexpected error occurred. Please try again.",
                "path": str(request.url.path),
            },
        )

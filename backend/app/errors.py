from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.logging_config import correlation_id_var


class DomainError(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        error_type: str,
        title: str,
        detail: str,
        extensions: dict[str, object] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error_type = error_type
        self.title = title
        self.detail = detail
        self.extensions = extensions or {}


class DuplicateInvoiceError(DomainError):
    def __init__(self, file_hash: str, existing_invoice_id: str) -> None:
        super().__init__(
            status_code=409,
            error_type="https://reconflow.dev/errors/duplicate-invoice",
            title="Duplicate Invoice Detected",
            detail=f"Invoice with SHA-256 {file_hash} has already been ingested.",
            extensions={
                "file_hash": file_hash,
                "existing_invoice_id": existing_invoice_id,
            },
        )


class MathValidationError(DomainError):
    def __init__(self, detail: str, expected: str, reported: str) -> None:
        super().__init__(
            status_code=422,
            error_type="https://reconflow.dev/errors/math-integrity-failed",
            title="Invoice Arithmetic Verification Failed",
            detail=detail,
            extensions={"expected_total": expected, "reported_total": reported},
        )


class NotFoundError(DomainError):
    def __init__(self, entity: str, identifier: str) -> None:
        super().__init__(
            status_code=404,
            error_type="https://reconflow.dev/errors/not-found",
            title=f"{entity} Not Found",
            detail=f"{entity} '{identifier}' does not exist.",
        )


class InvalidApprovalTokenError(DomainError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=403,
            error_type="https://reconflow.dev/errors/invalid-approval-token",
            title="Approval Authorization Rejected",
            detail=detail,
        )


class StateConflictError(DomainError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=409,
            error_type="https://reconflow.dev/errors/invalid-state-transition",
            title="Invalid Invoice State Transition",
            detail=detail,
        )


class ExtractionUnavailable(DomainError):
    def __init__(self) -> None:
        super().__init__(status_code=503, error_type="https://reconflow.dev/errors/extraction-unavailable",
                         title="Extraction temporarily unavailable",
                         detail="Retry after the extraction provider becomes available.")


class ExtractionError(DomainError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=422,
            error_type="https://reconflow.dev/errors/extraction-failed",
            title="Document Extraction Failed",
            detail=detail,
        )


def problem_response(
    *,
    request: Request,
    status_code: int,
    error_type: str,
    title: str,
    detail: str,
    extensions: dict[str, object] | None = None,
) -> JSONResponse:
    body: dict[str, object] = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": str(request.url.path),
        "correlation_id": correlation_id_var.get(),
    }
    if extensions:
        body.update(extensions)
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type="application/problem+json",
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return problem_response(
            request=request,
            status_code=exc.status_code,
            error_type=exc.error_type,
            title=exc.title,
            detail=exc.detail,
            extensions=exc.extensions,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return problem_response(
            request=request,
            status_code=422,
            error_type="https://reconflow.dev/errors/request-validation",
            title="Request Validation Failed",
            detail="One or more request parameters failed schema validation.",
            extensions={"errors": exc.errors()},
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        return problem_response(
            request=request,
            status_code=exc.status_code,
            error_type="https://reconflow.dev/errors/http-error",
            title="HTTP Error",
            detail=str(exc.detail),
        )

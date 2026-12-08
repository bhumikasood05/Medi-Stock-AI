"""FastAPI application entrypoint for MediStock AI."""

from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import engine, init_db_tables
from app.schemas.common import ErrorResponse

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure SQLAlchemy tables exist on non-serverless startup when DB is configured."""
    if engine is not None and not os.getenv("VERCEL"):
        try:
            init_db_tables()
        except SQLAlchemyError as exc:
            logger.warning("Startup table initialization skipped (%s).", type(exc).__name__)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Last-Mile Healthcare Supply Chain Intelligence API. "
            "Uses explicitly simulated healthcare inventory data for hackathon demonstration; "
            "predictions are decision-support estimates and not clinically validated."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return clean, sanitized validation error messages without echoing raw secrets."""
        formatted_errors = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", []) if part != "body")
            msg = err.get("msg", "Invalid input")
            formatted_errors.append(f"{loc}: {msg}" if loc else msg)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ErrorResponse(
                error="validation_error",
                detail="; ".join(formatted_errors) or "Invalid request parameters.",
            ).model_dump(),
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        """Catch unexpected errors without leaking sensitive details."""
        logger.exception("Unhandled error on %s", request.url.path, exc_info=exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error="internal_server_error",
                detail="An unexpected server error occurred.",
            ).model_dump(),
        )

    application.include_router(api_router, prefix=settings.api_v1_prefix)

    @application.get("/", tags=["System & Health"])
    @application.get("/api", tags=["System & Health"])
    def read_root() -> dict[str, str]:
        """Provide quick links to API documentation and health endpoints."""
        return {
            "service": settings.app_name,
            "docs": "/docs",
            "health": f"{settings.api_v1_prefix}/health",
        }

    return application


app = create_app()

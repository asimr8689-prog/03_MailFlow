from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .. import __version__
from ..core.errors import MailFlowError
from ..core.parsing import MAX_RAW_BYTES
from ..core.security import RedactingFilter
from .deps import get_settings
from .routes import router


def create_app() -> FastAPI:
    handler = logging.StreamHandler()
    handler.addFilter(RedactingFilter())
    logger = logging.getLogger("mailflow")
    logger.handlers = [handler]

    app = FastAPI(title="MailFlow API", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["X-API-Key", "Content-Type"],
    )

    @app.middleware("http")
    async def limit_body(request: Request, call_next):
        # Also enforce a body limit at the reverse proxy: chunked requests carry no length.
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_RAW_BYTES:
            return JSONResponse({"detail": "request too large"}, status_code=413)
        return await call_next(request)

    @app.exception_handler(MailFlowError)
    async def domain_error(_: Request, exc: MailFlowError):
        return JSONResponse(
            {"error": type(exc).__name__, "detail": str(exc)}, status_code=exc.status
        )

    @app.get("/health", tags=["system"])
    def health():
        return {"status": "ok", "version": __version__}

    app.include_router(router)
    return app


app = create_app()

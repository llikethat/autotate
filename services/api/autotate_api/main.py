"""FastAPI application entry point."""

from fastapi import FastAPI

from autotate_api.routes import export, pipeline, references, review, scope, shots, storage
from common.logging import configure_logging
from common.schemas import Health


def create_app() -> FastAPI:
    """Build and return the FastAPI application."""
    configure_logging()
    # The interactive docs pages load scripts from a CDN, so they are turned off.
    app = FastAPI(title="Autotate API", version="0.1.0", docs_url=None, redoc_url=None)

    @app.get("/healthz", response_model=Health)
    def healthz() -> Health:
        """Return liveness of the API process."""
        return Health(status="ok", service="api")

    app.include_router(storage.router)
    app.include_router(shots.router)
    app.include_router(scope.router)
    app.include_router(pipeline.router)
    app.include_router(review.router)
    app.include_router(references.router)
    app.include_router(export.router)
    return app


app = create_app()

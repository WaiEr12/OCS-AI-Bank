from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import admin, health, ocs, subjects
from app.db.database import init_db


def create_app() -> FastAPI:
    init_db()

    app = FastAPI(title="OCS AI Bank", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(ocs.router, prefix="/api/ocs", tags=["ocs"])
    app.include_router(admin.router, prefix="/api/admin", tags=["admin"])
    app.include_router(subjects.router, prefix="/api/admin", tags=["subjects"])

    @app.api_route("/", methods=["GET", "HEAD"])
    def root() -> Response:
        return Response(content="OCS AI Bank is running", media_type="text/plain")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        return Response(status_code=204)

    app.mount("/admin", StaticFiles(directory="static/admin", html=True), name="admin")
    return app


app = create_app()

"""Backend API.    uvicorn --factory api.main:create_app --port 8010"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.db import Database
from api.jobs import JobRunner
from api.routes import router
from api.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.db = Database(settings.db_path)
        app.state.jobs = JobRunner(settings, app.state.db)
        app.state.jobs.resume()
        yield
        app.state.jobs.close()

    app = FastAPI(title="Chấm trắc nghiệm", version="1.0", lifespan=lifespan)
    app.include_router(router)
    return app

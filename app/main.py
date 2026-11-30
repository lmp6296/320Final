from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.controller.routes import router
from app.repository.repo import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Requirements Engineering Assistant", lifespan=lifespan)
app.include_router(router)

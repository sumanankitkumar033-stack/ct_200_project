from __future__ import annotations
from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.db import init_db
from app.routers import documents, selections, generations, ingestion


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="CT-200 QA Traceability API",
    description="Ingests the CT-200 manual into a versioned tree, generates "
                "QA test-case ideas from selected sections, and tracks staleness "
                "as the document evolves.",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(ingestion.router)
app.include_router(documents.router)
app.include_router(selections.router)
app.include_router(generations.router)


@app.get("/health")
def health():
    return {"status": "ok"}

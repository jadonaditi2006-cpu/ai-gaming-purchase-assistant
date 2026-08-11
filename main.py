"""
Entry point. Run with:  uvicorn main:app --reload
Then open http://127.0.0.1:8000/docs for interactive Swagger docs of every module.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import router
from src.core.config import settings

app = FastAPI(title=settings.APP_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # fine for a college project; restrict in real deployments
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api")


@app.get("/")
def root():
    return {"message": f"{settings.APP_NAME} is running. See /docs for the API."}

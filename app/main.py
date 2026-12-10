"""FastAPI service: GET /health and POST /ask, following API_CONTRACT.md."""

import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv

load_dotenv()  # read GROQ_API_KEY etc. from .env before importing rag settings

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app import rag

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("policy-qa")


@asynccontextmanager
async def lifespan(app):
    # Build the index once at startup so the first question is not slow.
    rag.build_index()
    log.info("Indexed %d policy sections", len(rag.CHUNKS))
    if not os.getenv("GROQ_API_KEY"):
        log.warning("GROQ_API_KEY is not set: /ask will return 500 until it is set")
    yield


app = FastAPI(title="Kestrel Nova Policy Q&A", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)

    @field_validator("question")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("question must not be empty")
        return value  # returned unchanged so we can echo it exactly


ERROR_MESSAGES = {
    "missing": "question is required",
    "string_type": "question must be a string",
    "string_too_short": "question must not be empty",
    "string_too_long": "question must be at most 1000 characters",
    "json_invalid": "request body must be valid JSON",
    "model_attributes_type": "request body must be a JSON object",
}


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    """Return {"error": "..."} with 422 instead of FastAPI's default {"detail": [...]}."""
    first = exc.errors()[0] if exc.errors() else {}
    kind = first.get("type", "")
    message = ERROR_MESSAGES.get(kind)
    if message is None:
        message = str(first.get("msg", "invalid request")).removeprefix("Value error, ")
    return JSONResponse(status_code=422, content={"error": message})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask")
def ask(body: AskRequest):
    try:
        result = rag.answer_question(body.question)
    except rag.ProviderError as exc:
        log.error("Provider error: %s", exc)
        return JSONResponse(status_code=500, content={"error": f"LLM provider unavailable: {exc}"})
    except Exception:
        log.exception("Unexpected error")
        return JSONResponse(status_code=500, content={"error": "internal server error"})
    return {"question": body.question, **result}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))

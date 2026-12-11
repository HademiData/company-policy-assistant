import hashlib
import re

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import rag
from app.main import app


@pytest.fixture
def api(monkeypatch):
    dimensions = 128

    def fake_embed(texts):
        vectors = np.zeros((len(texts), dimensions), dtype=float)
        for row, text in enumerate(texts):
            for token in re.findall(r"\w+", text.lower()):
                index = int.from_bytes(
                    hashlib.blake2b(token.encode(), digest_size=8).digest(), "big"
                ) % dimensions
                vectors[row, index] += 1
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(norms == 0, 1, norms)

    state = {"result": None, "error": None}

    def fake_call_llm(question, chunks):
        if state["error"] is not None:
            raise state["error"]
        return state["result"]

    monkeypatch.setattr(rag, "embed", fake_embed)
    monkeypatch.setattr(rag, "call_llm", fake_call_llm)
    with TestClient(app) as client:
        yield client, state


def set_answer(state, quote, doc_id="08_parental_leave_policy", section="2"):
    state["result"] = {
        "answered": True,
        "answer": "Fathers and partners receive 10 working days of paternity leave at full pay.",
        "citations": [{"doc_id": doc_id, "section": section, "quote": quote}],
    }


def test_health(api):
    client, _ = api
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_missing_question(api):
    client, _ = api
    response = client.post("/ask", json={})
    assert response.status_code == 422
    assert set(response.json()) == {"error"}


@pytest.mark.parametrize(
    "question",
    ["", "   ", "x" * 1001, 123],
)
def test_invalid_question_values(api, question):
    client, _ = api
    response = client.post("/ask", json={"question": question})
    assert response.status_code == 422
    assert "error" in response.json()


def test_invalid_json(api):
    client, _ = api
    response = client.post(
        "/ask", content="not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert "error" in response.json()


def test_valid_answer_keeps_exact_question_and_citation(api):
    client, state = api
    quote = "Fathers and partners receive 10 working days of paternity leave at full pay."
    set_answer(state, quote)

    question = "  How much paternity leave do I get?  "
    response = client.post("/ask", json={"question": question})

    assert response.status_code == 200
    assert response.json()["answered"] is True
    assert response.json()["question"] == question
    assert response.json()["citations"] == [
        {
            "doc_id": "08_parental_leave_policy",
            "section": "2",
            "quote": quote,
        }
    ]


def test_answer_uses_verified_quote_instead_of_unverified_llm_text(api):
    client, state = api
    quote = "Fathers and partners receive 10 working days of paternity leave at full pay."
    set_answer(state, quote)
    state["result"]["answer"] = "Everyone receives unlimited paternity leave."

    response = client.post("/ask", json={"question": "How much paternity leave do I get?"})

    assert response.status_code == 200
    assert response.json()["answered"] is True
    assert response.json()["answer"] == quote


def test_answer_includes_quotes_from_each_cited_document(api):
    client, state = api
    quotes = [
        {
            "doc_id": "04_business_travel_policy",
            "section": "4",
            "quote": "Domestic hotels: maximum **NGN 80,000 per night**.",
        },
        {
            "doc_id": "05_expense_reimbursement_policy",
            "section": "3",
            "quote": "Items above NGN 50,000: line manager and Finance approval.",
        },
    ]
    state["result"] = {
        "answered": True,
        "answer": "Unverified paraphrase is not used.",
        "citations": quotes,
    }

    response = client.post("/ask", json={"question": "Travel costs and claims"})

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert set(response.json()) == {"question", "answered", "answer", "citations"}
    assert response.json()["answer"] == "\n".join(quote["quote"] for quote in quotes)
    assert response.json()["citations"] == quotes


def test_wrong_section_is_corrected(api):
    client, state = api
    quote = "Fathers and partners receive 10 working days of paternity leave at full pay."
    set_answer(state, quote, section="1")

    response = client.post("/ask", json={"question": "paternity leave"})

    assert response.status_code == 200
    assert response.json()["citations"][0]["section"] == "2"


def test_invented_quote_returns_refusal(api):
    client, state = api
    set_answer(state, "This invented policy quote is not real.")

    response = client.post("/ask", json={"question": "paternity leave"})

    assert response.status_code == 200
    assert response.json()["answered"] is False
    assert response.json()["answer"] == rag.REFUSAL
    assert response.json()["citations"] == []


def test_llm_refusal_uses_fixed_refusal_response(api):
    client, state = api
    state["result"] = {
        "answered": False,
        "answer": "A different refusal message.",
        "citations": [],
    }

    response = client.post("/ask", json={"question": "uncovered topic"})

    assert response.status_code == 200
    assert response.json()["answered"] is False
    assert response.json()["answer"] == rag.REFUSAL
    assert response.json()["citations"] == []


def test_provider_error_is_http_500(api):
    client, state = api
    state["error"] = rag.ProviderError("provider unavailable")

    response = client.post("/ask", json={"question": "paternity leave"})

    assert response.status_code == 500
    assert "error" in response.json()


def test_load_chunks_returns_48_complete_chunks():
    chunks = rag.load_chunks()
    assert len(chunks) == 48
    assert all({"doc_id", "section", "text"} <= chunk.keys() for chunk in chunks)
    assert all(not chunk["doc_id"].endswith(".md") for chunk in chunks)


def test_markdown_quote_is_verified(api):
    client, state = api
    quote = "Domestic hotels: maximum **NGN 80,000 per night**."
    state["result"] = {
        "answered": True,
        "answer": "The domestic hotel limit is NGN 80,000 per night.",
        "citations": [
            {
                "doc_id": "04_business_travel_policy",
                "section": "4",
                "quote": quote,
            }
        ],
    }

    response = client.post("/ask", json={"question": "domestic hotel limit"})

    assert response.status_code == 200
    assert response.json()["answered"] is True
    assert response.json()["citations"][0]["quote"] == quote

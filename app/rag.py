"""Retrieval and answer generation for the policy Q&A assistant.

Flow: split each policy into its numbered sections -> embed the sections ->
embed the question -> take the top-k most similar sections (cosine) ->
ask the LLM to answer from those sections only -> keep only citations whose
quote really appears in the cited section.
"""

import json
import os
import re
from pathlib import Path

import numpy as np
from chromadb import PersistentClient

POLICY_DIR = Path(__file__).resolve().parent.parent / "policies"
VECTOR_DB_DIR = Path(__file__).resolve().parent.parent / "data" / "chroma"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
TOP_K = int(os.getenv("TOP_K", "5"))
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
REFUSAL = "The policy documents do not contain information about this."

SECTION_RE = re.compile(r"^## (\d+)\.\s*(.+)$")

# Filled in by build_index()
CHUNKS = []        # list of dicts: doc_id, section, heading, title, text
EMBEDDINGS = None  # numpy array, one normalised row per chunk
_model = None
_collection = None


# ---------- 1. Loading and chunking ----------

def load_chunks(policy_dir=POLICY_DIR):
    """One chunk per top-level '## N. Heading' section of every policy file.

    Text before the first section (disclaimer, title, version line) is not a
    numbered section, so it is never used as a chunk or a citation.
    """
    chunks = []
    for path in sorted(policy_dir.glob("*.md")):
        doc_id = path.stem  # file name without .md
        title, current = doc_id, None
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                continue
            match = SECTION_RE.match(line)
            if match:
                current = {"doc_id": doc_id, "section": match.group(1),
                           "heading": match.group(2).strip(), "title": title, "lines": []}
                chunks.append(current)
            elif current is not None:
                current["lines"].append(line)
    for c in chunks:
        c["text"] = "\n".join(c.pop("lines")).strip()
    return chunks


# ---------- 2. Embeddings and retrieval ----------

def embed(texts):
    """Return L2-normalised embeddings, so a dot product equals cosine similarity."""
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer  # slow import, load once
        _model = SentenceTransformer(EMBEDDING_MODEL)
    return np.asarray(_model.encode(texts, normalize_embeddings=True))


def build_index():
    global CHUNKS, EMBEDDINGS, _collection
    CHUNKS = load_chunks()
    # Include the policy title and section heading so a section like
    # "## 2. Paternity leave" is easy to match even if its body is short.
    texts = [f"{c['title']} - {c['heading']}\n{c['text']}" for c in CHUNKS]
    EMBEDDINGS = embed(texts)

    VECTOR_DB_DIR.mkdir(parents=True, exist_ok=True)
    client = PersistentClient(path=str(VECTOR_DB_DIR))
    existing = {collection.name for collection in client.list_collections()}
    if "company_policies" in existing:
        client.delete_collection("company_policies")
    _collection = client.create_collection(
        name="company_policies",
        metadata={"hnsw:space": "cosine"},
    )
    _collection.add(
        ids=[f"{c['doc_id']}#{c['section']}" for c in CHUNKS],
        embeddings=EMBEDDINGS.tolist(),
        documents=texts,
        metadatas=[
            {
                "type": "policy_section",
                "doc_id": c["doc_id"],
                "section": c["section"],
                "heading": c["heading"],
                "title": c["title"],
            }
            for c in CHUNKS
        ],
    )


def retrieve(question, k=TOP_K):
    query = embed([question])[0]
    result = _collection.query(
        query_embeddings=query.tolist(),
        n_results=k,
        include=["distances", "metadatas"],
    )

    retrieved = []
    for metadata, distance in zip(
        result["metadatas"][0],
        result["distances"][0],
    ):
        chunk = next(
            c
            for c in CHUNKS
            if c["doc_id"] == metadata["doc_id"]
            and c["section"] == metadata["section"]
        )
        retrieved.append(dict(chunk, score=float(1 - distance)))
    return retrieved


# ---------- 3. Citation checking ----------

def normalise(text):
    """Ignore markdown symbols and extra spaces, as the contract's checker does."""
    text = re.sub(r"(?m)^\s*[-*]\s+", "", text)  # bullet markers at line starts
    text = text.replace("**", "").replace("#", "")
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    return " ".join(text.split())


def verify_citations(raw_citations):
    """Keep only citations whose quote appears word for word in the cited document.

    If the quote is in the document but the model gave the wrong section
    number, the section number is corrected. Anything else is dropped.
    """
    verified, seen = [], set()
    for cit in raw_citations or []:
        if not isinstance(cit, dict):
            continue
        doc_id = str(cit.get("doc_id", "")).removesuffix(".md").strip()
        section = str(cit.get("section", "")).strip().rstrip(".")
        quote = str(cit.get("quote", "")).strip().strip('"').strip()
        q_norm = normalise(quote)
        if len(q_norm) < 3:
            continue
        doc_chunks = [c for c in CHUNKS if c["doc_id"] == doc_id]
        # Try the cited section first, then the other sections of the same document.
        doc_chunks.sort(key=lambda c: c["section"] != section)
        for c in doc_chunks:
            if q_norm in normalise(c["text"]):
                key = (doc_id, c["section"], q_norm)
                if key not in seen:
                    seen.add(key)
                    verified.append({"doc_id": doc_id, "section": c["section"], "quote": quote})
                break
    return verified


# ---------- 4. Answer generation ----------

SYSTEM_PROMPT = f"""You answer employee questions for Kestrel Nova Ltd using ONLY the policy sections provided.

Rules:
- Use only facts stated in the sections. Never use general knowledge or guess.
- If the sections do not contain the information needed, set "answered" to false.
- If a question has several parts, answer every part that the sections cover. If a part is not covered, say so in the answer.
- Simple arithmetic on figures from the sections is allowed (for example 50% of an amount); show the figures you used.
- Answer in short, plain language, addressed to the employee.
- For every fact in your answer, add a citation with:
  - "doc_id": exactly as shown in the section header
  - "section": the section number exactly as shown in the section header
  - "quote": a short passage (one sentence or bullet) copied EXACTLY, word for word, from that section
- If the answer uses more than one document, cite each document used.
- Cite only text your answer relies on.

Reply with JSON only, in this shape:
{{"answered": true, "answer": "...", "citations": [{{"doc_id": "...", "section": "...", "quote": "..."}}]}}
or, when the sections do not contain the answer:
{{"answered": false, "answer": "{REFUSAL}", "citations": []}}"""


class ProviderError(Exception):
    """The LLM provider failed or returned something unusable."""


def call_llm(question, chunks):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ProviderError("GROQ_API_KEY is not set")
    from groq import Groq

    context = "\n\n".join(
        f"[doc_id: {c['doc_id']} | section: {c['section']} | {c['title']} - {c['heading']}]\n{c['text']}"
        for c in chunks
    )
    # timeout x (1 try + 1 retry) stays under the 60-second request limit
    client = Groq(api_key=api_key, timeout=25, max_retries=1)
    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Policy sections:\n\n{context}\n\nQuestion: {question}"},
            ],
        )
        content = response.choices[0].message.content or ""
    except Exception as exc:
        raise ProviderError(f"LLM request failed: {type(exc).__name__}") from exc
    try:
        return json.loads(content[content.find("{"): content.rfind("}") + 1])
    except ValueError as exc:
        raise ProviderError("LLM returned invalid JSON") from exc


def answer_question(question):
    """Return {"answered", "answer", "citations"}. Raises ProviderError on LLM failure."""
    chunks = retrieve(question)
    result = call_llm(question, chunks)

    answer = str(result.get("answer", "")).strip()
    citations = verify_citations(result.get("citations"))
    answered = result.get("answered") is True and bool(answer)

    # An answer with no citation we can verify is unsupported, so we refuse
    # instead of returning possibly invented policy text.
    if not answered or not citations:
        return {"answered": False, "answer": REFUSAL, "citations": []}
    return {"answered": True, "answer": answer, "citations": citations}

# Kestrel Nova Policy Q&A Assistant

An API that answers employee questions using the company policy documents. Answers include policy citations and exact quotes; unsupported questions receive a fixed refusal.

## System flow

```mermaid
flowchart TD
    P[Policy files] --> S[Split into 48 sections]
    S --> E[Create local embeddings]
    E --> C[Store vectors in Chroma]
    C --> DB[(data/chroma)]

    U[Employee question] --> API[POST /ask]
    API --> V{Valid question?}
    V -->|No| X[422 validation error]
    V -->|Yes| Q[Embed question and search Chroma]
    DB --> Q
    Q --> R[Get top 5 sections]
    R --> G[Generate answer with Groq]
    G --> K[Check citations against policy text]
    K --> D{Supported answer?}
    D -->|Yes| A[Return answer and citations]
    D -->|No| F[Return fixed refusal]
```

## Vector database

**Before:** The first version used NumPy arrays and cosine similarity. That was simple for 48 policy sections and needed no vector-database dependency, but the index existed only in application memory.

**Now:** The app uses Chroma, a local persistent vector database, stored in `data/chroma/`. At startup, it rebuilds the `company_policies` collection from the source policies. This keeps the index in sync with the files, though it is regenerated at every restart.

- Embeddings are created locally with `sentence-transformers/all-MiniLM-L6-v2`.
- Chroma stores and searches the 48 policy section vectors.
- No hosted vector database is used. Groq receives the question and retrieved sections to generate an answer.

## Run the app

Use Python 3.12 or later.

```bash
pip install -r requirements.txt
cp .env.example .env
# Add your GROQ_API_KEY to .env
python -m app.main
```

The API listens on port 8000 by default. Set `PORT` in `.env` to use another port. On first startup, the embedding model is downloaded.

## Try it

```bash
curl http://localhost:8000/health

curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"How much paternity leave do I get?"}'
```

`GET /health` checks service availability. `POST /ask` accepts a question up to 1,000 characters. Invalid questions return 422; provider or processing errors return 500.

The answer model is `openai/gpt-oss-120b` on Groq by default. Set `GROQ_MODEL` to change it.

## Tests and evaluation

```bash
python -m pytest -q
python evaluate.py  # run while the API is running
```

GitHub Actions runs tests on pushes and pull requests targeting `main`. Require the test check in branch protection to prevent untested changes from merging. No deployment job is configured yet; if one is added to this workflow, it should depend on the `test` job. The evaluation uses 15 questions and writes results to `data/results.csv`.

## Project files

- `app/main.py` — API routes and validation
- `app/rag.py` — policy indexing, Chroma retrieval, answer generation, and citation checks
- `policies/` — source policy documents
- `data/chroma/` — local vector database, generated at runtime
- `data/test_questions.csv` — evaluation questions
- `docs/build_issues.md` — brief record of build issues and decisions

## 15-question evaluation results

The evaluation was run against the live app. After manually checking the answers and citations:

| Result | Count |
|---|---:|
| Correct answers | 11 |
| Correct refusals | 1 |
| Failures | 3 |

The evaluator's first pass marked questions 2, 7, and 12 partially correct. Manual review confirmed the facts and citations were present; the checker missed non-breaking spaces in questions 2 and 7, and punctuation after the amount in question 12.

The three failures were provider rate limits, so no answer could be evaluated:

- **Q10:** supplier gift worth NGN 25,000.
- **Q13:** pension contribution, expected to be refused because the policies do not cover it.
- **Q15:** stock-option vesting, also expected to be refused because the policies do not cover it.

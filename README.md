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

After cloning the repository, open a terminal in the project root. Use Python 3.12 or later, then create and activate a virtual environment and install the dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

On Windows, activate the environment with `.venv\Scripts\activate` in Command Prompt or `.venv\Scripts\Activate.ps1` in PowerShell. Copy `.env.example` to `.env` (for example, with `Copy-Item .env.example .env` in PowerShell), then add your Groq API key as `GROQ_API_KEY=your_key_here` in `.env`. The `.env` file is git-ignored; do not commit your key.

Start the app with the virtual environment activated:

```bash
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

### Run all automated test cases

From the project root, run:

```bash
python -m pytest -v
```

Pytest discovers and runs every automated case in `tests/`. Verbose output lists each case and ends with the number passed or failed. The suite covers the health endpoint, missing/invalid questions and invalid JSON, valid answers and citations, incorrect or unsupported citations, refusals, provider errors, and policy loading. Answers contain only policy excerpts whose citations have been verified; generated paraphrases are not returned.

### Run the live 15-question evaluation

This is separate from the automated tests. Start the API, then run:

```bash
python evaluate.py
```

The evaluation sends 15 questions to the running API and writes results to `data/results.csv`; it requires the API and its configured model provider to be available.

GitHub Actions runs the automated tests on pushes and pull requests targeting `main`. Require the test check in branch protection to prevent untested changes from merging. No deployment job is configured yet; if one is added to this workflow, it should depend on the `test` job.

## Project files

- `app/main.py` — API routes and validation
- `app/rag.py` — policy indexing, Chroma retrieval, answer generation, and citation checks
- `policies/` — source policy documents
- `data/chroma/` — local vector database, generated at runtime
- `data/test_questions.csv` — evaluation questions
- `docs/build_issues.md` — brief record of build issues and decisions

## 15-question evaluation results

The latest evaluation was run against the updated live app. Its automatic first-pass summary is:

| Result | Count |
|---|---:|
| Correct answers | 11 |
| Correct refusals | 3 |
| Failures | 1 |

The remaining failure was:

- **Q12:** Partially correct. The answer cited the repayment rule and unused-leave payout, but did not calculate that 50% of NGN 300,000 is NGN 150,000.

Q13 was rate-limited during the full run, then returned the expected refusal when retried separately.

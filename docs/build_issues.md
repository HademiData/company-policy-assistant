# Build Issues

## Port 8000 is already in use

Starting the app with `python -m app.main` can fail if another service is already using port 8000.

Check the existing service with `curl http://localhost:8000/health`, or set a different port with `PORT=8001 python -m app.main`.

## VS Code test discovery unavailable

VS Code did not discover the pytest tests because no test controller was registered.

Run the full suite directly. Verbose output lists each test case and ends with a passed/failed summary:

```bash
python -m pytest -v
```

## Missing or invalid API key

The `/ask` endpoint requires `GROQ_API_KEY`. Put it in `.env` as:

```text
GROQ_API_KEY=your_key_here
```

If the key is missing or unavailable, `/ask` returns HTTP 500.

## Started without a vector database

The first version used NumPy arrays and cosine-similarity search instead of a vector database. This was initially chosen because the project had only 48 policy sections, the approach was simple, and it avoided another dependency. However, the vectors existed only in application memory and were not managed by a dedicated vector store.

### Resolution

We later added **Chroma**, a local persistent vector database, to store and search the 48 policy-section embeddings. Embeddings are generated with `sentence-transformers/all-MiniLM-L6-v2`, and Chroma data is stored in `data/chroma/`. The collection is refreshed on application startup. No vector data is sent to a third-party database service.

## Chroma dimension mismatch

Chroma collections can retain an old embedding dimension after test or model changes.

The app now recreates the `company_policies` collection during startup, preventing stale vectors from blocking startup or retrieval.

## Evaluation approach

We use two kinds of checks because they answer different questions:

- **Pytest** runs fast, repeatable API tests with a deterministic fake embedder and mocked LLM. It checks validation, response behavior, citation verification, and error handling without a Groq key or network request. This is the check run by GitHub Actions.
- **Live evaluation** runs `python evaluate.py` against the running API for 15 questions: 12 answerable and 3 expected refusals. It checks expected facts, policy citations, and quotes against the source text. Results are reviewed manually because model wording can vary and the automatic outcome is only a first pass.

The two approaches are intentionally separate: unit tests are reliable for every code change, while the live evaluation exercises retrieval and the real model but requires a running service and API access.

## Live evaluation findings and improvements

### Findings

The initial 15-question run produced **11 correct answers, 2 correct refusals, and 2 failures**. Question 12 was partially correct: the answer included the repayment rule and unused-leave payout, but omitted the NGN 150,000 calculation for a NGN 300,000 certification. Question 13 received a Groq `RateLimitError`. On separate retries, Q12 remained partially correct and Q13 returned the expected refusal. The refreshed results therefore contain **11 correct answers, 3 correct refusals, and 1 failure**. Questions 13, 14, and 15 are now recorded as correct refusals.

### What to improve

1. **Support simple derived amounts in answers.** The current excerpt-only response cites the source rule but does not calculate the NGN 150,000 repayment amount for Q12.
2. **Handle provider limits separately from answer quality.** Respect Groq's retry guidance (including `Retry-After` when provided), use bounded backoff, and slow down batch evaluations. Q13 succeeded on its separate retry.
3. **Repeat Q12 after implementing the calculation.** Confirm the answer includes the repayment amount and citations for both the repayment rule and unused-leave payout.

## Security measures and remaining gaps

- `.env` is ignored by Git; `.env.example` contains a placeholder, not a real key.
- The API rejects missing, blank, non-string, or over-1,000-character questions with HTTP 422.
- The server checks each quote against the cited policy text and returns only verified quote excerpts as the answer; it discards generated paraphrases. If no quote can be verified, it returns the fixed refusal. This ensures answer text comes from the cited policy, though answers may be less conversational and the model still selects which excerpts are relevant.
- Chroma data under `data/chroma/` is ignored by Git. GitHub Actions has read-only repository permissions and does not need the Groq key to run mocked tests.
- Unexpected server errors return a generic message; provider failures are reported as HTTP 500.
- **Not implemented:** user authentication and rate limiting. Do not expose the API publicly without adding appropriate access controls. Questions and retrieved policy sections are sent to Groq for answer generation, so follow the organization's data-sharing requirements.

## Reflection checks: hardcoded behavior

The policy text is loaded from `policies/*.md`, but some application choices are fixed in code. This is acceptable for the current single-company assessment; revisit these points before reusing the app for another organization:

- **Company identity and answer instructions:** `SYSTEM_PROMPT` names Kestrel Nova and sets the answer/citation rules. Make the company name configurable if the app is reused, while keeping citation and evidence safeguards mandatory.
- **Models and vector storage:** The embedding model, Chroma directory, and collection name are constants. Consider moving these to validated settings. `GROQ_MODEL` and `TOP_K` are already configurable through environment variables.
- **API contract:** The 1,000-character question limit and refusal text are fixed. Keep them fixed if required by the contract; otherwise expose them as documented settings and test their boundaries.
- **Policy format:** Files are discovered dynamically, but the parser expects numbered Markdown headings in the form `## N. Heading`. Document this format and validate it when loading policies.
- **Evaluation cases:** `evaluate.py` intentionally hardcodes expected facts, citations, and refusals for the 15 assessment questions. Update these expectations when the policies or assessment questions change; do not treat them as production policy logic.

Before adding configuration, decide which values genuinely vary by deployment. Avoid making safety rules or citation verification optional.

# Build Issues

## Port 8000 is already in use

Starting the app with `python -m app.main` can fail if another service is already using port 8000.

Check the existing service with `curl http://localhost:8000/health`, or set a different port with `PORT=8001 python -m app.main`.

## VS Code test discovery unavailable

VS Code did not discover the pytest tests because no test controller was registered.

Run the suite directly:

```bash
python -m pytest -q tests/test_api.py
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

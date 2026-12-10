# Kestrel Nova Policy Q&A Assistant

A small REST API that answers employee questions using **only** the 10 company policy documents in `policies/`. Every answer cites the policy file, the section number and an exact quote. If the documents don't contain the answer, it refuses instead of guessing.

## Quick start (GitHub Codespaces or any machine with Python 3.12)

```bash
pip install -r requirements.txt
# put your Groq key in .env:   GROQ_API_KEY=your_groq_api_key_here
python -m app.main
```

The service starts on port 8000. To use another port, set `PORT` in `.env`. On the first start it downloads the embedding model (about 90 MB), so give it a minute.

Get a free Groq API key at <https://console.groq.com/keys>. Paste it after `GROQ_API_KEY=` in `.env`. That file is in `.gitignore`, so it is never committed. `.env.example` shows every setting. Instead of `.env`, you can also set `GROQ_API_KEY` as a Codespaces secret.

### Try it (in a second terminal)

```bash
curl http://localhost:8000/health

curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "How much paternity leave do I get?"}'

curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Can I bring my dog to the office?"}'

curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": ""}'        # -> 422 {"error": "question must not be empty"}
```

### Run the evaluation

With the API running:

```bash
python evaluate.py
```

This sends all 15 questions in `test_questions.csv` to `/ask` and writes `results.csv`. The columns are `id, question, answered, answer, citations, outcome, notes`. The script also prints the summary counts.

## Project layout

```
app/main.py         FastAPI app: /health, /ask, validation and error handling
app/rag.py          chunking, embeddings, retrieval, LLM call, citation checks
policies/           the 10 policy documents, unchanged
test_questions.csv  the 15 assessment questions
evaluate.py         evaluation script -> results.csv
```

## Models used

| Purpose | Model |
|---|---|
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (runs locally on CPU) |
| Answer generation | `openai/gpt-oss-120b` on Groq (change it with `GROQ_MODEL`) |

Groq shut down `llama-3.3-70b-versatile` in August 2026 and recommends `openai/gpt-oss-120b` as its replacement. That's why gpt-oss-120b is the default.

## How it works

1. **Load and split.** At startup, each policy file is split at its top-level `## N. Heading` lines, giving one chunk per section (48 chunks in total). The disclaimer, title and version line come before section 1 and are skipped, because they aren't numbered sections and must not be cited.
2. **Embed.** Each chunk is embedded as `"<policy title> - <section heading>\n<section text>"` with all-MiniLM-L6-v2. The embeddings are normalised and kept in a NumPy array in memory, with no vector database.
3. **Retrieve.** The question is embedded the same way. The **top 5** sections by cosine similarity (a dot product of normalised vectors) are retrieved.
4. **Generate.** The 5 sections, each labelled with its `doc_id` and section number, go to the LLM with instructions to:
   - answer only from them;
   - refuse when they don't contain the answer;
   - cite every fact with a quote copied word for word;
   - reply in JSON.

   Temperature is 0.
5. **Verify citations.** The server checks every quote against the source text, ignoring `**`, `#`, bullet markers and extra spaces, which is what the contract's checker ignores.
   - If the quote is found in the cited section, the citation is kept.
   - If it's found in a different section of the same document, the section number is corrected.
   - If it isn't found anywhere in that document, the citation is dropped.
6. **Respond.** The result goes back in the contract format. The `question` field is the question exactly as received.

## Design choices and reasons

- **One chunk per section.** The policies are short and each section covers one topic, typically 1–5 sentences. Splitting by section never cuts a rule in half, and it gives the `section` number the contract requires for free. Smaller chunks would lose context, such as which limit applies to domestic travel. Bigger chunks would make citations less precise.
- **all-MiniLM-L6-v2.** It's small, fast on CPU, free, and runs locally with no API key. Every section is well within its 256-token input limit.
- **Top 5 chunks.** Questions 11 and 12 each need sections from two different policies. Five sections out of 48 leaves room for both, plus some margin when the second document ranks lower. That's still only about 1,000 tokens of context, so the LLM isn't distracted by unrelated policies.
- **Policy title included in the embedding text.** Short sections like "## 2. Paternity leave" match better when the embedding also knows they belong to the Parental Leave Policy.
- **How refusal works.**
  - **The LLM decides first.** It's told to refuse when the retrieved sections don't contain the answer.
  - **The server double-checks.** If the model claims an answer but none of its quotes can be found in the policies, the server returns the refusal instead. An answer with no verifiable support could be invented. A refusal always uses the fixed text `The policy documents do not contain information about this.` with `citations: []`.
  - **No similarity cutoff.** Questions such as "What percentage of my salary does the company contribute to my pension?" share many words with real policies, so a score threshold would be unreliable.
- **Errors are never disguised as refusals.** A missing API key, a Groq outage or unusable model output returns HTTP 500 with `{"error": "..."}`. Invalid input returns 422 with `{"error": "..."}`. FastAPI's default `{"detail": [...]}` format is replaced to match the contract.
- **Staying under 60 seconds.** The Groq client uses a 25-second timeout with one retry.
- **Minimal dependencies.** FastAPI, Uvicorn, sentence-transformers (with CPU-only PyTorch), the Groq SDK and python-dotenv. The evaluation script uses only the standard library plus this project's own code.

## Evaluation method

`evaluate.py` produces a first-pass `outcome` for each question:

- For the 12 answerable questions, it checks that the answer contains the key facts from the policies (for example `21` days for international travel) and cites the expected `doc_id#section`.
- It re-checks every returned quote against the policy files.
- For questions 13–15, which the documents don't cover, a refusal counts as `correct_refusal`.

Every answer in `results.csv` was then read by hand, and any outcome or note the automatic check got wrong was corrected.

## Results

> **To fill in after running `python evaluate.py` in Codespaces.** Replace this block with the real numbers from `results.csv`. Don't edit outcomes to look better: honest failure reporting counts in your favour.

| | Count |
|---|---|
| Correct answers | _TBD_ |
| Correct refusals | _TBD_ |
| Failures (partially_correct + incorrect + wrong_refusal + missed_refusal) | _TBD_ |

Failures and their causes are explained in the `notes` column of `results.csv`.

## Known limitations

- Retrieval uses a single embedding search. If a needed section isn't in the top 5, the answer will be incomplete. This is most likely for questions that span two documents.
- Refusals depend on the LLM following its instructions. The citation check catches unsupported answers, but not a correct quote attached to an over-confident conclusion.
- Arithmetic (for example, 50% of the course cost) is done by the LLM. It's explained in the answer, but it isn't checked by code.
- Answers depend on the Groq service being available. Without it, `/ask` returns 500.

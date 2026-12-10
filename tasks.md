 TASKS.md — Instructions for Copilot

Project: **Kestrel Nova Company Policy Q&A Assistant** (RAG with citations), built for a job assessment.

Work through the tasks **in order**. Finish and check each one before starting the next. After each task, show the real command output.

---

## Rules (read first)

- The project structure is final. **Do not move, rename or rewrite** `app/main.py`, `app/rag.py` or `evaluate.py` unless a task below asks for it.
- **Never modify anything in `policies/`.**
- **Never print, log or commit the API key.** `.env` must stay out of Git.
- **Don't invent results.** Only report what a command actually printed. Don't say a test passed unless you ran it.
- Keep everything simple: no Docker, no database, no frontend, no extra frameworks.
- If something fails, explain the error and suggest the smallest fix. Ask me before changing `app/` code.

---

## Task 1 — Check the setup

Confirm these files exist at the top of the repository:

```
app/main.py
app/rag.py
policies/            (10 .md files, 01_ to 10_)
test_questions.csv   (15 questions)
evaluate.py
requirements.txt
.env.example
.env
.gitignore
README.md
```

Commands:

```bash
ls -a
ls policies | wc -l          # should print 10
cat .gitignore               # must contain .env
git check-ignore .env        # must print .env (meaning Git ignores it)
```

---

## Task 2 — Install and start the service

```bash
pip install -r requirements.txt
python -m app.main
```

- The first start downloads the embedding model (about 90 MB).
- Wait for the log line: `Indexed 48 policy sections`.
- If the install fails on the `--extra-index-url` line, remove that line from `requirements.txt` and run the install again.

Leave this terminal running. Open a **second terminal** for the next tasks.

---

## Task 3 — Manual API checks

Run each command and show me the output:

```bash
# 1. Health check -> {"status":"ok"}
curl http://localhost:8000/health

# 2. Answerable question -> answered: true, citation from 08_parental_leave_policy section 2
curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
  -d '{"question": "How much paternity leave do I get?"}'

# 3. Unanswerable question -> answered: false, citations: []
curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
  -d '{"question": "Can I bring my dog to the office?"}'

# 4. Two-document question -> citations from 04_business_travel_policy AND 05_expense_reimbursement_policy
curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
  -d '{"question": "I stayed in a hotel costing NGN 70,000 per night on a domestic work trip. Is that within the limit, and who needs to approve my claim?"}'

# 5. Empty question -> 422 {"error": "..."}
curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
  -d '{"question": ""}'

# 6. Missing question -> 422 {"error": "..."}
curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{}'
```

If any `/ask` call returns `500`, show me the error message (it never contains the key).

---

## Task 4 — Add a `tests/` folder (pytest)

Create:

```
tests/
  test_api.py
  conftest.py      (only if shared fixtures are needed)
```

**Important:** the tests must **not** call Groq or download the embedding model. Use pytest's `monkeypatch` to:

- replace `app.rag.embed` with a simple fake: a bag-of-words vector, returned as an L2-normalised numpy array with one row per text;
- replace `app.rag.call_llm` with a fake that returns a dict such as
  `{"answered": True, "answer": "...", "citations": [{"doc_id": "...", "section": "...", "quote": "..."}]}`.

Use `fastapi.testclient.TestClient(app.main.app)` inside a `with` block, so the startup step (building the index) runs.

Tests to write:

| # | Test | Expected result |
|---|---|---|
| 1 | `GET /health` | 200, `{"status": "ok"}` |
| 2 | `POST /ask` with `{}` | 422, body has only an `"error"` key |
| 3 | `question` is `""` | 422 with `"error"` |
| 4 | `question` is only spaces `"   "` | 422 with `"error"` |
| 5 | `question` is 1001 characters | 422 with `"error"` |
| 6 | `question` is a number (`123`) | 422 with `"error"` |
| 7 | Body is invalid JSON (`"not json"`) | 422 with `"error"` |
| 8 | Valid answer from the fake LLM with a real quote | 200, `answered: true`, question echoed **exactly** (including spaces), citation kept |
| 9 | Fake LLM gives a real quote but the wrong section number | Section number is corrected to the right one |
| 10 | Fake LLM gives an invented quote only | Refusal: `answered: false`, answer is exactly `"The policy documents do not contain information about this."`, `citations: []` |
| 11 | Fake LLM returns `answered: false` | Same exact refusal text, `citations: []` |
| 12 | `call_llm` raises `app.rag.ProviderError` | **500** with `"error"` (never 200 with `answered: false`) |
| 13 | `app.rag.load_chunks()` | 48 chunks; every chunk has `doc_id`, `section` and `text`; `doc_id` has no `.md` |
| 14 | Quote with markdown, e.g. `"Domestic hotels: maximum **NGN 80,000 per night**."` from `04_business_travel_policy` section 4 | Accepted as a valid citation |

Real quotes you can use in the tests (copied from the policies):

- `08_parental_leave_policy`, section `2`: `Fathers and partners receive 10 working days of paternity leave at full pay.`
- `04_business_travel_policy`, section `4`: `Domestic hotels: maximum NGN 80,000 per night.`

Then:

- add `pytest` and `httpx` to `requirements.txt`, keeping the existing lines unchanged;
- run the tests:

```bash
pytest -q
```

Show me the real output. All tests should pass **without** a Groq key and **without** internet access to Hugging Face.

---

## Task 5 — Run the evaluation

With the service running (Task 2):

```bash
python evaluate.py
```

Check the result:

```bash
python -c "import csv; r=list(csv.DictReader(open('results.csv'))); print(len(r), 'rows'); print(list(r[0].keys()))"
```

Expected: `15 rows` and exactly these columns:
`id, question, answered, answer, citations, outcome, notes`

Then **read every row of `results.csv` with me**:

- The `outcome` from the script is a first guess. If it's wrong for a question, correct it **honestly**.
- Every row whose outcome is not `correct` or `correct_refusal` must have a note explaining what went wrong and why, for example "retrieved the travel policy but not the expense policy".
- Allowed outcomes: `correct`, `partially_correct`, `incorrect`, `correct_refusal`, `wrong_refusal`, `missed_refusal`.
- Expected refusals: questions **13, 14, 15** (pension, dog, stock options). The documents don't cover these.

---

## Task 6 — Rewrite the README so it's simple and easy to understand

Rewrite `README.md` in plain, short sentences that a non-expert can follow. Keep all the facts that are in it now; just make them clearer. Use this structure:

1. **What this project does.** 2–3 sentences.
2. **Quick start.** The exact commands, in order:
   ```bash
   pip install -r requirements.txt
   cp .env.example .env        # then paste your Groq key after GROQ_API_KEY=
   python -m app.main
   ```
   Mention: port 8000 by default, changeable with `PORT` in `.env`.
3. **How to test it.**
   - the `curl` commands for `/health` and `/ask` (from Task 3);
   - `pytest -q` for the automated tests;
   - `python evaluate.py` for the 15-question evaluation.
4. **Models used.**
   - Embeddings: `sentence-transformers/all-MiniLM-L6-v2` (local, free).
   - Answers: `openai/gpt-oss-120b` on Groq. Groq retired `llama-3.3-70b-versatile` in August 2026, so it isn't used.
5. **How it works.** A numbered list of 5–6 short steps: split into sections → embed → retrieve the top 5 → LLM answers from those only → quotes checked against the files → response.
6. **Design choices (and why).** One or two lines each:
   - How documents are split: one chunk per `## N.` section (48 chunks), because each section is one topic and gives the section number for citations.
   - Embedding model: small, fast, free, runs on CPU.
   - Chunks retrieved: 5, so questions that need two policies can get both.
   - How refusal works: the LLM refuses when the sections don't contain the answer; the server also refuses if no quote can be verified; there's no similarity cutoff, because unrelated questions share words with the policies.
   - How citations are checked: every quote is matched against the policy text, ignoring `**`, `#`, `-` and extra spaces.
   - Errors: 422 for bad input, 500 for provider failure, never a fake refusal.
7. **Project files.** A short tree with one line per file.
8. **Security.** The key is read from `.env`, which is git-ignored, and `.env.example` has placeholders only.
9. **Results.** Use the **real** counts from the final `results.csv`:

   | | Count |
   |---|---|
   | Correct answers | ? |
   | Correct refusals | ? |
   | Failures | ? |

   Then add one bullet per failure, saying which question it was and why it failed.
10. **Known limitations.** 3–4 short bullets.

The contract requires the summary counts to be **at the end** of the README. Make sure they're in the final section or just before "Known limitations"; if in doubt, put them last.

---

## Task 7 — Final checks before committing

```bash
# 1. Tests pass
pytest -q

# 2. .env is NOT going to be committed (it must NOT appear in this list)
git status

# 3. No API key anywhere in tracked files (this should print nothing)
git grep -n "gsk_" -- . ':!TASKS.md'

# 4. results.csv has 15 rows
python -c "import csv; print(len(list(csv.DictReader(open('results.csv')))))"

# 5. Policies are untouched (this should print nothing)
git diff --stat policies/
```

If all checks are clean:

```bash
git add .
git status            # check one more time that .env is not listed
git commit -m "Policy Q&A assistant with tests, evaluation results and README"
git push
```

**If `.env` or a key ever shows up in a commit, stop and don't push.** Removing a key from Git history is hard. It's easier to delete the key in the Groq console and create a new one.

---

## Task 8 — After submitting

- Delete the test API key in the Groq console (console.groq.com/keys) and create a new one for future use.
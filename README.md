# Kestrel Nova Policy Q&A Assistant

## What this project does

This project answers employee questions using the company policy files. Each answer includes a policy citation and a quote that is checked against the source. It refuses questions the policies do not cover.

## Quick start

Use Python 3.12 or later.

```bash
pip install -r requirements.txt
cp .env.example .env        # then paste your Groq key after GROQ_API_KEY=
python -m app.main
```

The service uses port 8000 by default. Set `PORT` in `.env` to use another port.
The first start downloads the embedding model, about 90 MB.

## How to test it

Start the service, then run these commands in another terminal:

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
  -d '{"question": "I stayed in a hotel costing NGN 70,000 per night on a domestic work trip. Is that within the limit, and who needs to approve my claim?"}'

curl -i -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": ""}'

curl -i -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{}'
```

Run the automated tests with `pytest -q`. Run the 15-question evaluation with `python evaluate.py` while the service is running. It writes its results to `results.csv`.

## Models used

- Embeddings: `sentence-transformers/all-MiniLM-L6-v2`. It runs locally and is free.
- Answers: `openai/gpt-oss-120b` on Groq. Groq retired `llama-3.3-70b-versatile` in August 2026, so this project does not use it.

## How it works

1. The service reads each policy and splits it at numbered `## N.` section headings. Text before the first section is skipped.
2. It embeds each section with its policy title and heading.
3. It embeds the question and retrieves the five most similar sections.
4. The LLM is asked to answer using only those sections and to cite exact quotes.
5. The service checks each quote against the source policy.
6. It returns the answer, citations, and the original question.

## Design choices

- Each numbered section is one chunk. There are 48 chunks; sections cover one topic and provide the citation number.
- The embedding model is small, fast, free, and runs on CPU. Embeddings are kept in memory; no vector database is used.
- The service retrieves five chunks so a question that needs two policies can include both.
- The LLM refuses when the retrieved sections do not contain the answer. The server also refuses when it cannot verify a quote. There is no similarity cutoff because unrelated questions can share words with policy text.
- Citation checks ignore `**`, `#`, bullet markers, and extra spaces. A quote found in another section of the same policy is assigned the matching section number.
- Invalid input returns HTTP 422. Provider failures return HTTP 500, not a fake refusal. Groq requests use a 25-second timeout and one retry.
- The evaluation script checks expected facts, citations, and quotes, then writes one row per question.

## Project files

```text
.env                         Local settings and API key; ignored by Git
.env.example                 Settings template with placeholders
.gitignore                   Git ignore rules
README.md                    Project guide
app/main.py                  FastAPI endpoints and request validation
app/rag.py                   Policy loading, retrieval, generation, and citation checks
evaluate.py                  15-question evaluation script
policies/01_annual_leave_policy.md
policies/02_sick_leave_policy.md
policies/03_remote_and_hybrid_work_policy.md
policies/04_business_travel_policy.md
policies/05_expense_reimbursement_policy.md
policies/06_it_equipment_and_security_policy.md
policies/07_learning_and_development_policy.md
policies/08_parental_leave_policy.md
policies/09_code_of_conduct_gifts_policy.md
policies/10_working_hours_and_overtime_policy.md
requirements.txt              Runtime and test dependencies
results.csv                   Latest evaluation output
test_questions.csv            The 15 evaluation questions
tests/__init__.py             Makes the tests importable
tests/test_api.py             API and citation tests
```

## Security

The API key is read from `.env`, which is ignored by Git. `.env.example` contains placeholders only. Do not commit `.env` or share its key.

## Results

The latest evaluation could not get responses because `GROQ_API_KEY` was not set. Each request failed before an answer could be evaluated:

- Q1, annual leave after probation: request failed because `GROQ_API_KEY` is not set.
- Q2, carrying unused leave days: request failed because `GROQ_API_KEY` is not set.
- Q3, medical certificates for sick leave: request failed because `GROQ_API_KEY` is not set.
- Q4, required office days: request failed because `GROQ_API_KEY` is not set.
- Q5, advance notice for international travel: request failed because `GROQ_API_KEY` is not set.
- Q6, expense claim deadline: request failed because `GROQ_API_KEY` is not set.
- Q7, lost work laptop: request failed because `GROQ_API_KEY` is not set.
- Q8, yearly training budget: request failed because `GROQ_API_KEY` is not set.
- Q9, paternity leave: request failed because `GROQ_API_KEY` is not set.
- Q10, supplier gift worth NGN 25,000: request failed because `GROQ_API_KEY` is not set.
- Q11, domestic hotel limit and claim approval: request failed because `GROQ_API_KEY` is not set.
- Q12, certification repayment and unused annual leave: request failed because `GROQ_API_KEY` is not set.
- Q13, pension contribution: request failed because `GROQ_API_KEY` is not set.
- Q14, bringing a dog to the office: request failed because `GROQ_API_KEY` is not set.
- Q15, employee stock option vesting: request failed because `GROQ_API_KEY` is not set.

## Known limitations

- Retrieval only considers the five highest-scoring sections. It may miss a needed section, especially for questions spanning two policies.
- The LLM may follow instructions imperfectly. Quote checking catches unsupported citations, but not every incorrect conclusion.
- Arithmetic is performed by the LLM and is not checked by code.
- Answers require the Groq service to be available.

| Evaluation result | Count |
|---|---:|
| Correct answers | 0 |
| Correct refusals | 0 |
| Failures | 15 |

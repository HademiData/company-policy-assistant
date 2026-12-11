"""Run all questions in data/test_questions.csv and write data/results.csv.

Usage (with the API already running):
    python evaluate.py                     # uses http://localhost:8000
    python evaluate.py http://host:port

The outcome column is a first-pass automatic judgement: it checks the answer for
the key facts and citations listed in EXPECTED below (taken from the policy
documents). Read every answer yourself and correct the outcome/notes if needed.
"""

import csv
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from app.rag import load_chunks, normalise

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
DATA_DIR = Path(__file__).resolve().parent / "data"

# For each question: key facts the answer must contain (each inner list holds
# acceptable spellings) and the doc_id#section citations it should include.
# refuse=True means the documents do not contain the answer.
EXPECTED = {
    1: {"facts": [["20"]], "cites": ["01_annual_leave_policy#3"]},
    2: {"facts": [["5", "five"], ["31 march"]], "cites": ["01_annual_leave_policy#5"]},
    3: {"facts": [["more than 2", "more than two", "3 or more", "three or more"]], "cites": ["02_sick_leave_policy#3"]},
    4: {"facts": [["tuesday"], ["thursday"]], "cites": ["03_remote_and_hybrid_work_policy#1"]},
    5: {"facts": [["21"]], "cites": ["04_business_travel_policy#2"]},
    6: {"facts": [["30 days", "30 calendar days", "thirty days"]], "cites": ["05_expense_reimbursement_policy#2"]},
    7: {"facts": [["24 hours"], ["it support", "it-support"]], "cites": ["06_it_equipment_and_security_policy#2"]},
    8: {"facts": [["400,000", "400000"]], "cites": ["07_learning_and_development_policy#1"]},
    9: {"facts": [["10 working days", "ten working days"]], "cites": ["08_parental_leave_policy#2"]},
    10: {"facts": [["declare", "declared", "declaration"], ["compliance"]], "cites": ["09_code_of_conduct_gifts_policy#2"]},
    11: {"facts": [["80,000", "80000"], ["finance"]],
         "cites": ["04_business_travel_policy#4", "05_expense_reimbursement_policy#3"]},
    12: {"facts": [["150,000", "150000"], ["paid out", "pay out", "basic daily rate"]],
         "cites": ["07_learning_and_development_policy#4", "01_annual_leave_policy#6"]},
    13: {"refuse": True},
    14: {"refuse": True},
    15: {"refuse": True},
}

SOURCE = {}  # (doc_id, section) -> normalised section text, for the quote check
for chunk in load_chunks():
    SOURCE[(chunk["doc_id"], chunk["section"])] = normalise(chunk["text"])


def ask(question):
    request = urllib.request.Request(
        f"{BASE_URL}/ask",
        data=json.dumps({"question": question}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def has_fact(answer, spellings):
    return any(re.search(rf"(?<![\w,]){re.escape(s)}(?![\w,])", answer.lower()) for s in spellings)


def judge(qid, response):
    expected = EXPECTED[qid]
    answered = response["answered"]
    if expected.get("refuse"):
        if not answered:
            return "correct_refusal", ""
        return "missed_refusal", "Answered although the documents do not cover this question."
    if not answered:
        return "wrong_refusal", "Refused although the answer is in " + ", ".join(expected["cites"]) + "."

    problems = []
    missing_facts = [s[0] for s in expected["facts"] if not has_fact(response["answer"], s)]
    if missing_facts:
        problems.append("answer is missing: " + ", ".join(missing_facts))
    got = {f"{c['doc_id']}#{c['section']}" for c in response["citations"]}
    missing_cites = [c for c in expected["cites"] if c not in got]
    if missing_cites:
        problems.append("missing citation: " + ", ".join(missing_cites))
    bad_quotes = [f"{c['doc_id']}#{c['section']}" for c in response["citations"]
                  if normalise(c["quote"]) not in SOURCE.get((c["doc_id"], c["section"]), "")]
    if bad_quotes:
        problems.append("quote not found in source: " + ", ".join(bad_quotes))

    if not problems:
        return "correct", ""
    if len(missing_facts) == len(expected["facts"]):
        return "incorrect", "; ".join(problems)
    return "partially_correct", "; ".join(problems)


def main():
    with (DATA_DIR / "test_questions.csv").open(newline="", encoding="utf-8") as f:
        questions = list(csv.DictReader(f))

    rows = []
    for q in questions:
        qid = int(q["id"])
        try:
            response = ask(q["question"])
        except (urllib.error.URLError, TimeoutError) as exc:
            # A failed request is recorded as a failure, never as a refusal.
            detail = exc.read().decode() if isinstance(exc, urllib.error.HTTPError) else str(exc)
            rows.append({"id": qid, "question": q["question"], "answered": "", "answer": "",
                         "citations": "", "outcome": "incorrect", "notes": f"Request failed: {detail}"})
            print(f"{qid:>2}  ERROR  {detail}")
            continue
        outcome, notes = judge(qid, response)
        rows.append({
            "id": qid,
            "question": q["question"],
            "answered": str(response["answered"]).lower(),
            "answer": response["answer"],
            "citations": ";".join(f"{c['doc_id']}#{c['section']}" for c in response["citations"]),
            "outcome": outcome,
            "notes": notes,
        })
        print(f"{qid:>2}  {outcome:<17} {notes}")

    results_path = DATA_DIR / "results.csv"
    with results_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["id", "question", "answered", "answer", "citations", "outcome", "notes"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)

    counts = {}
    for row in rows:
        counts[row["outcome"]] = counts.get(row["outcome"], 0) + 1
    correct, refusals = counts.get("correct", 0), counts.get("correct_refusal", 0)
    print(f"\nWrote {results_path.relative_to(DATA_DIR.parent)} with {len(rows)} rows")
    print(f"Correct answers: {correct}  Correct refusals: {refusals}  Failures: {len(rows) - correct - refusals}")
    print("Breakdown:", counts)


if __name__ == "__main__":
    main()

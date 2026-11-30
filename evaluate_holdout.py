"""Run the fixed final Holdout set and save a new JSONL result file."""

import argparse
import csv
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from evaluate_rag import ROOT, EvaluationInputError, _write_results


HOLDOUT_INPUT = ROOT / "tests" / "holdout_20_baseline.csv"
HOLDOUT_SIZE = 20


def _read_holdout_questions():
    rows = []
    seen_ids = set()
    with HOLDOUT_INPUT.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        headers = reader.fieldnames or []
        if not {"id", "question"}.issubset(headers) or len(headers) != len(set(headers)):
            raise EvaluationInputError("The Holdout CSV must have unique columns including id and question.")

        for row in reader:
            if None in row or None in row.values():
                raise EvaluationInputError("The Holdout CSV contains a malformed row.")
            question_id = row["id"].strip()
            question = row["question"].strip()
            if not question_id or not question:
                raise EvaluationInputError("Every Holdout row must have an id and a question.")
            if question_id in seen_ids:
                raise EvaluationInputError("Holdout question IDs must be unique.")

            seen_ids.add(question_id)
            rows.append({"id": question_id, "question": question, "expected_route": row.get("expected_route")})

    if len(rows) != HOLDOUT_SIZE:
        raise EvaluationInputError(f"The Holdout CSV must contain exactly {HOLDOUT_SIZE} questions.")
    return rows


def run_holdout(output_path, *, confirm_final=False, answer_question=None):
    """Run all Holdout questions in CSV order after explicit confirmation."""
    if confirm_final is not True:
        raise EvaluationInputError("Explicit confirmation is required (--confirm-final).")

    output_path = Path(output_path)
    if output_path.suffix.casefold() != ".jsonl":
        raise EvaluationInputError("The Holdout output must end in .jsonl.")
    if os.path.lexists(output_path):
        raise FileExistsError("The output already exists. Choose a new file.")

    rows = _read_holdout_questions()
    with output_path.open("x", encoding="utf-8", newline="") as output:
        if answer_question is not None:
            return _write_results(rows, output, ".jsonl", answer_question)

        # The service prints raw LLM responses. Keep those out of the CLI console.
        with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stdout(sink), redirect_stderr(sink):
            from rag_service import close_es, get_rag_answer

            try:
                return _write_results(rows, output, ".jsonl", get_rag_answer)
            finally:
                close_es()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--confirm-final", action="store_true", required=True, help="authorize the final Holdout run")
    parser.add_argument("--output", type=Path, required=True, help="new .jsonl result file")
    args = parser.parse_args(argv)

    try:
        summary = run_holdout(args.output, confirm_final=args.confirm_final)
    except EvaluationInputError as error:
        parser.error(str(error))
    except FileExistsError:
        parser.error("The output already exists. Choose a new file.")
    except Exception as error:
        parser.error(f"Holdout setup or output failed ({type(error).__name__}).")

    print(f"Saved {summary['written']} result(s), including {summary['failed']} error(s).")
    return int(summary["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())

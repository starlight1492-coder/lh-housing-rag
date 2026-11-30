"""Run the RAG pipeline against a development CSV and save per-question traces."""

import argparse
import csv
import json
import math
import os
import re
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit


ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT = ROOT / "tests/development_80_scored.csv"
RESERVED_INPUTS = (
    ROOT / "tests/holdout_20_baseline.csv",
    ROOT / "tests/lh_rag_qa_100.csv",
    ROOT / "docs/evaluation/baseline_v0.1.0.csv",
)
RESERVED_INPUT_NAMES = {path.name.casefold() for path in RESERVED_INPUTS}
TRACE_FIELDS = ("analysis", "sql", "es", "timings_ms", "failed_stage")
RESULT_FIELDS = (
    "id", "question", "expected_route", "status", "actual_route", "answer", "sources",
    *TRACE_FIELDS, "error",
)
REDACTED = "[REDACTED]"
SECRET_NAMES = {"pwd", "dbpass", "espass", "token", "secret", "cookie", "setcookie"}
SECRET_SUFFIXES = (
    "apikey", "servicekey", "password", "passwd", "secretkey", "secret", "token", "authorization",
)
INLINE_SECRET = re.compile(
    r"(\b(?:api[_ -]?(?:key|키)|service[_ -]?key|password|passwd|pwd|비밀번호|authorization|"
    r"access[_ -]?token|refresh[_ -]?token)[\"']?\s*[:=]\s*)"
    r"(?!\[REDACTED\])(?:\"[^\"]*\"|'[^']*'|(?:(?:bearer|basic)\s+)?[^\s&,;\"'<>}\]]+)",
    re.IGNORECASE,
)
URL_PASSWORD = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^/\s:@]+:)[^/\s@]+@", re.IGNORECASE)
OPENAI_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{12,}")


class EvaluationInputError(ValueError):
    """An evaluation setup error whose message is safe to report."""


def _read_questions(path, question_ids):
    path = Path(path)
    resolved = path.resolve()
    if (
        path.name.casefold() in RESERVED_INPUT_NAMES
        or resolved.name.casefold() in RESERVED_INPUT_NAMES
        or (resolved.exists() and any(
            protected.exists() and resolved.samefile(protected)
            for protected in RESERVED_INPUTS
        ))
    ):
        raise EvaluationInputError("Select a development CSV. This input is reserved.")
    if path.suffix.casefold() != ".csv":
        raise EvaluationInputError("The development input must be a CSV file.")

    selected = set(question_ids or ())
    with resolved.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if not {"id", "question"}.issubset(reader.fieldnames or ()):
            raise EvaluationInputError("The development CSV must contain id and question columns.")
        rows = [row for row in reader if not selected or row["id"] in selected]
    if not rows or selected.difference(row["id"] for row in rows):
        raise EvaluationInputError("The development CSV does not contain all requested questions.")
    return rows


def _is_secret_name(name):
    if name.strip() in {"비밀번호", "API 키"}:
        return True
    normalized = re.sub(r"[^a-z0-9]", "", name.casefold())
    return normalized in SECRET_NAMES or normalized.endswith(SECRET_SUFFIXES)


def _configured_secrets():
    values = {value for name, value in os.environ.items() if value and _is_secret_name(name)}
    try:
        es_password = urlsplit(os.environ.get("ES_URL", "")).password
    except ValueError:
        es_password = None
    if es_password:
        values.add(es_password)

    variants = set()
    for value in values:
        decoded = unquote(value)
        variants.update((value, decoded, quote(decoded, safe="")))
    return sorted(variants - {""}, key=len, reverse=True)


def _redact_text(text, secrets):
    for secret in secrets:
        text = text.replace(secret, REDACTED)
    text = URL_PASSWORD.sub(rf"\g<1>{REDACTED}@", text)
    text = INLINE_SECRET.sub(rf"\g<1>{REDACTED}", text)
    return OPENAI_KEY.sub(REDACTED, text)


def _safe_record_value(value, secrets):
    if isinstance(value, Mapping):
        return {
            _redact_text(str(key), secrets): (
                REDACTED if _is_secret_name(str(key)) else _safe_record_value(item, secrets)
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_safe_record_value(item, secrets) for item in value]
    if isinstance(value, str):
        return _redact_text(value, secrets)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    # MariaDB date and Decimal values are represented as text without rounding.
    return _redact_text(str(value), secrets)


def _evaluate_question(row, answer_question):
    question = (row["question"] or "").strip()
    trace = {}
    record = {
        "id": row["id"],
        "question": question,
        "expected_route": row.get("expected_route"),
        "status": "ok",
        "actual_route": None,
        "answer": None,
        "sources": None,
        "error": None,
    }
    try:
        if not row["id"] or not question or None in row:
            trace["failed_stage"] = "input"
            raise EvaluationInputError("The question row is invalid.")
        response = answer_question(question, trace=trace)
        record.update(actual_route=response["route"], answer=response["answer"], sources=response["sources"])
    except Exception as error:
        record.update(status="error", error=type(error).__name__)
    record.update({field: trace.get(field) for field in TRACE_FIELDS})
    return record


def _write_results(rows, output, output_format, answer_question):
    secrets = _configured_secrets()
    writer = None
    if output_format == ".csv":
        writer = csv.DictWriter(output, fieldnames=RESULT_FIELDS)
        writer.writeheader()

    failed = 0
    for row in rows:
        record = _evaluate_question(row, answer_question)
        failed += record["status"] == "error"
        safe_record = {key: _safe_record_value(value, secrets) for key, value in record.items()}
        if writer is None:
            output.write(json.dumps(safe_record, ensure_ascii=False) + "\n")
        else:
            writer.writerow({
                key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                for key, value in safe_record.items()
            })
        output.flush()
    return {"written": len(rows), "failed": failed}


def run_evaluation(input_path, output_path, *, answer_question=None, question_ids=None):
    """Execute selected development questions and write one result per question."""
    output_path = Path(output_path)
    output_format = output_path.suffix.casefold()
    if output_format not in {".csv", ".jsonl"}:
        raise EvaluationInputError("The evaluation output must end in .csv or .jsonl.")
    rows = _read_questions(input_path, question_ids)
    encoding = "utf-8-sig" if output_format == ".csv" else "utf-8"
    with output_path.open("x", encoding=encoding, newline="") as output:
        if answer_question is not None:
            return _write_results(rows, output, output_format, answer_question)

        from rag_service import close_es, get_rag_answer

        try:
            return _write_results(rows, output, output_format, get_rag_answer)
        finally:
            close_es()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="development input CSV")
    parser.add_argument("--output", required=True, type=Path, help="new .csv or .jsonl result file")
    parser.add_argument("--id", action="append", dest="question_ids", help="question ID to run (repeatable)")
    args = parser.parse_args(argv)
    try:
        summary = run_evaluation(args.input, args.output, question_ids=args.question_ids)
    except EvaluationInputError as error:
        parser.error(str(error))
    except FileExistsError:
        parser.error("The output already exists. Choose a new file.")
    except Exception as error:
        parser.error(f"Evaluation setup or output failed ({type(error).__name__}).")

    print(f"Saved {summary['written']} result(s), including {summary['failed']} error(s).")
    return int(summary["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())

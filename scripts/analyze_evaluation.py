"""Recompute metrics from saved RAG results and separately adjudicated answer scores."""

import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import median
from urllib.parse import parse_qsl, urlsplit


ROOT = Path(__file__).resolve().parents[1]
EVALUATION = ROOT / "docs/evaluation"
BASELINE = EVALUATION / "baseline_v0.1.0.csv"
BASELINE_TRACE = EVALUATION / "trace_v0.1.0.jsonl"
SPLITS = {
    "development": (80, ROOT / "tests/development_80_scored.csv", EVALUATION / "v0.2.0_development.jsonl"),
    "holdout": (20, ROOT / "tests/holdout_20_baseline.csv", EVALUATION / "holdout_v0.2.0.jsonl"),
}
GRADE_FILES = {
    split: EVALUATION / f"{split}_v0.2.0_scored.csv" for split in SPLITS
}
# Fixed from the question intent and gold before looking at either version's SQL mode.
COUNT_IDS = {"T011", "T012", "T013", "T014", "T019", "T027", "T028"}
SQL_ROUTES = {"SQL", "BOTH"}
ROUTES = ("SQL", "ES", "BOTH", "CLARIFY", "OUT_OF_SCOPE")
ACTUAL_ROUTES = (*ROUTES, "ERROR", "UNKNOWN")
STAGES = ("analysis", "sql", "es", "generation", "total")
FAQ_NAME = "★ 2024 주택청약 FAQ.pdf"
PDF_PAGE = re.compile(r"PDF\s*(\d+)(?:\s*[~–-]\s*(\d+))?\s*쪽")
COUNT_NUMBER = re.compile(r"([\d,]+)\s*(?:\*{1,2}\s*)?건")
TOTAL_NUMBER = re.compile(r"(?:총|모두)\s*(?:\*{1,2}\s*)?([\d,]+)\s*(?:\*{1,2}\s*)?건")
GOLD_FIELDS = ("question", "expected_route", "expected_answer", "expected_source", "expected_pan_ids")
BASELINE_FIELDS = (*GOLD_FIELDS, "actual_route", "actual_answer", "actual_sources", "response_time", "http_status")


def indexed(rows, label):
    result = {}
    for row in rows:
        question_id = row["id"]
        if not question_id or not question_id.strip() or question_id in result:
            raise ValueError(f"Blank or duplicate ID in {label}.")
        result[question_id] = row
    return result


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return indexed(csv.DictReader(handle, strict=True), path.name)


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as handle:
        return indexed((json.loads(line) for line in handle if line.strip()), path.name)


def require_join(reference, other, label, fields=()):
    missing = sorted(reference.keys() - other.keys())
    extra = sorted(other.keys() - reference.keys())
    mismatches = {
        field: sorted(i for i in reference.keys() & other.keys() if reference[i][field] != other[i][field])
        for field in fields
    }
    if missing or extra or any(mismatches.values()):
        raise ValueError(f"ID or field mismatch in {label}. Resolve before comparing metrics.")
    return {"matched_ids": len(reference), "missing_ids": missing, "extra_ids": extra, "field_mismatches": mismatches}


def rate(num, den):
    return {"numerator": num, "denominator": den, "value": num / den if den else None}


def gold_notice_ids(row):
    return {notice_id.strip() for notice_id in row["expected_pan_ids"].split(";") if notice_id.strip()}


def legacy_sources(row):
    return json.loads(row["actual_sources"]) if row["actual_sources"] else []


def legacy_notice_ids(row):
    return {
        value for source in legacy_sources(row) if source.get("type") == "SQL"
        for key, value in parse_qsl(urlsplit(source.get("url") or "").query)
        if key.casefold() == "panid" and value
    }


def run_ok(row, version):
    return row["http_status"] == "200" if version == "v0.1.0" else row["status"] == "ok"


def actual_route(row, version):
    if not run_ok(row, version):
        return "ERROR"
    return row["actual_route"] if row["actual_route"] in ROUTES else "UNKNOWN"


def routing(gold, run, version):
    matrix = {expected: dict.fromkeys(ACTUAL_ROUTES, 0) for expected in ROUTES}
    for question_id, ref in gold.items():
        matrix[ref["expected_route"]][actual_route(run[question_id], version)] += 1
    return {
        "accuracy": rate(sum(matrix[route][route] for route in ROUTES), len(gold)),
        "matrix": matrix,
    }


def sql_retrieval(gold, run, version):
    eligible = [i for i, row in gold.items() if row["expected_route"] in SQL_ROUTES and i not in COUNT_IDS]
    tp = fp = fn = exact = measured = 0
    mismatch_ids = []
    for question_id in eligible:
        ref = gold_notice_ids(gold[question_id])
        row = run[question_id]
        actual = set()
        has_list = False
        if run_ok(row, version):
            if version == "v0.1.0":
                actual = legacy_notice_ids(row)
                has_list = actual_route(row, version) in SQL_ROUTES
            elif (row.get("sql") or {}).get("mode") == "LIST":
                actual = {str(i) for i in row["sql"]["pan_ids"] if i is not None}
                has_list = True

        tp += len(ref & actual)
        fp += len(actual - ref)
        fn += len(ref - actual)
        measured += has_list
        is_exact = has_list and ref == actual
        exact += is_exact
        if not is_exact:
            mismatch_ids.append(question_id)

    return {
        "eligible_questions": len(eligible), "observed_lists": measured,
        "expected_notice_ids": tp + fn, "returned_notice_ids": tp + fp,
        "tp": tp, "fp": fp, "fn": fn,
        "micro_precision": rate(tp, tp + fp), "micro_recall": rate(tp, tp + fn),
        "micro_f1": rate(2 * tp, 2 * tp + fp + fn), "exact_match": rate(exact, len(eligible)),
        "non_exact_ids": mismatch_ids,
    }


def explicit_count(answer, preferred):
    answer = answer or ""
    values = preferred.findall(answer) if preferred else []
    values = values or COUNT_NUMBER.findall(answer)
    numbers = {int(value.replace(",", "")) for value in values}
    return next(iter(numbers)) if len(numbers) == 1 else None


def count_accuracy(gold, run, version):
    details = {}
    for question_id in gold.keys() & COUNT_IDS:
        ref = gold[question_id]
        expected = explicit_count(ref["expected_answer"], None)
        if expected is None or expected != len(gold_notice_ids(ref)):
            raise ValueError(f"COUNT reference conflicts with gold IDs for {question_id}.")
        row = run[question_id]
        answer_field = "actual_answer" if version == "v0.1.0" else "answer"
        observed = explicit_count(row[answer_field], TOTAL_NUMBER) if run_ok(row, version) else None
        trace = row.get("sql") or {}
        details[question_id] = {
            "expected_count": expected, "explicit_answer_count": observed,
            "trace_count": trace.get("total_count") if trace.get("mode") == "COUNT" else None,
            "correct": observed == expected,
        }
    return {
        "accuracy": rate(sum(item["correct"] for item in details.values()), len(details)),
        "questions": dict(sorted(details.items())),
    }


def page_gold(row):
    source = row["expected_source"]
    if FAQ_NAME not in source:
        return set()
    match = PDF_PAGE.search(source)
    if not match:
        return set()
    first, last = match.groups()
    return set(range(int(first), int(last or first) + 1))


def ranked_es(row, version):
    if version == "v0.1.0":
        sources = (source for source in legacy_sources(row) if source.get("type") == "ES")
        return list(enumerate(sources, start=1))
    return [(item["rank"], item["metadata"]) for item in (row.get("es") or [])]


def faq_retrieval(gold, run, version):
    ranks = {}
    for question_id, ref in gold.items():
        pages = page_gold(ref)
        if not pages:
            continue
        row = run[question_id]
        matches = []
        if run_ok(row, version):
            for rank, item in ranked_es(row, version):
                file_name = str(item.get("file_name") or "").replace("\\", "/").rsplit("/", 1)[-1]
                label = str(item.get("page_label") or "").strip()
                if 1 <= rank <= 5 and file_name == FAQ_NAME and label.isdecimal() and int(label) in pages:
                    matches.append(rank)
        ranks[question_id] = min(matches, default=None)
    n = len(ranks)
    return {
        "unit": "FAQ PDF page (not chunk)",
        "hit_at_5": rate(sum(rank is not None for rank in ranks.values()), n),
        "mrr_at_5": rate(sum(1 / rank for rank in ranks.values() if rank is not None), n),
        "first_matching_rank": ranks,
    }


def finite_time(raw, scale=1):
    if raw is None or raw == "":
        return None
    value = float(raw) * scale
    return value if math.isfinite(value) and value >= 0 else None


def duration_stats(values):
    values = sorted(value for value in values if value is not None)
    n = len(values)
    if not n:
        return {"n": 0, "mean_ms": None, "median_ms": None, "p95_ms": None}
    position = 0.95 * (n - 1)
    low, high = math.floor(position), math.ceil(position)
    return {
        "n": n, "mean_ms": sum(values) / n, "median_ms": median(values),
        "p95_ms": values[low] + (values[high] - values[low]) * (position - low),
    }


def elapsed(row, version):
    if version == "v0.1.0":
        return finite_time(row.get("response_time"), 1000)
    return finite_time((row.get("timings_ms") or {}).get("total"))


def latency(run, version):
    groups = {route: [] for route in ACTUAL_ROUTES}
    for row in run.values():
        groups[actual_route(row, version)].append(elapsed(row, version))
    return {
        "scope": "HTTP client elapsed" if version == "v0.1.0" else "direct get_rag_answer elapsed",
        "success": duration_stats(elapsed(row, version) for row in run.values() if run_ok(row, version)),
        "all_attempts": duration_stats(elapsed(row, version) for row in run.values()),
        "by_actual_route": {route: duration_stats(values) for route, values in groups.items()},
    }


def stage_latency(run):
    return {
        stage: duration_stats(finite_time((row.get("timings_ms") or {}).get(stage)) for row in run.values())
        for stage in STAGES
    }


def answer_scores(grades, key):
    counts = dict.fromkeys((0, 1, 2), 0)
    for grade in grades.values():
        counts[int(grade[f"{key}_score"])] += 1
    return {
        "score_counts": counts,
        "full_correct_rate": rate(counts[2], len(grades)),
        "weighted_answer_accuracy": rate(counts[2] * 2 + counts[1], 2 * len(grades)),
        "review_ids": [i for i, row in grades.items() if row[f"{key}_review_reason"].strip()],
    }


def score_changes(grades, baseline, current):
    pairs = {i: (int(row["baseline_score"]), int(row["v020_score"])) for i, row in grades.items()}
    transitions = {str(a): {str(b): 0 for b in range(3)} for a in range(3)}
    for a, b in pairs.values():
        transitions[str(a)][str(b)] += 1
    return {
        "score_transition_matrix": transitions,
        "improved_ids": [i for i, (a, b) in pairs.items() if b > a],
        "decreased_ids": [i for i, (a, b) in pairs.items() if b < a],
        "full_to_wrong_ids": [i for i, pair in pairs.items() if pair == (2, 0)],
        "both_below_full_ids": [i for i, (a, b) in pairs.items() if a < 2 and b < 2],
        "new_execution_error_ids": [i for i in baseline if run_ok(baseline[i], "v0.1.0") and not run_ok(current[i], "v0.2.0")],
        "persistent_execution_error_ids": [i for i in baseline if not run_ok(baseline[i], "v0.1.0") and not run_ok(current[i], "v0.2.0")],
        "resolved_execution_error_ids": [i for i in baseline if not run_ok(baseline[i], "v0.1.0") and run_ok(current[i], "v0.2.0")],
    }


def version_metrics(gold, run, grades, version):
    is_legacy = version == "v0.1.0"
    errors = [i for i, row in run.items() if not run_ok(row, version)]
    return {
        "execution_success": rate(len(run) - len(errors), len(gold)),
        "execution_errors": {
            i: ({"http_status": run[i]["http_status"]} if is_legacy else
                {"failed_stage": run[i]["failed_stage"], "error": run[i]["error"]}) for i in errors
        },
        "routing": routing(gold, run, version), "sql_list_notice_ids": sql_retrieval(gold, run, version),
        "count": count_accuracy(gold, run, version), "faq": faq_retrieval(gold, run, version),
        "latency": latency(run, version), "stage_latency": None if is_legacy else stage_latency(run),
        "answer_quality_ai": answer_scores(grades, "baseline" if is_legacy else "v020"),
    }


def analyze():
    baseline = read_csv(BASELINE)
    baseline_trace = read_jsonl(BASELINE_TRACE)
    count_intent_in_scope = set()
    split_results = {}
    all_ids = set()
    ids_by_question = {}
    sources = [BASELINE, BASELINE_TRACE]
    for split, (n, reference_path, result_path) in SPLITS.items():
        gold = read_csv(reference_path)
        if len(gold) != n or all_ids & gold.keys():
            raise ValueError(f"Invalid cohort size or overlap for {split}.")
        all_ids.update(gold)
        for question_id, ref in gold.items():
            normalized = " ".join(ref["question"].split())
            if not normalized:
                raise ValueError(f"Blank question for {question_id}.")
            ids_by_question.setdefault(normalized, []).append(question_id)
        count_intent_in_scope.update(i for i in gold if i in COUNT_IDS and gold[i]["expected_route"] in SQL_ROUTES)
        current = read_jsonl(result_path)
        grades = read_csv(GRADE_FILES[split])
        old = {i: baseline[i] for i in gold if i in baseline}
        alignment = {
            "baseline": require_join(gold, old, f"{split} baseline", BASELINE_FIELDS),
            "v0.2.0": require_join(gold, current, f"{split} v0.2.0", ("question", "expected_route")),
            "scores": require_join(gold, grades, f"{split} answer scores", ("question", "expected_route")),
        }
        for i, grade in grades.items():
            for key, row, version in (("baseline", old[i], "v0.1.0"), ("v020", current[i], "v0.2.0")):
                if grade[f"{key}_score"] not in {"0", "1", "2"} or not grade[f"{key}_reason"].strip():
                    raise ValueError(f"Invalid answer grade for {i}.")
                if not run_ok(row, version) and grade[f"{key}_score"] != "0":
                    raise ValueError(f"Execution errors must be scored zero for {i}.")
            if split == "development" and grade["baseline_score"] != gold[i]["judge_core_score"]:
                raise ValueError(f"Changed baseline development score for {i}.")
        split_results[split] = {
            "n": n, "alignment": alignment,
            "v0.1.0": version_metrics(gold, old, grades, "v0.1.0"),
            "v0.2.0": version_metrics(gold, current, grades, "v0.2.0"),
            "changes": score_changes(grades, old, current),
        }
        if split == "development":
            trace_sample = {i: row for i, row in baseline_trace.items() if i in gold}
            if any(row["question"] != gold[i]["question"] for i, row in trace_sample.items()):
                raise ValueError("Question mismatch in the baseline timing sample.")
            split_results[split]["separate_stage_trace_sample"] = {
                "ids": list(trace_sample),
                "v0.1.0": stage_latency(trace_sample),
                "v0.2.0_same_ids": stage_latency({i: current[i] for i in trace_sample}),
            }
        sources.extend((reference_path, result_path, GRADE_FILES[split]))

    if all_ids != baseline.keys() or COUNT_IDS != count_intent_in_scope:
        raise ValueError("The baseline union or COUNT intent cohort does not reconcile.")
    return {
        "source_sha256": {path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in sources},
        "verification": {
            "baseline_rows": len(baseline), "split_overlap": 0, "unique_joined_ids": len(all_ids),
            "duplicate_question_id_groups": [ids for ids in ids_by_question.values() if len(ids) > 1],
        },
        "methodology": {
            "automatic": {
                "execution": "HTTP 200 or JSONL status ok over all assigned IDs.",
                "routing": "Same as gold over all IDs; run errors have an ERROR column.",
                "sql": "Gold SQL/BOTH excluding COUNT intents in both versions. Distinct ID sets per question; failed runs predict an empty set. Exact match also requires a successful list path.",
                "count": "Question intent fixed independent of models. Exact explicit total in answer compared with agreed gold text and count of gold IDs. No inference from returned rows or implicit absence.",
                "faq": "Exact FAQ filename and PDF page or page range, first five ES ranks. Unsuccessful, absent or missed results contribute zero. Supply-plan pages alone are excluded.",
                "latency": "Milliseconds. Successful requests and all attempts shown separately; by-route uses observed routes plus ERROR. Non-recorded or invalid times are excluded. P95 linearly interpolates index .95*(n-1).",
                "stages": "Statistics of recorded finite stage durations, including elapsed work on failed rows. Skipped/null stages are excluded. Baseline diagnostic traces are a separate, nonrepresentative sample.",
            },
            "answer_quality": "AI adjudication from scored CSVs, not inferred by this script. Full rate = score-2 rows/N. Weighted rate = total points/(2N). Pending review rows use their provisional grades.",
            "count_intent_ids": sorted(COUNT_IDS),
            "intermediate_trace_use": "Development case diagnosis only; never replace final observations or expand samples.",
        },
        "splits": split_results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EVALUATION / "final_metrics.json")
    args = parser.parse_args()
    try:
        result = analyze()
        # The analysis can be reproduced at a fresh path without overwriting any saved run.
        with args.output.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
    except FileExistsError:
        parser.exit(2, "Output already exists. Choose a new path.\n")
    except (KeyError, TypeError, ValueError, OSError, csv.Error) as error:
        parser.exit(2, f"Could not analyze the saved evaluation ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()

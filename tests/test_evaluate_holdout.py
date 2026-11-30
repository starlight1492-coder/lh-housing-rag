import contextlib
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import quote

import evaluate_holdout
from evaluate_rag import EvaluationInputError, RESULT_FIELDS


FIELDS = ("id", "question", "expected_route", "expected_answer", "expected_filters")
RESPONSE = {"answer": "모의 답변", "route": "SQL", "sources": []}


class HoldoutEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.input = self.directory / "synthetic_holdout.csv"
        self.output = self.directory / "synthetic_results.jsonl"
        self.rows = [
            (f"{index:03d}", f"  모의 질문 {index}  ", "ES", "mock-reference-answer", "mock-reference-filter")
            for index in range(1, 21)
        ]
        self.write_input(self.rows)
        self.enterContext(patch.object(evaluate_holdout, "HOLDOUT_INPUT", self.input))
        self.enterContext(patch.dict(sys.modules, {"rag_service": None}))
        self.execute = Mock(return_value=RESPONSE)

    def write_input(self, rows, header=FIELDS):
        with self.input.open("w", encoding="utf-8-sig", newline="") as source:
            writer = csv.writer(source)
            writer.writerow(header)
            writer.writerows(rows)

    def run_mock_evaluation(self):
        return evaluate_holdout.run_holdout(self.output, confirm_final=True, answer_question=self.execute)

    def test_programmatic_call_requires_confirmation_before_access(self):
        with patch.object(Path, "open", side_effect=AssertionError("A file was accessed without confirmation")):
            with self.assertRaises(EvaluationInputError):
                evaluate_holdout.run_holdout(self.output, answer_question=self.execute)

        self.execute.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_cli_requires_explicit_confirmation(self):
        for options in ([], ["--confirm-fin"]):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()):
                with patch.object(Path, "open") as file_open:
                    with self.assertRaises(SystemExit) as raised:
                        evaluate_holdout.main(["--output", str(self.output), *options])
                self.assertEqual(raised.exception.code, 2)
                file_open.assert_not_called()
                self.assertFalse(self.output.exists())

    def test_rejects_wrong_question_count_before_creating_output(self):
        too_many = [*self.rows, ("021", "추가 모의 질문", "ES", "mock-answer", "mock-filter")]
        for invalid_rows in (self.rows[:-1], too_many):
            with self.subTest(count=len(invalid_rows)):
                self.write_input(invalid_rows)
                with self.assertRaises(EvaluationInputError):
                    self.run_mock_evaluation()
                self.assertFalse(self.output.exists())
        self.execute.assert_not_called()

    def test_rejects_duplicate_ids_before_creating_output(self):
        original_id = self.rows[0][0]
        for duplicate_id in (original_id, f" {original_id} "):
            with self.subTest(duplicate_id=duplicate_id):
                duplicate = (duplicate_id, *self.rows[-1][1:])
                self.write_input([*self.rows[:-1], duplicate])
                with self.assertRaises(EvaluationInputError):
                    self.run_mock_evaluation()
                self.assertFalse(self.output.exists())
        self.execute.assert_not_called()

    def test_rejects_unusable_questions_before_creating_output(self):
        for index in (0, 1):
            with self.subTest(field=FIELDS[index]):
                row = list(self.rows[-1])
                row[index] = "  "
                self.write_input([*self.rows[:-1], row])
                with self.assertRaises(EvaluationInputError):
                    self.run_mock_evaluation()
                self.assertFalse(self.output.exists())
        self.execute.assert_not_called()

    def test_rejects_missing_or_duplicate_input_columns(self):
        for header in (("id", "prompt"), ("id", "question", "id")):
            with self.subTest(header=header):
                self.write_input([row[:len(header)] for row in self.rows], header)
                with self.assertRaises(EvaluationInputError):
                    self.run_mock_evaluation()
                self.assertFalse(self.output.exists())
        self.execute.assert_not_called()

    def test_rejects_non_jsonl_output_before_opening_input(self):
        csv_output = self.output.with_suffix(".csv")
        with patch.object(Path, "open", side_effect=AssertionError("A file was accessed for non-JSONL output")):
            with self.assertRaises(EvaluationInputError):
                evaluate_holdout.run_holdout(csv_output, confirm_final=True, answer_question=self.execute)

        self.execute.assert_not_called()
        self.assertFalse(csv_output.exists())

    def test_existing_output_blocks_file_reads_and_execution(self):
        previous = b'{"id":"001"}\n'
        self.output.write_bytes(previous)

        with patch.object(Path, "open", side_effect=AssertionError("A file was accessed during a repeat run")):
            with self.assertRaises(FileExistsError):
                self.run_mock_evaluation()

        self.assertEqual(self.output.read_bytes(), previous)
        self.execute.assert_not_called()

    def test_exclusive_creation_protects_output_created_after_precheck(self):
        open_path = Path.open
        previous = b"another process owns this output\n"

        def open_with_concurrent_output(path, *args, **kwargs):
            if path == self.output:
                with open_path(path, "xb") as output:
                    output.write(previous)
            return open_path(path, *args, **kwargs)

        with patch.object(Path, "open", open_with_concurrent_output):
            with self.assertRaises(FileExistsError):
                self.run_mock_evaluation()

        self.assertEqual(self.output.read_bytes(), previous)
        self.execute.assert_not_called()

    def test_jsonl_flushes_once_per_question_and_continues_after_error(self):
        synthetic_password = "mock-password+/with space"
        encoded_password = quote(synthetic_password, safe="")
        observed_rows = []

        def answer(question, *, trace):
            observed_rows.append(len(self.output.read_text(encoding="utf-8").splitlines()))
            trace.update(analysis={"route": "SQL"}, sql={"mode": "COUNT", "total_count": 0})
            if question == "모의 질문 2":
                trace["failed_stage"] = "es"
                raise RuntimeError(synthetic_password)
            return {
                **RESPONSE,
                "answer": f"모의 답변 {synthetic_password}",
                "sources": [{"url": f"https://example.invalid/{encoded_password}"}],
            }

        self.execute.side_effect = answer
        with patch.dict(os.environ, {"DB_PASSWORD": synthetic_password}, clear=True):
            summary = self.run_mock_evaluation()

        contents = self.output.read_text(encoding="utf-8")
        records = [json.loads(line) for line in contents.splitlines()]
        self.assertEqual(summary, {"written": 20, "failed": 1})
        self.assertEqual(observed_rows, list(range(20)))
        self.assertEqual([record["id"] for record in records], [row[0] for row in self.rows])
        self.assertEqual([record["status"] for record in records], ["ok", "error"] + ["ok"] * 18)
        for call, row, record in zip(self.execute.call_args_list, self.rows, records, strict=True):
            self.assertEqual(call.args, (row[1].strip(),))
            self.assertEqual(set(call.kwargs), {"trace"})
            self.assertEqual(record["expected_route"], row[2])
            self.assertEqual(set(record), set(RESULT_FIELDS))
        self.assertEqual(len({id(call.kwargs["trace"]) for call in self.execute.call_args_list}), 20)
        self.assertEqual(records[0]["answer"], "모의 답변 [REDACTED]")
        self.assertEqual(records[0]["sources"], [{"url": "https://example.invalid/[REDACTED]"}])
        self.assertEqual(records[1]["sql"], {"mode": "COUNT", "total_count": 0})
        self.assertEqual(records[1]["failed_stage"], "es")
        self.assertEqual(records[1]["error"], "RuntimeError")
        for protected in (synthetic_password, encoded_password, self.rows[0][3], self.rows[0][4]):
            self.assertNotIn(protected, contents)

    def test_confirmed_cli_uses_mock_service_and_closes_it(self):
        synthetic_key = "mock-key-for-stdout"
        synthetic_password = "mock-password-for-stderr"

        def answer(question, *, trace):
            print(synthetic_key)
            return RESPONSE

        def close():
            print(synthetic_password, file=sys.stderr)

        self.execute.side_effect = answer
        close_es = Mock(side_effect=close)
        service = SimpleNamespace(get_rag_answer=self.execute, close_es=close_es)
        stdout = io.StringIO()
        stderr = io.StringIO()
        with patch.dict(sys.modules, {"rag_service": service}), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            exit_code = evaluate_holdout.main(["--output", str(self.output), "--confirm-final"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(self.execute.call_count, 20)
        self.assertEqual(len(self.output.read_text(encoding="utf-8").splitlines()), 20)
        self.assertIn("20", stdout.getvalue())
        for secret in (synthetic_key, synthetic_password):
            self.assertNotIn(secret, stdout.getvalue() + stderr.getvalue())
        close_es.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()

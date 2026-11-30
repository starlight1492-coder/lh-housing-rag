import contextlib
import csv
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch
from urllib.parse import quote

from pydantic import ValidationError

from evaluate_rag import main, run_evaluation
from query_validator import validate_llm_analysis

ROOT = Path(__file__).resolve().parents[1]
SQL_FILTERS = {"region": "경기도", "housing_type": "행복주택", "status": "공고중"}
SQL_ROW = {
    "PAN_ID": "000123",
    "PAN_NM": "모의 모집공고",
    "CNP_CD_NM": "경기도",
    "AIS_TP_CD_NM": "행복주택",
    "PAN_SS": "공고중",
    "PAN_NT_ST_DT": date(2026, 1, 2),
    "CLSG_DT": date(2026, 1, 31),
    "DTL_URL": "https://example.invalid/notice",
}
SQL_SOURCE = {"type": "SQL", "title": SQL_ROW["PAN_NM"], "url": SQL_ROW["DTL_URL"]}
SQL_LIST_ANSWER = (
    "수집된 모집공고는 총 {total_count}건입니다.\n"
    "그중 1건을 안내합니다.\n\n"
    "1. 모의 모집공고\n"
    "   - 공고일: 2026-01-02\n"
    "   - 마감일: 2026-01-31\n"
    "   - 공고상태: 공고중\n\n"
    "※ 공고 상태는 데이터 수집 당시의 정보입니다. "
    "현재 접수 가능 여부는 LH 상세공고에서 확인해주세요."
)
ES_ROWS = [
    {
        "content": "모의 FAQ 본문",
        "score": 0.85,
        "metadata": {"file_name": "mock.pdf", "page_label": "12", "reference_date": "2024"},
    },
    {
        "content": "다음 검색 문서",
        "score": None,
        "metadata": {"file_name": "mock.pdf", "page_label": "20"},
    },
]
ANALYSIS = {
    "route": "BOTH",
    **SQL_FILTERS,
    "es_query": "모의 FAQ",
    "sql_mode": "LIST",
    "plan_filters": None,
}
SQL_LIST_TRACE = {
    "mode": "LIST", "total_count": 1, "count": 1, "pan_ids": ["000123"], "rows": [SQL_ROW],
}


def llm_text(value):
    return SimpleNamespace(text=value)


def llm_analysis(route="BOTH", **overrides):
    needs_sql = route in ("SQL", "BOTH")
    needs_es = route in ("ES", "BOTH")

    data = {
        "in_scope": route != "OUT_OF_SCOPE",
        "needs_sql": needs_sql,
        "needs_es": needs_es,
        "needs_clarification": route == "CLARIFY",
        **(SQL_FILTERS if needs_sql else dict.fromkeys(SQL_FILTERS)),
        "es_query": "모의 FAQ" if needs_es else None,
        "sql_mode": "LIST" if needs_sql else None,
        "plan_filters": None,
        **overrides,
    }
    return llm_text(json.dumps(data))


def load_module(file_name, modules):
    spec = importlib.util.spec_from_file_location(f"_evaluation_test_{Path(file_name).stem}", ROOT / file_name)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**modules, spec.name: module}):
        spec.loader.exec_module(module)
    return module


def load_mock_service():
    complete = Mock(side_effect=AssertionError("Unexpected LLM call"))
    return load_module("rag_service.py", {
        "dotenv": SimpleNamespace(load_dotenv=Mock()),
        "llama_index.llms.openai": SimpleNamespace(OpenAI=Mock(return_value=SimpleNamespace(complete=complete))),
        "search_sql": SimpleNamespace(
            search_sql=Mock(return_value=[SQL_ROW]), count_sql=Mock(return_value=1),
        ),
        "search_es": SimpleNamespace(
            search_es=Mock(return_value=ES_ROWS),
            search_plan=Mock(return_value=ES_ROWS),
            close_es=Mock(),
        ),
    })


class RagTraceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def assert_timing(self, trace, stage):
        elapsed = trace["timings_ms"][stage]
        self.assertIsInstance(elapsed, (float, int))
        self.assertGreaterEqual(elapsed, 0)

    def assert_search_skipped(self, trace, stage):
        self.assertIsNone(trace[stage])
        self.assertIsNone(trace["timings_ms"][stage])

    def assert_no_search_calls(self, service):
        service.count_sql.assert_not_called()
        service.search_sql.assert_not_called()
        service.search_es.assert_not_called()
        service.search_plan.assert_not_called()

    def test_both_records_searches_and_keeps_answer_contract(self):
        service = load_mock_service()
        service.llm.complete.side_effect = [llm_analysis(), llm_text("모의 답변")]
        trace = {}

        result = service.get_rag_answer("모의 질문", trace=trace)

        self.assertEqual(result, {
            "answer": "모의 답변",
            "route": "BOTH",
            "sources": [
                SQL_SOURCE,
                {"type": "ES", "title": "[문서 1]", **ES_ROWS[0]["metadata"]},
                {"type": "ES", "title": "[문서 2]", "reference_date": None, **ES_ROWS[1]["metadata"]},
            ],
        })
        self.assertEqual(trace["analysis"], ANALYSIS)
        self.assertEqual(trace["sql"], SQL_LIST_TRACE)
        self.assertEqual(trace["es"], [
            {"rank": rank, **row} for rank, row in enumerate(ES_ROWS, start=1)
        ])
        for stage in ("analysis", "sql", "es", "generation", "total"):
            self.assert_timing(trace, stage)
        self.assertIsNone(trace["failed_stage"])
        self.assertEqual(service.llm.complete.call_count, 2)
        service.count_sql.assert_called_once_with(**SQL_FILTERS)
        service.search_sql.assert_called_once_with(**SQL_FILTERS)
        service.search_es.assert_called_once_with("모의 FAQ")
        service.search_plan.assert_not_called()

    def test_single_routes_mark_skips_and_distinguish_empty_results(self):
        for route, ran, skipped in (("SQL", "sql", "es"), ("ES", "es", "sql")):
            with self.subTest(route=route):
                service = load_mock_service()
                service.count_sql.return_value = 0
                service.search_sql.return_value = []
                service.search_es.return_value = []
                if route == "SQL":
                    service.llm.complete.side_effect = [llm_analysis("SQL")]
                else:
                    service.llm.complete.side_effect = [
                        llm_analysis("ES", es_query="  모의 문서 검색어  ", plan_filters={}),
                        llm_text("모의 답변"),
                    ]
                trace = {}

                result = service.get_rag_answer("모의 질문", trace=trace)

                self.assertEqual(result["route"], route)
                self.assertEqual(result["sources"], [])
                self.assert_search_skipped(trace, skipped)
                self.assert_timing(trace, ran)
                self.assertIsNone(trace["failed_stage"])
                service.search_plan.assert_not_called()
                if route == "SQL":
                    self.assertEqual(trace["sql"], {
                        "mode": "LIST", "total_count": 0, "count": 0, "pan_ids": [], "rows": [],
                    })
                    self.assertEqual(result["answer"], (
                        "수집된 데이터에서 검색 조건에 해당하는 모집공고가 조회되지 않았습니다. "
                        "최신 정보는 LH 공식 홈페이지에서 확인해주세요."
                    ))
                    self.assertIsNone(trace["timings_ms"]["generation"])
                    service.llm.complete.assert_called_once()
                    service.count_sql.assert_called_once_with(**SQL_FILTERS)
                    service.search_sql.assert_called_once_with(**SQL_FILTERS)
                    service.search_es.assert_not_called()
                else:
                    self.assertEqual(trace["es"], [])
                    self.assertIsNone(trace["analysis"]["region"])
                    self.assertIsNone(trace["analysis"]["plan_filters"])
                    self.assertEqual(result["answer"], "모의 답변")
                    self.assert_timing(trace, "generation")
                    self.assertEqual(service.llm.complete.call_count, 2)
                    service.count_sql.assert_not_called()
                    service.search_sql.assert_not_called()
                    service.search_es.assert_called_once_with("모의 문서 검색어")

    def test_sql_list_reports_total_and_displayed_rows(self):
        service = load_mock_service()
        service.count_sql.return_value = 27
        service.llm.complete.side_effect = [llm_analysis("SQL", region=" 경기 ", status="공고 중")]
        trace = {}

        result = service.get_rag_answer("경기 행복주택 공고 목록", trace=trace)

        self.assertEqual(result, {
            "answer": SQL_LIST_ANSWER.format(total_count=27), "route": "SQL", "sources": [SQL_SOURCE],
        })
        self.assertEqual(trace["analysis"], {**ANALYSIS, "route": "SQL", "es_query": None})
        self.assertEqual(trace["sql"], {**SQL_LIST_TRACE, "total_count": 27})
        self.assert_search_skipped(trace, "es")
        self.assert_timing(trace, "sql")
        self.assertIsNone(trace["timings_ms"]["generation"])
        self.assertIsNone(trace["failed_stage"])
        service.llm.complete.assert_called_once()
        service.count_sql.assert_called_once_with(**SQL_FILTERS)
        service.search_sql.assert_called_once_with(**SQL_FILTERS)
        service.search_es.assert_not_called()
        service.search_plan.assert_not_called()

    def test_sql_count_only_queries_total_including_zero(self):
        for total_count in (27, 0):
            with self.subTest(total_count=total_count):
                service = load_mock_service()
                service.count_sql.return_value = total_count
                service.llm.complete.side_effect = [llm_analysis(
                    "SQL", region="전국", housing_type="국민임대주택", status="접수 중", sql_mode="COUNT",
                )]
                trace = {}

                result = service.get_rag_answer("전국 접수 중인 국민임대주택 공고는 몇 건?", trace=trace)

                self.assertEqual(result, {
                    "answer": f"수집된 데이터 기준 국민임대 접수중 모집공고는 총 {total_count}건입니다.",
                    "route": "SQL",
                    "sources": [],
                })
                self.assertEqual(trace["analysis"], {
                    "route": "SQL", "region": None, "housing_type": "국민임대", "status": "접수중",
                    "es_query": None, "sql_mode": "COUNT", "plan_filters": None,
                })
                self.assertEqual(trace["sql"], {"mode": "COUNT", "total_count": total_count})
                self.assert_search_skipped(trace, "es")
                self.assert_timing(trace, "sql")
                self.assertIsNone(trace["timings_ms"]["generation"])
                self.assertIsNone(trace["failed_stage"])
                service.llm.complete.assert_called_once()
                service.count_sql.assert_called_once_with(region=None, housing_type="국민임대", status="접수중")
                service.search_sql.assert_not_called()
                service.search_es.assert_not_called()
                service.search_plan.assert_not_called()

    def test_es_metadata_filtering_uses_plan_search(self):
        service = load_mock_service()
        filters = {"project_name": "모의지구", "block": "A-01", "housing_type": "나눔형", "area": "59"}
        normalized_filters = {**filters, "housing_type": "공공분양(나눔형)"}
        metadata = {
            **normalized_filters, "document_type": "공급계획",
            "file_name": "mock-plan.pdf", "page_label": "7", "reference_date": "2026",
        }
        plan_row = {"content": "모의 공급계획 본문", "score": None, "metadata": metadata}
        service.search_plan.return_value = [plan_row]
        service.llm.complete.side_effect = [
            llm_analysis("ES", es_query="모의 공급계획", plan_filters=filters),
            llm_text("모의 공급계획 답변"),
        ]
        trace = {}

        result = service.get_rag_answer("모의지구 A-01 나눔형 전용 59㎡ 공급계획", trace=trace)

        self.assertEqual(result, {
            "answer": "모의 공급계획 답변",
            "route": "ES",
            "sources": [{
                "type": "ES", "title": "[문서 1]", "file_name": "mock-plan.pdf",
                "page_label": "7", "reference_date": "2026",
            }],
        })
        self.assertEqual(trace["analysis"]["plan_filters"], normalized_filters)
        self.assertEqual(trace["es"], [{"rank": 1, **plan_row}])
        self.assert_search_skipped(trace, "sql")
        self.assert_timing(trace, "es")
        self.assert_timing(trace, "generation")
        self.assertIsNone(trace["failed_stage"])
        self.assertEqual(service.llm.complete.call_count, 2)
        self.assertIn(plan_row["content"], service.llm.complete.call_args.args[0])
        service.search_plan.assert_called_once_with(**normalized_filters)
        service.search_es.assert_not_called()
        service.count_sql.assert_not_called()
        service.search_sql.assert_not_called()

    def check_terminal_route(self, route, question, answer):
        service = load_mock_service()
        service.llm.complete.side_effect = [llm_analysis(
            route, **SQL_FILTERS, es_query="제외할 검색어", sql_mode="LIST", plan_filters={"area": "59"},
        )]
        trace = {}

        result = service.get_rag_answer(question, trace=trace)

        self.assertEqual(result, {"answer": answer, "route": route, "sources": []})
        self.assertEqual(trace["analysis"], {**dict.fromkeys(ANALYSIS), "route": route})
        for stage in ("sql", "es"):
            self.assert_search_skipped(trace, stage)
        self.assertIsNone(trace["timings_ms"]["generation"])
        for stage in ("analysis", "total"):
            self.assert_timing(trace, stage)
        self.assertIsNone(trace["failed_stage"])
        service.llm.complete.assert_called_once()
        self.assert_no_search_calls(service)

    def test_out_of_scope_returns_guidance_without_search(self):
        self.check_terminal_route(
            "OUT_OF_SCOPE", "오늘 야구 경기 결과는?",
            "LH 주택청약 관련 정보를 제공하는 서비스입니다. 모집공고, 공급계획, 청약 제도에 대해 질문해주세요.",
        )

    def test_clarify_requests_details_without_search(self):
        self.check_terminal_route(
            "CLARIFY", "그건 어떻게 되나요?", "어떤 주택이나 모집공고에 대한 질문인지 조금 더 구체적으로 알려주세요.",
        )

    def test_invalid_analysis_records_failed_stage(self):
        service = load_mock_service()
        service.llm.complete.side_effect = [llm_text("not JSON")]
        trace = {}

        with self.assertRaises(ValidationError):
            service.get_rag_answer("모의 질문", trace=trace)

        self.assertEqual(trace["failed_stage"], "analysis")
        for stage in ("analysis", "sql", "es"):
            self.assertIsNone(trace[stage])
        for stage in ("sql", "es", "generation"):
            self.assertIsNone(trace["timings_ms"][stage])
        self.assert_timing(trace, "analysis")
        self.assert_timing(trace, "total")
        service.llm.complete.assert_called_once()
        self.assert_no_search_calls(service)

    def test_search_and_generation_errors_keep_completed_stages(self):
        for failed_stage in ("es", "generation"):
            with self.subTest(failed_stage=failed_stage):
                service = load_mock_service()
                service.llm.complete.side_effect = [llm_analysis(), RuntimeError("mock failure")]
                if failed_stage == "es":
                    service.search_es.side_effect = RuntimeError("mock failure")
                trace = {}

                with self.assertRaises(RuntimeError):
                    service.get_rag_answer("모의 질문", trace=trace)

                self.assertEqual(trace["failed_stage"], failed_stage)
                self.assertEqual(trace["analysis"], ANALYSIS)
                self.assertEqual(trace["sql"], SQL_LIST_TRACE)
                for stage in ("analysis", "sql", "es", "total"):
                    self.assert_timing(trace, stage)
                if failed_stage == "es":
                    self.assertIsNone(trace["es"])
                    self.assertIsNone(trace["timings_ms"]["generation"])
                    service.llm.complete.assert_called_once()
                else:
                    self.assertEqual(trace["es"][0]["content"], ES_ROWS[0]["content"])
                    self.assert_timing(trace, "generation")
                    self.assertEqual(service.llm.complete.call_count, 2)
                service.count_sql.assert_called_once_with(**SQL_FILTERS)
                service.search_sql.assert_called_once_with(**SQL_FILTERS)
                service.search_es.assert_called_once_with("모의 FAQ")
                service.search_plan.assert_not_called()

    def test_fastapi_keeps_existing_request_and_response(self):
        from fastapi.testclient import TestClient

        service = load_mock_service()
        service.llm.complete.side_effect = [llm_analysis("SQL")]
        module = load_module("fastApp.py", {
            "rag_service": service,
            "search_es": SimpleNamespace(close_es=service.close_es),
        })

        with TestClient(module.app) as client:
            self.assertEqual(client.post("/rag", json={"question": " "}).status_code, 422)
            service.llm.complete.assert_not_called()
            self.assert_no_search_calls(service)
            response = client.post("/rag", json={"question": "  모의 질문  "})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "answer": SQL_LIST_ANSWER.format(total_count=1),
            "route": "SQL",
            "sources": [SQL_SOURCE],
        })
        service.llm.complete.assert_called_once()
        self.assertIn("<question>\n모의 질문\n</question>", service.llm.complete.call_args.args[0])
        service.count_sql.assert_called_once_with(**SQL_FILTERS)
        service.search_sql.assert_called_once_with(**SQL_FILTERS)
        service.search_es.assert_not_called()
        service.search_plan.assert_not_called()
        service.close_es.assert_called_once_with()


class PlanFilterTests(unittest.TestCase):
    def test_plan_filters_normalize_housing_type(self):
        for raw_type, expected_type in (
            (" 나눔형 ", "공공분양(나눔형)"),
            (" 일반형 ", "공공분양(일반형)"),
            ("공공분양(일반형)", "공공분양(일반형)"),
        ):
            with self.subTest(housing_type=raw_type):
                filters = {"project_name": "모의지구", "block": "A-01", "area": "59"}
                analysis = validate_llm_analysis(llm_analysis("ES", plan_filters={
                    **filters, "housing_type": raw_type,
                }).text)

                self.assertEqual(analysis["plan_filters"], {**filters, "housing_type": expected_type})

    def test_search_plan_builds_exact_metadata_filters(self):
        client = Mock()
        vector_index = Mock()
        modules = {
            "dotenv": SimpleNamespace(load_dotenv=Mock()),
            "llama_index.core": SimpleNamespace(VectorStoreIndex=vector_index, Settings=SimpleNamespace()),
            "llama_index.vector_stores.elasticsearch": SimpleNamespace(ElasticsearchStore=Mock()),
            "llama_index.embeddings.openai": SimpleNamespace(OpenAIEmbedding=Mock()),
            "elasticsearch": SimpleNamespace(Elasticsearch=Mock(return_value=client)),
        }
        with patch.dict(os.environ, {"ES_INDEX": "mock-plans", "ES_URL": "http://example.invalid"}):
            search_module = load_module("search_es.py", modules)

        metadata = {
            "document_type": "공급계획", "project_name": "모의지구", "block": "A-01",
            "housing_type": "공공분양(나눔형)", "area": "59",
        }
        client.search.side_effect = [
            {"hits": {"hits": [
                {"_source": {"content": "모의 공급계획", "metadata": metadata}, "_score": None},
            ]}},
            {"hits": {"hits": []}},
        ]

        result = search_module.search_plan(
            project_name=" 모의지구 ", block="A-01", housing_type="공공분양(나눔형)", area="59",
        )
        empty_result = search_module.search_plan(housing_type="   ", area="59")

        search_options = {"index": "mock-plans", "size": 100, "track_total_hits": True}
        document_type = {"term": {"metadata.document_type.keyword": "공급계획"}}
        area = {"term": {"metadata.area.keyword": "59"}}
        self.assertEqual(client.search.call_args_list, [
            call(**search_options, query={"bool": {"filter": [
                document_type,
                {"term": {"metadata.project_name.keyword": "모의지구"}},
                {"term": {"metadata.block.keyword": "A-01"}},
                {"term": {"metadata.housing_type.keyword": "공공분양(나눔형)"}},
                area,
            ]}}),
            call(**search_options, query={"bool": {"filter": [document_type, area]}}),
        ])
        vector_index.from_vector_store.return_value.as_retriever.return_value.retrieve.assert_not_called()
        self.assertEqual(result, [{"content": "모의 공급계획", "score": None, "metadata": metadata}])
        self.assertEqual(empty_result, [])


class EvaluationRunnerTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.directory = Path(directory)
        self.input = self.directory / "development_mock.csv"
        with self.input.open("w", newline="", encoding="utf-8-sig") as source:
            writer = csv.writer(source)
            writer.writerow(("id", "question", "expected_route"))
            writer.writerows((("001", "첫 질문", "SQL"), ("002", "둘 질문", "BOTH"), ("003", "셋 질문", "ES")))

    def test_jsonl_flushes_before_next_question_and_keeps_partial_trace(self):
        output = self.directory / "evaluation.jsonl"
        service = load_mock_service()
        secret = "mock-db-password-turn-2"
        service.llm.complete.side_effect = [
            llm_analysis("SQL"),
            llm_analysis("BOTH"),
            llm_analysis("ES"),
            llm_text("셋 답변"),
        ]
        service.search_es.side_effect = [RuntimeError(secret), ES_ROWS]
        observed_counts = []

        def answer_question(question, *, trace):
            observed_counts.append(len(output.read_text(encoding="utf-8-sig").splitlines()))
            return service.get_rag_answer(question, trace=trace)

        with patch.dict(os.environ, {"DB_PASSWORD": secret}, clear=True), contextlib.redirect_stdout(io.StringIO()):
            summary = run_evaluation(self.input, output, answer_question=answer_question)

        raw = output.read_text(encoding="utf-8-sig")
        first, second, third = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual(summary, {"written": 3, "failed": 1})
        self.assertEqual(observed_counts, [0, 1, 2])
        self.assertEqual([row["id"] for row in (first, second, third)], ["001", "002", "003"])
        self.assertEqual([row["status"] for row in (first, second, third)], ["ok", "error", "ok"])
        self.assertEqual(first["actual_route"], "SQL")
        self.assertEqual(first["answer"], SQL_LIST_ANSWER.format(total_count=1))
        self.assertEqual(first["sql"]["mode"], "LIST")
        self.assertEqual(first["sql"]["total_count"], 1)
        self.assertEqual(first["sql"]["rows"][0]["PAN_NT_ST_DT"], "2026-01-02")
        self.assertIsNone(first["es"])
        self.assertEqual(second["failed_stage"], "es")
        self.assertEqual(second["analysis"], ANALYSIS)
        self.assertEqual(second["sql"]["pan_ids"], ["000123"])
        self.assertEqual(second["error"], "RuntimeError")
        self.assertIsNone(second["es"])
        self.assertIsNone(second["timings_ms"]["generation"])
        self.assertEqual(third["actual_route"], "ES")
        self.assertEqual(third["answer"], "셋 답변")
        self.assertIsNone(third["sql"])
        self.assertEqual(third["es"][0]["rank"], 1)
        self.assertNotIn(secret, raw)
        self.assertEqual(service.llm.complete.call_count, 4)
        for observed_call, question in zip(service.llm.complete.call_args_list, ("첫 질문", "둘 질문", "셋 질문", "셋 질문")):
            self.assertIn(question, observed_call.args[0])
        self.assertEqual(service.count_sql.call_args_list, [call(**SQL_FILTERS), call(**SQL_FILTERS)])
        self.assertEqual(service.search_sql.call_args_list, [call(**SQL_FILTERS), call(**SQL_FILTERS)])
        self.assertEqual(service.search_es.call_args_list, [call("모의 FAQ"), call("모의 FAQ")])
        service.search_plan.assert_not_called()

    def test_csv_cli_selects_id_and_redacts_nested_credentials(self):
        output = self.directory / "evaluation.csv"
        secret = "mock-key+/with space"
        other_secret = "mock-value-in-password-field"
        analysis = {**ANALYSIS, "plan_filters": {
            "project_name": "모의지구", "block": None, "housing_type": "공공분양(일반형)", "area": None,
        }}
        trace_data = {
            "analysis": analysis,
            "sql": {**SQL_LIST_TRACE, "rows": [{**SQL_ROW, "PASSWORD": other_secret}]},
            "es": [{"rank": 1, **ES_ROWS[0], "metadata": {"url": f"https://example.invalid/{quote(secret, safe='')}"}}],
            "timings_ms": {"analysis": 1.0, "sql": 1.0, "es": 1.0, "generation": 1.0, "total": 4.0},
            "failed_stage": None,
        }

        def answer_question(question, *, trace):
            trace.update(trace_data)
            return {"answer": f"{question} 응답 {secret}", "route": "BOTH", "sources": []}

        execute = Mock(side_effect=answer_question)
        close_es = Mock()
        modules = {"rag_service": SimpleNamespace(get_rag_answer=execute, close_es=close_es)}
        with patch.dict(sys.modules, modules), patch.dict(os.environ, {"OPENAI_API_KEY": secret}, clear=True):
            with contextlib.redirect_stdout(io.StringIO()):
                exit_code = main(["--input", str(self.input), "--output", str(output), "--id", "002"])

        self.assertEqual(exit_code, 0)
        execute.assert_called_once()
        self.assertEqual(execute.call_args.args, ("둘 질문",))
        close_es.assert_called_once_with()
        with output.open(newline="", encoding="utf-8-sig") as result:
            row, = csv.DictReader(result)
        self.assertEqual(row["id"], "002")
        self.assertEqual(row["expected_route"], "BOTH")
        sql = json.loads(row["sql"])
        self.assertEqual(sql["pan_ids"], ["000123"])
        self.assertEqual(sql["mode"], "LIST")
        self.assertEqual(sql["total_count"], 1)
        self.assertEqual(sql["rows"][0]["PASSWORD"], "[REDACTED]")
        self.assertEqual(json.loads(row["analysis"]), analysis)
        self.assertEqual(json.loads(row["es"])[0]["rank"], 1)
        self.assertEqual(json.loads(row["timings_ms"])["total"], 4.0)
        raw = output.read_text(encoding="utf-8-sig")
        self.assertNotIn(secret, raw)
        self.assertNotIn(quote(secret, safe=""), raw)
        self.assertNotIn(other_secret, raw)

    def test_existing_output_never_overwrites_or_executes_questions(self):
        output = self.directory / "existing.jsonl"
        output.write_text("기존 평가", encoding="utf-8")
        execute = Mock()

        with self.assertRaises(FileExistsError):
            run_evaluation(self.input, output, answer_question=execute)

        self.assertEqual(output.read_text(encoding="utf-8"), "기존 평가")
        execute.assert_not_called()

    def test_protected_inputs_are_rejected_before_open(self):
        output = self.directory / "evaluation.jsonl"
        execute = Mock()
        for name in ("holdout_20_baseline.csv", "lh_rag_qa_100.csv", "baseline_v0.1.0.csv"):
            with self.subTest(name=name):
                protected_input = self.directory / name
                protected_input.touch()
                with patch.object(Path, "open", side_effect=AssertionError("Protected input was opened")):
                    with self.assertRaises(ValueError):
                        run_evaluation(protected_input, output, answer_question=execute)
                self.assertFalse(output.exists())
        execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()

# LH 주택청약 Hybrid RAG v0.2.0 단위 테스트 보고서

프로젝트 가상환경에서 기존 테스트 9개를 실행해 실패 5건을 재현했다. 호환성을 수정하고 신규 테스트 7개를 추가한 뒤, 전체 16개가 통과했다. 외부 의존성은 모의 객체로 대체했다.

## 수정한 파일

- [`tests/test_evaluation.py`](../tests/test_evaluation.py)에서 기존 검증을 현재 서비스 계약에 맞추고 신규 경로를 검증했다.
- [`docs/UNIT_TEST_REPORT.md`](UNIT_TEST_REPORT.md)에 확인한 결과와 평가 실행 방법을 기록했다.

`rag_service.py`, `query_validator.py`, `search_sql.py`, `search_es.py`, `fastApp.py`, `evaluate_rag.py`는 작업 전후 SHA-256 값이 일치했다. 평가 데이터셋과 Baseline에는 변경이 없었고, 최종 검증용 20문항은 열람하거나 실행하지 않았다.

## 기존 실패 원인과 수정 내용

| 실패 | 원인 | 수정 및 검증 |
| --- | --- | --- |
| BOTH의 SQL trace | 기대값에 `mode`와 `total_count`가 빠져 있었다. | 두 필드를 포함한 전체 SQL trace와 기존 출처 및 ES 순위를 검증했다. |
| FastAPI `/rag` 응답 | SQL LIST에 두 번째 LLM 호출과 모의 답변을 기대했다. | Python이 생성한 목록 답변과 출처를 그대로 비교하고, LLM 1회 호출과 SQL 인자를 확인했다. 기존 공백 입력의 422 응답 및 종료 시 정리도 검증했다. |
| SQL·ES 단독 경로 하위 테스트 2건 | 두 사례가 공통 BOTH 분석 결과를 사용했다. | 각 경로에 맞는 4개 판단 플래그를 사용했다. ES는 유효한 별도 검색어의 공백 제거와 전달을 검증했다. SQL은 건수와 목록이 모두 0인 경우를, ES는 검색 결과가 빈 배열인 경우를 검증했다. |
| JSONL 연속 실행 | 첫 SQL 문항에 사용되지 않는 답변을 넣어 이후 분석 순서가 어긋났다. | SQL 1회, ES 검색에서 실패하는 BOTH 1회, 마지막 ES 2회로 총 4회 호출을 검증했다. |

실행하지 않은 SQL·ES 단계는 trace와 소요 시간에 각각 `None`이 남는다. 실행한 검색이 0건이면 SQL LIST는 `total_count: 0`과 `rows: []`, SQL COUNT는 `total_count: 0`, ES는 `[]`를 남기며 해당 단계의 소요 시간이 기록된다. 순수 SQL의 Python 답변 생성에서는 LLM 답변 생성 시간이 `None`이다.

잘못된 JSON의 Pydantic `ValidationError`, 분석·검색·생성 오류가 발생했을 때의 단계 기록, 완료된 단계의 trace 보존을 검증했다. JSONL 행별 저장과 오류 이후 다음 문항 처리, CSV 문항 선택, 중첩 필드와 URL 인코딩 값의 마스킹, 기존 결과 파일 보호, 예약 입력의 파일 열기 전 차단도 확인했다.

## 신규 테스트 7개

| 테스트 | 검증 내용 |
| --- | --- |
| `test_sql_list_reports_total_and_displayed_rows` | 전체 27건과 표시 1건을 답변과 trace에서 구분한다. 같은 정규화 조건으로 건수와 목록을 각각 조회하고 LLM 호출은 1회다. |
| `test_sql_count_only_queries_total_including_zero` | 양수와 0건 응답을 검증한다. 전국 조건은 `None`으로 전달하며, 건수 조회와 LLM 분석을 각각 1회 수행한다. |
| `test_es_metadata_filtering_uses_plan_search` | 정규화된 사업지구·블록·주택유형·면적을 `search_plan()`에 전달하고 벡터 검색을 건너뛴다. 출처·순위·답변 근거 및 LLM 2회 호출을 확인한다. |
| `test_search_plan_builds_exact_metadata_filters` | 실제 검색 함수가 보내는 제어된 ES 요청에서 문서 유형 및 네 가지 `term` 조건, 공백과 미지정 조건 제외, 응답 변환과 빈 결과를 확인한다. ES 클라이언트는 모의 객체다. |
| `test_out_of_scope_returns_guidance_without_search` | 범위 안내와 빈 출처를 반환한다. 검색이 실행되지 않고 LLM 호출은 1회다. |
| `test_clarify_requests_details_without_search` | 질문을 구체화해 달라고 안내한다. 검색이 실행되지 않고 LLM 호출은 1회다. |
| `test_plan_filters_normalize_housing_type` | `나눔형`과 `일반형`의 앞뒤 공백 제거와 공급계획 표준 유형 변환을 확인한다. 이미 표준화된 값과 다른 검색 조건을 보존한다. |

## 전체 테스트 실행 결과

프로젝트 루트에서 가상환경의 Python을 사용했다.

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p test_evaluation.py -v
```

| 실행 | 테스트 수 | 실패 | 오류 | 종료 코드 |
| --- | ---: | ---: | ---: | ---: |
| 수정 전 재현 | 9 | 5 | 0 | 1 |
| 수정 후 검증 | 16 | 0 | 0 | 0 |

수정 전 실패 집계에는 SQL·ES 단독 경로의 하위 테스트 2건이 포함된다. 실제 OpenAI API, MariaDB, Elasticsearch 호출 없이 모의 데이터와 임시 결과 파일로 검증했다.

## 발견한 서비스 오류와 잠재적 위험

- **SQL LIST 답변 포맷 오류의 단계가 기록되지 않는다.** 필수 공고 필드를 뺀 모의 행으로 `KeyError`를 재현했다. SQL trace와 오류 종류는 남지만 `failed_stage`와 `timings_ms.generation`이 비어 있다. Python 답변 포맷터 호출이 단계 추적 블록 밖에 있다. [rag_service.py](../rag_service.py#L341)
- **공백뿐인 공급계획 조건이 문서 유형만으로 검색을 유발할 수 있다.** 공백뿐인 사업지구명이 검증 후에도 남아 메타데이터 경로를 선택하는 것을 모의 입력으로 확인했다. ES 요청을 만들 때 공백 조건을 제외하므로, 다른 조건이 없으면 공급계획 문서 유형 전체가 검색 범위가 된다. [query_validator.py](../query_validator.py#L236) · [rag_service.py](../rag_service.py#L316) · [search_es.py](../search_es.py#L95)
- **평가 파일 마스킹과 별개로 LLM 원본 응답이 콘솔에 출력된다.** 서비스는 검증 전 원문을 출력한다. 모델이 민감한 입력을 되풀이하면 콘솔 로그에 포함될 수 있다. [rag_service.py](../rag_service.py#L173)
- **`BOTH`에서 `COUNT`가 목록까지 조회한다.** 현재 검증기는 이 조합을 허용한다. 서비스는 순수 SQL에서만 건수 전용 분기를 사용하므로, 건수와 제도 설명을 함께 묻는 질문에서 목록 조회와 SQL 출처가 추가되고 trace의 `mode`는 `COUNT`로 남을 수 있다. [query_validator.py](../query_validator.py#L155) · [rag_service.py](../rag_service.py#L246)
- **공급계획 검색 결과의 100건 제한이 trace에 드러나지 않는다.** 검색은 전체 일치 건수를 요청하지만 반환된 히트만 전달해 실제 일치 건수가 100건을 넘는지 후속 단계에서 알 수 없다. [search_es.py](../search_es.py#L112)

## 최종 성능 평가 실행 방법과 현재 CLI 범위

`evaluate_rag.py`는 현행 `get_rag_answer(question, trace=trace)`와 호환된다. CSV와 JSONL에서 기존 응답 필드와 `sql.mode`, `sql.total_count`, `analysis.plan_filters`가 보존되는 것을 모의 실행으로 확인했다. 이 러너는 문항별 결과와 오류를 저장하며, 경로 정확도나 답변 품질 점수는 별도 채점에서 집계해야 한다. [evaluate_rag.py](../evaluate_rag.py#L123)

승인된 **개발 평가**를 실행할 때는 프로젝트 루트에서 다음 명령을 사용한다. 기본 입력은 개발용 CSV다. `--id`를 반복 지정하면 개발 문항 일부를 선택할 수 있다. 결과 파일은 존재하는 디렉터리 안에 새 이름으로 지정하며, 확장자로 JSONL 또는 CSV를 선택할 수 있다. 이 명령은 FastAPI 서버를 거치지 않고 서비스와 외부 의존성을 직접 사용한다. [evaluate_rag.py](../evaluate_rag.py#L171)

```powershell
& .\.venv\Scripts\python.exe .\evaluate_rag.py --output .\docs\evaluation\v0.2.0_development.jsonl
```

종료 코드 `0`은 문항 처리 오류 없이 저장 완료, `1`은 한 건 이상의 문항 처리 오류와 함께 저장 완료, `2`는 입력·출력 또는 초기화 오류를 의미한다. [evaluate_rag.py](../evaluate_rag.py#L191)

**공식 최종 20문항 평가에는 별도 승인된 실행 절차가 필요하다.** 현행 CLI는 최종 검증 세트, 혼합 100문항 세트, 기존 Baseline을 열기 전에 거부한다. 위 개발 명령과 최종 성능 평가는 이 작업에서 실행하지 않았다. [evaluate_rag.py](../evaluate_rag.py#L46)

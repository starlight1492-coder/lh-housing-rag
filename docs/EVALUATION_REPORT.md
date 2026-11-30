# LH 주택청약 RAG 평가 환경

v0.1.0 이후의 개선을 비교할 수 있도록 질문 분석, 검색, 답변 생성 결과를 문항 단위로 저장한다. FastAPI와 평가 프로그램은 같은 RAG 함수를 사용한다.

## 코드 구조

| 파일 | 역할 |
| --- | --- |
| `rag_service.py` | `get_rag_answer(question, trace=trace)`가 기존 실행 경로에서 평가 데이터를 수집한다. 일반 요청은 `trace` 없이 호출하며 응답 필드는 `answer`, `route`, `sources`다. |
| `evaluate_rag.py` | 개발용 CSV에서 질문을 읽고, 문항마다 RAG를 한 번 실행해 CSV 또는 JSONL로 저장한다. |
| `tests/test_evaluation.py` | SQL, Elasticsearch, LLM을 모의 객체로 연결해 서비스와 평가 프로그램을 검증한다. |
| `docs/evaluation/mock_trace.jsonl` | 성공, ES 오류, SQL 검색 0건을 담은 모의 실행 결과다. |

## 평가 결과 필드

| 필드 | 기록 내용 |
| --- | --- |
| `id`, `question`, `expected_route` | 개발 CSV의 문항 ID, 질문, 기대 검색 경로다. `expected_route`는 선택 열이다. |
| `status`, `actual_route`, `answer`, `sources` | 실행 상태와 최종 RAG 응답이다. |
| `analysis` | 질문 분석기의 반환값인 `route`, `region`, `housing_type`, `status`, `es_query`다. ES 검색이 실행되면 분석 결과의 `es_query`가 비어 있을 때 원문 질문을 사용한다. |
| `sql` | 반환 건수 `count`, 공고 ID 목록 `pan_ids`, 반환된 모든 행 `rows`다. 공고 ID는 DB가 반환한 타입을 유지하며 날짜와 Decimal은 문자열로 저장한다. |
| `es` | 검색 순서대로 기록한 `rank`(1부터 시작), `score`, `content`, `metadata`다. |
| `timings_ms` | 질문 분석 `analysis`, SQL 검색 `sql`, ES 검색 `es`, 답변 생성 `generation`, 전체 `total`의 경과 시간이다. 단위는 밀리초다. 전체 시간에는 출처 구성까지 포함된다. |
| `failed_stage`, `error` | 실패 단계와 예외 클래스 이름이다. 실패 전에 완료한 단계의 결과와 실행 시간은 함께 저장한다. |

검색을 건너뛴 경우 검색 결과와 해당 단계 시간은 `null`이다. 성공한 검색에서 결과가 0건이면 SQL은 `count: 0`과 빈 목록을, ES는 빈 목록을 기록한다. 실행 중 예외가 발생한 단계에도 경과 시간을 남긴다. 기록 파일을 쓰는 시간은 전체 RAG 실행 시간에 포함되지 않는다.

저장할 때 구성된 자격 증명 값과 API 키·비밀번호 필드를 마스킹한다. 예외는 클래스 이름만 저장한다. 결과는 새 파일에 문항별로 쓰고 즉시 플러시한다. 실행 중 문항 하나가 실패하면 오류 행을 저장한 뒤 다음 문항을 실행한다.

## 실행 방법

프로젝트 루트에서 실행한다. 개발 CSV는 UTF-8이며 `id`와 `question` 열이 필요하다. 기본 입력은 `tests/development_80_scored.csv`다.

```powershell
.\.venv\Scripts\python.exe .\evaluate_rag.py --id T001 --id T002 --output .\docs\evaluation\development_trace_sample.jsonl
```

`--id`를 반복해 문항을 선택할 수 있다. 옵션을 생략하면 개발 CSV의 전체 문항을 입력 순서대로 실행한다. `--input`으로 다른 개발 CSV를 지정할 수 있다. 사용자가 제공하는 입력에도 개발 문항만 포함해야 한다. 저장소의 최종 검증용 CSV, 혼합 100문항 CSV, 기존 Baseline 결과 경로는 입력으로 선택할 수 없다.

출력 확장자는 `.jsonl` 또는 `.csv`다. CSV는 UTF-8 BOM으로 저장하며 목록과 객체가 들어가는 셀은 JSON 문자열로 읽을 수 있다. 기존 파일 경로를 지정하면 실행을 거부한다. 종료 코드는 성공 `0`, 문항 오류 포함 `1`, 입력·출력 또는 초기화 오류 `2`다.

개발 문항을 실행하는 명령은 설정된 MariaDB, Elasticsearch, OpenAI에 연결한다. FastAPI 서버를 시작할 필요는 없다. 일반적으로 성공 문항은 질문 분석과 답변 생성에 LLM을 한 번씩 사용한다. SQL과 ES는 해당 경로에서만 각각 한 번 호출한다. ES 검색 과정에서 기존 임베딩 호출이 발생할 수 있다.

## 검증 결과

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_evaluation.py -v
```

모의 테스트 9건이 통과했다. FastAPI 요청과 응답 계약, 세 가지 검색 경로, 단계별 기록과 소요 시간, 중간 오류 후 다음 문항 실행, 문항별 저장 시점, 두 출력 형식, 자격 증명 마스킹, 기존 파일 보호, 제한 입력 거부를 확인했다. 검색 모듈과 프런트엔드는 수정 없이 사용했고, 질문 분석과 답변 생성 함수의 소스는 기존 버전과 일치했다.

모의 결과 3건을 저장했다. `MOCK001`에는 SQL과 ES 결과 및 최종 답변이 기록됐다. `MOCK002`에는 의도한 ES 오류와 그전에 완료된 SQL 결과가 기록됐다. 이어서 실행된 `MOCK003`에는 SQL 결과 0건과 응답이 기록됐다. 전체 모의 호출 수는 LLM 5회, SQL 3회, ES 2회였다. 실제 서비스 호출은 0회였고 최종 검증 문항은 읽거나 실행하지 않았다.

기존 `tests/test_rag.py`는 가져오는 시점에 Baseline 실행을 시작한다. 위의 파일 지정 명령으로 모의 테스트를 실행한다.

## 남은 검증

실제 서비스에서 수집되는 데이터로 기록 스키마와 단계별 응답 시간을 검증하는 작업이 남아 있다. 이번 모의 기록의 시간은 실제 서비스 성능 비교에 사용할 수 없다. v0.1.0의 라우팅과 답변 품질 이슈는 개발 문항에서 후속 개선을 검증할 대상으로 남아 있다.

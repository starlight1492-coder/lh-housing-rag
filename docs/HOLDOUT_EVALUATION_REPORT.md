# LH 주택청약 Hybrid RAG v0.2.0 Holdout 평가 준비 보고서

최종 검증용 20문항을 위한 별도 러너를 추가했다. 신규 모의 테스트 11개와 기존 개발 평가 테스트 16개가 모두 통과했다. 실제 Holdout 질문과 정답은 열람하지 않았으며, 파일 존재 여부만 확인했다.

## 최종 평가 실행 파일 구조

| 구성 | 역할 |
| --- | --- |
| [`evaluate_holdout.py`](../evaluate_holdout.py) | `main()`에서 필수 확인 옵션과 출력 파일을 받는다. `_read_holdout_questions()`가 고정 입력을 검증하고, `run_holdout()`이 결과 파일을 배타적으로 생성해 평가를 실행한다. |
| [`evaluate_rag.py`](../evaluate_rag.py#L148) | 기존 `_write_results()`를 재사용한다. 개발 평가와 같은 JSONL 필드, 날짜 등 검색 결과 직렬화, 민감정보 마스킹, 문항별 저장과 오류 처리를 제공한다. |
| [`tests/test_evaluate_holdout.py`](../tests/test_evaluate_holdout.py) | 임시 CSV와 모의 RAG 함수로 입력 검증, 출력 보호, 20문항 호출 및 결과 저장을 검증한다. |

입력 순서대로 문항마다 `get_rag_answer(question, trace=trace)`를 한 번 호출한다. 각 호출에는 질문 문자열과 해당 문항의 빈 trace가 전달된다. `expected_route`가 있으면 기존 JSONL 호환을 위해 결과 행에만 저장한다. 정답과 기대 검색 조건은 RAG 호출과 결과 행에서 제외한다. 문항별 JSONL 행을 쓴 직후 `flush()`를 실행한다. 응답 처리 중 오류가 나면 오류 유형과 확보한 trace를 저장하고 다음 문항을 처리한다. [evaluate_holdout.py](../evaluate_holdout.py#L16) · [evaluate_rag.py](../evaluate_rag.py#L123)

## 데이터 보호 방식

- **명시적 실행 확인.** CLI에서 `--confirm-final` 전체 옵션이 있어야 입력 접근과 서비스 실행이 허용된다. 축약 옵션은 거부한다. [evaluate_holdout.py](../evaluate_holdout.py#L69)
- **입력 고정 및 사전 검증.** 입력은 `tests/holdout_20_baseline.csv`로 고정된다. CSV의 `id`, `question` 열과 행 형식을 확인하고, 앞뒤 공백을 제거한 ID와 질문이 비어 있지 않으며 ID가 중복되지 않는 정확히 20개 행인지 검증한다. 이 검사가 끝난 뒤에 결과 파일을 생성하고 서비스를 시작한다. [evaluate_holdout.py](../evaluate_holdout.py#L12)
- **출력 파일 보호.** 새 `.jsonl` 경로만 받는다. 경로가 이미 존재하면 입력을 열기 전에 중단한다. 배타적 생성 모드 `x`로 사전 확인 직후 다른 프로세스가 만든 파일도 보호한다. 중단으로 일부 행만 남은 파일도 같은 경로에서 덮어쓰거나 이어서 실행할 수 없다. [evaluate_holdout.py](../evaluate_holdout.py#L43)
- **민감정보 처리.** 기존 결과 마스킹을 적용한다. 서비스 로드부터 호출과 종료까지 Python 표준 출력과 표준 오류를 숨겨 원본 LLM 응답이 콘솔에 표시되는 것을 막는다. 결과 저장 오류는 예외 유형만 표시한다. [evaluate_holdout.py](../evaluate_holdout.py#L55) · [evaluate_rag.py](../evaluate_rag.py#L148)
- **개발용 러너의 입력 차단 유지.** `evaluate_rag.py`의 최종 검증 세트, 혼합 세트, 기존 Baseline 입력 거부 로직을 유지했다. [evaluate_rag.py](../evaluate_rag.py#L46)

## 단위 테스트 결과

프로젝트 가상환경에서 두 평가 테스트 모듈을 실행했다.

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_evaluat*.py' -v
```

| 대상 | 통과 | 실패 | 오류 |
| --- | ---: | ---: | ---: |
| Holdout 신규 테스트 | 11 | 0 | 0 |
| 기존 평가 테스트 | 16 | 0 | 0 |
| 합계 | 27 | 0 | 0 |

모의 테스트는 확인 옵션 누락 및 축약, 19·21문항, ID 중복, 빈 ID·질문, 필수 열 누락과 중복, 잘못된 출력 확장자, 기존 파일과 동시 생성 파일 보호를 검증했다. 문항당 1회 호출, 문항별 trace, 기존 JSONL 구조, 행별 flush, 오류 이후 계속 실행, 민감정보 마스킹 및 콘솔 억제, 서비스 종료도 확인했다. 실제 OpenAI API, MariaDB, Elasticsearch 호출은 없었다.

## 실제 최종 평가 실행 명령어

사용자가 최종 평가를 시작할 때 프로젝트 루트의 PowerShell에서 실행한다. 출력 파일은 새 경로여야 하며 상위 디렉터리는 존재해야 한다.

```powershell
& .\.venv\Scripts\python.exe .\evaluate_holdout.py --confirm-final --output .\docs\evaluation\holdout_v0.2.0.jsonl
```

종료 코드 `0`은 문항 처리 오류 없이 저장 완료, `1`은 문항 오류를 기록하고 나머지 문항까지 저장 완료, `2`는 입력·초기화·출력 또는 종료 처리 오류를 뜻한다. 실제 입력의 형식과 문항 수는 사용자 실행 시 검증된다. 위 최종 평가 명령은 이번 작업에서 실행하지 않았다.

## 기존 서비스 코드 변경 여부

`rag_service.py`, `query_validator.py`, `search_sql.py`, `search_es.py`, `fastApp.py`, 개발 평가 러너 `evaluate_rag.py`와 기존 `tests/test_evaluation.py`의 작업 전후 SHA-256 값이 동일하다. 평가 데이터셋과 Baseline 결과에는 변경이 없다.

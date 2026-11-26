# LH 주택청약 AI 도우미 프론트엔드 작업 보고서

## 작업 개요

LH 모집공고, 연간 주택 공급계획, 청약 FAQ를 자연어로 질문하고 답변의 검색 대상과 출처를 확인하는 포트폴리오 화면을 구현했습니다. FastAPI에서 Jinja2로 렌더링하거나 Python 표준 라이브러리로 Mock 화면을 띄울 수 있습니다.

## 디자인 설계

- 흰색 바탕과 네이비 텍스트로 정보의 위계를 잡고, 청록색을 질문 전송과 선택 상태에 사용했습니다. 자체 주택 아이콘과 일러스트를 적용하고 헤더에 `LH 비공식 포트폴리오`를 표시했습니다.
- 데스크톱에서는 이용 안내와 데이터 기준 시점을 사이드바에 배치했습니다. 화면 폭이 820px 이하에서는 헤더의 이용 안내 버튼으로 사이드바를 열 수 있습니다.
- 질문과 AI 답변은 말풍선의 위치와 색으로 구분합니다. 검색 대상은 답변 제목 옆에, 출처는 답변 아래에 표시합니다. 2024년 FAQ와 2026년 3월 공급계획의 기준 시점은 사이드바와 ES 출처가 있는 답변 하단에서 확인할 수 있습니다.

## 생성 파일

| 경로 | 역할 |
| --- | --- |
| `templates/index.html` | Jinja2 템플릿, 헤더, 이용 안내, 채팅 화면, 추천 질문 5개 |
| `static/css/style.css` | 데스크톱·모바일 레이아웃, 입력과 메시지 상태, 포커스 표시 |
| `static/js/chat.js` | 채팅 처리, API 호출, 응답 정규화, Mock 응답과 오류 처리 |
| `static/images/housing-hero.webp` | 환영 화면에 사용하는 주택 일러스트 |
| `docs/FRONTEND_REPORT.md` | 실행, 연동, 테스트 결과 안내 |

## 구현 기능

- 추천 질문을 누르면 입력창에 채워지며 전송 전에 편집할 수 있습니다. Enter로 전송하고 Shift + Enter로 줄을 바꿉니다. 한글 입력 조합과 공백만 있는 입력은 전송 대상에서 제외합니다.
- 응답 준비 상태를 표시하고 요청이 진행되는 동안 중복 전송을 막습니다. 사용자의 질문, AI 답변 또는 오류가 표시되면 대화 영역을 최신 메시지로 스크롤합니다.
- 새 대화는 입력값과 현재 메시지를 초기화하고 진행 중인 요청을 브라우저에서 취소합니다. 대화 상태는 현재 페이지 메모리에만 둡니다.
- 답변을 복사한 결과를 버튼과 접근성 상태 영역에 표시합니다. 실제 API 연결 오류나 응답 형식 오류는 오류 메시지와 재시도 버튼으로 표시합니다.
- 출처에 제공된 공고명, 상세공고 URL, PDF 파일명과 페이지 번호, 기준 시점을 표시합니다. 질문, 답변, 출처 텍스트는 `textContent`로 삽입합니다. 출처 링크는 사용자 정보가 포함되지 않은 절대 HTTP 또는 HTTPS URL로 제한합니다.
- Mock 모드는 헤더, 입력창 아래, 개별 답변에서 예시 응답임을 표시합니다. 추천 질문의 Mock 답변은 `SQL`, `SQL`, `ES`, `ES`, `BOTH` 순서로 반환합니다.

## 임시 API 규격

브라우저는 같은 출처의 `POST /rag`에 `Content-Type: application/json`으로 질문을 보냅니다.

```json
{"question": "경기도 행복주택 모집공고와 신청 조건을 알려줘."}
```

응답의 `answer`는 일반 텍스트, `route`는 `SQL`(MariaDB), `ES`(Elasticsearch), `BOTH`(두 데이터베이스) 중 하나입니다. `sources`는 출처 목록입니다. 제공할 출처가 없으면 빈 배열을 반환합니다. 개별 출처의 선택 필드는 `null`이거나 생략할 수 있습니다.

```json
{
  "answer": "AI가 생성한 답변",
  "route": "BOTH",
  "sources": [
    {
      "type": "SQL",
      "title": "LH 주택 모집공고",
      "url": null
    },
    {
      "type": "ES",
      "title": "주택청약 FAQ",
      "file_name": "2024 주택청약 FAQ.pdf",
      "page_label": "12",
      "url": null,
      "reference_date": "2024"
    }
  ]
}
```

`requestApi()`는 HTTP 요청과 오류 처리를 담당합니다. `normalizeResponse()`와 `normalizeSource()`는 응답을 화면에 사용하는 형태로 변환합니다. 최종 API 스키마가 달라지면 이 함수들의 매핑을 조정합니다.

## Mock 모드 실행

프로젝트 루트에서 다음 명령을 실행한 뒤 `http://127.0.0.1:8765/templates/index.html`을 엽니다.

```powershell
python -m http.server --bind 127.0.0.1 8765
```

표준 HTTP 서버에서 템플릿을 직접 열면 자동으로 Mock 모드를 사용합니다. 추천 질문을 선택한 뒤 전송하면 로딩, 답변, 검색 대상, 출처, 복사와 새 대화를 확인할 수 있습니다. FastAPI로 렌더링할 때도 아래 코드의 `CHAT_MODE`를 `"mock"`으로 지정하면 같은 예시 응답을 사용합니다.

Mock 모드에서 `/mock-error`를 질문으로 전송하면 로딩 뒤 예시 오류와 재시도 버튼이 표시됩니다. 이 질문의 재시도는 같은 오류를 재현하며, 이후 다른 질문을 보내면 예시 답변을 받을 수 있습니다.

## 실제 FastAPI 연동

기존 FastAPI 앱에서 `/static`을 마운트하고 `GET /`이 `templates/index.html`을 렌더링하도록 연결합니다. 같은 경로가 이미 등록되어 있으면 기존 정적 파일 마운트와 페이지 핸들러를 사용해 렌더링을 연결합니다. 다음 예시는 앱 모듈이 프로젝트 루트에 있는 경우를 기준으로 하며 `CHAT_MODE` 한 곳에서 전환합니다. [FastAPI 템플릿 안내](https://fastapi.tiangolo.com/advanced/templates/) · [FastAPI 정적 파일 안내](https://fastapi.tiangolo.com/tutorial/static-files/)

```python
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

# 기존 FastAPI 인스턴스 app에 추가합니다.
BASE_DIR = Path(__file__).resolve().parent
CHAT_MODE = "api"

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.get("/", response_class=HTMLResponse)
async def chat_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"chat_mode": CHAT_MODE},
    )
```

`POST /rag`의 질문 모델과 응답 모델은 다음과 같이 연결할 수 있습니다. 예시의 `run_rag`는 백엔드에서 개발 중인 호출 함수로 대체하고, 반환값을 `RagResponse` 필드에 맞춥니다. 동기 함수라면 엔드포인트를 `def`로 정의하고 `await`를 제외합니다.

```python
from typing import Literal

from pydantic import BaseModel, Field


class RagQuestion(BaseModel):
    question: str = Field(min_length=1)


class RagSource(BaseModel):
    type: Literal["SQL", "ES"] | None = None
    title: str | None = None
    file_name: str | None = None
    page_label: str | int | None = None
    url: str | None = None
    reference_date: str | None = None


class RagResponse(BaseModel):
    answer: str
    route: Literal["SQL", "ES", "BOTH"]
    sources: list[RagSource] = Field(default_factory=list)


@app.post("/rag", response_model=RagResponse)
async def rag_endpoint(body: RagQuestion):
    return await run_rag(body.question)
```

## 테스트 결과

Windows의 Chrome 157.0.8103.81 헤드리스 브라우저에서 자동 검증 12개 그룹이 모두 통과했습니다. 검증용 로컬 HTTP 서버는 Jinja2 3.1.6으로 템플릿을 렌더링하고 `POST /rag`에 테스트 응답을 반환했습니다. `python -m http.server`에서 HTML·CSS·JS·WebP 모두 HTTP 200 응답을 확인했고, 같은 방식의 서버에서 실제 브라우저로 첫 추천 질문의 Mock 응답을 확인했습니다. `node --check static/js/chat.js`가 통과했습니다.

| 확인 항목 | 실제 결과 |
| --- | --- |
| 초기 화면과 Mock 모드 | 정적 HTML과 Jinja2 기본 렌더링에서 Mock 표기, 추천 질문 5개와 일러스트 표시 확인 |
| 추천 질문과 응답 | 질문 입력 반영, 사용자·AI 메시지, 5개 예시의 `SQL`·`ES`·`BOTH` 라벨 확인 |
| 키보드와 빈 질문 | Enter 전송, Shift + Enter 줄바꿈, 공백 입력 차단, 조합 이벤트 중 Enter 차단 확인 |
| 로딩과 새 대화 | 로딩 표시, 중복 전송 차단, 진행 중인 요청을 초기화한 뒤 이전 응답이 화면에 나타나지 않음 확인 |
| API 요청과 출처 | `POST /rag` JSON 본문, 실제 API 모드 표시, 안전한 출처 링크와 선택 필드 표시 확인 |
| API 오류 | HTTP 503, 연결 끊김, JSON 파싱 실패, 응답 필드 누락에서 오류 표시 확인. 503 재시도에서 질문 말풍선 하나를 유지하며 API 응답으로 복구 확인 |
| Mock 오류 | `/mock-error`에서 로딩, 예시 오류, 재시도와 새 대화 후 정상 응답을 확인. 동일 입력을 API 모드에서 보내면 `POST /rag`에 전달되는 점도 확인 |
| 렌더링과 복사 | 질문·답변·출처의 HTML 형태 문자열이 평문으로 표시되는지 확인. HTTPS 링크와 비허용 스킴 처리, 실제 클립보드의 답변 본문 확인 |
| 자동 스크롤 | 연속 질문으로 스크롤이 발생하는 대화에서 최신 메시지로 이동 확인 |
| 반응형 화면 | 320·390·768·820·821·1440px에서 가로 넘침 여부 확인. 모바일 이용 안내 열기·닫기 및 안내가 열렸을 때 배경 채팅의 키보드 접근 차단 확인 |
| 브라우저 상태 | 자동 검증 시나리오에서 처리되지 않은 JavaScript 오류 없음 확인. 데스크톱과 모바일 화면 캡처로 레이아웃을 검토 |

## 검증 범위와 향후 확인 사항

- API 검증은 로컬 테스트 서버까지 수행했습니다. 실제 FastAPI 앱, MariaDB, Elasticsearch 및 RAG 답변 품질을 포함한 통합 검증은 백엔드 연동 후 진행할 항목입니다.
- 한글 입력 조합은 브라우저에서 발생시킨 조합 이벤트로 검증했습니다. 실제 Windows 한글 입력기와 모바일 키보드, Safari·Firefox는 이번 환경의 검증 범위 밖입니다.
- Codex 내장 브라우저의 미리보기 호스트 오류로 탭을 열지 못했습니다. 로컬 Chrome 자동 검증과 데스크톱·모바일 캡처로 화면을 확인했습니다.
- 실제 연동 후 `POST /rag` 경로, HTTP 에러 상태, 최종 출처 필드와 기준 시점이 이 화면의 규격과 맞는지 확인할 수 있습니다.

## 작업 범위 준수

프로젝트에 작성한 파일은 위에 나열한 `templates/`, `static/`, `docs/FRONTEND_REPORT.md`의 다섯 개입니다. 프로젝트 조사에는 목록을 사용했고, 검증은 브라우저와 임시 HTTP 응답으로 진행했습니다. 프론트엔드 실행에는 HTML, CSS, JavaScript와 Python 표준 HTTP 서버를 사용합니다.

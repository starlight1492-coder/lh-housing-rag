from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from rag_service import get_rag_answer
from search_es import close_es


# --------------------------------------------------
# 1. 서버 종료 시 Elasticsearch 연결 종료
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app):
    try:
        yield
    finally:
        close_es()


# --------------------------------------------------
# 2. FastAPI 설정
# --------------------------------------------------

app = FastAPI(
    title="LH 주택청약 AI 도우미",
    lifespan=lifespan
)

BASE_DIR = Path(__file__).resolve().parent

app.mount(
    "/static",
    StaticFiles(directory=BASE_DIR / "static"),
    name="static"
)

templates = Jinja2Templates(
    directory=BASE_DIR / "templates"
)


# --------------------------------------------------
# 3. 요청 데이터 규격
# --------------------------------------------------

class QuestionRequest(BaseModel):

    question: str = Field(min_length=1, max_length=1000)


# --------------------------------------------------
# 4. 메인 화면
# --------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def index(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"chat_mode": "api"}
    )



# --------------------------------------------------
# 6. RAG API
# --------------------------------------------------

@app.post("/rag")
async def rag(body: QuestionRequest):

    question = body.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="질문을 입력해주세요."
        )

    result = get_rag_answer(question)
    print(result.keys())  # 추가

    return result
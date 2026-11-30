import pandas as pd
import requests
import time
import json

from pathlib import Path


# --------------------------------------------------
# 1. 경로 및 테스트 설정
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

TEST_FILE = BASE_DIR / "tests/lh_rag_qa_100.csv"

OUTPUT_DIR = BASE_DIR / "docs/evaluation"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "baseline_v0.1.0.csv"

API_URL = "http://127.0.0.1:8000/rag"


# --------------------------------------------------
# 2. 테스트 데이터 불러오기
# --------------------------------------------------

df = pd.read_csv(
    TEST_FILE,
    dtype=str,
    keep_default_na=False
)

# 우선 5문항만 테스트


# --------------------------------------------------
# 3. 테스트 결과 컬럼 추가
# --------------------------------------------------

df["actual_sources"] = ""
df["response_time"] = ""
df["http_status"] = ""
df["route_check"] = ""
df["error"] = ""
df["error_detail"] = ""


# --------------------------------------------------
# 4. 질문 반복 테스트
# --------------------------------------------------

for idx, row in df.iterrows():

    question = row["question"]

    print("=" * 60)
    print("문제 번호:", row["id"])
    print("질문:", question)

    start = time.perf_counter()

    try:

        response = requests.post(
            API_URL,
            json={"question": question},
            timeout=120
        )

        df.loc[idx, "http_status"] = str(response.status_code)
        if not response.ok:
            df.loc[idx, "error_detail"] = response.text
        response.raise_for_status()

        result = response.json()

        # 실제 답변 및 검색 대상 저장
        df.loc[idx, "actual_answer"] = result["answer"]
        df.loc[idx, "actual_route"] = result["route"]

        # 검색 출처 저장
        df.loc[idx, "actual_sources"] = json.dumps(
            result["sources"],
            ensure_ascii=False
        )

        # Routing 정확도 확인
        if row["expected_route"] == result["route"]:

            df.loc[idx, "route_check"] = "PASS"

        else:

            df.loc[idx, "route_check"] = "FAIL"

        print("기대 Route:", row["expected_route"])
        print("실제 Route:", result["route"])
        print("답변:", result["answer"])

    except Exception as e:

        df.loc[idx, "error"] = str(e)

        print("오류:", e)

    finally:

        elapsed = time.perf_counter() - start

        df.loc[idx, "response_time"] = f"{elapsed:.2f}"

        print(f"응답 시간: {elapsed:.2f}초")

        # 매 질문이 끝날 때마다 결과 저장
        df.to_csv(
            OUTPUT_FILE,
            index=False,
            encoding="utf-8-sig"
        )


print("테스트 종료")
print("저장 경로:", OUTPUT_FILE)
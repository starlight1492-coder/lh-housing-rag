import pandas as pd
from llama_index.core import Document


# --------------------------------------------------
# 1. 전처리된 CSV 파일 읽기
# --------------------------------------------------

df = pd.read_csv(
    "data/housing_plan.csv",
    dtype=str,
    keep_default_na=False
)


# --------------------------------------------------
# 2. 행 단위 Document 객체 생성
# --------------------------------------------------

documents = []

for _, row in df.iterrows():

    text = f"""
2026년 LH 주택 공급계획 (2026년 3월 기준)
주택유형: {row["주택유형"]}
공급시기: {row["공급시기"]}
지역본부: {row["지역본부"]}
사업지구: {row["사업지구"]}
블록명: {row["블록명"]}
총세대수: {row["총세대수"]}세대
전용면적: {row["전용면적"]}㎡
공급호수: {row["공급호수"]}호
비고: {row["비고"]}
"""

    doc = Document(
        text=text.strip(),
        metadata={
            "file_name": "2026년LH연간주택토지공급계획안내.pdf",
            "page_label": "1",
            "document_type": "공급계획",
            "reference_date": "2026-03"
        }
    )

    documents.append(doc)


# --------------------------------------------------
# 3. Document 생성 결과 확인
# --------------------------------------------------

print("전체 문서 수:", len(documents))

print("\n===== 첫 번째 문서 =====")
print(documents[0].text)

print("\n===== 메타데이터 =====")
print(documents[0].metadata)
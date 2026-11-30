import os
import pandas as pd

from dotenv import load_dotenv

from llama_index.core import (
    VectorStoreIndex,
    StorageContext,
    Document,
    Settings
)

from llama_index.vector_stores.elasticsearch import ElasticsearchStore
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.readers.file import PyMuPDFReader

load_dotenv()


# --------------------------------------------------
# 임베딩 모델 설정
# --------------------------------------------------

Settings.embed_model = OpenAIEmbedding(
    model="text-embedding-3-small"
)


# --------------------------------------------------
# Elasticsearch 설정값
# --------------------------------------------------

ES_URL = os.getenv("ES_URL")
INDEX_NAME = os.getenv("ES_INDEX")


# --------------------------------------------------
# 5. 문서 불러오기
# --------------------------------------------------
# 5-1. FAQ PDF 불러오기
reader = PyMuPDFReader()

faq_docs = reader.load(
    file_path="data/★ 2024 주택청약 FAQ.pdf"
)

print("FAQ 문서 수:", len(faq_docs))
print(type(faq_docs[0]))

# 5-2. 공급계획 CSV 읽기
df = pd.read_csv(
    "data/housing_plan.csv",
    dtype=str,
    keep_default_na=False
)

csv_docs = []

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
            "reference_date": "2026-03",

             # 검색 조건으로 사용할 메타데이터
            "project_name": row["사업지구"].strip(),
            "block": row["블록명"].strip(),
            "housing_type": row["주택유형"].strip(),
            "area": row["전용면적"].strip()
        }
    )

    csv_docs.append(doc)

print("공급계획 문서 수:", len(csv_docs))
print(type(csv_docs[0]))

# 5-3. 전체 Document 통합
documents = faq_docs + csv_docs

print("FAQ 문서 수:", len(faq_docs))
print("CSV 문서 수:", len(csv_docs))
print("전체 문서 수:", len(documents))
# --------------------------------------------------
# Elasticsearch 저장 및 연결 종료
# --------------------------------------------------

vector_store = ElasticsearchStore(
    index_name=INDEX_NAME,
    es_url=ES_URL
)

try:

    storage_context = StorageContext.from_defaults(
        vector_store=vector_store
    )

    index = VectorStoreIndex.from_documents(
        documents,
        storage_context=storage_context,
        show_progress=True
    )

    print("문서 저장 완료")

finally:

    vector_store.close()



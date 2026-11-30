import os
from pathlib import Path
from dotenv import load_dotenv

from llama_index.core import VectorStoreIndex, Settings
from llama_index.vector_stores.elasticsearch import ElasticsearchStore
from llama_index.embeddings.openai import OpenAIEmbedding

from elasticsearch import Elasticsearch

load_dotenv()

# --------------------------------------------------
# 임베딩 모델 설정
# --------------------------------------------------

Settings.embed_model = OpenAIEmbedding(
    model="text-embedding-3-small"
)


# --------------------------------------------------
# Elasticsearch 연결 설정
# --------------------------------------------------

ES_URL = os.getenv("ES_URL")
INDEX_NAME = os.getenv("ES_INDEX")

es = Elasticsearch(ES_URL)

vector_store = ElasticsearchStore(
    index_name=INDEX_NAME,
    es_url=ES_URL
)


# --------------------------------------------------
# 기존 인덱스 불러오기
# --------------------------------------------------

index = VectorStoreIndex.from_vector_store(
    vector_store=vector_store
)

retriever = index.as_retriever(
    similarity_top_k=5
)
# --------------------------------------------------
# Elasticsearch 검색 함수
# --------------------------------------------------

def search_es(question):

    nodes = retriever.retrieve(question)

    results = []

    for node in nodes:

        meta = node.node.metadata.copy()

        # 파일명 통일
        filename = meta.get("file_name") or meta.get("file_path")

        meta["file_name"] = (
            Path(filename).name if filename else None
        )

        # 페이지 번호 통일
        meta["page_label"] = (
            meta.get("page_label") or meta.get("source")
        )

        results.append({
            "content": node.node.get_content(),
            "score": node.score,
            "metadata": meta
        })

    return results
# 공급계획 메타데이터 기반 정확 일치 검색
def search_plan(
    project_name=None,
    block=None,
    housing_type=None,
    area=None
):
    # 공급계획 문서로 검색 대상 제한
    filters = [
        {"term": {
            "metadata.document_type.keyword": "공급계획"
        }}
    ]
    conditions = {
        "project_name": project_name,
        "block": block,
        "housing_type": housing_type,
        "area": area
    }
    # 유효한 검색 조건만 필터에 추가
    for key, value in conditions.items():
        if value is not None and str(value).strip():
            filters.append({
                "term": {
                    f"metadata.{key}.keyword": str(value).strip()
                }
            })
    # 벡터 유사도가 아닌 메타데이터 정확 일치 검색
    result = es.search(
        index=INDEX_NAME,
        size=100,
        track_total_hits=True,
        query={
            "bool": {
                "filter": filters
            }
        }
    )
    results = []
    for hit in result["hits"]["hits"]:

        source = hit["_source"]

        results.append({
            "content": source["content"],
            "score": hit["_score"],
            "metadata": source["metadata"]
        })
    return results
# --------------------------------------------------
# 전체 저장 Node 개수 조회
# --------------------------------------------------

def doc_count():

    result = es.count(index=INDEX_NAME)

    return result["count"]
# --------------------------------------------------
# Elasticsearch 연결 종료
# --------------------------------------------------

def close_es():

    try:
        vector_store.close()

    finally:
        es.close()

    print("Elasticsearch 연결 종료")

if __name__ == "__main__":
    try:
        print(len(search_plan("고양창릉", "S-03")))

        print(len(search_plan("고양창릉", "S-03", area="59")))

        print(len(search_plan("고양창릉", "S-02", area="84")))

    finally:
        close_es()
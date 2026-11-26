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
        questions = ["청약통장 가입 조건은?"]

        '''
        questions = [
            "2026년 서울 지역 주택 공급계획은?",
            "청약통장 가입 조건은?",
            "특별공급과 일반공급의 차이는?",
            "행복주택 공급계획을 알려줘."
        ]
        '''
        for question in questions:

            results = search_es(question)

            print("\n" + "=" * 50)
            print("질문:", question)
            print("검색 건수:", len(results))

            for i, row in enumerate(results, start=1):
                print(f"\n--- 검색 순위 {i} ---")
                print("점수:", row["score"])
                print("파일명:", row["metadata"].get("file_name"))
                print("페이지:", row["metadata"].get("page_label"))
                print("본문:", row["content"][:300])
    
    except Exception as e:

        print("검색 오류:", e)

    finally:
        print("메타데이터:", row["metadata"])
        vector_store.close()
        print("Elasticsearch 연결 종료")            
   


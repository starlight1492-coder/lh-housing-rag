from pydantic import BaseModel, ConfigDict
from typing import Literal
import json

class PlanFilters(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )

    project_name: str | None = None
    block: str | None = None
    housing_type: str | None = None
    area: str | None = None

class LLMQuestionAnalysis(BaseModel):

    model_config = ConfigDict(
        extra="forbid", 
        strict=True    
    )

    in_scope: bool
    needs_sql: bool
    needs_es: bool
    needs_clarification: bool

    region: str | None  
    housing_type: str | None
    status: str | None
    es_query: str | None

    sql_mode: Literal["LIST", "COUNT"] | None   
    plan_filters: PlanFilters | None = None

# Pydantic을 활용하여 질문 분석 결과의 자료형 및 허용값 검증
class QuestionAnalysis(BaseModel):

    model_config = ConfigDict(
        extra="forbid", #정의하지 않은 필드가 들어오면 오류 발생
        strict=True     #검증 과정에서 임의의 자료형 변환을 제한
    )

    route: Literal[
        "SQL",
        "ES", 
        "BOTH",
        "OUT_OF_SCOPE",
        "CLARIFY"
        ]

    region: str | None          #문자열 또는 None 허용
    housing_type: str | None
    status: str | None
    es_query: str | None

    sql_mode: Literal["LIST", "COUNT"] | None   #지정된 값만 허용
    plan_filters: PlanFilters | None = None

#공백 제거 및 DB 저장 기준값으로 변환
def normalize_value(value, mapping):

    if value is None:
        return None

    value = value.strip()

    return mapping.get(value, value)

REGION_MAP = {

    "전국": None,
    "전국 전체": None,
    "전체": None,
    "모든 지역": None,
    #사용자 표현과 DB 저장 지역명의 불일치 방지
    "서울": "서울특별시",
    "경기": "경기도",
    "인천": "인천광역시",
    "부산": "부산광역시",
    "대구": "대구광역시",
    "대전": "대전광역시",
    "울산": "울산광역시",
    "광주": "광주광역시",
    "세종": "세종특별자치시",
    "강원": "강원특별자치도",
    "강원도": "강원특별자치도",
    "전북": "전북특별자치도",
    "전라북도": "전북특별자치도",
    "전남": "전라남도",
    "경북": "경상북도",
    "경남": "경상남도",
    "충북": "충청북도",
    "충남": "충청남도",
    "제주": "제주특별자치도",
    "제주도": "제주특별자치도"
}

HOUSING_MAP = {
    "국민임대주택": "국민임대",
    "영구임대주택": "영구임대",
    "공공임대주택": "공공임대",
    "통합공공임대주택": "통합공공임대"
}

PLAN_HOUSING_MAP = {
    "나눔형": "공공분양(나눔형)",
    "일반형": "공공분양(일반형)"
}

STATUS_MAP = {
    "공고 중": "공고중",
    "접수 중": "접수중",
    "접수 마감": "접수마감",
    "정정공고 중": "정정공고중"
}  

VALID_REGIONS = (set(REGION_MAP.values()) - {None})| {
    "전남광주통합특별시",
    "대구광역시 외"
}

VALID_HOUSING_TYPES = {
    "행복주택",
    "국민임대",
    "영구임대",
    "공공임대",
    "통합공공임대",
    "가정어린이집"
}

VALID_STATUS = {
    "공고중",
    "정정공고중",
    "접수중",
    "접수마감"
}

def validate_value(value, allowed_values, field_name):

    if value is None:
        return

    if value not in allowed_values:

        raise ValueError(
            f"지원하지 않는 {field_name}: {value}"
        )

def validate_analysis(response_text):

    # 1. JSON 형식 및 자료형 검사
    analysis = QuestionAnalysis.model_validate_json(
        response_text
    ).model_dump()

    route = analysis["route"]

    # SQL 조회 목적 검증
    if route in ["SQL", "BOTH"]:

        if analysis["sql_mode"] is None:
            raise ValueError("SQL 조회 목적이 없습니다.")

    else:

        analysis["sql_mode"] = None
    ## 검색이 필요하지 않은 질문
    if route in ["OUT_OF_SCOPE", "CLARIFY"]:

        analysis["region"] = None
        analysis["housing_type"] = None
        analysis["status"] = None
        analysis["es_query"] = None
        analysis["plan_filters"] = None

        return analysis

    # 2. 검색 대상별 불필요한 조건 제거
    if route == "ES":

        analysis["region"] = None
        analysis["housing_type"] = None
        analysis["status"] = None

    elif route == "SQL":

        analysis["es_query"] = None

    # 3. 검색 조건 정규화
    analysis["region"] = normalize_value(
        analysis["region"],
        REGION_MAP
    )

    analysis["housing_type"] = normalize_value(
        analysis["housing_type"],
        HOUSING_MAP
    )

    analysis["status"] = normalize_value(
        analysis["status"],
        STATUS_MAP
    )

    # 4. 검색 조건 유효성 검사
    validate_value(
        analysis["region"],
        VALID_REGIONS,
        "지역명"
    )

    validate_value(
        analysis["housing_type"],
        VALID_HOUSING_TYPES,
        "주택 유형"
    )

    validate_value(
        analysis["status"],
        VALID_STATUS,
        "공고 상태"
    )

    # 5. ES 검색어 검사
    if route in ["ES", "BOTH"]:

        query = analysis["es_query"]

        if not query or query.strip().lower() in ("", "null"):

            raise ValueError("ES 검색어가 없습니다.")

        analysis["es_query"] = query.strip()

    # 6. 검증된 분석 결과 반환
    if route not in ["ES", "BOTH"]:
        analysis["plan_filters"] = None

    elif analysis["plan_filters"] is not None:

        filters = analysis["plan_filters"]

        # 공급계획 주택 유형 정규화
        filters["housing_type"] = normalize_value(
            filters["housing_type"],
            PLAN_HOUSING_MAP
        )

        # 모든 검색 조건이 비어 있는 경우
        if not any(filters.values()):
            analysis["plan_filters"] = None

    return analysis

# LLM 판단 결과를 기반으로 검색 경로 결정
def determine_route(data):

    # 서비스 범위 외 질문
    if not data["in_scope"]:
        return "OUT_OF_SCOPE"

    # SQL, ES 모두 필요한 경우
    if data["needs_sql"] and data["needs_es"]:
        return "BOTH"

    if data["needs_sql"]:
        return "SQL"

    if data["needs_es"]:
        return "ES"

    # 검색 자체가 불가능한 경우, 추가 질문 요청
    if data["needs_clarification"]:
        return "CLARIFY"

    raise ValueError("검색 대상을 결정할 수 없습니다.")

def validate_llm_analysis(response_text):

    # 1. LLM의 출력 형식 검증
    data = LLMQuestionAnalysis.model_validate_json(
        response_text
    ).model_dump()

    # 2. Python에서 최종 검색 조건 구성
    analysis = {
        "route": determine_route(data),
        "region": data["region"],
        "housing_type": data["housing_type"],
        "status": data["status"],
        "es_query": data["es_query"],
        "sql_mode": data["sql_mode"],
        "plan_filters": data.get("plan_filters"),
    }

    # 3. 기존 정규화 및 검증 기능 재사용
    return validate_analysis(
        json.dumps(analysis, ensure_ascii=False)
    )

if __name__ == "__main__":

    test_data = {
        "in_scope": True,
        "needs_sql": True,
        "needs_es": False,
        "needs_clarification": False,
        "region": None,
        "housing_type": "국민임대",
        "status": None,
        "es_query": None,
        "sql_mode": "COUNT"
    }

    response_text = json.dumps(
        test_data,
        ensure_ascii=False
    )

    result = validate_llm_analysis(response_text)

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=4
    ))
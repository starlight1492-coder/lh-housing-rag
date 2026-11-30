from DBConnection import get_db_connection

from DBConnection import get_db_connection


# --------------------------------------------------
# MariaDB 모집공고 검색
# --------------------------------------------------

# --------------------------------------------------
# 1. 공통 검색 조건 생성
# --------------------------------------------------
def build_conditions(region=None, housing_type=None, status=None):
    sql = """
        WHERE 1 = 1
    """
    params = []

    if region:
        sql += " AND CNP_CD_NM = %s"
        params.append(region)

    if housing_type:
        sql += " AND AIS_TP_CD_NM = %s"
        params.append(housing_type)

    if status:
        sql += " AND PAN_SS = %s"
        params.append(status)
    return sql,params    
# --------------------------------------------------
# 2. 모집공고 전체 건수 조회
# --------------------------------------------------
def count_sql(region=None, housing_type=None, status=None):
    conditions, params = build_conditions(
        region,
        housing_type,
        status
    )

    sql = "SELECT COUNT(*) AS total_count FROM lh_notice"
    sql += conditions

    conn = None
    cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(sql, params)

        result = cursor.fetchone()

        return result["total_count"]

    finally:
        if cursor is not None:
            cursor.close()

        if conn is not None:
            conn.close()   
# --------------------------------------------------
# 3. 모집공고 목록 검색
# --------------------------------------------------
def search_sql(region=None, housing_type=None, status=None):

    conditions, params= build_conditions(
        region,housing_type, status
    )
    sql = " SELECT * FROM lh_notice"
    sql += conditions
    sql += "ORDER BY PAN_NT_ST_DT DESC LIMIT 20"

    conn = None
    cursor = None

    try:

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute(sql, params)

        rows = cursor.fetchall()

        return rows

    finally:

        if cursor is not None:
            cursor.close()

        if conn is not None:
            conn.close()

if __name__ == "__main__":

    print("전체:", count_sql())

    print("국민임대:",
          count_sql(housing_type="국민임대"))

    print("행복주택:",
          count_sql(housing_type="행복주택"))

    print("접수중:",
          count_sql(status="접수중"))

    print("복합 조건:",
          count_sql(
              region="강원특별자치도",
              housing_type="행복주택",
              status="접수중"
          ))

    print("국민임대 목록 반환 건수:",
          len(search_sql(housing_type="국민임대")))
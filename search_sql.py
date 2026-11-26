from DBConnection import get_db_connection

from DBConnection import get_db_connection


# --------------------------------------------------
# MariaDB 모집공고 검색
# --------------------------------------------------

def search_sql(region=None, housing_type=None, status=None):

    sql = """
        SELECT *
        FROM lh_notice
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

    sql += " ORDER BY PAN_NT_ST_DT DESC LIMIT 20"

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

    # 1. 지역 검색
    result = search_sql(region="경기도")

    print("===== 지역 검색 =====")
    print("반환 건수:", len(result))

    for row in result:
        print(row)

    # 2. 주택 유형 검색
    result = search_sql(housing_type="행복주택")

    print("===== 주택 유형 검색 =====")
    print("반환 건수:", len(result))

    for row in result:
        print(row)

    # 3. 복합 조건 검색
    result = search_sql(
        region="경기도",
        housing_type="행복주택",
        status="접수중"
    )

    print("===== 복합 조건 검색 =====")
    print("반환 건수:", len(result))

    for row in result:
        print(row)
import os
import pymysql  # 1. 마리아DB 연동 라이브러리 임포트
from dotenv import load_dotenv

load_dotenv()
# 마리아 DB 연동하기
# row['title'], row['sname']처럼 컬럼 이름을 키로 사용 ( pymysql.cursors.DictCursor )


# --------------------------------------------------
# MariaDB 연결 함수
# --------------------------------------------------

def get_db_connection():

    connection = pymysql.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor
    )

    return connection
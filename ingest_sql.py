import os
import requests
from urllib.parse import unquote
import pandas as pd

from dotenv import load_dotenv
from DBConnection import get_db_connection

load_dotenv()
url = "https://apis.data.go.kr/B552555/lhLeaseNoticeInfo1/lhLeaseNoticeInfo1"

params = {
    "serviceKey": os.getenv("LH_API_KEY"),
    "PG_SZ": 200,
    "PAGE": 1,
    "UPP_AIS_TP_CD": "06",
    "PAN_NT_ST_DT": "2026.01.01",
    "CLSG_DT": "2026.12.31"
}

params['serviceKey'] = unquote(params['serviceKey'])
response = requests.get(
    url,
    params=params,
    timeout=30
)
response.raise_for_status()

print("HTTP 상태 코드:", response.status_code)
print("응답 내용:", response.text[:1000])


#import xml.etree.ElementTree as ET
data = response.json()

print(type(data))

items = []

for item in data:
    if "dsList" in item:
        items = item["dsList"]

print("수집 건수:", len(items))

if items:
    print("전체 조회 건수:", items[0].get("ALL_CNT"))
    print("컬럼 목록:", items[0].keys())



df = pd.DataFrame(items)

columns = [
    "PAN_ID",          # 공고 ID
    "PAN_NM",          # 공고명
    "UPP_AIS_TP_NM",    # 상위매물유형명
    "AIS_TP_CD_NM",     # 세부매물유형명
    "CNP_CD_NM",       # 지역명
    "PAN_SS",          # 공고 상태
    "PAN_NT_ST_DT",    # 공고 게시일
    "CLSG_DT",         # 공고 마감일
    "DTL_URL"          # 상세공고 URL
]

df = df[columns]

print(df.shape)
print(df.head())    
# 공고 ID 중복 확인
print(df["PAN_ID"].duplicated().sum())

# 결측값 확인
print(df.isnull().sum())

# 날짜 형식 확인
print(df[["PAN_NT_ST_DT", "CLSG_DT"]].head(10))

# 빈 문자열 확인
print((df == "").sum())

df["PAN_NT_ST_DT"] = pd.to_datetime(
    df["PAN_NT_ST_DT"], format="%Y.%m.%d"
).dt.date

df["CLSG_DT"] = pd.to_datetime(
    df["CLSG_DT"], format="%Y.%m.%d"
).dt.date

conn = None
cursor = None
try :       
    conn = get_db_connection()
    cursor = conn.cursor() 
    sql = """
    INSERT INTO lh_notice (
        PAN_ID,
        PAN_NM,
        UPP_AIS_TP_NM,
        AIS_TP_CD_NM,
        CNP_CD_NM,
        PAN_SS,
        PAN_NT_ST_DT,
        CLSG_DT,
        DTL_URL
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    """

    records = list(df.itertuples(index=False, name=None))

    cursor.executemany(sql, records)

    conn.commit()

    print("저장 완료:", cursor.rowcount)

except Exception as e:
    if conn is not None:
        conn.rollback()

    print("오류 발생:", e)

finally:
    if cursor is not None:
        cursor.close()

    if conn is not None:
        conn.close()
from fastapi import FastAPI, Response
from fastapi.responses import PlainTextResponse
import requests
import json
import os
import re
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
import io

app = FastAPI()

# 👉 구글 드라이브 폴더 ID (본인의 설정에 맞게 유지)
FOLDER_ID = "1Mh3gAlf63tq5_oiKAP4k-d5FAHbA6Z6o"

def clean_text(raw_html):
    if not raw_html: return ""
    # HTML 태그 제거
    clean = re.sub(r'<[^>]*>', ' ', raw_html)
    # 특수 패턴(?...? 등) 제거
    clean = re.sub(r'\?.*?\?', '', clean)
    # 연속된 공백 하나로 축소
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean

def get_drive_service():
    creds_json = os.environ.get("GOOGLE_USER_CREDENTIALS")
    if not creds_json:
        raise Exception("환경변수 GOOGLE_USER_CREDENTIALS를 찾을 수 없습니다.")
    creds_info = json.loads(creds_json)
    creds = Credentials.from_authorized_user_info(creds_info)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("drive", "v3", credentials=creds)

def upload_to_drive(filename, full_text):
    service = get_drive_service()

    file_metadata = {
        "name": filename,
        "parents": [FOLDER_ID]
    }

    file_stream = io.BytesIO(full_text.encode("utf-8"))
    media = MediaIoBaseUpload(file_stream, mimetype="text/plain", resumable=True)

    file = service.files().create(
        body=file_metadata,
        media_body=media,
        fields="id"
    ).execute()
    
    file_id = file.get("id")

    # 링크 공유 권한 설정 (누구나 읽기 가능)
    service.permissions().create(
        fileId=file_id,
        body={'type': 'anyone', 'role': 'reader'}
    ).execute()

    # 웹 보기 링크 가져오기
    file_info = service.files().get(fileId=file_id, fields="webViewLink").execute()
    return file_info.get("webViewLink")

@app.get("/{skey}", response_class=PlainTextResponse)
def get_data(skey: str):
    base_url = "https://sd.wips.co.kr/wipslink/doc/docContJson.wips"
    tabs = ["DS", "AB", "CL"]
    headers = {"User-Agent": "Mozilla/5.0"}
    raw = {}

    try:
        # 1. API 호출 및 데이터 수집
        for tab in tabs:
            url = f"{base_url}?skey={skey}&tabGb={tab}"
            resp = requests.get(url, headers=headers, timeout=10)
            resp.raise_for_status()
            raw[tab] = resp.json()

        # 각 탭 데이터 매핑
        ab = raw.get("AB", {})
        ds = raw.get("DS", {})
        cl = raw.get("CL", {})

        summary_vo = ab.get("docPageSummaryRsltVO", {})
        desc_vo = ds.get("docPageDescriptionRsltVO", {})

        # 2. 정보 추출
        title = clean_text(summary_vo.get("invTiList", [{}])[0].get("invTi")) or "제목 없음"
        pub_num = summary_vo.get("mngNum") or "정보 없음"
        appl_num = summary_vo.get("applNum") or "정보 없음"
        applicant = summary_vo.get("appt") or "정보 없음"  # 출원인 추가
        
        # 대표도면 및 전체 도면 리스트 추출
        main_drawing = desc_vo.get("exmpDrwImg") or "이미지 없음"
        drw_list_data = desc_vo.get("drwList", [])
        all_drawings = [d.get("drwUrl") for d in drw_list_data if d.get("drwUrl")]

        # 요약, 청구항, 상세설명
        abstract = clean_text(summary_vo.get("abList", [{}, {}])[1].get("ab")) or "요약 정보가 없습니다."
        claims = [clean_text(c.get("cl")) for c in cl.get("clList", []) if c.get("cl")]
        description = [clean_text(d.get("dtlDesc")) for d in ds.get("descList", []) if d.get("dtlDesc")]

        # 3. 전체 콘텐츠 구성 (드라이브 저장용 기본 베이스)
        content_list = [
            f"제목: {title}",
            f"SKEY: {skey}",
            f"출원인: {applicant}",
            f"공개번호: {pub_num}",
            f"출원번호: {appl_num}",
            f"대표도면: {main_drawing}",
            "\n[전체 도면 리스트]"
        ]

        if all_drawings:
            for i, url in enumerate(all_drawings, 1):
                content_list.append(f"도면 {i}: {url}")
        else:
            content_list.append("추출된 도면이 없습니다.")

        content_list.extend([
            "\n[요약]", 
            abstract, 
            "\n[청구항]"
        ])
        
        for i, c in enumerate(claims, 1):
            content_list.append(f"제 {i}항: {c}")

        content_list.append("\n[상세설명]")
        content_list.extend(description)

        # 4. 텍스트 병합 및 드라이브 업로드
        full_text_for_drive = "\n".join(content_list)
        drive_link = upload_to_drive(f"{skey}.txt", full_text_for_drive)

        # 5. 웹 화면 출력용 구성 (공유링크 삽입)
        web_display_content = content_list.copy()
        # SKEY 바로 아래(인덱스 2)에 공유 링크 추가
        web_display_content.insert(2, f"공유링크: {drive_link}")

        return "\n".join(web_display_content)

    except Exception as e:
        return f"Error: {str(e)}"

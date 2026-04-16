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

# 👉 구글 드라이브 폴더 ID
FOLDER_ID = "1Mh3gAlf63tq5_oiKAP4k-d5FAHbA6Z6o"

def clean_text(raw_html):
    if not raw_html: return ""
    clean = re.sub(r'<[^>]*>', ' ', raw_html)
    clean = re.sub(r'\?.*?\?', '', clean)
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
    service.permissions().create(
        fileId=file_id,
        body={'type': 'anyone', 'role': 'reader'}
    ).execute()
    file_info = service.files().get(fileId=file_id, fields="webViewLink").execute()
    return file_info.get("webViewLink")

@app.get("/{skey}", response_class=PlainTextResponse)
def get_data(skey: str):
    base_url = "https://sd.wips.co.kr/wipslink/doc/docContJson.wips"
    tabs = ["DS", "AB", "CL"]
    headers = {"User-Agent": "Mozilla/5.0"}
    raw = {}

    try:
        for tab in tabs:
            url = f"{base_url}?skey={skey}&tabGb={tab}"
            resp = requests.get(url, headers=headers, timeout=10)
            resp.raise_for_status()
            raw[tab] = resp.json()

        ab = raw.get("AB", {})
        ds = raw.get("DS", {})
        cl = raw.get("CL", {})

        summary_vo = ab.get("docPageSummaryRsltVO", {})
        desc_vo = ds.get("docPageDescriptionRsltVO", {})

        # 정보 추출
        title = clean_text(summary_vo.get("invTiList", [{}])[0].get("invTi")) or "제목 없음"
        pub_num = summary_vo.get("mngNum") or "정보 없음"
        appl_num = summary_vo.get("applNum") or "정보 없음"
        applicant = summary_vo.get("appt") or "정보 없음"
        main_drawing = desc_vo.get("exmpDrwImg") or "이미지 없음"
        
        drw_list_data = desc_vo.get("drwList", [])
        all_drawings = [d.get("drwUrl") for d in drw_list_data if d.get("drwUrl")]

        abstract = clean_text(summary_vo.get("abList", [{}, {}])[1].get("ab")) or "요약 정보가 없습니다."
        claims = [clean_text(c.get("cl")) for c in cl.get("clList", []) if c.get("cl")]
        description = [clean_text(d.get("dtlDesc")) for d in ds.get("descList", []) if d.get("dtlDesc")]

        # 1️⃣ 기본 콘텐츠 구성 (상단: 제목, 출원인, 번호 등)
        content_list = [
            f"제목: {title}",
            f"출원인: {applicant}",
            f"공개번호: {pub_num}",
            f"출원번호: {appl_num}",
            f"대표도면: {main_drawing}",
            "\n[요약]", abstract,
            "\n[청구항]"
        ]
        
        for i, c in enumerate(claims, 1):
            content_list.append(f"제 {i}항: {c}")

        content_list.append("\n[상세설명]")
        content_list.extend(description)

        # 2️⃣ [수정] 문서 끝으로 이동할 정보 추가 (SKEY 및 전체 도면 리스트)
        content_list.append("\n" + "="*50) # 구분선
        content_list.append(f"SKEY: {skey}")
        content_list.append("\n[전체 도면 리스트]")
        if all_drawings:
            for i, url in enumerate(all_drawings, 1):
                content_list.append(f"도면 {i}: {url}")
        else:
            content_list.append("추출된 도면이 없습니다.")
        
        full_text_for_drive = "\n".join(content_list)
        
        # 3️⃣ 드라이브 업로드
        drive_link = upload_to_drive(f"{skey}.txt", full_text_for_drive)

        # 4️⃣ 웹 출력용 (공유 링크는 상단 제목 아래 유지하거나 필요 시 조정 가능)
        web_display_content = content_list.copy()
        # 제목(인덱스 0) 바로 아래에 공유 링크 삽입
        web_display_content.insert(1, f"공유링크: {drive_link}")

        return "\n".join(web_display_content)

    except Exception as e:
        return f"Error: {str(e)}"

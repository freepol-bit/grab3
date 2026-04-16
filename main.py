# ... (상단 import 및 공통 함수 부분 생략) ...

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

        title = clean_text(summary_vo.get("invTiList", [{}])[0].get("invTi")) or "제목 없음"
        pub_num = summary_vo.get("mngNum") or "정보 없음"
        appl_num = summary_vo.get("applNum") or "정보 없음"
        applicant = summary_vo.get("appt") or "정보 없음"
        
        # 👉 대표도면 및 도면 리스트 추출
        drawing_url = desc_vo.get("exmpDrwImg") or "이미지 없음"
        
        # 👉 [추가] drwList에서 모든 도면 URL 추출
        drw_list_data = desc_vo.get("drwList", [])
        drawing_urls = [d.get("drwUrl") for d in drw_list_data if d.get("drwUrl")]

        abstract = clean_text(summary_vo.get("abList", [{}, {}])[1].get("ab")) or "요약 정보가 없습니다."
        claims = [clean_text(c.get("cl")) for c in cl.get("clList", []) if c.get("cl")]
        description = [clean_text(d.get("dtlDesc")) for d in ds.get("descList", []) if d.get("dtlDesc")]

        # 1️⃣ 공통 텍스트 구성 (기본 정보)
        common_content = [
            f"제목: {title}",
            f"SKEY: {skey}",
            f"출원인: {applicant}",
            f"공개번호: {pub_num}",
            f"출원번호: {appl_num}",
            f"대표도면: {drawing_url}",
            "\n[전체 도면 리스트]" # 👉 도면 리스트 섹션 추가
        ]
        
        if drawing_urls:
            for i, url in enumerate(drawing_urls, 1):
                common_content.append(f"도면 {i}: {url}")
        else:
            common_content.append("추출된 도면이 없습니다.")

        common_content.extend(["\n[요약]", abstract, "\n[청구항]"])
        for i, c in enumerate(claims, 1): common_content.append(f"제 {i}항: {c}")
        common_content.append("\n[상세설명]")
        common_content.extend(description)
        
        # 2️⃣ 드라이브 업로드용 텍스트 생성
        full_text_for_drive = "\n".join(common_content)
        drive_link = upload_to_drive(f"{skey}.txt", full_text_for_drive)

        # 3️⃣ 웹 화면 출력용 텍스트 생성 (SKEY 밑에 공유링크 삽입)
        web_display_content = common_content.copy()
        web_display_content.insert(2, f"공유링크: {drive_link}")

        return "\n".join(web_display_content)

    except Exception as e:
        return f"Error: {str(e)}"

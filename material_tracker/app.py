"""자재 업무 현황 트래커 (1단계 프로토타입)

실행:  streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="자재 업무 현황", page_icon="▦", layout="wide")

pages = [
    st.Page("views/dashboard.py", title="현황", icon=":material/dashboard:", default=True),
    st.Page("views/material.py", title="자재 이력", icon=":material/timeline:", url_path="material"),
    st.Page("views/upload.py", title="자료 업로드", icon=":material/upload_file:", url_path="upload"),
    st.Page("views/documents.py", title="문서함 · 본문 검색", icon=":material/folder_open:", url_path="documents"),
    st.Page("views/master_admin.py", title="기준정보 · 별칭", icon=":material/table:", url_path="master"),
]
nav = st.navigation(pages)

with st.sidebar:
    st.text_input("사용자 이름", key="user_name", placeholder="업로드 기록에 남을 이름",
                  help="1단계에서는 이름만 기록합니다. 3단계에서 사내 계정 로그인(SSO)으로 바뀝니다.")
    st.caption("1단계 프로토타입 · 자료는 이 서버의 DB와 파일 폴더에만 저장됩니다.")

nav.run()

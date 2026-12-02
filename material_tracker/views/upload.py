import html
from datetime import date

import streamlit as st

from tracker import config, ingest
from tracker.dates import date_from_filename
from tracker.db import Material
from tracker.parsers import SUPPORTED
from ui import current_user, db, material_href, page_header

page_header("자료 업로드", "업무 파일 올리기",
            "슬라이드·Excel·PDF·Word 파일을 올리면 자재코드·자재명을 찾아 각 자재의 이력에 연결합니다.")

if "upload_gen" not in st.session_state:
    st.session_state.upload_gen = 0
if done := st.session_state.pop("upload_done", None):
    st.success(f"{len(done)}개 파일을 저장했습니다.")
    for name, codes in done:
        chips = "".join(f"<a class='mt-chip' href='{material_href(c)}' target='_self'>{html.escape(c)}</a>" for c in codes)
        st.markdown(f"<div class='mt-feed'><b>{html.escape(name)}</b><div>{chips or '<span class=mt-mono>인식된 자재 없음</span>'}</div></div>",
                    unsafe_allow_html=True)

files = st.file_uploader(
    "파일 선택 (여러 개 가능)", accept_multiple_files=True,
    type=sorted(e.lstrip(".") for e in SUPPORTED), key=f"up-{st.session_state.upload_gen}",
    help=f"파일당 최대 {config.MAX_UPLOAD_MB}MB. 같은 파일(내용 기준)을 다시 올리면 중복으로 건너뜁니다.",
)
if not files:
    st.caption("팁: 파일명에 날짜(20261201, 2026-12-01, 261201 등)가 있으면 자료일로 자동 지정됩니다.")
    st.stop()

if not current_user():
    st.warning("왼쪽 사이드바에 **사용자 이름**을 넣으면 누가 올렸는지 기록됩니다.")

cache = st.session_state.setdefault("previews", {})
plans = []
with db() as s:
    matcher = ingest.build_matcher(s)
    for i, f in enumerate(files):
        data = f.getvalue()
        key = ingest.sha256(data)
        with st.container(border=True):
            st.markdown(f"**{html.escape(f.name)}** <span class='mt-mono'>{(f'{len(data) / 1024:,.0f} KB' if len(data) >= 1024 else f'{len(data)} B')}</span>",
                        unsafe_allow_html=True)
            try:
                if key not in cache:
                    cache[key] = ingest.preview(s, f.name, data, matcher)
                pv = cache[key]
            except Exception as e:  # 손상된 파일, 암호 걸린 파일 등
                st.error(f"읽을 수 없습니다: {e}")
                continue
            if pv.duplicate_of:
                st.info(f"이미 저장된 파일입니다 ({pv.duplicate_of.filename}, 자료일 {pv.duplicate_of.doc_date}). 건너뜁니다.")
                continue

            mats = {m.id: m for m in s.query(Material).filter(Material.id.in_(pv.materials.keys()))}
            chips = "".join(
                f"<span class='mt-chip'>{html.escape(mats[mid].code)} · {n}곳</span>"
                for mid, n in pv.materials.most_common() if mid in mats
            )
            st.markdown(f"인식된 자재 {len(pv.materials)}개 · 텍스트 조각 {len(pv.units)}개<br>"
                        f"{chips or '<span class=mt-mono>인식된 자재 없음 — 기준정보·별칭을 확인하세요</span>'}",
                        unsafe_allow_html=True)
            if pv.candidates:
                st.caption("기준정보에 없는 코드 후보: " + ", ".join(f"{c}({n})" for c, n in pv.candidates.most_common(10)))

            guessed = date_from_filename(f.name)
            c1, c2 = st.columns([1, 3])
            d = c1.date_input("자료일", value=guessed or date.today(), key=f"date-{key}",
                              help="타임라인 정렬 기준입니다. 업로드한 날이 아니라 자료가 작성된 날을 넣으세요.")
            if not guessed:
                c1.caption(":orange[파일명에 날짜가 없어 오늘로 지정됨]")
            note = c2.text_input("메모 (선택)", key=f"note-{key}", placeholder="예: 12월 1주 주간보고, 공급사 회신 자료")
            plans.append((f.name, data, d, note, pv))

if plans and st.button(f"{len(plans)}개 파일 저장", type="primary"):
    done = []
    with st.spinner("저장하고 인식하는 중…"):
        with db() as s:
            for name, data, d, note, pv in plans:
                doc, _ = ingest.save_document(s, name, data, d, uploader=current_user(), note=note, units=pv.units)
                codes = [m.code for m in s.query(Material).filter(Material.id.in_(pv.materials.keys())).order_by(Material.code)]
                done.append((name, codes))
    st.session_state.previews = {}
    st.session_state.upload_done = done
    st.session_state.upload_gen += 1
    st.rerun()

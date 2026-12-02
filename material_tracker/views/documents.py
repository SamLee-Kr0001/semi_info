import html

import pandas as pd
import streamlit as st

from tracker import ingest, queries
from tracker.db import Document
from ui import db, download_button, fmt_date, keyword_highlight, material_href, page_header

page_header("문서함", "올라온 자료 · 본문 검색", "모든 업로드 문서를 보고, 자재와 상관없이 본문 전체에서 찾습니다.")

tab_docs, tab_search = st.tabs(["문서 목록", "본문 검색"])

with tab_docs:
    with db() as s:
        rows = queries.documents(s)
    if not rows:
        st.info("아직 올라온 문서가 없습니다.")
    else:
        df = pd.DataFrame([{
            "id": r["doc"].id, "자료일": r["doc"].doc_date, "파일명": r["doc"].filename,
            "형식": r["doc"].file_type, "인식 자재": r["materials"], "업로드": r["doc"].uploaded_at,
            "올린 사람": r["doc"].uploader, "메모": r["doc"].note,
        } for r in rows])
        flt = st.text_input("파일명 필터", placeholder="예: 주간보고")
        if flt:
            df = df[df["파일명"].str.contains(flt, case=False, regex=False)]
        ev = st.dataframe(
            df.drop(columns=["id"]), hide_index=True, width="stretch",
            on_select="rerun", selection_mode="single-row",
            column_config={"업로드": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm")},
        )
        sel = ev.selection.rows if ev and ev.selection else []
        if sel:
            doc_id = int(df.iloc[sel[0]]["id"])
            with db() as s:
                doc = s.get(Document, doc_id)
                mats = queries.document_materials(s, doc_id)
                n_units = len(doc.units)
            with st.container(border=True):
                c1, c2, c3 = st.columns([5, 1, 1])
                c1.markdown(f"**{html.escape(doc.filename)}**  \n<span class='mt-mono'>자료일 {fmt_date(doc.doc_date)} · "
                            f"조각 {n_units}개</span>", unsafe_allow_html=True)
                with c2:
                    download_button(doc, key=f"ddl-{doc.id}")
                with c3:
                    with st.popover("삭제", width="stretch"):
                        st.write("문서와 이 문서에서 나온 이력을 모두 지웁니다.")
                        if st.button("삭제 확인", type="primary", key=f"del-{doc.id}"):
                            with db() as s:
                                ingest.delete_document(s, s.get(Document, doc.id))
                            st.rerun()
                st.markdown("".join(
                    f"<a class='mt-chip' href='{material_href(m.code)}' target='_self'>{html.escape(m.code)} · {n}곳</a>"
                    for m, n in mats) or "<span class='mt-mono'>인식된 자재 없음</span>", unsafe_allow_html=True)

with tab_search:
    q = st.text_input("본문에서 찾을 말", placeholder="예: Scratch, Audit, 양산 승인")
    if q.strip():
        with db() as s:
            hits = queries.search_text(s, q)
        st.caption(f"{len(hits)}건" + (" (최대 50건까지 표시)" if len(hits) >= 50 else ""))
        for unit, doc in hits:
            st.markdown(
                f"<div class='mt-item'><span class='loc'>{fmt_date(doc.doc_date)} · {html.escape(doc.filename)} · "
                f"{html.escape(unit.location)}</span>"
                f"<div style='white-space:pre-wrap'>{keyword_highlight(unit.text[:1200], q)}</div></div>",
                unsafe_allow_html=True,
            )

import html
from datetime import timedelta

import streamlit as st

from tracker import config, queries
from ui import db, fmt_date, material_href, material_link, page_header

page_header("업무 현황", "Tech · 공정 · 자재 현황", "기준정보의 Tech → 공정 → 자재 순서로, 자재별로 쌓인 자료를 봅니다.")

with db() as s:
    st_ = queries.stats(s)
    tree = queries.tree(s)
    feed = queries.recent_updates(s, days=7)

# ── 검색 ─────────────────────────────────────────────
with st.form("go", border=False):
    c1, c2 = st.columns([5, 1], vertical_alignment="bottom")
    q = c1.text_input("자재 찾기", placeholder="자재코드 또는 자재명  (예: ANCEU-5605, anceu5605, Ceria Slurry)")
    if c2.form_submit_button("이력 보기", type="primary", width="stretch") and q.strip():
        st.query_params.clear()
        st.switch_page("views/material.py", query_params={"q": q.strip()})

# ── 수치 ─────────────────────────────────────────────
k = st.columns(5)
k[0].metric("관리 자재", f"{st_['materials']:,}")
k[1].metric("누적 문서", f"{st_['documents']:,}")
k[2].metric("최근 7일 업로드", f"{st_['docs_week']:,}건")
k[3].metric("최근 7일 업데이트 자재", f"{st_['materials_week']:,}")
k[4].metric("미등록 코드 후보", f"{st_['candidates']:,}", help="기준정보·별칭 화면에서 등록하거나 무시할 수 있습니다.")

if not tree:
    st.info("아직 기준정보가 없습니다. 왼쪽 **기준정보 · 별칭** 메뉴에서 Tech·공정·자재 Excel을 먼저 올려 주세요.")
    st.stop()

left, right = st.columns([3, 2], gap="large")

# ── 왼쪽: Tech → 공정 → 자재 ────────────────────────────
with left:
    st.subheader("Tech · 공정별 자재")
    stale_days = st.select_slider("다음 기간 동안 새 자료가 없으면 표시", options=[14, 30, 60, 90], value=30,
                                  format_func=lambda d: f"{d}일")
    stale_before = config.now_local().date() - timedelta(days=stale_days)
    techs = list(tree.keys())
    tabs = st.tabs(techs)
    for tab, tech in zip(tabs, techs):
        with tab:
            for process, mats in tree[tech].items():
                latest = max((m["last_date"] for m in mats if m["last_date"]), default=None)
                with st.expander(f"**{process}** · 자재 {len(mats)} · 최근 자료 {latest or '없음'}", expanded=True):
                    rows = ["<div class='mt-row head'><span>자재코드</span><span>자재명</span>"
                            "<span class='r'>문서</span><span class='r'>최근 자료일</span></div>"]
                    for m in mats:
                        last = m["last_date"]
                        stale = (last is None) or (last < stale_before)
                        rows.append(
                            "<div class='mt-row'>"
                            f"<span>{material_link(m['code'])}</span>"
                            f"<span class='mt-name' title='{html.escape(m['name'], quote=True)}'>{html.escape(m['name'])}</span>"
                            f"<span class='r mt-mono'>{m['docs']}</span>"
                            f"<span class='r mt-mono{' mt-stale' if stale else ''}'>"
                            f"{last.isoformat() if last else '자료 없음'}</span></div>"
                        )
                    st.markdown("".join(rows), unsafe_allow_html=True)
    st.caption(f"주황색 날짜: 최근 {stale_days}일 동안 새 자료가 없는 자재")

# ── 오른쪽: 최근 7일 새 자료 ──────────────────────────────
with right:
    st.subheader("최근 7일 새 자료")
    if not feed:
        st.caption("최근 7일 동안 올라온 자료가 없습니다.")
    by_doc: dict[int, dict] = {}
    for r in feed:
        g = by_doc.setdefault(r["doc"].id, {"doc": r["doc"], "mats": []})
        g["mats"].append(r["material"])
    for g in by_doc.values():
        d = g["doc"]
        chips = "".join(
            f"<a class='mt-chip' href='{material_href(m.code)}' target='_self'>{html.escape(m.code)}</a>"
            for m in g["mats"]
        )
        st.markdown(
            f"<div class='mt-feed'><div><b>{html.escape(d.filename)}</b></div>"
            f"<div class='mt-mono'>자료일 {fmt_date(d.doc_date)} · 업로드 {d.uploaded_at:%m-%d %H:%M}"
            f"{' · ' + html.escape(d.uploader) if d.uploader else ''}</div>"
            f"<div style='margin-top:4px'>{chips}</div></div>",
            unsafe_allow_html=True,
        )

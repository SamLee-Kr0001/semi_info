import html
import re

import pandas as pd
import streamlit as st

from tracker import queries
from tracker.db import Material
from tracker.master import add_manual_alias
from tracker.ingest import rematch_all
from ui import db, download_button, fmt_date, highlight, keyword_highlight, material_link, page_header

params = st.query_params
code_param = params.get("code", "")
q_param = params.get("q", "")

page_header("자재 이력", "자재별 과거 → 현재 이력", "자재가 언급된 모든 자료를 자료일 순서로 모아 봅니다.")

with st.form("search", border=False):
    c1, c2 = st.columns([5, 1], vertical_alignment="bottom")
    q = c1.text_input("자재코드 또는 자재명", value=q_param or code_param,
                      placeholder="예: ANCEU-5605 / anceu5605 / Ceria Slurry")
    if c2.form_submit_button("찾기", type="primary", width="stretch"):
        st.query_params.clear()
        st.query_params["q"] = q.strip()
        st.rerun()

with db() as s:
    mat: Material | None = None
    target = code_param or q_param
    if target:
        mat = queries.find_material(s, target)
        if mat is None:
            results = queries.search_materials(s, target)
            if len(results) == 1:
                mat = results[0]
            elif results:
                st.write(f"**'{target}'** 검색 결과 {len(results)}건")
                st.markdown(
                    "".join(f"<div class='mt-feed'>{material_link(m.code)} &nbsp;<span class='mt-name'>"
                            f"{html.escape(m.name)}</span>{'' if m.active else ' <span class=mt-mono>(비활성)</span>'}</div>"
                            for m in results),
                    unsafe_allow_html=True,
                )
                st.stop()
            else:
                st.warning(f"'{target}'에 해당하는 자재가 없습니다. 기준정보에 없는 코드라면 **기준정보 · 별칭** 화면의 "
                           "'미등록 코드 후보'를 확인하거나, 문서함의 본문 검색을 이용해 보세요.")
                st.stop()
    if mat is None:
        st.info("자재코드나 자재명을 입력하거나, **현황** 화면에서 자재를 눌러 주세요.")
        st.stop()

    aliases = [a.alias for a in mat.aliases]
    usages = list(mat.usages)
    all_groups = queries.material_timeline(s, mat.id)

# ── 머리글: 기준정보 ────────────────────────────────────
st.markdown(
    f"<div class='mt-title' style='margin-top:10px'>{html.escape(mat.code)}"
    f" <span style='font-weight:500;color:#8a8f98'>· {html.escape(mat.name)}</span></div>"
    + ("" if mat.active else "<div class='mt-stale'>기준정보에서 빠진 자재입니다 (과거 이력만 표시)</div>"),
    unsafe_allow_html=True,
)
dates = [g["doc"].doc_date for g in all_groups]
m = st.columns(4)
m[0].metric("관련 문서", f"{len(all_groups)}")
m[1].metric("언급 위치", f"{sum(len(g['items']) for g in all_groups)}")
m[2].metric("첫 자료일", min(dates).isoformat() if dates else "-")
m[3].metric("최근 자료일", max(dates).isoformat() if dates else "-")

if usages:
    st.markdown("**Tech · 공정 · 공정조건** <span class='mt-mono'>(기준 Excel 최신값)</span>", unsafe_allow_html=True)
    rows = [{"Tech": u.tech, "공정": u.process, **(u.attributes or {})} for u in usages]
    st.dataframe(pd.DataFrame(rows).fillna(""), hide_index=True, width="stretch")

with st.expander(f"인식용 별칭 {len(aliases)}개 — 문서에서 이 이름들이 보이면 이 자재로 연결됩니다"):
    st.markdown("".join(f"<span class='mt-chip'>{html.escape(a)}</span>" for a in aliases), unsafe_allow_html=True)
    with st.form("alias", border=False):
        c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
        new_alias = c1.text_input("별칭 추가", placeholder="예: CS5 슬러리, 5605 Slurry")
        if c2.form_submit_button("추가 후 다시 인식", width="stretch") and new_alias.strip():
            with db() as s:
                err = add_manual_alias(s, mat.id, new_alias)
                if not err:
                    rematch_all(s)
            if err:
                st.error(err)
            else:
                st.success("등록했습니다. 모든 문서를 다시 인식했습니다.")
                st.rerun()

st.divider()

# ── 필터 ─────────────────────────────────────────────
if not all_groups:
    st.info("아직 이 자재가 언급된 자료가 없습니다.")
    st.stop()

types = sorted({g["doc"].file_type for g in all_groups})
f1, f2, f3, f4 = st.columns([2, 2, 2, 1.4], vertical_alignment="bottom")
period = f1.date_input("자료일 기간", value=(min(dates), max(dates)), min_value=min(dates), max_value=max(dates))
kw = f2.text_input("내용 키워드", placeholder="예: Defect, Scratch, 승인")
sel_types = f3.multiselect("파일 형식", types, default=types)
order_new = f4.toggle("최신순", value=True)
hide_repeat = st.toggle("이전 자료와 똑같은 문장은 접기", value=True,
                        help="주간보고처럼 지난 내용을 복사해 두는 경우, 처음 나온 문장만 '새 내용'으로 표시합니다.")

start, end = (period if isinstance(period, tuple) and len(period) == 2 else (min(dates), max(dates)))
with db() as s:
    groups = queries.material_timeline(s, mat.id, start, end, kw, sel_types)


# 같은 문장 판별: 오래된 자료부터 훑으며 처음 나온 문장만 '새 내용'
def _key(t: str) -> str:
    return re.sub(r"[\s|:·,.]+", " ", t).strip().lower()


seen: set[str] = set()
repeat_ids: set[tuple[int, str]] = set()
for g in sorted(all_groups, key=lambda g: (g["doc"].doc_date, g["doc"].uploaded_at)):
    for it in g["items"]:
        k = _key(it["snippet"])
        if k in seen:
            repeat_ids.add((g["doc"].id, it["location"]))
        seen.add(k)

if not order_new:
    groups = list(reversed(groups))

st.caption(f"{len(groups)}개 문서 · 자료일 {start} ~ {end}")
current_month = None
for g in groups:
    d = g["doc"]
    month = f"{d.doc_date:%Y년 %m월}"
    if month != current_month:
        st.markdown(f"<div class='mt-month'>{month}</div>", unsafe_allow_html=True)
        current_month = month
    items_html, n_new, n_rep = [], 0, 0
    for it in g["items"]:
        is_rep = (d.id, it["location"]) in repeat_ids
        n_rep += is_rep
        n_new += not is_rep
        if is_rep and hide_repeat:
            continue
        body = highlight(it["snippet"], aliases)
        if kw.strip():
            body = keyword_highlight(it["snippet"], kw) if kw.lower() in it["snippet"].lower() else body
        full = html.escape(it["text"])
        items_html.append(
            f"<div class='mt-item{'' if is_rep else ' new'}'><span class='loc'>{html.escape(it['location'])}"
            f"{' · ' + html.escape(it['title']) if it['title'] and it['title'] not in it['location'] else ''}"
            f"{' · 반복' if is_rep else ''}</span>{body}"
            f"<details><summary class='mt-mono'>이 위치의 전체 내용</summary>"
            f"<div style='white-space:pre-wrap;font-size:13px'>{full}</div></details></div>"
        )
    with st.container(border=True):
        c1, c2 = st.columns([6, 1])
        c1.markdown(
            f"**{html.escape(d.filename)}**  \n"
            f"<span class='mt-mono'>자료일 {fmt_date(d.doc_date)} · 업로드 {d.uploaded_at:%Y-%m-%d %H:%M}"
            f"{' · ' + html.escape(d.uploader) if d.uploader else ''} · 새 내용 {n_new} / 반복 {n_rep}</span>"
            + (f"  \n<span class='mt-mono'>메모: {html.escape(d.note)}</span>" if d.note else ""),
            unsafe_allow_html=True,
        )
        with c2:
            download_button(d, key=f"dl-{d.id}")
        if items_html:
            st.markdown("".join(items_html), unsafe_allow_html=True)
        else:
            st.caption("이전 자료와 같은 내용만 있습니다. (위 '똑같은 문장은 접기'를 끄면 보입니다)")

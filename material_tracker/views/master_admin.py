import html

import pandas as pd
import streamlit as st
from sqlalchemy import select

from tracker import ingest, master
from tracker.db import Alias, Candidate, Document, Material
from ui import db, material_link, page_header

page_header("기준정보", "기준정보 · 별칭 관리",
            "Tech·공정·공정조건 Excel을 가져오고, 문서에서 자재를 알아보는 이름(별칭)을 관리합니다.")

tab_import, tab_alias, tab_cand = st.tabs(["기준 Excel 가져오기", "별칭", "미등록 코드 후보"])

# ── 1. 기준 Excel ─────────────────────────────────────
with tab_import:
    st.markdown(
        "- 한 행 = 한 자재의 한 가지 쓰임(Tech·공정). 같은 자재가 여러 Tech·공정에 쓰이면 여러 행으로 둡니다.\n"
        "- **자재코드·자재명·Tech·공정** 외의 열(공정조건, 온도, 공급사 …)은 모두 그대로 저장돼 자재 화면에 표시됩니다.\n"
        "- Tech·공정 칸이 병합 셀이라 비어 있으면 위 행 값을 이어받습니다.\n"
        "- 가져올 때마다 **전체 표로 교체**합니다. 표에서 빠진 자재는 비활성으로 바뀌고 과거 이력은 남습니다."
    )
    up = st.file_uploader("기준정보 Excel", type=["xlsx", "xlsm"], key="master_file")
    if up:
        data = up.getvalue()
        try:
            sheets = master.sheet_names(data)
        except Exception as e:
            st.error(f"Excel을 읽을 수 없습니다: {e}")
            st.stop()
        sheet = st.selectbox("시트", sheets) if len(sheets) > 1 else sheets[0]
        df = master.read_sheet(data, sheet)
        cols = list(df.columns)
        guess = master.detect_columns(cols)
        st.write("**열 지정** (자동으로 추정했습니다. 다르면 바꿔 주세요)")
        opts = ["(없음)"] + cols
        mapping = {}
        cc = st.columns(4)
        for c, (role, label) in zip(cc, master.ROLE_LABELS.items()):
            default = opts.index(guess[role]) if guess.get(role) in opts else 0
            v = c.selectbox(label, opts, index=default, key=f"map-{role}")
            mapping[role] = None if v == "(없음)" else v
        others = [c for c in cols if c not in mapping.values()]
        st.caption("함께 저장될 나머지 열: " + (", ".join(others) if others else "없음"))
        st.dataframe(df.head(20), hide_index=True, width="stretch")
        st.caption(f"총 {len(df)}행 (위는 처음 20행)")

        if st.button("이 내용으로 기준정보 교체", type="primary"):
            try:
                with st.spinner("가져오고 모든 문서를 다시 인식하는 중…"):
                    with db() as s:
                        res = master.import_master(s, df, mapping)
                        n = ingest.rematch_all(s)
                st.success(f"신규 자재 {res.materials_new} · 갱신 {res.materials_updated} · 비활성 {res.materials_deactivated} · "
                           f"Tech·공정 행 {res.usages} · 건너뛴 빈 행 {res.skipped_rows} → 언급 {n}건 재인식")
                if res.alias_conflicts:
                    st.warning("이름이 겹쳐 별칭으로 쓰지 못한 항목:\n\n- " + "\n- ".join(sorted(set(res.alias_conflicts))[:30]))
            except ValueError as e:
                st.error(str(e))

# ── 2. 별칭 ──────────────────────────────────────────
with tab_alias:
    st.caption("자재코드와 자재명은 자동으로 등록됩니다. 문서에서 다르게 부르는 이름(약칭·한글명 등)을 추가하세요. "
               "공백·하이픈·대소문자 차이는 등록하지 않아도 자동으로 같게 봅니다 (ANCEU-5605 = anceu 5605).")
    with db() as s:
        mats = s.scalars(select(Material).order_by(Material.code)).all()
        rows = s.execute(select(Alias, Material).join(Material).order_by(Material.code, Alias.source)).all()
    if not mats:
        st.info("기준정보를 먼저 가져와 주세요.")
    else:
        with st.form("add_alias"):
            c1, c2, c3 = st.columns([2, 3, 1], vertical_alignment="bottom")
            mid = c1.selectbox("자재", [m.id for m in mats],
                               format_func=lambda i: next(f"{m.code} · {m.name}" for m in mats if m.id == i))
            text = c2.text_input("별칭")
            if c3.form_submit_button("추가", width="stretch") and text.strip():
                with db() as s:
                    err = master.add_manual_alias(s, mid, text)
                    if not err:
                        ingest.rematch_all(s)
                if err:
                    st.error(err)
                else:
                    st.rerun()
        src_label = {"code": "코드", "name": "자재명", "manual": "수동"}
        df = pd.DataFrame([{"id": a.id, "자재코드": m.code, "별칭": a.alias, "출처": src_label.get(a.source, a.source)}
                           for a, m in rows])
        ev = st.dataframe(df.drop(columns=["id"]), hide_index=True, width="stretch",
                          on_select="rerun", selection_mode="multi-row")
        sel = ev.selection.rows if ev and ev.selection else []
        manual_sel = [int(df.iloc[i]["id"]) for i in sel if df.iloc[i]["출처"] == "수동"]
        if sel:
            if st.button(f"선택한 수동 별칭 {len(manual_sel)}개 삭제", disabled=not manual_sel,
                         help="코드·자재명 별칭은 기준 Excel에서 관리되므로 여기서 지울 수 없습니다."):
                with db() as s:
                    for aid in manual_sel:
                        s.delete(s.get(Alias, aid))
                    s.flush()
                    ingest.rematch_all(s)
                st.rerun()

# ── 3. 미등록 코드 후보 ────────────────────────────────
with tab_cand:
    st.caption("문서에 자재코드처럼 생긴 문자열이 있는데 기준정보·별칭에 없는 것들입니다. "
               "기존 자재의 다른 표기라면 별칭으로 연결하고, 자재가 아니면 무시하세요. "
               "새 자재라면 기준 Excel에 추가한 뒤 다시 가져오면 됩니다.")
    show_ignored = st.toggle("무시한 후보도 보기", value=False)
    with db() as s:
        stmt = select(Candidate).order_by(Candidate.count.desc())
        if not show_ignored:
            stmt = stmt.where(Candidate.status == "new")
        cands = s.scalars(stmt).all()
        docs = {d.id: d.filename for d in s.scalars(select(Document))}
        mats = s.scalars(select(Material).where(Material.active.is_(True)).order_by(Material.code)).all()
    if not cands:
        st.info("미등록 코드 후보가 없습니다.")
    for c in cands:
        with st.container(border=True):
            c1, c2, c3, c4 = st.columns([2, 2.6, 1.2, 1], vertical_alignment="center")
            c1.markdown(f"**{html.escape(c.example)}** <span class='mt-mono'>· {c.count}회"
                        f"{' · 무시됨' if c.status == 'ignored' else ''}</span>  \n"
                        f"<span class='mt-mono'>처음: {html.escape(docs.get(c.first_document_id, '-'))}</span>",
                        unsafe_allow_html=True)
            target = c2.selectbox("연결할 자재", [None] + [m.id for m in mats], key=f"cand-m-{c.id}",
                                  format_func=lambda i: "기존 자재의 별칭으로 연결…" if i is None
                                  else next(f"{m.code} · {m.name}" for m in mats if m.id == i),
                                  label_visibility="collapsed")
            if c3.button("별칭으로 연결", key=f"cand-a-{c.id}", disabled=target is None, width="stretch"):
                with db() as s:
                    err = master.add_manual_alias(s, target, c.example)
                    if not err:
                        ingest.rematch_all(s)
                if err:
                    st.error(err)
                else:
                    st.rerun()
            if c.status == "new":
                if c4.button("무시", key=f"cand-i-{c.id}", width="stretch"):
                    with db() as s:
                        s.get(Candidate, c.id).status = "ignored"
                    st.rerun()
            elif c4.button("되돌리기", key=f"cand-r-{c.id}", width="stretch"):
                with db() as s:
                    s.get(Candidate, c.id).status = "new"
                st.rerun()

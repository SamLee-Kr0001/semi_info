"""핵심 로직 테스트: python -m pytest tests"""
import io
import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tracker import config  # noqa: E402
from tracker.dates import date_from_filename  # noqa: E402
from tracker.matcher import Matcher, normalize, snippet  # noqa: E402


def test_normalize_and_variants():
    m = Matcher([(1, "ANCEU-5605"), (2, "Ceria Slurry CS-5")])
    text = "anceu 5605 결과, ANCEU_5605 재평가, ANCEU5605B는 다른 자재, ceria slurry cs5 확인"
    found = [(h.material_id, h.matched) for h in m.find(text)]
    assert found == [(1, "anceu 5605"), (1, "ANCEU_5605"), (2, "ceria slurry cs5")]
    assert normalize("anceu - 5605") == "ANCEU5605"


def test_longer_alias_wins_and_korean_suffix():
    m = Matcher([(1, "ANCEU-5605"), (2, "ANCEU-5605B")])
    assert [h.material_id for h in m.find("ANCEU-5605B와 ANCEU-5605는")] == [2, 1]


def test_short_alias_ignored():
    m = Matcher([(1, "A1")])
    assert m.find("A1 공정") == []


def test_candidates_exclude_known():
    m = Matcher([(1, "ANCEU-5605")])
    assert m.candidates("ANCEU-5605 와 QXR-7781, ISO 문서") == ["QXR-7781"]


def test_snippet_is_matching_line():
    text = "제목\n첫 줄\nANCEU-5605 Defect 개선\n끝"
    s = text.index("ANCEU")
    assert snippet(text, s, s + 10) == "ANCEU-5605 Defect 개선"


@pytest.mark.parametrize("name,expected", [
    ("주간보고_20261201.pptx", date(2026, 12, 1)),
    ("회의록_2026-11-28.txt", date(2026, 11, 28)),
    ("보고 2026.3.5 최종.pptx", date(2026, 3, 5)),
    ("평가_261124_v2.xlsx", date(2026, 11, 24)),
    ("2026년 12월 1일 회의.docx", date(2026, 12, 1)),
    ("ANCEU-5605_정리.xlsx", None),
])
def test_dates(name, expected):
    assert date_from_filename(name) == expected


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "FILES_DIR", tmp_path / "files")
    from tracker.db import Base, make_engine, make_session_factory
    # TEST_DATABASE_URL을 주면 PostgreSQL 등 실제 DB에서도 같은 테스트를 돌린다
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 't.db'}"
    engine = make_engine(url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    S = make_session_factory(engine)
    with S() as s:
        yield s
    engine.dispose()


def _master_df(rows):
    return pd.DataFrame(rows, columns=["Tech", "공정", "자재코드", "자재명", "공정조건"]).fillna("")


def test_master_import_ingest_and_rematch(session):
    from tracker import ingest, master, queries
    df = _master_df([
        ["1b DRAM", "CMP", "ANCEU-5605", "Ceria Slurry CS-5", "2.5psi"],
        ["", "", "ANCEU-5610", "Ceria Slurry CS-7", "2.0psi"],   # 병합 셀 → 위 값 이어받기
    ])
    mapping = master.detect_columns(list(df.columns))
    assert mapping == {"code": "자재코드", "name": "자재명", "tech": "Tech", "process": "공정"}
    res = master.import_master(session, df, mapping)
    assert (res.materials_new, res.usages) == (2, 2)
    t = queries.tree(session)
    assert [m["code"] for m in t["1b DRAM"]["CMP"]] == ["ANCEU-5605", "ANCEU-5610"]

    body = b"2026-12-01\n\nanceu5605 Defect 0.6 / CS5 slurry lot change / QXR-7781 sample"
    doc, new = ingest.save_document(session, "memo_20261201.txt", body, date(2026, 12, 1), uploader="t")
    assert new and Path(doc.stored_path).exists()
    _, again = ingest.save_document(session, "copy.txt", body, date(2026, 12, 2))
    assert not again  # 같은 내용은 중복 저장하지 않음

    mat = queries.find_material(session, "ANCEU 5605")
    assert len(queries.material_timeline(session, mat.id)) == 1
    assert queries.stats(session)["candidates"] == 1

    # 별칭을 추가하면 기존 문서를 다시 인식해 연결된다
    m10 = queries.find_material(session, "ANCEU-5610")
    assert queries.material_timeline(session, m10.id) == []
    assert master.add_manual_alias(session, m10.id, "CS5 slurry") is None
    ingest.rematch_all(session)
    assert len(queries.material_timeline(session, m10.id)) == 1
    # 후보를 별칭으로 등록하면 후보 목록에서 빠진다
    master.add_manual_alias(session, m10.id, "QXR-7781")
    ingest.rematch_all(session)
    assert queries.stats(session)["candidates"] == 0

    # 기준정보에서 빠진 자재는 비활성, 이력은 유지
    res = master.import_master(session, _master_df([["1b DRAM", "CMP", "ANCEU-5605", "Ceria Slurry CS-5", "2.2psi"]]), mapping)
    assert res.materials_deactivated == 1
    assert len(queries.material_timeline(session, m10.id)) == 1


def test_parsers_roundtrip():
    from openpyxl import Workbook
    from pptx import Presentation
    from tracker.parsers import parse_file

    wb = Workbook()
    ws = wb.active
    ws.append(["자재코드", "상태"])
    ws.append(["ANCEU-5605", "양산 승인"])
    buf = io.BytesIO()
    wb.save(buf)
    units = parse_file("t.xlsx", buf.getvalue())
    assert units[0].text == "자재코드: ANCEU-5605 | 상태: 양산 승인" and "2행" in units[0].location

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "CMP"
    s.placeholders[1].text_frame.text = "ANCEU-5605 Defect"
    s.notes_slide.notes_text_frame.text = "메모"
    buf = io.BytesIO()
    prs.save(buf)
    u = parse_file("t.pptx", buf.getvalue())[0]
    assert u.location == "슬라이드 1" and u.title == "CMP" and "[노트] 메모" in u.text

    with pytest.raises(ValueError):
        parse_file("t.hwp", b"")

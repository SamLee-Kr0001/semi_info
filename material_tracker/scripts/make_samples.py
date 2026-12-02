"""동작 확인용 '가상' 샘플 데이터를 만든다. 실제 회사 자재·수치와 무관하다.

    python scripts/make_samples.py            # → samples/ 폴더에 생성
    python scripts/make_samples.py --load     # 생성 + DB에 바로 적재

자재코드는 사용자 예시(ANCEU-5605) 형식을 흉내 낸 가상의 값이다.
"""
import argparse
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "samples"

MASTER = [
    # Tech, 공정, 자재코드, 자재명, 공정조건, 온도(℃), 공급사, 비고
    ["1b DRAM", "CMP", "ANCEU-5605", "Ceria Slurry CS-5", "Down force 2.5psi / 90rpm", "25", "가상소재A", "STI CMP"],
    ["", "", "ANCEU-5610", "Ceria Slurry CS-7", "Down force 2.0psi / 80rpm", "25", "가상소재A", "평가 후보"],
    ["", "Photo", "PRK-3301", "ArF PR Alpha", "Bake 110℃ 60s", "110", "가상케미칼B", ""],
    ["", "Etch", "ETG-7720", "C4F6 Etch Gas", "20mT / 1200W", "", "가상가스C", "HARC"],
    ["1c DRAM", "CMP", "ANCEU-5605", "Ceria Slurry CS-5", "Down force 2.2psi / 85rpm", "23", "가상소재A", "1c 확대 적용 검토"],
    ["", "Dep", "PRC-1150", "Hf Precursor H1", "ALD 300℃", "300", "가상프리커서D", "High-k"],
    ["", "Clean", "CLN-4402", "Post-CMP Cleaner PC2", "희석비 1:50", "", "가상케미칼B", ""],
    ["V9 NAND", "Etch", "ETG-7731", "Channel Hole Etch Gas", "15mT / 3000W", "", "가상가스C", ""],
    ["", "Dep", "PRC-1180", "Mo Precursor M2", "ALD 450℃", "450", "가상프리커서D", "WL 저저항화"],
]

WEEKLY = {
    date(2026, 11, 17): [
        ("CMP 자재 평가 현황", [
            "ANCEU-5605: 1b STI CMP 2차 샘플 입고, Defect 1.2ea/wf (Target < 0.8)",
            "ANCEU 5610 (CS-7) 초기 Removal rate 평가 착수",
            "CLN-4402 Post-CMP Cleaner 희석비 조건 확인 중",
        ], "다음주 Defect 재측정 예정"),
        ("Etch / Dep", [
            "ETG-7720 HARC 식각 Profile 개선 확인 (Bowing 3nm 감소)",
            "PRC-1180 Mo Precursor 공급사 Audit 일정 협의 (12월 초)",
        ], ""),
    ],
    date(2026, 11, 24): [
        ("CMP 자재 평가 현황", [
            "anceu-5605 Defect 0.9ea/wf로 개선, Pad conditioning 조건 변경 효과",
            "Ceria Slurry CS-7 Removal rate 1,850Å/min, Uniformity 3.1%",
        ], "1c 적용 검토 요청 접수"),
        ("Photo", [
            "PRK-3301 ArF PR Alpha LWR 2.1nm, 기존 대비 동등",
            "QXR-7781 신규 PR 샘플 접수 (기준정보 미등록)",
        ], ""),
    ],
    date(2026, 12, 1): [
        ("CMP 자재 평가 현황", [
            "ANCEU-5605 Defect 0.6ea/wf 달성 → 1b 양산 적용 승인",
            "ANCEU-5605 1c DRAM 확대 적용 평가 착수 (Down force 2.2psi)",
            "ANCEU-5610 Scratch 이슈 발생, 원인 분석 중",
        ], "5605 양산 승인 공유 완료"),
        ("Dep", [
            "PRC-1150 Hf Precursor H1 Step coverage 98%",
            "Mo Precursor M2 공급사 Audit 완료, 개선 요청 2건",
        ], ""),
    ],
}

TRACKER = [
    ["자재코드", "자재명", "Tech", "평가항목", "결과", "상태", "담당", "업데이트"],
    ["ANCEU-5605", "Ceria Slurry CS-5", "1b DRAM", "Defect", "0.6ea/wf", "양산 승인", "김OO", "2026-12-01"],
    ["ANCEU-5605", "Ceria Slurry CS-5", "1c DRAM", "Removal rate", "평가 착수", "평가 중", "김OO", "2026-12-01"],
    ["ANCEU-5610", "Ceria Slurry CS-7", "1b DRAM", "Scratch", "이슈 발생", "보류", "이OO", "2026-11-30"],
    ["PRK-3301", "ArF PR Alpha", "1b DRAM", "LWR", "2.1nm", "평가 중", "박OO", "2026-11-24"],
    ["PRC-1180", "Mo Precursor M2", "V9 NAND", "Audit", "개선요청 2건", "평가 중", "최OO", "2026-12-01"],
]

MINUTES = """2026-11-28 CMP 자재 협의 회의록

참석: 공정팀, 소재팀, 가상소재A
1. ANCEU-5605 1b 양산 적용 일정: 12월 1주 승인 목표
2. CS-7(ANCEU-5610) Scratch 재현 Test 요청
3. 신규 후보 QXR-7781 샘플 일정 확인 필요

Action item: 5605 Defect 최종 Data 공유 (김OO)
"""


def make_master(path: Path):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "자재기준정보"
    ws.append(["Tech", "공정", "자재코드", "자재명", "공정조건", "온도(℃)", "공급사", "비고"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for row in MASTER:
        ws.append(row)
    wb.save(path)


def make_weekly(path: Path, d: date, sections):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = f"소재 평가 주간보고 ({d:%Y.%m.%d})"
    s.placeholders[1].text = "가상 샘플 데이터"
    for title, bullets, note in sections:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = title
        tf = slide.placeholders[1].text_frame
        tf.text = bullets[0]
        for b in bullets[1:]:
            tf.add_paragraph().text = b
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size = Pt(18)
        if note:
            slide.notes_slide.notes_text_frame.text = note
    # 마지막에 표 슬라이드
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = "주요 자재 Summary"
    rows = [["자재", "이번주 결과"]] + [[b.split()[0].strip(":"), " ".join(b.split()[1:])[:40]] for _, bl, _ in sections for b in bl[:1]]
    tbl = slide.shapes.add_table(len(rows), 2, Inches(0.5), Inches(1.5), Inches(9), Inches(0.4 * len(rows))).table
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            tbl.cell(i, j).text = v
    prs.save(path)


def make_tracker(path: Path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "평가트래커"
    for row in TRACKER:
        ws.append(row)
    wb.save(path)


def build() -> list[Path]:
    OUT.mkdir(exist_ok=True)
    files = []
    p = OUT / "자재기준정보_master.xlsx"
    make_master(p)
    files.append(p)
    for d, sections in WEEKLY.items():
        p = OUT / f"소재평가_주간보고_{d:%Y%m%d}.pptx"
        make_weekly(p, d, sections)
        files.append(p)
    p = OUT / "평가트래커_20261201.xlsx"
    make_tracker(p)
    files.append(p)
    p = OUT / "CMP자재협의_회의록_2026-11-28.txt"
    p.write_text(MINUTES, encoding="utf-8")
    files.append(p)
    return files


def load(files: list[Path]):
    from tracker import ingest, master
    from tracker.dates import date_from_filename
    from tracker.db import make_engine, make_session_factory
    Session = make_session_factory(make_engine())
    with Session() as s:
        data = files[0].read_bytes()
        df = master.read_sheet(data)
        res = master.import_master(s, df, master.detect_columns(list(df.columns)))
        print(f"기준정보: 신규 {res.materials_new}, Tech·공정 행 {res.usages}")
        for f in files[1:]:
            doc, new = ingest.save_document(s, f.name, f.read_bytes(), date_from_filename(f.name) or date.today(),
                                            uploader="샘플")
            print(f"{'저장' if new else '중복'}: {f.name}")
        s.commit()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--load", action="store_true", help="생성한 샘플을 DB에 적재")
    args = ap.parse_args()
    fs = build()
    print("\n".join(f"생성: {f.relative_to(ROOT)}" for f in fs))
    if args.load:
        load(fs)

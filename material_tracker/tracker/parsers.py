"""업무 파일에서 텍스트 조각(Unit)을 뽑는다.

조각 단위는 '사람이 원문에서 다시 찾아갈 수 있는 위치'로 정한다.
  pptx → 슬라이드 (본문·표·노트 포함)
  xlsx → 시트의 한 행 ("헤더: 값 | 헤더: 값" 형태로 펼쳐 열 이름을 같이 남김)
  pdf  → 페이지
  docx → 제목(Heading)으로 나뉜 구역, 표는 표 단위
  csv/txt/md → 행 또는 빈 줄로 나뉜 문단
"""
import csv
import io
from dataclasses import dataclass
from pathlib import Path

SUPPORTED = {".pptx", ".xlsx", ".xlsm", ".pdf", ".docx", ".csv", ".txt", ".md"}


@dataclass
class Unit:
    location: str
    title: str
    text: str


def _clean(v) -> str:
    if v is None:
        return ""
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


# ── PowerPoint ─────────────────────────────────────────
def _shape_lines(shape) -> list[str]:
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    lines = []
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for s in shape.shapes:
            lines += _shape_lines(s)
        return lines
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            cells = [_clean(c.text).replace("\n", " ") for c in row.cells]
            if any(cells):
                lines.append(" | ".join(cells))
        return lines
    if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        for p in shape.text_frame.paragraphs:
            t = p.text.replace("\x0b", " ").strip()  # \x0b: 줄바꿈(Shift+Enter)
            if t:
                lines.append(t)
    return lines


def parse_pptx(data: bytes) -> list[Unit]:
    from pptx import Presentation
    prs = Presentation(io.BytesIO(data))
    units = []
    for i, slide in enumerate(prs.slides, start=1):
        title = ""
        if slide.shapes.title is not None and slide.shapes.title.has_text_frame:
            title = slide.shapes.title.text_frame.text.strip()
        lines = []
        for shape in slide.shapes:
            lines += _shape_lines(shape)
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip() if slide.notes_slide.notes_text_frame else ""
            if notes:
                lines += ["[노트] " + n for n in notes.splitlines() if n.strip()]
        if lines:
            units.append(Unit(f"슬라이드 {i}", title, "\n".join(lines)))
    return units


# ── Excel ─────────────────────────────────────────────
def parse_xlsx(data: bytes) -> list[Unit]:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    units = []
    for ws in wb.worksheets:
        header = None
        for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = [_clean(v) for v in row]
            if not any(cells):
                continue
            if header is None:
                # 값이 2칸 이상 채워진 첫 행을 헤더로 본다
                if sum(1 for c in cells if c) >= 2:
                    header = [c or f"열{j + 1}" for j, c in enumerate(cells)]
                    continue
                header = []
            parts = []
            for j, c in enumerate(cells):
                if not c:
                    continue
                h = header[j] if j < len(header) else ""
                parts.append(f"{h}: {c}" if h else c)
            units.append(Unit(f"{ws.title} · {r_idx}행", ws.title, " | ".join(parts)))
    wb.close()
    return units


# ── PDF ───────────────────────────────────────────────
def parse_pdf(data: bytes) -> list[Unit]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    units = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            units.append(Unit(f"{i}페이지", "", text))
    return units


# ── Word ──────────────────────────────────────────────
def parse_docx(data: bytes) -> list[Unit]:
    import docx
    d = docx.Document(io.BytesIO(data))
    units, title, buf, sec = [], "", [], 0

    def flush():
        nonlocal buf
        if buf:
            units.append(Unit(f"구역 {sec}" + (f" · {title}" if title else ""), title, "\n".join(buf)))
        buf = []

    for p in d.paragraphs:
        text = p.text.strip()
        if not text:
            continue
        if p.style is not None and p.style.name.lower().startswith(("heading", "title", "제목")):
            flush()
            sec += 1
            title = text
        buf.append(text)
    if buf and sec == 0:
        sec = 1
    flush()
    for t_idx, table in enumerate(d.tables, start=1):
        rows = []
        for row in table.rows:
            cells = [_clean(c.text).replace("\n", " ") for c in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            units.append(Unit(f"표 {t_idx}", "", "\n".join(rows)))
    return units


# ── CSV / 텍스트 ──────────────────────────────────────
def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp949", "euc-kr", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def parse_csv(data: bytes) -> list[Unit]:
    rows = list(csv.reader(io.StringIO(_decode(data))))
    if not rows:
        return []
    header, units = rows[0], []
    for r_idx, row in enumerate(rows[1:], start=2):
        parts = [f"{header[j]}: {v}" if j < len(header) and header[j] else v
                 for j, v in enumerate(row) if v.strip()]
        if parts:
            units.append(Unit(f"{r_idx}행", "", " | ".join(parts)))
    return units


def parse_text(data: bytes) -> list[Unit]:
    blocks = [b.strip() for b in _decode(data).replace("\r\n", "\n").split("\n\n")]
    return [Unit(f"문단 {i}", "", b) for i, b in enumerate((b for b in blocks if b), start=1)]


_PARSERS = {
    ".pptx": parse_pptx, ".xlsx": parse_xlsx, ".xlsm": parse_xlsx, ".pdf": parse_pdf,
    ".docx": parse_docx, ".csv": parse_csv, ".txt": parse_text, ".md": parse_text,
}


def parse_file(filename: str, data: bytes) -> list[Unit]:
    ext = Path(filename).suffix.lower()
    if ext not in _PARSERS:
        raise ValueError(f"지원하지 않는 형식입니다: {ext or '(확장자 없음)'}  (지원: {', '.join(sorted(SUPPORTED))})")
    return _PARSERS[ext](data)

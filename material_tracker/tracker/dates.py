"""파일명에서 자료 기준일을 읽는다. (업로드일이 아니라 '언제 자료인가'로 타임라인을 정렬하기 위함)

지원: 20261201, 2026-12-01, 2026.12.01, 2026_12_01, 2026년 12월 1일, 261201(앞뒤가 숫자가 아닐 때)
"""
import re
from datetime import date

_PATTERNS = [
    re.compile(r"(?<!\d)(20\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일"),
    re.compile(r"(?<!\d)(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})(?!\d)"),
    re.compile(r"(?<!\d)(20\d{2})[-_.](\d{1,2})[-_.](\d{1,2})(?!\d)"),
    re.compile(r"(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)"),  # YYMMDD
]


def _valid(y: int, m: int, d: int) -> date | None:
    if y < 100:
        y += 2000
    if not 2000 <= y <= 2099:
        return None
    try:
        return date(y, m, d)
    except ValueError:
        return None


def date_from_filename(filename: str) -> date | None:
    for pat in _PATTERNS:
        for m in pat.finditer(filename):
            found = _valid(*(int(g) for g in m.groups()))
            if found:
                return found
    return None

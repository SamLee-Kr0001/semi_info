"""자재 인식: 자재코드·자재명·별칭을 표기 흔들림에 강하게 찾는다.

'ANCEU-5605'를 등록하면 'ANCEU5605', 'anceu 5605', 'ANCEU_5605'도 같은 자재로 본다.
원리: 별칭을 글자 덩어리(영문/숫자/한글…)로 쪼개고, 덩어리 사이에는 공백·-·_·.·/ 가
있어도 되고 없어도 되는 정규식을 만든다. 찾은 표기를 같은 방식으로 정규화(norm)하면
등록된 별칭의 norm과 정확히 같아지므로, 큰 정규식 하나로 찾고 사전으로 되짚는다.
"""
import re
from dataclasses import dataclass

from . import config

_SEP = r"[\s\-_./]*"
_TOKEN = re.compile(r"[A-Za-z]+|\d+|[가-힣]+|[^\sA-Za-z\d가-힣\-_./]+")
_EDGE_L = r"(?<![A-Za-z0-9])"
_EDGE_R = r"(?![A-Za-z0-9])"


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(text or "")


def normalize(text: str) -> str:
    """표기 흔들림을 없앤 비교용 키. 'anceu - 5605' → 'ANCEU5605'"""
    return "".join(tokens(text)).upper()


def alias_regex(alias: str) -> str:
    return _SEP.join(re.escape(t) for t in tokens(alias))


@dataclass
class Hit:
    material_id: int
    matched: str
    start: int
    end: int


class Matcher:
    def __init__(self, aliases: list[tuple[int, str]]):
        """aliases: [(material_id, 별칭 문자열), ...]"""
        self.by_norm: dict[str, int] = {}
        patterns = []
        for mid, alias in aliases:
            n = normalize(alias)
            if len(n) < config.MIN_ALIAS_LEN or n in self.by_norm:
                continue
            self.by_norm[n] = mid
            patterns.append(alias_regex(alias))
        # 긴 별칭을 먼저 시도해야 'ANCEU-5605B'가 'ANCEU-5605'로 잘못 잡히지 않는다
        patterns.sort(key=len, reverse=True)
        self.regex = (
            re.compile(_EDGE_L + "(?:" + "|".join(patterns) + ")" + _EDGE_R, re.IGNORECASE)
            if patterns else None
        )
        self.candidate_re = re.compile(config.CANDIDATE_REGEX)

    def find(self, text: str) -> list[Hit]:
        if not self.regex or not text:
            return []
        hits = []
        for m in self.regex.finditer(text):
            mid = self.by_norm.get(normalize(m.group(0)))
            if mid is not None:
                hits.append(Hit(mid, m.group(0), m.start(), m.end()))
        return hits

    def candidates(self, text: str) -> list[str]:
        """사전에 없는 '자재코드처럼 생긴' 문자열 (대문자 표기만)."""
        out = []
        for m in self.candidate_re.finditer(text or ""):
            if normalize(m.group(0)) not in self.by_norm:
                out.append(m.group(0))
        return out


def snippet(text: str, start: int, end: int, width: int = 160) -> str:
    """찾은 위치가 들어 있는 줄을 돌려준다. 줄이 길면 앞뒤를 잘라낸다."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line_end = len(text) if line_end == -1 else line_end
    if line_end - line_start <= width * 2:
        return text[line_start:line_end].strip()
    a = max(line_start, start - width)
    b = min(line_end, end + width)
    return ("…" if a > line_start else "") + text[a:b].strip() + ("…" if b < line_end else "")

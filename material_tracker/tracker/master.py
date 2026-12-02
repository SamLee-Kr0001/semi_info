"""기준 Excel(Tech·공정·자재코드·자재명·공정조건 …) 가져오기.

- 열 이름은 흔한 표기를 자동으로 알아보고, 화면에서 바꿀 수도 있다.
- Tech·공정 칸이 병합 셀이라 비어 있으면 위 행 값을 이어받는다.
- 기준 Excel은 '전체 표'로 본다: 가져올 때마다 Tech·공정·조건(usages)을 새로 채우고,
  표에서 빠진 자재는 비활성(active=False)으로만 바꿔 과거 이력은 남긴다.
- 자재코드·자재명은 자동으로 인식용 별칭이 된다.
"""
import io
import re
from dataclasses import dataclass, field

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Alias, Material, Usage
from .matcher import normalize

ROLE_LABELS = {"code": "자재코드", "name": "자재명", "tech": "Tech", "process": "공정"}

_SYNONYMS = {
    "code": ["자재코드", "소재코드", "materialcode", "matcode", "code", "코드", "partno", "partnumber", "품번", "자재번호"],
    "name": ["자재명", "소재명", "materialname", "material", "품명", "name", "자재", "소재"],
    "tech": ["tech", "technology", "기술", "테크", "node", "제품"],
    "process": ["공정", "공정명", "process", "step", "processstep", "모듈"],
}


def _key(col: str) -> str:
    return re.sub(r"[\s_\-./()]+", "", str(col)).lower()


def sheet_names(data: bytes) -> list[str]:
    return pd.ExcelFile(io.BytesIO(data)).sheet_names


def read_sheet(data: bytes, sheet: str | int = 0) -> pd.DataFrame:
    df = pd.read_excel(io.BytesIO(data), sheet_name=sheet, dtype=str)
    df = df.dropna(how="all").dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]
    return df.fillna("")


def detect_columns(columns: list[str]) -> dict[str, str | None]:
    keys = {c: _key(c) for c in columns}
    found: dict[str, str | None] = {}
    used = set()
    for role, syns in _SYNONYMS.items():
        found[role] = None
        # 정확히 같은 이름 우선, 그다음 포함 관계
        for exact in (True, False):
            for col, k in keys.items():
                if col in used:
                    continue
                if any((k == s) if exact else (s in k) for s in syns):
                    found[role] = col
                    used.add(col)
                    break
            if found[role]:
                break
    return found


@dataclass
class ImportResult:
    materials_new: int = 0
    materials_updated: int = 0
    materials_deactivated: int = 0
    usages: int = 0
    skipped_rows: int = 0
    alias_conflicts: list[str] = field(default_factory=list)


def _add_alias(session: Session, material: Material, text: str, source: str, result: ImportResult | None = None):
    n = normalize(text)
    if not n:
        return
    existing = session.scalar(select(Alias).where(Alias.norm == n))
    if existing:
        if existing.material_id != material.id and result is not None:
            result.alias_conflicts.append(f"'{text}' → 이미 다른 자재의 별칭")
        return
    session.add(Alias(material_id=material.id, alias=text, norm=n, source=source))
    session.flush()


def import_master(session: Session, df: pd.DataFrame, mapping: dict[str, str | None]) -> ImportResult:
    if not (mapping.get("code") or mapping.get("name")):
        raise ValueError("자재코드 또는 자재명 열은 반드시 지정해야 합니다.")
    df = df.copy()
    for role in ("tech", "process"):
        col = mapping.get(role)
        if col:
            df[col] = df[col].replace("", pd.NA).ffill().fillna("")

    role_cols = {c for c in mapping.values() if c}
    attr_cols = [c for c in df.columns if c not in role_cols and not c.lower().startswith("unnamed")]
    res = ImportResult()

    # 새로 채울 것이므로 기존 Tech·공정·조건은 모두 지운다
    for u in session.scalars(select(Usage)):
        session.delete(u)
    session.flush()

    seen: set[int] = set()
    for _, row in df.iterrows():
        code = str(row[mapping["code"]]).strip() if mapping.get("code") else ""
        name = str(row[mapping["name"]]).strip() if mapping.get("name") else ""
        if not code and not name:
            res.skipped_rows += 1
            continue
        code = code or name
        mat = session.scalar(select(Material).where(Material.code == code))
        if mat is None:
            mat = Material(code=code, name=name, active=True)
            session.add(mat)
            session.flush()
            res.materials_new += 1
        elif mat.id not in seen:
            if name and mat.name != name:
                mat.name = name
            mat.active = True
            res.materials_updated += 1
        seen.add(mat.id)
        _add_alias(session, mat, code, "code", res)
        if name:
            _add_alias(session, mat, name, "name", res)

        attrs = {c: str(row[c]).strip() for c in attr_cols if str(row[c]).strip()}
        session.add(Usage(
            material_id=mat.id,
            tech=str(row[mapping["tech"]]).strip() if mapping.get("tech") else "",
            process=str(row[mapping["process"]]).strip() if mapping.get("process") else "",
            attributes=attrs,
        ))
        res.usages += 1

    for mat in session.scalars(select(Material).where(Material.active.is_(True))):
        if mat.id not in seen:
            mat.active = False
            res.materials_deactivated += 1
    session.flush()
    return res


def add_manual_alias(session: Session, material_id: int, text: str) -> str | None:
    """수동 별칭 등록. 실패하면 이유를 돌려준다."""
    n = normalize(text)
    if len(n) < 2:
        return "별칭이 너무 짧습니다."
    existing = session.scalar(select(Alias).where(Alias.norm == n))
    if existing:
        owner = session.get(Material, existing.material_id)
        return f"이미 '{owner.code}'의 별칭으로 등록돼 있습니다."
    session.add(Alias(material_id=material_id, alias=text.strip(), norm=n, source="manual"))
    session.flush()
    return None

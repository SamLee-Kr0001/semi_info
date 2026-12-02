"""업로드 → 저장 → 텍스트 추출 → 자재 인식 → 이력(mentions) 기록."""
import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import config
from .db import Alias, Candidate, Document, DocUnit, Material, Mention
from .matcher import Matcher, normalize, snippet
from .parsers import Unit, parse_file


def build_matcher(session: Session) -> Matcher:
    rows = session.execute(
        select(Alias.material_id, Alias.alias).join(Material).where(Material.active.is_(True))
    ).all()
    return Matcher([(mid, a) for mid, a in rows])


@dataclass
class Preview:
    """저장 전에 '이 파일에서 무엇을 찾았는지' 보여주기 위한 결과."""
    units: list[Unit]
    materials: Counter = field(default_factory=Counter)        # material_id → 언급 조각 수
    candidates: Counter = field(default_factory=Counter)       # 미등록 코드 → 횟수
    duplicate_of: Document | None = None


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def preview(session: Session, filename: str, data: bytes, matcher: Matcher | None = None) -> Preview:
    matcher = matcher or build_matcher(session)
    dup = session.scalar(select(Document).where(Document.sha256 == sha256(data)))
    units = parse_file(filename, data)
    pv = Preview(units=units, duplicate_of=dup)
    for u in units:
        text = f"{u.title}\n{u.text}" if u.title and u.title not in u.text else u.text
        for mid in {h.material_id for h in matcher.find(text)}:
            pv.materials[mid] += 1
        for c in matcher.candidates(text):
            pv.candidates[c] += 1
    return pv


def _safe_name(name: str) -> str:
    name = Path(name).name
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name)[:180] or "file"


def _match_unit(session: Session, matcher: Matcher, unit: DocUnit, cand_counter: Counter | None):
    text = f"{unit.title}\n{unit.text}" if unit.title and unit.title not in unit.text else unit.text
    first: dict[int, tuple] = {}
    count: Counter = Counter()
    for h in matcher.find(text):
        count[h.material_id] += 1
        first.setdefault(h.material_id, h)
    for mid, h in first.items():
        session.add(Mention(
            material_id=mid, document_id=unit.document_id, unit_id=unit.id,
            matched=h.matched[:300], snippet=snippet(text, h.start, h.end), hits=count[mid],
        ))
    if cand_counter is not None:
        for c in matcher.candidates(text):
            cand_counter[c] += 1


def _record_candidates(session: Session, counter: Counter, document_id: int | None):
    for raw, n in counter.items():
        key = normalize(raw)
        cand = session.scalar(select(Candidate).where(Candidate.norm == key))
        if cand is None:
            session.add(Candidate(norm=key, example=raw, count=n, first_document_id=document_id))
            session.flush()
        else:
            cand.count += n


def save_document(session: Session, filename: str, data: bytes, doc_date: date,
                  uploader: str = "", note: str = "", units: list[Unit] | None = None) -> tuple[Document, bool]:
    """파일을 저장하고 인식까지 마친다. (문서, 새로 저장했는지) 를 돌려준다."""
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"파일이 너무 큽니다 (최대 {config.MAX_UPLOAD_MB}MB).")
    digest = sha256(data)
    existing = session.scalar(select(Document).where(Document.sha256 == digest))
    if existing:
        return existing, False

    units = units if units is not None else parse_file(filename, data)
    config.ensure_dirs()
    folder = config.FILES_DIR / digest[:2]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{digest[:16]}_{_safe_name(filename)}"
    path.write_bytes(data)

    doc = Document(
        sha256=digest, filename=Path(filename).name, stored_path=str(path),
        file_type=Path(filename).suffix.lower().lstrip("."), size=len(data),
        doc_date=doc_date, uploader=uploader.strip(), note=note.strip(),
    )
    session.add(doc)
    session.flush()
    db_units = [DocUnit(document_id=doc.id, seq=i, location=u.location[:300], title=u.title[:500], text=u.text)
                for i, u in enumerate(units)]
    session.add_all(db_units)
    session.flush()

    matcher = build_matcher(session)
    cands: Counter = Counter()
    for u in db_units:
        _match_unit(session, matcher, u, cands)
    _record_candidates(session, cands, doc.id)
    session.flush()
    return doc, True


def rematch_all(session: Session) -> int:
    """사전(기준 Excel·별칭)이 바뀐 뒤 모든 문서를 다시 인식한다. 파일을 다시 읽지 않고 저장된 조각을 쓴다."""
    session.execute(delete(Mention))
    matcher = build_matcher(session)
    # 등록된 자재가 된 후보는 지우고, 남은 후보의 횟수는 다시 센다(무시 상태는 유지)
    ignored = {c.norm: c for c in session.scalars(select(Candidate).where(Candidate.status == "ignored"))}
    session.execute(delete(Candidate).where(Candidate.status != "ignored"))
    for c in ignored.values():
        c.count = 0
    session.flush()

    per_doc: dict[int, Counter] = {}
    for unit in session.scalars(select(DocUnit).order_by(DocUnit.document_id, DocUnit.seq)):
        _match_unit(session, matcher, unit, per_doc.setdefault(unit.document_id, Counter()))
    for doc_id, counter in per_doc.items():
        _record_candidates(session, counter, doc_id)
    for norm in matcher.by_norm:
        session.execute(delete(Candidate).where(Candidate.norm == norm))
    session.flush()
    return session.query(Mention).count()


def delete_document(session: Session, doc: Document) -> None:
    path = Path(doc.stored_path)
    session.delete(doc)
    session.flush()
    if path.exists() and config.FILES_DIR in path.resolve().parents:
        path.unlink()

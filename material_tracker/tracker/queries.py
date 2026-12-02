"""화면에서 쓰는 조회. 화면 코드에는 SQL을 두지 않는다."""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import false, func, or_, select
from sqlalchemy.orm import Session

from . import config
from .db import Alias, Candidate, Document, DocUnit, Material, Mention, Usage
from .matcher import normalize


def stats(session: Session) -> dict:
    week_ago = config.now_local() - timedelta(days=7)
    return {
        "materials": session.scalar(select(func.count()).select_from(Material).where(Material.active.is_(True))) or 0,
        "documents": session.scalar(select(func.count()).select_from(Document)) or 0,
        "mentions": session.scalar(select(func.count()).select_from(Mention)) or 0,
        "docs_week": session.scalar(select(func.count()).select_from(Document).where(Document.uploaded_at >= week_ago)) or 0,
        "materials_week": session.scalar(
            select(func.count(func.distinct(Mention.material_id))).join(Document, Mention.document_id == Document.id)
            .where(Document.uploaded_at >= week_ago)) or 0,
        "candidates": session.scalar(select(func.count()).select_from(Candidate).where(Candidate.status == "new")) or 0,
    }


def material_activity(session: Session) -> dict[int, dict]:
    """자재별 언급 문서 수, 최근 자료일, 최근 업로드 시각."""
    rows = session.execute(
        select(Mention.material_id, func.count(func.distinct(Mention.document_id)),
               func.max(Document.doc_date), func.max(Document.uploaded_at))
        .join(Document, Mention.document_id == Document.id)
        .group_by(Mention.material_id)
    ).all()
    return {mid: {"docs": n, "last_date": d, "last_upload": u} for mid, n, d, u in rows}


def tree(session: Session) -> dict[str, dict[str, list[dict]]]:
    """Tech → 공정 → [자재] (활성 자재만, 기준 Excel 순서 유지)."""
    act = material_activity(session)
    out: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    seen = set()
    rows = session.execute(
        select(Usage, Material).join(Material).where(Material.active.is_(True)).order_by(Usage.id)
    ).all()
    for usage, mat in rows:
        key = (usage.tech, usage.process, mat.id)
        if key in seen:
            continue
        seen.add(key)
        out[usage.tech or "(Tech 미지정)"][usage.process or "(공정 미지정)"].append(
            {"id": mat.id, "code": mat.code, "name": mat.name, **act.get(mat.id, {"docs": 0, "last_date": None, "last_upload": None})}
        )
    return out


def recent_updates(session: Session, days: int = 7, limit: int = 40) -> list[dict]:
    """최근 업로드된 문서 기준으로 '어떤 자재에 새 자료가 들어왔나'."""
    since = config.now_local() - timedelta(days=days)
    rows = session.execute(
        select(Document, Material, func.count(Mention.id))
        .join(Mention, Mention.document_id == Document.id)
        .join(Material, Material.id == Mention.material_id)
        .where(Document.uploaded_at >= since)
        .group_by(Document.id, Material.id)
        .order_by(Document.uploaded_at.desc(), Material.code)
        .limit(limit)
    ).all()
    return [{"doc": d, "material": m, "units": n} for d, m, n in rows]


def search_materials(session: Session, q: str, limit: int = 30) -> list[Material]:
    q = (q or "").strip()
    if not q:
        return []
    like = f"%{q}%"
    nq = normalize(q)
    stmt = (
        select(Material).outerjoin(Alias)
        .where(or_(Material.code.ilike(like), Material.name.ilike(like), Alias.alias.ilike(like),
                   Alias.norm.like(f"%{nq}%") if nq else false()))
        .distinct().order_by(Material.active.desc(), Material.code).limit(limit)
    )
    return list(session.scalars(stmt))


def find_material(session: Session, q: str) -> Material | None:
    """정확히 일치(코드·별칭 정규화 기준)하면 바로 그 자재."""
    nq = normalize(q)
    if not nq:
        return None
    alias = session.scalar(select(Alias).where(Alias.norm == nq))
    if alias:
        return session.get(Material, alias.material_id)
    return session.scalar(select(Material).where(func.upper(Material.code) == q.strip().upper()))


def material_timeline(session: Session, material_id: int, start: date | None = None, end: date | None = None,
                      keyword: str = "", file_types: list[str] | None = None) -> list[dict]:
    """문서 단위로 묶은 이력. 최신 자료일 → 오래된 순."""
    stmt = (
        select(Mention, Document, DocUnit)
        .join(Document, Mention.document_id == Document.id)
        .join(DocUnit, Mention.unit_id == DocUnit.id)
        .where(Mention.material_id == material_id)
    )
    if start:
        stmt = stmt.where(Document.doc_date >= start)
    if end:
        stmt = stmt.where(Document.doc_date <= end)
    if file_types:
        stmt = stmt.where(Document.file_type.in_(file_types))
    if keyword.strip():
        stmt = stmt.where(DocUnit.text.ilike(f"%{keyword.strip()}%"))
    stmt = stmt.order_by(Document.doc_date.desc(), Document.uploaded_at.desc(), DocUnit.seq)

    grouped: dict[int, dict] = {}
    for mention, doc, unit in session.execute(stmt):
        g = grouped.setdefault(doc.id, {"doc": doc, "items": []})
        g["items"].append({"location": unit.location, "title": unit.title, "snippet": mention.snippet,
                           "matched": mention.matched, "hits": mention.hits, "text": unit.text})
    return list(grouped.values())


def search_text(session: Session, q: str, limit: int = 50) -> list[tuple[DocUnit, Document]]:
    """자재와 무관하게 전체 문서 본문에서 찾기."""
    if not q.strip():
        return []
    stmt = (select(DocUnit, Document).join(Document)
            .where(DocUnit.text.ilike(f"%{q.strip()}%"))
            .order_by(Document.doc_date.desc(), DocUnit.seq).limit(limit))
    return list(session.execute(stmt).all())


def documents(session: Session) -> list[dict]:
    counts = dict(session.execute(
        select(Mention.document_id, func.count(func.distinct(Mention.material_id))).group_by(Mention.document_id)
    ).all())
    docs = session.scalars(select(Document).order_by(Document.uploaded_at.desc())).all()
    return [{"doc": d, "materials": counts.get(d.id, 0)} for d in docs]


def document_materials(session: Session, document_id: int) -> list[tuple[Material, int]]:
    return list(session.execute(
        select(Material, func.count(Mention.id)).join(Mention)
        .where(Mention.document_id == document_id).group_by(Material.id).order_by(Material.code)
    ).all())

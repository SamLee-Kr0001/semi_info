"""DB 스키마. SQLite(프로토타입)와 PostgreSQL(사내 서버) 모두에서 동작한다.

materials   ── 자재 (자재코드·자재명). 기준 Excel에서 들어온다.
usages      ── 자재가 쓰이는 Tech·공정과 공정조건 등 나머지 열 (자재 1 : N)
aliases     ── 문서에서 자재를 알아보기 위한 이름들 (코드·자재명·수동 등록)
documents   ── 업로드된 원본 파일 (sha256으로 중복 방지)
doc_units   ── 파일에서 뽑은 텍스트 조각 (슬라이드·행·페이지 단위)
mentions    ── 어떤 자재가 어떤 문서의 어디에 언급됐는지 (= 이력 타임라인)
candidates  ── 사전에 없지만 자재코드처럼 생긴 문자열 (등록 대기)
"""
from datetime import date, datetime

from sqlalchemy import (JSON, Date, DateTime, ForeignKey, Integer, String, Text,
                        UniqueConstraint, create_engine, event)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


class Material(Base):
    __tablename__ = "materials"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(300), default="")
    active: Mapped[bool] = mapped_column(default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=config.now_local)

    usages: Mapped[list["Usage"]] = relationship(back_populates="material", cascade="all, delete-orphan")
    aliases: Mapped[list["Alias"]] = relationship(back_populates="material", cascade="all, delete-orphan")


class Usage(Base):
    __tablename__ = "usages"
    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id", ondelete="CASCADE"), index=True)
    tech: Mapped[str] = mapped_column(String(200), default="")
    process: Mapped[str] = mapped_column(String(200), default="")
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)  # 공정조건 등 나머지 열 그대로
    material: Mapped[Material] = relationship(back_populates="usages")


class Alias(Base):
    __tablename__ = "aliases"
    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(300))
    norm: Mapped[str] = mapped_column(String(300), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # code | name | manual
    material: Mapped[Material] = relationship(back_populates="aliases")


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    filename: Mapped[str] = mapped_column(String(500))
    stored_path: Mapped[str] = mapped_column(String(1000))
    file_type: Mapped[str] = mapped_column(String(20))
    size: Mapped[int] = mapped_column(Integer, default=0)
    doc_date: Mapped[date] = mapped_column(Date, index=True)  # 자료 기준일 (타임라인 정렬 기준)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=config.now_local, index=True)
    uploader: Mapped[str] = mapped_column(String(100), default="")
    note: Mapped[str] = mapped_column(Text, default="")

    units: Mapped[list["DocUnit"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocUnit(Base):
    __tablename__ = "doc_units"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    location: Mapped[str] = mapped_column(String(300))  # "슬라이드 4", "Tracker · 12행"
    title: Mapped[str] = mapped_column(String(500), default="")
    text: Mapped[str] = mapped_column(Text)
    document: Mapped[Document] = relationship(back_populates="units")


class Mention(Base):
    __tablename__ = "mentions"
    __table_args__ = (UniqueConstraint("material_id", "unit_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    unit_id: Mapped[int] = mapped_column(ForeignKey("doc_units.id", ondelete="CASCADE"), index=True)
    matched: Mapped[str] = mapped_column(String(300))   # 문서에 실제로 적힌 표기
    snippet: Mapped[str] = mapped_column(Text)
    hits: Mapped[int] = mapped_column(Integer, default=1)


class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    norm: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    example: Mapped[str] = mapped_column(String(100))
    count: Mapped[int] = mapped_column(Integer, default=0)
    first_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new | ignored


def make_engine(url: str | None = None):
    url = url or config.DATABASE_URL
    if url.startswith("sqlite"):
        config.ensure_dirs()
        engine = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # SQLite는 외래키 CASCADE를 기본으로 끈다
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    else:
        engine = create_engine(url, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    return engine


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)

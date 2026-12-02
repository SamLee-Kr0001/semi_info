"""환경 설정. 모든 값은 환경변수로 덮어쓸 수 있다.

TRACKER_DATA_DIR : 원본 파일과 SQLite DB를 둘 폴더 (기본 ./data)
DATABASE_URL     : SQLAlchemy URL. 비우면 SQLite 사용.
                   사내 PostgreSQL 예) postgresql+psycopg://user:pw@db:5432/tracker
CANDIDATE_REGEX  : 사전에 없는 '자재코드처럼 생긴' 문자열을 잡는 정규식
"""
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DATA_DIR = Path(os.environ.get("TRACKER_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
FILES_DIR = DATA_DIR / "files"

DATABASE_URL = os.environ.get("DATABASE_URL") or f"sqlite:///{DATA_DIR / 'tracker.db'}"

# 예: ANCEU-5605, ABC5605, AB_12345, XYZ-1234A
CANDIDATE_REGEX = os.environ.get(
    "CANDIDATE_REGEX", r"(?<![A-Za-z0-9])[A-Z]{2,6}[-_ ]?\d{3,6}[A-Z]?(?![A-Za-z0-9])"
)

# 별칭이 너무 짧으면(예: "A") 오탐이 많아 인식 사전에서 제외한다
MIN_ALIAS_LEN = int(os.environ.get("MIN_ALIAS_LEN", "3"))

MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "100"))

TZ = ZoneInfo(os.environ.get("TRACKER_TZ", "Asia/Seoul"))


def now_local() -> datetime:
    """DB에는 사내 기준 시간대의 naive datetime으로 저장한다 (SQLite/PostgreSQL 공통)."""
    return datetime.now(TZ).replace(tzinfo=None)


def ensure_dirs() -> None:
    FILES_DIR.mkdir(parents=True, exist_ok=True)

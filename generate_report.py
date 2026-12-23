"""
generate_report.py
──────────────────
GitHub Actions의 "Run workflow"로 직접 실행하는 스크립트. 정기 자동 실행은 없다.
오늘 보고서가 이미 있으면 새로 만든 것으로 교체한다. DRY_RUN=true면 저장하지 않고 로그에만 출력한다.

필요한 GitHub Secrets:
  GEMINI_API_KEY  - Gemini API 키
  GITHUB_TOKEN    - (Actions에서 자동 제공) repo read/write 권한
  REPO_NAME       - "username/repo-name" 형태의 저장소 이름

실행 방법 (로컬 테스트):
  GEMINI_API_KEY=... GITHUB_TOKEN=... REPO_NAME=user/repo python generate_report.py
"""

import base64
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

from github import Github

from briefing import DEFAULT_KEYWORDS, REPORT_TITLE, generate_report, recent_company_news
from sources import collect_sources, covered_titles, without_abstracts

# ── 로깅 ────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# ── 상수 ────────────────────────────────────────────────────
KEYWORD_FILE  = "keywords.json"
HISTORY_FILE  = "daily_history.json"
MAX_HISTORY   = 30          # 아카이브 최대 보관 수

# ── 환경변수 로드 ────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GITHUB_TOKEN   = os.environ.get("GITHUB_TOKEN", "")
REPO_NAME      = os.environ.get("REPO_NAME", "")
DRY_RUN        = os.environ.get("DRY_RUN", "").lower() == "true"

def _require_env():
    missing = [k for k, v in {
        "GEMINI_API_KEY": GEMINI_API_KEY,
        "GITHUB_TOKEN":   GITHUB_TOKEN,
        "REPO_NAME":      REPO_NAME,
    }.items() if not v]
    if missing:
        logger.error(f"필수 환경변수 누락: {missing}")
        sys.exit(1)


# ════════════════════════════════════════════════════════════
# 1. GitHub I/O
# ════════════════════════════════════════════════════════════
def _get_repo():
    return Github(GITHUB_TOKEN).get_repo(REPO_NAME)

def _read_json_from_github(filename: str, default):
    try:
        repo = _get_repo()
        contents = repo.get_contents(filename)
        if contents.encoding == "none":
            # Contents API는 1MB 초과 파일에 inline content를 주지 않음(encoding="none").
            # 이 경우 decoded_content가 예외를 던지므로 Git Blob API로 원본을 다시 조회한다.
            blob = repo.get_git_blob(contents.sha)
            raw = base64.b64decode(blob.content)
            return json.loads(raw.decode("utf-8"))
        return json.loads(contents.decoded_content.decode("utf-8"))
    except Exception as e:
        logger.warning(f"GitHub 읽기 실패 [{filename}]: {e}")
        return default

def _write_json_to_github(filename: str, data):
    try:
        repo = _get_repo()
        content_str = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        try:
            existing = repo.get_contents(filename)
            repo.update_file(
                existing.path,
                f"[Auto] Update {filename} - {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
                content_str,
                existing.sha,
            )
        except Exception:
            repo.create_file(
                filename,
                f"[Auto] Create {filename}",
                content_str,
            )
        logger.info(f"GitHub 저장 완료: {filename}")
        return True
    except Exception as e:
        logger.error(f"GitHub 저장 실패 [{filename}]: {e}")
        return False


# ════════════════════════════════════════════════════════════
# 2. 키워드 로드
# ════════════════════════════════════════════════════════════
def load_keywords() -> list[str]:
    data = _read_json_from_github(KEYWORD_FILE, {})
    keywords = data.get("Daily Report", [])
    if not keywords:
        logger.warning("키워드 없음 → 기본 키워드 사용")
        keywords = DEFAULT_KEYWORDS
    logger.info(f"키워드 ({len(keywords)}개): {keywords}")
    return keywords


# ════════════════════════════════════════════════════════════
# 3. 히스토리 저장
# ════════════════════════════════════════════════════════════
def save_report(date_str: str, report_text: str, articles: list[dict]):
    history = _read_json_from_github(HISTORY_FILE, [])

    # 같은 날짜 항목 제거 후 맨 앞에 추가
    history = [h for h in history if h.get("date") != date_str]
    history.insert(0, {
        "date":           date_str,
        "title":          REPORT_TITLE,
        "report":         report_text,
        "articles":       without_abstracts(articles),
        "generated_at":   datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    })

    # 오래된 항목 정리
    history = history[:MAX_HISTORY]

    _write_json_to_github(HISTORY_FILE, history)
    logger.info(f"히스토리 저장 완료 (총 {len(history)}건)")


# ════════════════════════════════════════════════════════════
# 4. 메인
# ════════════════════════════════════════════════════════════
def main():
    logger.info("=" * 60)
    logger.info(f"Semi Insight - {REPORT_TITLE}")
    logger.info("=" * 60)

    _require_env()

    target_date_str = (datetime.now(timezone.utc) + timedelta(hours=9)).strftime("%Y-%m-%d")
    logger.info(f"대상 날짜: {target_date_str}")

    # 키워드 로드
    keywords = ["HBM", "동진쎄미켐", "JSR", "High-NA EUV"]

    # 자료 수집
    history = _read_json_from_github(HISTORY_FILE, [])
    articles = collect_sources(keywords, covered_titles(history, target_date_str))
    if not articles:
        logger.info("이전 보고서 이후 새로 나온 자료 없음 → 보고서를 만들지 않음")
        return

    # AI 리포트 생성
    report_text = generate_report(
        GEMINI_API_KEY, articles, keywords, recent_company_news(history, target_date_str)
    )

    if DRY_RUN:
        for i, a in enumerate(articles, start=1):
            print(f"{i} {a['Type']} | {a['Source']} | {a['Date']} | {a.get('Keyword', '')} | 초록 {len(a.get('Abstract', ''))}자 | {a['Title']}")
        print(report_text)
        return

    # 저장
    save_report(target_date_str, report_text, articles)

    logger.info(f"✅ {REPORT_TITLE} 생성 완료!")


if __name__ == "__main__":
    main()


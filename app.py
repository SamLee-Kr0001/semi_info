import streamlit as st
import base64
import markdown as md
from urllib.parse import urlparse
from bs4 import BeautifulSoup
from datetime import datetime, timedelta, timezone
import json
import os
import re
import logging
from github import Github, GithubException

from briefing import DEFAULT_KEYWORDS, LEGACY_REPORT_TITLE, REPORT_TITLE, generate_report, recent_company_news
from sources import PAPER, collect_sources, covered_titles, without_abstracts

# ==========================================
# 로깅 설정
# ==========================================
logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


# ==========================================
# 0. 페이지 설정
# ==========================================
st.set_page_config(layout="wide", page_title="Semi Insight · 패터닝 소재", page_icon="◆")

DAILY_REPORT = "Daily Report"
KEYWORD_FILE = 'keywords.json'
HISTORY_FILE = 'daily_history.json'
MAX_HISTORY = 30   # 아카이브 최대 보관 수 (generate_report.py와 동일하게 유지)

# [수정] api_key 전역 기본값 선언 → NameError 방지
api_key = ""

# ==========================================
# 화면 테마 (taste-skill deal: lunar-grey-bronze / Manrope + JetBrains Mono)
# ==========================================
# 근흑(near-black) 바탕에 브론즈 포인트: 웨이퍼·구리 배선 같은 반도체 소재의
# 금속성을 한 가지 색으로만 받는다. 인터페이스는 90% 이상 무채색으로 둔다.
if "dark_mode" not in st.session_state:
    st.session_state.dark_mode = True

def get_theme():
    if st.session_state.dark_mode:
        return {
            "bg":          "#111111",
            "surface":     "#1A1A1A",
            "surface2":    "#232323",
            "line":        "rgba(242,242,242,0.12)",
            "line2":       "rgba(242,242,242,0.22)",
            "text":        "#F2F2F2",
            "text2":       "#D4D4D4",
            "muted":       "#8F8F8F",
            "accent":      "#A08672",
            "accent_ink":  "#111111",
            "accent_soft": "rgba(160,134,114,0.16)",
            "shadow":      "0 18px 40px rgba(0,0,0,0.45)",
        }
    return {
        "bg":          "#F3F1EE",
        "surface":     "#FFFFFF",
        "surface2":    "#E9E6E2",
        "line":        "rgba(22,21,20,0.12)",
        "line2":       "rgba(22,21,20,0.24)",
        "text":        "#161514",
        "text2":       "#2E2B28",
        "muted":       "#6B6560",
        "accent":      "#7A5F4B",
        "accent_ink":  "#FFFFFF",
        "accent_soft": "rgba(122,95,75,0.12)",
        "shadow":      "0 18px 40px rgba(22,21,20,0.10)",
    }

T = get_theme()

# Manrope(라틴·숫자) + Pretendard(한글) + JetBrains Mono(날짜·수치)
_FONT = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400..700'
    '&family=JetBrains+Mono:wght@400..500&display=swap" rel="stylesheet">'
    '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/'
    'dist/web/variable/pretendardvariable-dynamic-subset.min.css">'
)

_CSS = """
<style>
:root {
  --bg: {bg}; --surface: {surface}; --surface2: {surface2};
  --line: {line}; --line2: {line2};
  --ink: {text}; --ink2: {text2}; --muted: {muted};
  --accent: {accent}; --accent-ink: {accent_ink}; --accent-soft: {accent_soft};
  --shadow: {shadow};
  --f-text: "Manrope", "Pretendard Variable", Pretendard, system-ui, sans-serif;
  --f-mono: "JetBrains Mono", ui-monospace, "SFMono-Regular", Menlo, monospace;
  --r-lg: 20px; --r-md: 12px; --r-sm: 8px;
  --ease: cubic-bezier(.2,.7,.2,1);
}
html, body, .stApp, [data-testid="stAppViewContainer"], .block-container,
.stMarkdown, .stMarkdown p, button, input, textarea {
  font-family: var(--f-text) !important;
}
[data-testid="stIconMaterial"] { font-family: 'Material Symbols Rounded' !important; font-size: 18px !important; }
.stApp, [data-testid="stAppViewContainer"] { background: var(--bg) !important; color: var(--ink); }
[data-testid="stHeader"] { background: transparent !important; }
/* 투명 헤더가 상단 바 버튼의 클릭을 가로채지 않게 한다 */
[data-testid="stHeader"], [data-testid="stHeader"] div { pointer-events: none !important; }
[data-testid="stHeader"] button, [data-testid="stHeader"] a { pointer-events: auto !important; }
.stAppDeployButton, [data-testid="stDecoration"] { display: none !important; }
.block-container { max-width: 1360px !important; padding: 24px 40px 96px !important; }
.stMarkdown, .stMarkdown p, .stMarkdown li { color: var(--ink2); }
label[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] { color: var(--muted) !important; font-size: 13px !important; }
* { box-sizing: border-box; }
::selection { background: var(--accent); color: var(--accent-ink); }
::-webkit-scrollbar { width: 8px; height: 8px; }
::-webkit-scrollbar-thumb { background: var(--line2); border-radius: 999px; }
a { color: var(--accent); text-decoration: none; }
:focus-visible { outline: 2px solid var(--accent) !important; outline-offset: 2px; }

/* ── 버튼: 한 가지 모양, 채움은 주 동작 하나만 ─────────────── */
div.stButton > button, button[data-testid="stPopoverButton"], [data-testid="stPopover"] > div > button {
  font-size: 14px !important; font-weight: 500 !important; letter-spacing: -0.005em;
  min-height: 40px; border-radius: 999px !important; padding: 8px 18px !important;
  background: transparent !important; color: var(--ink) !important;
  border: 1px solid var(--line2) !important; box-shadow: none !important;
  transition: transform .18s var(--ease), background-color .18s var(--ease), border-color .18s var(--ease) !important;
}
div.stButton > button:hover, button[data-testid="stPopoverButton"]:hover {
  background: var(--surface2) !important; border-color: var(--ink) !important; transform: translateY(-1px);
}
div.stButton > button:active, button[data-testid="stPopoverButton"]:active { transform: translateY(0) scale(.97) !important; }
div.stButton > button[kind="primary"] {
  background: var(--accent) !important; color: var(--accent-ink) !important; border-color: var(--accent) !important;
  font-weight: 600 !important; padding: 10px 22px !important;
}
div.stButton > button[kind="primary"] p { color: var(--accent-ink) !important; }
div.stButton > button[kind="primary"]:hover { filter: brightness(1.08); }
div.stButton > button:disabled { opacity: .35 !important; transform: none !important; }
div.stButton > button p, button[data-testid="stPopoverButton"] p { color: inherit !important; font-size: 14px !important; }
[data-testid="stPopoverBody"] { background: var(--surface) !important; border: 1px solid var(--line2) !important; border-radius: var(--r-md) !important; }
.stTextInput input {
  font-size: 15px !important; background: var(--surface2) !important; color: var(--ink) !important;
  border: 1px solid var(--line2) !important; border-radius: var(--r-sm) !important; min-height: 40px;
}
.stTextInput input:focus { border-color: var(--accent) !important; box-shadow: 0 0 0 3px var(--accent-soft) !important; }
[data-testid="stToggle"] label p, .stCheckbox label p { color: var(--muted) !important; font-size: 13px !important; }
[data-testid="stAlert"], [data-testid="stAlertContainer"] { background: var(--surface) !important; border: 1px solid var(--line) !important; border-radius: var(--r-md) !important; color: var(--ink2) !important; }
[data-testid="stAlert"] p { color: var(--ink2) !important; }
[data-testid="stStatusWidget"], [data-testid="stExpander"] { background: var(--surface) !important; border-color: var(--line) !important; }

/* ── 상단 바 ───────────────────────────────────────────── */
.si-brand { display: flex; align-items: center; gap: 10px; height: 40px; }
.si-mark { width: 22px; height: 22px; position: relative; flex-shrink: 0; }
.si-mark i { position: absolute; width: 9px; height: 9px; border-radius: 2px; background: var(--ink); }
.si-mark i:nth-child(1) { left: 0; top: 0; } .si-mark i:nth-child(2) { right: 0; top: 0; opacity: .45; }
.si-mark i:nth-child(3) { left: 0; bottom: 0; opacity: .45; } .si-mark i:nth-child(4) { right: 0; bottom: 0; background: var(--accent); }
.si-name { font-size: 18px; font-weight: 600; letter-spacing: -0.02em; color: var(--ink); }
.si-name span { color: var(--muted); font-weight: 500; }
.si-rule { height: 1px; background: var(--line); margin: 14px 0 0; }

/* ── 히어로: 오늘 브리핑 자체가 주인공 ───────────────────────── */
@keyframes si-enter { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
@keyframes si-grow { from { transform: scaleX(0); } to { transform: scaleX(1); } }
@keyframes si-pulse { 0%,100% { opacity: 1; } 50% { opacity: .3; } }
.si-hero { display: grid; grid-template-columns: repeat(12, minmax(0,1fr)); column-gap: 24px; row-gap: 40px; padding: 72px 0 80px; border-bottom: 1px solid var(--line); }
.si-hero > :first-child { grid-column: 1 / 8; padding-right: 40px; }
.si-hero > :last-child { grid-column: 8 / 13; }
.si-hero > * { animation: si-enter .7s var(--ease) both; }
.si-hero > *:nth-child(2) { animation-delay: .12s; }
.si-kicker { display: flex; align-items: center; gap: 10px; font: 500 13px/1 var(--f-mono); color: var(--muted); letter-spacing: 0; margin-bottom: 28px; }
.si-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--accent); animation: si-pulse 2.4s ease-in-out infinite; }
.si-dot.is-idle { background: var(--muted); animation: none; }
.stMarkdown .si-h1 { font-family: var(--f-text) !important; font-size: clamp(34px, 4.2vw, 60px) !important; line-height: 1.1 !important; font-weight: 600 !important; letter-spacing: -0.04em; color: var(--ink) !important; margin: 0 0 32px !important; padding: 0 !important; word-break: keep-all; }
.stMarkdown .si-q { color: var(--muted) !important; }
.si-lead { font-size: 19px; line-height: 1.75; color: var(--ink2); max-width: 62ch; margin: 0; word-break: keep-all; }
.si-leads { display: grid; gap: 28px; }
.stMarkdown .si-lead-label { font-family: var(--f-text) !important; font-size: 15px !important; font-weight: 600 !important; letter-spacing: -0.01em; color: var(--accent) !important; margin: 0 0 8px !important; padding: 0 !important; }
.si-leads .si-lead { font-size: 18px; }
.si-lead-empty { font-size: 19px; line-height: 1.7; color: var(--muted); margin: 0; }

/* 히어로 오른쪽: 오늘 판의 수치 패널 */
.si-panel { background: var(--surface); border: 1px solid var(--line); border-radius: var(--r-lg); padding: 28px; align-self: start; }
.si-panel-head { display: flex; justify-content: space-between; align-items: baseline; font: 500 13px/1 var(--f-mono); color: var(--muted); padding-bottom: 20px; border-bottom: 1px solid var(--line); }
.si-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; padding: 24px 0; border-bottom: 1px solid var(--line); }
.si-stat b { display: block; font: 500 clamp(26px, 2.4vw, 34px)/1 var(--f-mono); letter-spacing: -0.04em; color: var(--ink); margin-bottom: 8px; }
.si-stat span { font-size: 13px; color: var(--muted); }
.si-src-title { font-size: 13px; font-weight: 500; color: var(--muted); margin: 22px 0 14px; }
.si-src { display: grid; grid-template-columns: 112px 1fr 28px; align-items: center; gap: 12px; font-size: 14px; color: var(--ink2); margin-bottom: 10px; }
.si-src em { font-style: normal; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.si-src i { display: block; height: 6px; border-radius: 3px; background: var(--accent); transform-origin: left; animation: si-grow .9s var(--ease) .35s both; }
.si-src s { text-decoration: none; font: 500 13px/1 var(--f-mono); color: var(--muted); text-align: right; }

/* ── 본문 장(章) ───────────────────────────────────────── */
.si-h2row { display: flex; justify-content: space-between; align-items: baseline; gap: 24px; padding: 96px 0 40px; }
.stMarkdown .si-h2 { font-family: var(--f-text) !important; font-size: clamp(26px, 2.6vw, 38px) !important; font-weight: 600 !important; letter-spacing: -0.035em; color: var(--ink) !important; margin: 0 !important; padding: 0 !important; line-height: 1.2 !important; word-break: keep-all; }
.si-meta { font: 500 13px/1 var(--f-mono); color: var(--muted); white-space: nowrap; }
.si-chapter { display: grid; grid-template-columns: repeat(12, minmax(0,1fr)); column-gap: 24px; row-gap: 16px; padding: 40px 0 48px; border-top: 1px solid var(--line); }
.si-chapter > :first-child { grid-column: 1 / 6; padding-right: 40px; }
.si-chapter > :last-child { grid-column: 6 / 13; }
.si-chapter-num { font: 500 13px/1 var(--f-mono); color: var(--accent); margin-bottom: 14px; }
.stMarkdown .si-chapter-title { font-family: var(--f-text) !important; font-size: 24px !important; line-height: 1.3 !important; font-weight: 600 !important; letter-spacing: -0.025em; color: var(--ink) !important; margin: 0 !important; padding: 0 !important; word-break: keep-all; }
.stMarkdown .si-body h4 { font-family: var(--f-text) !important; padding: 0 !important; }
.stMarkdown [data-testid="stHeaderActionElements"] { display: none !important; }
.si-cites { white-space: nowrap; }
.si-body { font-size: 17px; line-height: 1.8; color: var(--ink2); max-width: 68ch; word-break: keep-all; }
.si-body h4 { font-size: 18px; line-height: 1.45; font-weight: 600; letter-spacing: -0.015em; color: var(--ink); margin: 32px 0 10px; }
.si-body h4:first-child { margin-top: 0; }
.si-body p { margin: 0 0 18px; color: var(--ink2); }
.si-body ul, .si-body ol { padding-left: 20px; margin: 0 0 18px; }
.si-body li { color: var(--ink2); margin-bottom: 6px; }
.si-body strong { color: var(--ink); font-weight: 600; }

/* 인용 번호: 기사로 바로 가는 작은 칩 */
.si-cite {
  display: inline-flex; align-items: center; justify-content: center; min-width: 22px; height: 20px;
  padding: 0 5px; margin: 0 1px; border-radius: 6px; vertical-align: 2px;
  font: 500 11.5px/1 var(--f-mono); color: var(--muted) !important; background: var(--surface2); text-decoration: none !important;
  transition: background-color .15s var(--ease), color .15s var(--ease), transform .15s var(--ease);
}
.si-cite:hover { background: var(--accent); color: var(--accent-ink) !important; transform: translateY(-1px); }

/* ── 본문 비교표: 좁은 화면에서는 표만 가로로 스크롤 ── */
.si-table { overflow-x: auto; margin: 20px 0; }
.si-table table { border-collapse: collapse; min-width: 720px; width: 100%; font-size: 14px; line-height: 1.5; }
.si-table th, .si-table td { border: 0; border-bottom: 1px solid {line}; padding: 10px 12px 10px 0; text-align: left; vertical-align: top; }
.si-table th { color: {text}; font-weight: 600; white-space: nowrap; }
/* ── 키워드 입력칸: 테마 색에 맞춘다 ── */
[data-testid="stTextArea"] [data-baseweb="textarea"], [data-testid="stTextArea"] [data-baseweb="base-input"], [data-testid="stTextArea"] textarea { background: {surface2} !important; color: {text} !important; caret-color: {text}; border-color: {line2} !important; }
/* ── 참고 기사 ─────────────────────────────────────────── */
.si-refs { border-top: 1px solid var(--line); padding-top: 8px; }
.si-refs summary { cursor: pointer; list-style: none; display: flex; justify-content: space-between; align-items: center; padding: 20px 0; font-size: 17px; font-weight: 600; color: var(--ink); }
.si-refs summary::-webkit-details-marker { display: none; }
.si-refs summary::after { content: '+'; font: 400 22px/1 var(--f-mono); color: var(--muted); transition: transform .25s var(--ease); }
.si-refs[open] summary::after { transform: rotate(45deg); }
.si-ref-grid { display: grid; grid-template-columns: 1fr 1fr; column-gap: 48px; }
.si-ref { display: grid; grid-template-columns: 36px 1fr; gap: 12px; padding: 14px 0; border-bottom: 1px solid var(--line); color: var(--ink2) !important; font-size: 15px; line-height: 1.5; }
.si-ref b { font: 500 13px/1.6 var(--f-mono); color: var(--muted); }
.si-ref em { font-style: normal; display: block; font-size: 13px; color: var(--muted); margin-top: 4px; }
.si-ref span { background: linear-gradient(currentColor, currentColor) 0 100% / 0 1px no-repeat; transition: background-size .3s var(--ease), color .15s; }
.si-ref:hover span { background-size: 100% 1px; color: var(--ink); }

/* ── 아카이브: 날짜 타일 ───────────────────────────────── */
.si-month { font: 500 13px/1 var(--f-mono); color: var(--muted); margin: 8px 0 14px; }
[class*="st-key-day-"] div.stButton > button, [class*="st-key-dayon-"] div.stButton > button {
  width: 100%; min-height: 56px; border-radius: var(--r-md) !important; padding: 8px 8px !important;
  background: var(--surface) !important; border: 1px solid var(--line) !important;
}
[class*="st-key-day-"] div.stButton > button p, [class*="st-key-dayon-"] div.stButton > button p {
  font: 500 13px/1.3 var(--f-mono) !important; color: var(--ink2) !important; white-space: nowrap;
}
[class*="st-key-day-"] div.stButton > button:hover { border-color: var(--line2) !important; transform: translateY(-2px); box-shadow: var(--shadow) !important; }
[class*="st-key-dayon-"] div.stButton > button { border-color: var(--accent) !important; background: var(--accent-soft) !important; }
[class*="st-key-dayon-"] div.stButton > button p { color: var(--ink) !important; }

.si-foot { margin-top: 96px; padding-top: 24px; border-top: 1px solid var(--line); display: flex; justify-content: space-between; gap: 24px; font-size: 13px; color: var(--muted); }
.si-foot span { font-family: var(--f-mono); }

@media (max-width: 900px) {
  .block-container { padding: 16px 20px 64px !important; }
  .si-hero { padding: 48px 0 56px; }
  .si-hero > :first-child, .si-hero > :last-child, .si-chapter > :first-child, .si-chapter > :last-child { grid-column: 1 / -1; padding-right: 0; }
  .si-ref-grid { grid-template-columns: 1fr; }
  .si-h2row { flex-direction: column; align-items: flex-start; gap: 12px; padding-top: 72px; }
  .si-lead { font-size: 17px; }
}
@media (max-width: 640px) {
  .st-key-archive [data-testid="stHorizontalBlock"] { flex-direction: row !important; flex-wrap: wrap !important; gap: 8px !important; }
  .st-key-archive [data-testid="stColumn"] { width: calc(25% - 6px) !important; flex: 0 0 calc(25% - 6px) !important; min-width: 0 !important; }
  .st-key-archive [data-testid="stColumn"]:empty { display: none; }
  [class*="st-key-day-"] div.stButton > button p, [class*="st-key-dayon-"] div.stButton > button p { font-size: 12px !important; white-space: normal; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
</style>
"""

def _inject_css(t):
    css = _CSS
    for k, v in t.items():
        css = css.replace("{" + k + "}", v)
    # 빈 줄이 있으면 Streamlit 마크다운이 <style> 블록을 중간에서 끊는다
    css = "\n".join(line for line in css.split("\n") if line.strip())
    st.markdown(_FONT + css, unsafe_allow_html=True)

_inject_css(T)

# ==========================================
# 1. 데이터 관리 (GitHub Auto-Sync)
# ==========================================
def sync_to_github(filename, content_data):
    """저장에 성공하면 None, 실패하면 사용자에게 보여줄 원인을 반환한다."""
    if "GITHUB_TOKEN" not in st.secrets or "REPO_NAME" not in st.secrets:
        return "Streamlit secrets에 GITHUB_TOKEN 또는 REPO_NAME이 없습니다."
    content_str = json.dumps(content_data, ensure_ascii=False, indent=4, default=str)
    try:
        repo = Github(st.secrets["GITHUB_TOKEN"]).get_repo(st.secrets["REPO_NAME"])
        try:
            contents = repo.get_contents(filename)
        except GithubException as e:
            if e.status != 404:
                raise
            repo.create_file(filename, f"Create {filename}", content_str)
        else:
            repo.update_file(contents.path, f"Update {filename}", content_str, contents.sha)
        return None
    except GithubException as e:
        logger.warning(f"GitHub sync error [{filename}]: {e}")
        return {
            401: "GITHUB_TOKEN이 만료됐거나 잘못됐습니다. 새로 발급해 Streamlit secrets에 넣어주세요.",
            403: "GITHUB_TOKEN에 쓰기 권한이 없습니다. Contents 권한을 Read and write로 바꿔주세요.",
            404: "저장소를 찾을 수 없습니다. REPO_NAME과 GITHUB_TOKEN의 저장소 접근 권한을 확인해주세요.",
        }.get(e.status, f"GitHub 오류 {e.status}")
    except Exception as e:
        logger.warning(f"GitHub sync error [{filename}]: {e}")
        return f"GitHub에 연결하지 못했습니다 ({type(e).__name__})."

def load_keywords():
    data = {DAILY_REPORT: []}
    if "GITHUB_TOKEN" in st.secrets:
        try:
            g = Github(st.secrets["GITHUB_TOKEN"])
            repo = g.get_repo(st.secrets["REPO_NAME"])
            contents = repo.get_contents(KEYWORD_FILE)
            loaded = json.loads(contents.decoded_content.decode("utf-8"))
            if DAILY_REPORT in loaded:
                data[DAILY_REPORT] = loaded[DAILY_REPORT]
            return data
        except Exception as e:
            logger.warning(f"GitHub keyword load error: {e}")
    if os.path.exists(KEYWORD_FILE):
        try:
            with open(KEYWORD_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if DAILY_REPORT in loaded:
                data[DAILY_REPORT] = loaded[DAILY_REPORT]
        except Exception as e:
            logger.warning(f"Local keyword load error: {e}")
    if not data.get(DAILY_REPORT):
        data[DAILY_REPORT] = list(DEFAULT_KEYWORDS)
    return data

def save_keywords(data):
    try:
        with open(KEYWORD_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
    except Exception as e:
        logger.warning(f"Local keyword save error: {e}")
    return sync_to_github(KEYWORD_FILE, data)

def load_daily_history_from_source():
    if "GITHUB_TOKEN" in st.secrets:
        try:
            g = Github(st.secrets["GITHUB_TOKEN"])
            repo = g.get_repo(st.secrets["REPO_NAME"])
            contents = repo.get_contents(HISTORY_FILE)
            if contents.encoding == "none":
                # Contents API는 1MB 초과 파일에 inline content를 주지 않음(encoding="none").
                # 이 경우 decoded_content가 예외를 던지므로 Git Blob API로 원본을 다시 조회한다.
                blob = repo.get_git_blob(contents.sha)
                raw = base64.b64decode(blob.content)
                return json.loads(raw.decode("utf-8"))
            return json.loads(contents.decoded_content.decode("utf-8"))
        except Exception as e:
            logger.warning(f"GitHub history load error: {e}")
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Local history load error: {e}")
    return []

# ==========================================
# Session State 초기화
# ==========================================
if 'keywords' not in st.session_state:
    st.session_state.keywords = load_keywords()
if 'daily_history' not in st.session_state:
    st.session_state.daily_history = load_daily_history_from_source()

def save_daily_history(new_report_data):
    current_history = [h for h in st.session_state.daily_history if h['date'] != new_report_data['date']]
    current_history.insert(0, new_report_data)
    current_history = current_history[:MAX_HISTORY]  # 무제한 증가 방지 (GitHub Contents API 1MB 제한 대비)
    st.session_state.daily_history = current_history
    try:
        with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
            json.dump(current_history, f, ensure_ascii=False, indent=4, default=str)
    except Exception as e:
        logger.warning(f"Local history save error: {e}")
    st.session_state.history_sync_error = sync_to_github(HISTORY_FILE, current_history)

# ==========================================
# 2. 리포트 본문 처리
# ==========================================
def sanitize_url(url_str):
    """[추가] URL scheme 검증 → XSS 방지"""
    try:
        parsed = urlparse(url_str)
        if parsed.scheme in ("http", "https"):
            return url_str
    except Exception:
        pass
    return "#"

def split_report_sections(report_html):
    """[추가] 리포트 HTML을 h2(##) 기준 4단으로 분리 → 단별 카드 렌더링에 사용.
    h2가 하나도 없으면 빈 리스트를 반환해 호출부가 폴백 렌더링으로 전환하게 한다."""
    soup = BeautifulSoup(report_html, 'html.parser')
    sections = []
    current = None
    for el in list(soup.contents):
        if getattr(el, 'name', None) == 'h2':
            if current is not None:
                sections.append(current)
            current = {'title': el.decode_contents(), 'body': []}
        elif current is not None:
            current['body'].append(str(el))
    if current is not None:
        sections.append(current)
    return sections

# ==========================================
# 3. 키워드 관리 UI
# ==========================================
def render_keyword_manager():
    current = st.session_state.keywords.get(DAILY_REPORT, [])
    with st.form("keyword_form", border=False):
        text = st.text_area(
            "한 줄에 키워드 하나씩 적어주세요. 추가, 수정, 삭제 모두 여기서 합니다.",
            value="\n".join(current),
            height=320,
            placeholder="예: High-NA EUV\n동진쎄미켐",
        )
        submitted = st.form_submit_button("키워드 저장", type="primary", use_container_width=True)
    if submitted:
        cleaned = {}
        for keyword in (" ".join(line.split()) for line in text.splitlines()):
            if keyword:
                cleaned.setdefault(keyword.lower(), keyword)
        keywords = list(cleaned.values())
        if not keywords:
            st.error("키워드를 하나 이상 적어주세요.")
            return
        st.session_state.keywords[DAILY_REPORT] = keywords
        error = save_keywords(st.session_state.keywords)
        st.session_state.keyword_notice = (len(keywords), error)
        st.rerun()

    if "keyword_notice" in st.session_state:
        count, error = st.session_state.keyword_notice
        if error:
            st.warning(f"키워드 {count}개를 지금 화면에만 적용했습니다. 앱이 재시작되면 되돌아갑니다. {error}")
        else:
            st.success(f"키워드 {count}개를 저장했습니다. 다음에 만드는 브리핑부터 적용됩니다.")

# ==========================================
# 4. 메인 앱 UI
# ==========================================
# [수정] 구버전 Streamlit 호환 폴리필: st.popover가 없으면 st.expander로 대체
if not hasattr(st, "popover"):
    st.popover = st.expander

from collections import Counter
from html import escape as _esc

_WEEKDAYS = ['월', '화', '수', '목', '금', '토', '일']

def _ko_date(d):
    return f"{d.month}월 {d.day}일 {_WEEKDAYS[d.weekday()]}요일"

def _clean_title(title_html):
    """'📌 핵심 요약 (Executive Brief)' → '핵심 요약' : 앞쪽 이모지와 영문 괄호 병기를 걷어낸다."""
    t = re.sub(r'<[^>]+>', '', title_html)
    t = re.sub(r'^[^\w가-힣]+', '', t).strip()
    t = re.sub(r'\s*\((Executive Brief)\)\s*$', '', t)
    return t

def _with_citations(html, articles):
    """본문의 [n] 인용을 해당 기사로 가는 작은 칩 링크로 바꾼다."""
    def chip(n):
        idx = int(n) - 1
        if 0 <= idx < len(articles):
            a = articles[idx]
            link = sanitize_url(a.get('Link', '#'))
            title = _esc(re.sub(r'<[^>]+>', '', a.get('Source', '') + ' · ' + a.get('Title', '')), quote=True)
            return f"<a class='si-cite' href='{link}' target='_blank' rel='noopener' title='{title}'>{n}</a>"
        return f"[{n}]"
    def repl(m):
        # 연속된 인용과 바로 뒤 문장부호를 한 덩어리로 묶어 줄바꿈으로 떨어지지 않게 한다
        chips = ''.join(chip(n) for n in re.findall(r'\d+', m.group(1)))
        return f"<span class='si-cites'>{chips}{m.group(2)}</span>"
    return re.sub(r'\s?((?:\[\d+\])+)([.,]?)', repl, html)

def _formula_html(m):
    """$Sn_4-Si_6Ph_{12}$ 같은 LaTeX 표기를 위·아래 첨자 HTML로 바꾼다."""
    t = m.group(1)
    for tex, char in ((r'\times', '×'), (r'\pm', '±'), (r'\mu', 'μ'), (r'\cdot', '·'), (r'\ ', ' ')):
        t = t.replace(tex, char)
    t = re.sub(r'\\(?:text|mathrm)\{([^}]*)\}', r'\1', t)
    t = re.sub(r'_(?:\{([^}]*)\}|(\w))', lambda x: f"<sub>{x[1] or x[2]}</sub>", t)
    t = re.sub(r'\^(?:\{([^}]*)\}|(\w))', lambda x: f"<sup>{x[1] or x[2]}</sup>", t)
    return re.sub(r'[\\{}]', '', t)

def _tidy_report(text):
    """모델이 양식을 어겨도 인용 링크와 화학식이 제대로 보이도록 보정한다."""
    text = re.sub(r'\[(\d+(?:\s*,\s*\d+)+)\]', lambda m: ''.join(f"[{n}]" for n in re.findall(r'\d+', m[1])), text)
    return re.sub(r'\$(?=\S)([^$\n가-힣]{1,80}?)(?<=\S)\$(?!\d)', _formula_html, text)

def _lead_html(body, articles):
    """핵심 요약을 산업계·기술 블록으로 나눈다. 소제목이 없는 지난 보고서는 한 문단으로 보여준다."""
    head, *groups = re.split(r'<h3>(.*?)</h3>', body)
    def lead(html):
        return f"<p class='si-lead'>{_with_citations(re.sub(r'</?p>', '', html).strip(), articles)}</p>"
    if not groups:
        return lead(head)
    return "<div class='si-leads'>" + "".join(
        f"<div><h2 class='si-lead-label'>{label}</h2>{lead(text)}</div>"
        for label, text in zip(groups[::2], groups[1::2])
    ) + "</div>"

def _sections_of(entry):
    report_html = md.markdown(_tidy_report(entry['report']), extensions=['tables'])
    report_html = report_html.replace('<table>', "<div class='si-table'><table>").replace('</table>', '</table></div>')
    return split_report_sections(report_html), report_html

# ── 날짜 계산 ──────────────────────────────────────────
now_kst = datetime.now(timezone.utc) + timedelta(hours=9)
target_date = now_kst.date()
target_date_str = target_date.strftime('%Y-%m-%d')

history = st.session_state.daily_history
today_report = next((h for h in history if h['date'] == target_date_str), None)

if "view_date" not in st.session_state:
    st.session_state.view_date = target_date_str
view_entry = next((h for h in history if h['date'] == st.session_state.view_date), None)
if view_entry is None:
    view_entry = today_report
    st.session_state.view_date = target_date_str
is_today_view = st.session_state.view_date == target_date_str

# ── 상단 바: 로고 · 키워드 · API Key · 화면 밝기 ──────────────
top_l, top_kw, top_key, top_mode = st.columns([6, 1.5, 1.5, 1.3], vertical_alignment="center")
with top_l:
    st.markdown(
        "<div class='si-brand'><span class='si-mark' aria-hidden='true'><i></i><i></i><i></i><i></i></span>"
        f"<span class='si-name'>Semi Insight <span>· {REPORT_TITLE}</span></span></div>",
        unsafe_allow_html=True
    )
with top_kw:
    with st.popover("수집 키워드", use_container_width=True):
        render_keyword_manager()
with top_key:
    with st.popover("API Key", use_container_width=True):
        user_key = st.text_input("Gemini API Key", type="password",
                                  label_visibility="collapsed",
                                  placeholder="Gemini API Key를 입력하세요")
        if user_key:
            api_key = user_key
        elif "GEMINI_API_KEY" in st.secrets:
            api_key = st.secrets["GEMINI_API_KEY"]
        if "GITHUB_TOKEN" in st.secrets:
            st.caption("GitHub 동기화 연결됨")
with top_mode:
    light = st.toggle("밝은 화면", value=not st.session_state.dark_mode)
    if light == st.session_state.dark_mode:
        st.session_state.dark_mode = not light
        st.rerun()
st.markdown("<div class='si-rule'></div>", unsafe_allow_html=True)

# ── 히어로: 오늘(또는 고른 날) 브리핑의 핵심 요약이 곧 첫 화면 ────────
n_keywords = len(st.session_state.keywords.get(DAILY_REPORT, []))
if view_entry:
    v_date = datetime.strptime(view_entry['date'], '%Y-%m-%d').date()
    articles = view_entry.get('articles', [])
    sections, report_html = _sections_of(view_entry)
    lead_html, rest = "", sections
    if sections:
        lead_html = _lead_html(''.join(sections[0]['body']).strip(), articles)
        rest = sections[1:]
    sources = Counter(re.sub(r'<[^>]+>', '', a.get('Source', '')).strip() or '기타' for a in articles)
    top = sources.most_common(5)
    top_max = top[0][1] if top else 1
    src_rows = "".join(
        f"<div class='si-src'><em>{_esc(name)}</em>"
        f"<i style='width:{max(6, round(cnt / top_max * 100))}%'></i><s>{cnt}</s></div>"
        for name, cnt in top
    )
    when = "오늘" if is_today_view else _ko_date(v_date)
    kicker_state = "" if is_today_view else " is-idle"
    kicker_text = f"{v_date.isoformat()} · " + ("오늘 브리핑" if is_today_view else "지난 브리핑")
    st.markdown(
        "<section class='si-hero'>"
        "<div>"
        f"<div class='si-kicker'><span class='si-dot{kicker_state}'></span>{kicker_text}</div>"
        f"<h1 class='si-h1'>{when}의 {_esc(view_entry.get('title', LEGACY_REPORT_TITLE))}</h1>"
        f"{lead_html}"
        "</div>"
        "<aside class='si-panel' aria-label='이번 브리핑 수치'>"
        f"<div class='si-panel-head'><span>{_ko_date(v_date)}</span><span>{len(rest)}개 장</span></div>"
        "<div class='si-stats'>"
        f"<div class='si-stat'><b>{len(articles)}</b><span>읽은 자료</span></div>"
        f"<div class='si-stat'><b>{sum(a.get('Type') == PAPER for a in articles)}</b><span>신규 논문</span></div>"
        f"<div class='si-stat'><b>{n_keywords}</b><span>수집 키워드</span></div>"
        "</div>"
        "<div class='si-src-title'>자료가 많은 출처</div>"
        f"{src_rows}"
        "</aside>"
        "</section>",
        unsafe_allow_html=True
    )
else:
    st.markdown(
        "<section class='si-hero'>"
        "<div>"
        f"<div class='si-kicker'><span class='si-dot is-idle'></span>{target_date_str} · 아직 만들기 전</div>"
        f"<h1 class='si-h1'>오늘의 {REPORT_TITLE}. <span class='si-q'>아직 만들어지지 않았습니다.</span></h1>"
        "<p class='si-lead-empty'>이전 보고서에 없던 SPIE 논문, 전문지, 뉴스를 찾아 패터닝 소재 기술을 정리합니다. 신규 논문이 있는 날에는 논문 브리핑이 포함됩니다. "
        "아래 버튼을 누르면 만들어지며, 보통 1~3분 걸립니다.</p>"
        "</div><div></div></section>",
        unsafe_allow_html=True
    )

# ── 리포트 생성 액션 ───────────────────────────────────
def _run_generation():
    status_box = st.status("브리핑을 만드는 중...", expanded=True)
    keywords = st.session_state.keywords[DAILY_REPORT]
    status_box.write(f"키워드 {len(keywords)}개로 새 뉴스·전문지·SPIE 논문을 찾는 중: {', '.join(keywords)}")
    try:
        items = collect_sources(keywords,
                                covered_titles(st.session_state.daily_history, target_date_str))
    except RuntimeError as e:
        status_box.update(label="자료 수집 실패", state="error")
        st.error(str(e))
        return
    if not items:
        status_box.update(label="이전 보고서 이후 새로 나온 자료가 없습니다.", state="complete")
        return
    status_box.write(f"AI 분석 중... (자료 {len(items)}건, 신규 논문 {sum(i['Type'] == PAPER for i in items)}건)")
    try:
        report = generate_report(api_key, items, keywords,
                                 recent_company_news(st.session_state.daily_history, target_date_str))
    except RuntimeError as e:
        status_box.update(label="AI 분석 실패", state="error")
        st.error(str(e))
    else:
        save_data = {'date': target_date_str, 'title': REPORT_TITLE, 'report': report,
                     'articles': without_abstracts(items)}
        status_box.write("GitHub에 저장 중...")
        save_daily_history(save_data)
        status_box.update(label="완료", state="complete")
        st.session_state.view_date = target_date_str
        st.rerun()

if st.session_state.get("history_sync_error"):
    st.warning(f"브리핑이 GitHub에 저장되지 않아 앱이 재시작되면 사라집니다. {st.session_state.history_sync_error}")
if not today_report:
    if not api_key:
        st.info("브리핑을 만들려면 오른쪽 위 API Key에 Gemini API Key를 먼저 넣어주세요.")
    if st.button("오늘 브리핑 만들기", type="primary", disabled=not bool(api_key)):
        _run_generation()

# ── 본문: 나머지 장(章) ─────────────────────────────────
if view_entry:
    articles = view_entry.get('articles', [])
    h_l, h_r1, h_r2 = st.columns([7, 1.4, 1.6], vertical_alignment="bottom")
    with h_l:
        st.markdown(
            "<div class='si-h2row'><h2 class='si-h2'>상세 분석</h2></div>",
            unsafe_allow_html=True
        )
    with h_r1:
        if st.button("새로 불러오기", use_container_width=True, key="reload_history"):
            # GitHub에서 최신 히스토리 강제 재로드
            st.session_state.daily_history = load_daily_history_from_source()
            st.rerun()
    with h_r2:
        if today_report and is_today_view:
            if st.button("브리핑 다시 만들기", use_container_width=True, disabled=not bool(api_key)):
                _run_generation()
        elif not is_today_view:
            if st.button("오늘 브리핑으로", use_container_width=True, key="back_today"):
                st.session_state.view_date = target_date_str
                st.session_state.scroll_top = True
                st.rerun()

    if rest:
        chapters = ""
        for i, sec in enumerate(rest, start=2):
            body_html = _with_citations(''.join(sec['body']).strip(), articles)
            # 장 제목이 h3이므로 본문 소제목은 한 단계 아래(h4)로 내린다
            body_html = re.sub(r'<(/?)h3>', r'<\1h4>', body_html)
            chapters += (
                "<article class='si-chapter'>"
                f"<div><div class='si-chapter-num'>{i:02d}</div><h3 class='si-chapter-title'>{_esc(_clean_title(sec['title']))}</h3></div>"
                f"<div class='si-body'>{body_html}</div>"
                "</article>"
            )
        st.markdown(chapters, unsafe_allow_html=True)
    elif not sections:
        st.markdown(f"<div class='si-body'>{_with_citations(report_html, articles)}</div>", unsafe_allow_html=True)

    refs_html = "".join(
        f"<a class='si-ref' href='{sanitize_url(a.get('Link', '#'))}' target='_blank' rel='noopener'>"
        f"<b>{n:02d}</b><div><span>{_esc(re.sub(r'<[^>]+>', '', a.get('Title', '')))}</span>"
        f"<em>{_esc(' · '.join(filter(None, [a.get('Type'), re.sub(r'<[^>]+>', '', a.get('Source', '')), a.get('Keyword') and f"키워드 {a['Keyword']}"])))}</em></div></a>"
        for n, a in enumerate(articles, start=1)
    )
    st.markdown(
        f"<details class='si-refs'><summary>참고 자료 {len(articles)}건</summary>"
        f"<div class='si-ref-grid'>{refs_html}</div></details>",
        unsafe_allow_html=True
    )

# ── 아카이브: 날짜 타일을 누르면 그날 브리핑이 위에 열린다 ─────────
if history:
    st.markdown(
        f"<div class='si-h2row'><h2 class='si-h2'>지난 {len(history)}일의 브리핑</h2></div>",
        unsafe_allow_html=True
    )
    with st.container(key="archive"):
        months = {}
        for entry in history:
            months.setdefault(entry['date'][:7], []).append(entry)
        for month_key, entries in months.items():
            y, m = month_key.split('-')
            st.markdown(f"<div class='si-month'>{y}년 {int(m)}월 · {len(entries)}건</div>", unsafe_allow_html=True)
            per_row = 8  # 모바일에서는 CSS로 4칸씩 접혀 줄이 고르게 떨어진다
            for row_start in range(0, len(entries), per_row):
                cols = st.columns(per_row)
                for col, entry in zip(cols, entries[row_start:row_start + per_row]):
                    d = datetime.strptime(entry['date'], '%Y-%m-%d').date()
                    selected = entry['date'] == st.session_state.view_date
                    label = f"{d.month}.{d.day:02d} {_WEEKDAYS[d.weekday()]}" + (" · 오늘" if entry['date'] == target_date_str else "")
                    key = ("dayon-" if selected else "day-") + entry['date']
                    if col.button(label, key=key, use_container_width=True):
                        st.session_state.view_date = entry['date']
                        st.session_state.scroll_top = True
                        st.rerun()

st.markdown(
    "<footer class='si-foot'><div>Semi Insight · 논문·전문지·뉴스를 Gemini로 요약한 사내용 브리핑입니다. 정확한 내용은 원문을 확인하세요.</div>"
    f"<span>{now_kst.strftime('%Y-%m-%d %H:%M')} KST</span></footer>",
    unsafe_allow_html=True
)

# 날짜를 바꾸면 화면 맨 위(히어로)로 올려 고른 날의 브리핑이 바로 보이게 한다.
if st.session_state.pop("scroll_top", False):
    import streamlit.components.v1 as components
    components.html(
        "<script>const d=window.parent.document;"
        "(d.querySelector('[data-testid=\"stMain\"]')||d.querySelector('[data-testid=\"stAppViewContainer\"]')||d.documentElement)"
        ".scrollTo({top:0,behavior:'instant'});window.parent.scrollTo(0,0);</script>",
        height=0,
    )

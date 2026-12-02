"""여러 화면이 같이 쓰는 Streamlit 도우미."""
import html
import re
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import streamlit as st

from tracker.db import make_engine, make_session_factory
from tracker.matcher import Matcher

WEEKDAYS = "월화수목금토일"


@st.cache_resource
def _session_factory():
    return make_session_factory(make_engine())


@contextmanager
def db():
    """with db() as s: ...  — 예외가 나면 롤백, 아니면 커밋."""
    s = _session_factory()()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def current_user() -> str:
    return st.session_state.get("user_name", "").strip()


def material_href(code: str) -> str:
    return f"material?code={quote(code)}"


def material_link(code: str, label: str | None = None) -> str:
    return f"<a class='mt-link' href='{material_href(code)}' target='_self'>{html.escape(label or code)}</a>"


def fmt_date(d) -> str:
    if not d:
        return "-"
    return f"{d:%Y-%m-%d} ({WEEKDAYS[d.weekday()]})"


def highlight(text: str, aliases: list[str]) -> str:
    """자재 표기 부분만 <mark>로 강조한 안전한 HTML."""
    m = Matcher([(0, a) for a in aliases])
    out, pos = [], 0
    for h in m.find(text):
        out.append(html.escape(text[pos:h.start]))
        out.append(f"<mark>{html.escape(text[h.start:h.end])}</mark>")
        pos = h.end
    out.append(html.escape(text[pos:]))
    return "".join(out)


def keyword_highlight(text: str, kw: str) -> str:
    if not kw.strip():
        return html.escape(text)
    parts = re.split(f"({re.escape(kw.strip())})", text, flags=re.IGNORECASE)
    return "".join(f"<mark>{html.escape(p)}</mark>" if i % 2 else html.escape(p) for i, p in enumerate(parts))


def download_button(doc, key: str):
    p = Path(doc.stored_path)
    if p.exists():
        st.download_button("원본 받기", data=p.read_bytes(), file_name=doc.filename, key=key,
                           width="stretch")
    else:
        st.caption("원본 파일 없음")


CSS = """
<style>
.block-container { max-width: 1280px; padding-top: 3.6rem; }
.mt-kicker { font-size: 13px; color: #8a8f98; letter-spacing: .02em; margin-bottom: 2px; }
.mt-title { font-size: 30px; font-weight: 700; letter-spacing: -0.02em; margin: 0 0 4px; }
.mt-sub { color: #8a8f98; margin-bottom: 18px; }
.mt-link { font-weight: 600; text-decoration: none; }
.mt-link:hover { text-decoration: underline; }
.mt-mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; color: #8a8f98; }
.mt-row { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 2fr) 70px 130px; gap: 10px;
          padding: 7px 4px; border-bottom: 1px solid rgba(128,128,128,.18); align-items: baseline; font-size: 14px; }
.mt-row.head { font-size: 12px; color: #8a8f98; border-bottom-width: 2px; }
.mt-row .r { text-align: right; }
.mt-name { color: #8a8f98; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.mt-stale { color: #b07a3c; }
.mt-month { font-weight: 700; font-size: 15px; margin: 22px 0 8px; padding-bottom: 4px;
            border-bottom: 2px solid rgba(128,128,128,.25); }
.mt-item { padding: 6px 0 6px 12px; border-left: 3px solid rgba(128,128,128,.25); margin: 6px 0; font-size: 14.5px; line-height: 1.6; }
.mt-item .loc { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: #8a8f98; display: block; }
.mt-item.new { border-left-color: #4f7cff; }
mark { background: rgba(255, 196, 0, .35); color: inherit; padding: 0 2px; border-radius: 3px; }
.mt-chip { display: inline-block; padding: 1px 8px; margin: 2px 4px 2px 0; border-radius: 999px; font-size: 12.5px;
           border: 1px solid rgba(128,128,128,.35); }
.mt-feed { padding: 8px 0; border-bottom: 1px solid rgba(128,128,128,.18); font-size: 14px; }
@media (max-width: 700px) {
  .mt-row { grid-template-columns: minmax(0,1fr) 60px 100px; }
  .mt-row .mt-name { display: none; }
}
</style>
"""


def page_header(kicker: str, title: str, sub: str = ""):
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        f"<div class='mt-kicker'>{html.escape(kicker)}</div><div class='mt-title'>{html.escape(title)}</div>"
        + (f"<div class='mt-sub'>{html.escape(sub)}</div>" if sub else ""),
        unsafe_allow_html=True,
    )

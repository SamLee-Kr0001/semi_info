"""보고서 자료 수집: 뉴스(Google News), 전문지(Google News site 검색), 학술 논문(Crossref·OpenAlex)."""

import concurrent.futures
import html
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

NEWS, TRADE, PAPER = "뉴스", "전문지", "논문"

# 보관 보고서(최대 30개)보다 긴 기간을 검색하면 오래전에 다룬 자료가 신규로 다시 잡힐 수 있다
NEWS_DAYS, TRADE_DAYS, PAPER_DAYS = 7, 30, 30
NEWS_LIMIT, TRADE_LIMIT, PAPER_LIMIT = 50, 25, 40
_PER_QUERY = 8
_ABSTRACT_CHARS = 1000

_KO = {"hl": "ko", "gl": "KR", "ceid": "KR:ko"}
_EN = {"hl": "en-US", "gl": "US", "ceid": "US:en"}

_TRADE_SITES = [
    "semiengineering.com", "semiconductor-digest.com", "cen.acs.org", "chemistryworld.com",
    "spie.org", "eetimes.com", "phys.org", "imec-int.com", "thelec.net", "thelec.kr",
]
_TRADE_QUERIES = ["photoresist", "EUV resist", "lithography materials", "area-selective deposition", "directed self-assembly"]

# 학술 검색은 단어 일부만 맞아도 결과에 넣으므로 패터닝 소재 관련 표현의 점수로 거른다
_RELEVANCE = [
    (3, r"photo-?resists?\b|\bphotoacid|\bEUV resist|\b(?:dry|oxide|amplified|inorganic|molecular|hybrid|tone|e-beam|beam|lithographic) resists?\b"),
    (2, r"lithograph|\bnanoimprint|\bhard-?masks?\b|area[- ]selective (?:atomic|deposition|ALD)|directed self-assembl"),
    (1, r"\bEUV\b|extreme[- ]ultraviolet|semiconductor|\bpattern(?:ing|ed)\b|line[- ]edge roughness|block copolymer"),
]
_MIN_RELEVANCE = 2

_NEWS_TOPIC = re.compile(
    r"레지스트|감광|노광|리소그래피|패터닝|포토마스크|펠리클|하드마스크|극자외선|나노임프린트"
    r"|photo-?resist|\bEUV\b|lithograph|photomask|pellicle|hard-?mask|nanoimprint|patterning|self-assembl|area[- ]selective",
    re.I,
)


def relevance(text):
    return sum(score for score, pattern in _RELEVANCE if re.search(pattern, text, re.I))


def _plain(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    return re.sub(r"\s+", " ", text).strip()


def _title_key(title):
    return re.sub(r"\W+", "", title).lower()


def _dedupe(items):
    seen, unique = set(), []
    for item in items:
        key = _title_key(item["Title"])
        if key and key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _google_news(query, days, edition, kind):
    for wait in (3, 8, 0):
        res = requests.get(
            "https://news.google.com/rss/search",
            params={"q": f"{query} when:{days}d", **edition},
            timeout=10,
        )
        if res.status_code != 429:
            break
        time.sleep(wait)
    res.raise_for_status()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    items = []
    for node in BeautifulSoup(res.content, "xml").find_all("item"):
        try:
            published = parsedate_to_datetime(node.pubDate.text)
        except (AttributeError, ValueError):
            continue
        if published < cutoff or not node.title or not node.link:
            continue
        if kind == NEWS and not _NEWS_TOPIC.search(node.title.text):
            continue
        items.append({
            "Type": kind,
            "Title": _plain(node.title.text),
            "Link": node.link.text.strip(),
            "Source": node.source.text.strip() if node.source else "Google News",
            "Date": published.strftime("%Y-%m-%d"),
        })
        if len(items) >= _PER_QUERY:
            break
    return items


def _paper(title, link, journal, date, abstract):
    return {
        "Type": PAPER, "Title": _plain(title), "Link": link, "Source": _plain(journal) or "학술지",
        "Date": date, "Abstract": _plain(abstract)[:_ABSTRACT_CHARS],
    }


def _crossref(query, since):
    time.sleep(1)  # 익명 요청은 동시 1건, 초당 1건 안팎만 허용된다
    res = requests.get(
        "https://api.crossref.org/works",
        params={
            "query.bibliographic": query,
            "filter": f"from-pub-date:{since},type:journal-article,type:proceedings-article",
            "select": "DOI,title,container-title,abstract,published",
            "rows": 20,
        },
        timeout=25,
    )
    res.raise_for_status()
    papers = []
    for w in res.json()["message"]["items"]:
        if not w.get("title"):
            continue
        parts = (w.get("published") or {}).get("date-parts", [[None]])[0]
        date = "-".join(f"{p:02d}" for p in parts if p)
        journal = (w.get("container-title") or [""])[0]
        papers.append(_paper(w["title"][0], f"https://doi.org/{w['DOI']}", journal, date, w.get("abstract")))
    return papers


def _openalex_abstract(index):
    words = sorted((pos, word) for word, positions in (index or {}).items() for pos in positions)
    return " ".join(word for _, word in words)


def _openalex(query, since):
    res = requests.get(
        "https://api.openalex.org/works",
        params={
            "search": query,
            "filter": f"from_publication_date:{since},type:article",
            "select": "doi,title,publication_date,primary_location,abstract_inverted_index",
            "per-page": 20,
        },
        timeout=25,
    )
    res.raise_for_status()
    papers = []
    for w in res.json()["results"]:
        if not w.get("title") or not w.get("doi"):
            continue
        journal = ((w.get("primary_location") or {}).get("source") or {}).get("display_name")
        papers.append(_paper(w["title"], w["doi"], journal, w["publication_date"],
                             _openalex_abstract(w.get("abstract_inverted_index"))))
    return papers


def _run(jobs, workers):
    """(이름, 함수, 인자) 작업을 병렬 실행한다. 일부 소스가 실패해도 나머지 자료로 진행한다."""
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [(name, pool.submit(fn, *args)) for name, fn, args in jobs]
        for name, future in futures:
            try:
                results.append(future.result())
            except Exception as e:
                logger.warning(f"수집 실패 [{name}]: {str(e)[:200]}")
    return results


def _interleave(groups):
    """검색어별 결과를 한 건씩 번갈아 뽑아 특정 검색어가 한도를 독차지하지 않게 한다."""
    longest = max(map(len, groups), default=0)
    return [g[i] for i in range(longest) for g in groups if i < len(g)]


def _select_papers(groups, seen):
    best = {}
    for paper in (p for g in groups for p in g):
        key = _title_key(paper["Title"])
        # 같은 논문이 두 DB에 있으면 초록이 있는 쪽을 남긴다
        if key and key not in seen and (key not in best or len(paper["Abstract"]) > len(best[key]["Abstract"])):
            best[key] = paper
    scored = [(relevance(f"{p['Title']} {p['Abstract']}"), p) for p in best.values()]
    scored = [(s, p) for s, p in scored if s >= _MIN_RELEVANCE]
    scored.sort(key=lambda x: (x[0], bool(x[1]["Abstract"]), x[1]["Date"]), reverse=True)
    return [p for _, p in scored[:PAPER_LIMIT]]


def covered_titles(history, today):
    """오늘 이전 보고서들이 이미 다룬 자료. 오늘 보고서는 다시 만들 수 있으므로 제외한다."""
    return {_title_key(a["Title"]) for h in history if h["date"] != today for a in h.get("articles", [])}


def collect_sources(keywords, seen=frozenset()):
    """이전 보고서에서 다루지 않은(seen에 없는) 자료를 논문 → 전문지 → 뉴스 순서로 모은다.
    논문에는 요약에 쓸 Abstract가 들어 있다."""
    since = (datetime.now(timezone.utc) - timedelta(days=PAPER_DAYS)).strftime("%Y-%m-%d")
    english = [k for k in keywords if k.isascii()] or ["photoresist"]
    sites = " OR ".join(f"site:{s}" for s in _TRADE_SITES)

    news_jobs = [(f"뉴스 {k}", _google_news, (k, NEWS_DAYS, ed, NEWS)) for k in keywords for ed in (_KO, _EN)]
    trade_jobs = [(f"전문지 {q}", _google_news, (f"{q} ({sites})", TRADE_DAYS, _EN, TRADE)) for q in _TRADE_QUERIES]
    crossref_jobs = [(f"Crossref {k}", _crossref, (k, since)) for k in english]
    openalex_jobs = [(f"OpenAlex {k}", _openalex, (k, since)) for k in english]

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        google_future = pool.submit(_run, trade_jobs + news_jobs, 3)
        crossref_future = pool.submit(_run, crossref_jobs, 1)
        openalex_future = pool.submit(_run, openalex_jobs, 3)
        google = google_future.result()
        paper_groups = crossref_future.result() + openalex_future.result()

    if not google and not paper_groups:
        raise RuntimeError("모든 자료 검색에 실패했습니다. 잠시 후 다시 시도해주세요.")
    google = [[a for a in g if _title_key(a["Title"]) not in seen] for g in google]
    papers = _select_papers(paper_groups, seen)
    trade = _dedupe(_interleave([g for g in google if g and g[0]["Type"] == TRADE]))[:TRADE_LIMIT]
    news = _dedupe(_interleave([g for g in google if g and g[0]["Type"] == NEWS]))[:NEWS_LIMIT]
    result = _dedupe(papers + trade + news)
    logger.info(f"신규 자료 수집 완료: {len(result)}건 (논문 {len(papers)} · 전문지 {len(trade)} · 뉴스 {len(news)})")
    return result


def without_abstracts(items):
    """보관용 목록. 초록까지 저장하면 daily_history.json이 GitHub 1MB 한도를 넘는다."""
    return [{k: v for k, v in item.items() if k != "Abstract"} for item in items]

"""보고서 자료 수집: 뉴스(Google News), 전문지(Google News site 검색), SPIE 논문(Crossref)."""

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
NEWS_LIMIT, TRADE_LIMIT, PAPER_LIMIT = 50, 25, 20
_PER_QUERY = 8
_TRADE_GROUP = 3  # 전문지는 기사가 적어 키워드 몇 개를 한 번에 검색한다
_ABSTRACT_CHARS = 1000

_KO = {"hl": "ko", "gl": "KR", "ceid": "KR:ko"}
_EN = {"hl": "en-US", "gl": "US", "ceid": "US:en"}

_TRADE_SITES = [
    "semiengineering.com", "semiconductor-digest.com", "cen.acs.org", "chemistryworld.com",
    "eetimes.com", "phys.org", "imec-int.com", "thelec.net", "thelec.kr",
]
_SPIE_DOI_PREFIX = "10.1117"
_JM3_ISSN = "2708-8340"  # SPIE의 패터닝 전문 저널(Journal of Micro/Nanopatterning, Materials, and Metrology)

# 논문 검색은 단어 일부만 맞아도 결과에 넣으므로 패터닝 소재 관련 표현의 점수로 거른다
_RELEVANCE = [
    (3, r"photo-?resists?\b|\bphotoacid|\bEUV resist|\b(?:dry|oxide|amplified|inorganic|molecular|hybrid|tone|e-beam|beam|lithographic) resists?\b"),
    (2, r"lithograph|\bnanoimprint|\bhard-?masks?\b|area[- ]selective (?:atomic|deposition|ALD)|directed self-assembl"),
    (1, r"\bEUV\b|extreme[- ]ultraviolet|semiconductor|\bpattern(?:ing|ed)\b|line[- ]edge roughness|block copolymer"),
]
_MIN_RELEVANCE = 3      # 광학 전반을 다루는 SPIE 학회 논문
_MIN_RELEVANCE_JM3 = 2  # 패터닝 전문 저널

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


def _has_keyword(keyword, text):
    """입력 키워드의 단어가 모두 들어 있는지. '패터닝 소재'는 두 단어가 다 있어야 한다."""
    text = text.lower()
    return all(word in text for word in keyword.lower().split())


def _fits_keywords(title, keywords):
    """구글은 본문만 스친 기사도 돌려주므로 제목으로 거른다. 입력 키워드가 제목에 있으면 주제와 상관없이 남기고,
    패터닝 관련 키워드로 찾은 기사는 제목에 다른 패터닝 용어가 있어도 남긴다."""
    if any(_has_keyword(k, title) for k in keywords):
        return True
    on_topic = any(_NEWS_TOPIC.search(k) or "resist" in k.lower() for k in keywords)
    return on_topic and bool(_NEWS_TOPIC.search(title))


def _dedupe(items):
    seen, unique = set(), []
    for item in items:
        key = _title_key(item["Title"])
        if key and key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _google_news(query, days, edition, kind, seen, keywords):
    """keywords는 이 검색에 쓴 입력 키워드. 하나일 때는 어떤 키워드로 찾았는지 기록한다."""
    for wait in (2, 5, 0):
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
        title = _plain(node.title.text)
        if _title_key(title) in seen:
            continue
        if not _fits_keywords(title, keywords):
            continue
        items.append({
            "Type": kind,
            "Title": title,
            "Link": node.link.text.strip(),
            "Source": node.source.text.strip() if node.source else "Google News",
            "Date": published.strftime("%Y-%m-%d"),
            **({"Keyword": keywords[0]} if len(keywords) == 1 else {}),
        })
        if len(items) >= _PER_QUERY:
            break
    return items


def _days_ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")


def _spie_papers(since, keyword=None):
    """SPIE 논문을 키워드로 찾는다. 키워드가 없으면 JM3의 새 논문을 모두 가져온다.
    검색어가 길면 일치 조건이 엄격해져 결과가 없으므로 키워드를 합치지 않는다. since는 DOI 등록일 기준."""
    scope = f"prefix:{_SPIE_DOI_PREFIX}" if keyword else f"issn:{_JM3_ISSN}"
    res = requests.get(
        "https://api.crossref.org/works",
        params={
            **({"query.bibliographic": keyword} if keyword else {}),
            # 예전 논문의 DOI가 새로 등록되는 경우가 있어 발표일도 최근 반년으로 제한한다
            "filter": f"{scope},from-created-date:{since},from-pub-date:{_days_ago(180)}",
            "select": "DOI,title,container-title,abstract,published",
            "rows": 30 if keyword else 100,
        },
        timeout=20,
    )
    res.raise_for_status()
    papers = []
    for w in res.json()["message"]["items"]:
        if not w.get("title"):
            continue
        parts = (w.get("published") or {}).get("date-parts", [[None]])[0]
        papers.append({
            "Type": PAPER,
            "Title": _plain(w["title"][0]),
            "Link": f"https://doi.org/{w['DOI']}",
            "Source": f"SPIE · {_plain((w.get('container-title') or ['논문'])[0])}",
            "Date": "-".join(f"{p:02d}" for p in parts if p),
            "Abstract": _plain(w.get("abstract"))[:_ABSTRACT_CHARS],
        })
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


def _select_papers(papers, keywords, seen):
    scored = []
    for paper in papers:
        text = f"{paper['Title']} {paper['Abstract']}"
        score = relevance(text)
        if _title_key(paper["Title"]) not in seen and (
            score >= (_MIN_RELEVANCE_JM3 if "/1.jmm." in paper["Link"].lower() else _MIN_RELEVANCE) or any(_has_keyword(k, paper["Title"]) for k in keywords)
        ):
            scored.append((score, paper["Date"], paper))
    scored.sort(key=lambda x: x[:2], reverse=True)
    return [paper for *_, paper in scored[:PAPER_LIMIT]]


def covered_titles(history, today):
    """오늘 이전 보고서들이 이미 다룬 자료. 오늘 보고서는 다시 만들 수 있으므로 제외한다."""
    return {_title_key(a["Title"]) for h in history if h["date"] != today for a in h.get("articles", [])}


def collect_sources(keywords, seen=frozenset()):
    """이전 보고서에서 다루지 않은(seen에 없는) 자료를 논문 → 전문지 → 뉴스 순서로 모은다.
    논문에는 요약에 쓸 Abstract가 들어 있다."""
    since = _days_ago(PAPER_DAYS)
    english = [k for k in keywords if k.isascii()] or ["photoresist"]
    sites = " OR ".join(f"site:{s}" for s in _TRADE_SITES)

    news_jobs = [(f"뉴스 {k}", _google_news, (k, NEWS_DAYS, ed, NEWS, seen, [k])) for k in keywords for ed in (_KO, _EN)]
    trade_jobs = []
    for i in range(0, len(keywords), _TRADE_GROUP):
        group = keywords[i:i + _TRADE_GROUP]
        query = f"({' OR '.join(f'({k})' for k in group)}) ({sites})"
        trade_jobs.append((f"전문지 {', '.join(group)}", _google_news, (query, TRADE_DAYS, _EN, TRADE, seen, group)))

    paper_jobs = [("SPIE JM3", _spie_papers, (since,))]
    paper_jobs += [(f"SPIE {k}", _spie_papers, (since, k)) for k in english]

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        google_future = pool.submit(_run, trade_jobs + news_jobs, 5)
        paper_future = pool.submit(_run, paper_jobs, 1)  # Crossref 익명 요청은 동시 1건만 허용된다
        google, paper_groups = google_future.result(), paper_future.result()

    if not google and not paper_groups:
        raise RuntimeError("모든 자료 검색에 실패했습니다. 잠시 후 다시 시도해주세요.")
    found = _dedupe([p for g in paper_groups for p in g])
    covered = sum(_title_key(p["Title"]) in seen for p in found)
    papers = _select_papers(found, keywords, seen)
    logger.info(f"SPIE 검색 {len(found)}건 → 이미 다룸 {covered}건, 신규 관련 논문 {len(papers)}건")
    trade = _dedupe(_interleave([g for g in google if g and g[0]["Type"] == TRADE]))[:TRADE_LIMIT]
    news = _dedupe(_interleave([g for g in google if g and g[0]["Type"] == NEWS]))[:NEWS_LIMIT]
    result = _dedupe(papers + trade + news)
    logger.info(f"신규 자료 수집 완료: {len(result)}건 (논문 {len(papers)} · 전문지 {len(trade)} · 뉴스 {len(news)})")
    return result


def without_abstracts(items):
    """보관용 목록. 초록까지 저장하면 daily_history.json이 GitHub 1MB 한도를 넘는다."""
    return [{k: v for k, v in item.items() if k != "Abstract"} for item in items]

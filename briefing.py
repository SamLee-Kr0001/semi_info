"""app.py(수동 생성)와 generate_report.py(자동 생성)가 함께 쓰는 보고서 주제·양식·Gemini 호출."""

import logging
import re
import time

import requests

logger = logging.getLogger(__name__)

REPORT_TITLE = "반도체 패터닝 기술 브리핑"
LEGACY_REPORT_TITLE = "반도체 소재 브리핑"  # title 필드가 없던 시절의 보고서

DEFAULT_KEYWORDS = ["photoresist", "포토레지스트", "EUV lithography", "High-NA EUV"]

_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_FALLBACK_MODELS = ["gemini-flash-latest", "gemini-flash-lite-latest"]
_MAX_MODELS = 6

_PROMPT = """당신은 반도체 패터닝(리소그래피·포토레지스트) 기술 수석 애널리스트입니다.
아래 뉴스만 근거로, 패터닝 공정·소재 엔지니어와 기술 임원이 읽을 [{title}]을 작성하세요.

[관점] 모든 내용을 "패터닝 기술에 무엇이 달라지는가"로 해석합니다.
- 다룰 것: 노광(EUV·High-NA EUV·ArF·KrF), 멀티패터닝, 나노임프린트·DSA 등 대안 기술, 포토레지스트(CAR·금속산화물·건식), PAG·하부막·하드마스크, 현상·식각 전사, 마스크·펠리클, 해상도·감도·LER·결함.
- 다루지 않을 것: 일반 공급망·통상 정책·지자체 행사·주가·실적·인사. 패터닝 기술의 개발이나 양산 적용에 직접 영향을 주는 경우에만 그 영향 중심으로 한 문장 언급.
- 키워드만 겹치는 무관한 기사(ETF·옵션 시세, 스포츠, 광고성 글 등)는 무시하고 인용하지 않습니다.

[절대 금지]
- "오늘날 반도체 산업은", "최근 반도체 업계는", "글로벌 반도체 시장은", "급변하는 가운데"처럼 산업 전체를 막연히 요약하는 상투적 문장. 모든 섹션의 모든 문장에 적용되며, 문장은 구체적 기업명·기술명·숫자·사건으로 시작합니다.
- 기사 제목 나열이나 번역. 뉴스에 없는 수치·사양·일정의 추측.

[작성 원칙]
1) 두괄식: 각 섹션 첫 문장에 결론, 이어서 근거.
2) 기술 용어는 정확하게, 문장은 간결하게.
3) 모든 주장에 뉴스 번호를 인용하되 반드시 [1][2]처럼 번호마다 대괄호를 따로 씁니다. [1, 2] 형식 금지.
4) 해당하는 뉴스가 없는 섹션은 지어내지 말고 "관련 신규 보도 없음." 한 줄만 씁니다.

[뉴스 데이터]
{news}

[보고서 양식 - Markdown. 아래 다섯 개의 ## 제목을 순서와 표기 그대로 사용하고, 제목 앞뒤에 다른 글을 쓰지 않습니다]
## 핵심 요약
패터닝 기술 관점에서 가장 중요한 판단 3~4문장. 목록 없이 한 문단.

## 노광 기술
노광 장비·광원·멀티패터닝·대안 기술의 변화. 이슈가 둘 이상이면 ### 소제목으로 구분.

## 포토레지스트·패터닝 소재
레지스트와 주변 소재(PAG·하부막·하드마스크·현상액·마스크·펠리클)의 변화. 이슈가 둘 이상이면 ### 소제목으로 구분.

## 공정 적용과 양산
노드·제품별 적용 현황, 해상도·감도·결함·수율 과제, 식각 전사 등 공정 통합 이슈.

## 기술 시사점
패터닝 로드맵에 주는 의미와 앞으로 확인할 관전 포인트.
"""


def build_prompt(news_data):
    news = "\n".join(
        f"[{i}] {re.sub(r'<[^>]+>', '', item['Title'])} (출처: {item['Source']})"
        for i, item in enumerate(news_data, start=1)
    )
    return _PROMPT.format(title=REPORT_TITLE, news=news)


def rank_models(names):
    """텍스트 생성용 Gemini만 남겨 flash → flash-lite → pro, 정식판 → 미리보기, 최신 버전 순으로 정렬.
    tts·image·live 같은 특수 모델은 generateContent를 지원한다고 표시돼도 텍스트 요청에 400을 반환한다."""
    ranked = []
    for name in names:
        m = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-(flash-lite|flash|pro)(-\d{3})?(-preview(?:-[\d-]+)?)?", name)
        if m:
            tier = ("flash", "flash-lite", "pro").index(m.group(2))
            ranked.append((tier, bool(m.group(4)), -float(m.group(1)), name))
    return [r[-1] for r in sorted(ranked)]


def _candidate_models(headers):
    try:
        res = requests.get(f"{_API_BASE}/models", params={"pageSize": 1000}, headers=headers, timeout=10)
        res.raise_for_status()
        models = rank_models(
            m["name"].removeprefix("models/")
            for m in res.json().get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
        )
    except Exception as e:
        logger.warning(f"모델 목록 조회 실패: {e}")
        models = []
    return models[:_MAX_MODELS] + _FALLBACK_MODELS


def _extract_report(payload):
    """(본문, 오류) 중 하나를 반환. 잘렸거나 양식이 없는 응답은 오류로 처리한다."""
    candidates = payload.get("candidates") or []
    if not candidates:
        return None, "candidates 없음"
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    reason = candidates[0].get("finishReason", "STOP")
    if reason != "STOP":
        return None, f"응답 중단 ({reason})"
    start = text.find("## ")
    if start < 0 or len(text) < 300:
        return None, f"양식에 맞지 않는 응답 ({len(text)} chars)"
    return text[start:], None


def generate_report(api_key, news_data):
    """패터닝 브리핑 Markdown을 생성한다. 모든 모델이 실패하면 RuntimeError."""
    headers = {"x-goog-api-key": api_key}
    contents = [{"parts": [{"text": build_prompt(news_data)}]}]
    last_error = "응답 없음"

    for model in _candidate_models(headers):
        config = {
            "temperature": 0.4,
            "maxOutputTokens": 8192,
            "thinkingConfig": {"thinkingBudget": 0},
        }
        for attempt in range(3):
            try:
                res = requests.post(
                    f"{_API_BASE}/models/{model}:generateContent",
                    headers=headers,
                    json={"contents": contents, "generationConfig": config},
                    timeout=120,
                )
                if res.status_code == 200:
                    text, error = _extract_report(res.json())
                    if text:
                        logger.info(f"리포트 생성 완료 [{model}] ({len(text)} chars)")
                        return text
                else:
                    error = f"{res.status_code} {res.text[:300]}"
            except (requests.RequestException, ValueError) as e:
                res, error = None, str(e)

            last_error = f"[{model}] {error}"
            logger.warning(f"Gemini 실패 {last_error}")
            status = res.status_code if res is not None else None
            if status == 400 and "thinkingConfig" in config:
                del config["thinkingConfig"]  # 사고 기능을 끌 수 없는 모델
            elif status in (429, 500, 503):
                time.sleep(2 ** (attempt + 1))
            elif status != 200:
                break

    raise RuntimeError(f"AI 리포트 생성 실패: {last_error}")

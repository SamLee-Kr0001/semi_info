"""app.py와 generate_report.py가 함께 쓰는 보고서 주제·양식·Gemini 호출."""

import logging
import queue
import re
import threading
import time

import requests

from sources import PAPER

logger = logging.getLogger(__name__)

REPORT_TITLE = "패터닝 소재 기술 브리핑"
LEGACY_REPORT_TITLE = "반도체 소재 브리핑"  # title 필드가 없던 시절의 보고서

DEFAULT_KEYWORDS = ["photoresist", "포토레지스트", "EUV lithography", "High-NA EUV"]

_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_FALLBACK_MODELS = ["gemini-flash-latest", "gemini-flash-lite-latest"]
_MAX_MODELS = 6
_TIMEOUT = 150      # 모델 하나의 응답 대기 한도(초)
_HEDGE_AFTER = 20   # 이 시간 안에 답이 없으면 다음 모델에도 함께 요청한다
_DEADLINE = 300     # 전체 작성 한도

_PROMPT = """당신은 포토레지스트를 비롯한 반도체 패터닝 소재를 연구하는 수석 화학자이자 기술 애널리스트입니다.
아래 자료만 근거로, 소재 연구원과 기술 임원이 매일 읽는 [{title}]을 작성하세요.
자료는 모두 이전 보고서에서 다루지 않은 신규 자료입니다. 분량은 자료의 양에 맞추고, 자료가 적은 날은 짧게 씁니다.

[관점] "패터닝 소재에 어떤 새 기술이 나왔고, 기술이 어디로 가고 있는가"에 답합니다.
- 다룰 것: 포토레지스트(CAR·금속산화물·건식·분자/하이브리드), PAG·수지·첨가제, 하부막·하드마스크, 현상·린스, DSA·선택적 증착(ASD), 나노임프린트 레지스트, 펠리클·마스크 소재. 화학 구조, 반응 메커니즘, 공정 조건, 해상도·감도·LER·식각 내성.
- 논문과 전문지의 기술 내용을 중심에 두고, 뉴스는 산업 적용을 보여주는 근거로 씁니다.
- 다루지 않을 것: 주가·실적·시장 규모 전망·인사·행사·통상 정책. 키워드만 겹치는 무관한 자료(바이오용 소프트 리소그래피, 천문 EUV, ETF 등)는 무시하고 인용하지 않습니다.

[근거와 해설의 구분 - 가장 중요]
- 자료 번호는 그 자료의 제목이나 초록에 실제로 적힌 내용에만 답니다.
- 수치·조성·성능은 초록에 적힌 값만 씁니다. 제목만 있는 자료에서 메커니즘이나 성능을 추정하지 않습니다.
- 자료에 없는 배경 설명이나 전망("~할 것으로 보인다" 포함)은 "해설:"로 시작하는 별도 문장으로 쓰고 번호를 달지 않습니다. 꼭 필요한 곳에만 짧게 씁니다.

[절대 금지]
- "오늘날 반도체 산업은", "최근 반도체 업계는", "급변하는 가운데"처럼 막연히 상황을 요약하는 상투적 문장. 모든 섹션에 적용되며, 문장은 구체적 물질명·기술명·기관명·숫자로 시작합니다.
- 제목 나열이나 번역, 섹션 간 같은 내용 반복.

[작성 원칙]
1) 두괄식: 각 섹션 첫 문장에 결론, 이어서 근거.
2) 화학·공정 용어는 정확하게, 문장은 간결하게. 첫 등장하는 약어는 풀어 씁니다. 배수 표현은 숫자로 옮깁니다(two orders of magnitude → 약 100배).
   - 학계에서 통용되는 한국어 용어만 씁니다: iodine=요오드, LCDU=국소 임계치수 균일도, moiety=작용기, swelling=팽윤, contrast=콘트라스트, developer=현상액.
   - acidity, kinetics 같은 일반 영어 단어는 한국어로 씁니다. 전문 용어인데 통용되는 번역이 확실하지 않으면 지어내지 말고 영어 원어를 그대로 씁니다. 한자는 쓰지 않습니다.
   - LaTeX나 $ 기호를 쓰지 않습니다. 화학식과 단위는 Sn4-Si6Ph12, 18 mJ/cm2처럼 일반 글자로 씁니다.
3) 인용은 반드시 [1][2]처럼 번호마다 대괄호를 따로 씁니다. [1, 2] 형식 금지.
4) 성능 비교에 도움이 될 때만 표를 하나 쓰되, 자료 번호 열을 포함해 5열 이하로 합니다.
5) 해당하는 자료가 없는 섹션은 지어내지 말고 "관련 신규 자료 없음." 한 줄만 씁니다.

[자료]
{sources}

[보고서 양식 - Markdown. 아래 ## 제목들과 핵심 요약의 ### 제목 두 개를 순서와 표기 그대로 사용하고, 제목 앞뒤에 다른 글을 쓰지 않습니다]
## 핵심 요약
### 산업계
기업의 개발·평가·양산·투자·협력 가운데 패터닝 소재와 관련된 가장 중요한 소식 1~3문장. 목록 없이 한 문단.
### 기술
새로 보고된 소재·화학·공정 기술 가운데 가장 중요한 내용 2~3문장. 목록 없이 한 문단.

## 신규 기술 동향
포토레지스트와 주변 패터닝 소재(하부막·하드마스크·현상액·DSA·ASD·펠리클 등) 기술이 어떤 방향으로 움직이는지 주제별 ### 소제목으로 서술. 여러 자료를 묶어 흐름을 보여주고, 개별 논문의 상세 내용은 신규 논문 섹션에 맡깁니다.

## 업체 동향
소재·장비·칩 기업별 개발, 평가, 양산 적용, 투자, 협력 소식. 문장은 기업명으로 시작합니다. 여러 기업의 공동 발표는 한 항목으로 묶어 한 번만 쓰고, 뉴스·전문지에 나온 패터닝 소재 관련 기업 소식을 빠짐없이 다룹니다.
{paper_section}
## 기술 시사점
오늘 자료가 연구개발에 주는 의미와 앞으로 확인할 관전 포인트.
"""

_REQUIRED_HEADINGS = ("## 핵심 요약", "### 산업계", "### 기술", "## 신규 기술 동향", "## 업체 동향", "## 기술 시사점")
_ALLOWED_SECTIONS = {h for h in _REQUIRED_HEADINGS if h.startswith("## ")} | {"## 신규 논문"}

# 신규 논문이 있는 날에만 양식에 들어간다
_PAPER_SECTION = """
## 신규 논문
패터닝 소재와 관련된 논문을 중요한 순서로 다룹니다. 10편 이하면 빠짐없이, 그보다 많으면 비슷한 주제끼리 묶습니다. 논문(또는 묶음)마다 ### 소제목을 두고 무엇을 만들거나 밝혔는지, 작동 원리, 보고된 성능, 남은 한계를 자료에 있는 범위에서 줄글로 서술합니다. 자료에 없는 항목은 언급하지 않고 넘어갑니다.
"""


def _source_line(i, item):
    line = f"[{i}] ({item['Type']}, {item['Source']}, {item['Date']}) {item['Title']}"
    return f"{line}\n    초록: {item['Abstract']}" if item.get("Abstract") else line


def build_prompt(items):
    sources = "\n".join(_source_line(i, item) for i, item in enumerate(items, start=1))
    has_papers = any(item["Type"] == PAPER for item in items)
    return _PROMPT.format(
        title=REPORT_TITLE, sources=sources, paper_section=_PAPER_SECTION if has_papers else ""
    )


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
    lines = {line.strip() for line in text.splitlines()}
    missing = [h for h in _REQUIRED_HEADINGS if h not in lines]
    if missing:
        return None, f"양식 누락: {', '.join(missing)}"
    sections = re.split(r"(?m)^(?=## )", text[start:])
    kept = [sec for sec in sections if sec.split("\n", 1)[0].strip() in _ALLOWED_SECTIONS]
    return "".join(kept).strip(), None


def _call_model(headers, model, contents, no_thinking_control):
    """한 번 호출해 (본문, 오류, 재시도 가능 여부)를 반환한다."""
    config = {"temperature": 0.4, "maxOutputTokens": 8192}
    if model not in no_thinking_control:
        config["thinkingConfig"] = {"thinkingBudget": 0}
    try:
        res = requests.post(
            f"{_API_BASE}/models/{model}:generateContent",
            headers=headers,
            json={"contents": contents, "generationConfig": config},
            timeout=_TIMEOUT,
        )
        if res.status_code == 200:
            text, error = _extract_report(res.json())
            return text, error, True
    except (requests.RequestException, ValueError) as e:
        return None, str(e), False
    error = f"{res.status_code} {res.text[:300]}"
    if res.status_code == 400 and model not in no_thinking_control:
        no_thinking_control.add(model)  # 사고 기능을 끌 수 없는 모델
        return None, error, True
    return None, error, res.status_code in (429, 500, 503)


def generate_report(api_key, items):
    """패터닝 소재 브리핑 Markdown을 생성한다. 모든 모델이 실패하면 RuntimeError.

    최신 모델은 자주 과부하라 순서대로 기다리면 몇 분씩 걸린다. 실패하면 즉시, 답이 늦으면
    _HEDGE_AFTER초 뒤에 다음 모델에도 요청하고 가장 먼저 완성된 보고서를 쓴다."""
    headers = {"x-goog-api-key": api_key}
    contents = [{"parts": [{"text": build_prompt(items)}]}]
    waiting = list(dict.fromkeys(_candidate_models(headers)))
    no_thinking_control = set()
    results = queue.Queue()
    running = 0
    failures = 0
    last_error = "응답 없음"
    deadline = time.monotonic() + _DEADLINE

    def work(model):
        try:
            results.put((model, *_call_model(headers, model, contents, no_thinking_control)))
        except Exception as e:
            results.put((model, None, str(e), False))

    while (waiting or running) and time.monotonic() < deadline:
        if waiting:
            # 데몬 스레드라서 먼저 끝난 결과를 쓰고 나면 남은 요청을 기다리지 않는다
            threading.Thread(target=work, args=(waiting.pop(0),), daemon=True).start()
            running += 1
        wait = _HEDGE_AFTER if waiting else max(1, deadline - time.monotonic())
        try:
            model, text, error, retryable = results.get(timeout=wait)
        except queue.Empty:
            continue
        running -= 1
        if text:
            logger.info(f"리포트 생성 완료 [{model}] ({len(text)} chars)")
            return text
        last_error = f"[{model}] {error}"
        logger.warning(f"Gemini 실패 {last_error}")
        if retryable:
            waiting.append(model)
            failures += 1
            if failures % 4 == 0:
                time.sleep(5)  # 모두 과부하일 때 요청을 몰아치지 않는다

    raise RuntimeError(f"AI 리포트 생성 실패: {last_error}")

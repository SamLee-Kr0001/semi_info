---
name: frontend-page
description: Semi Insight(app.py, Streamlit) 화면을 새로 만들거나 고칠 때 쓰는 프론트엔드 규칙. 새 페이지·섹션·카드·버튼 추가, 레이아웃/색/폰트/반응형 수정, 다크·라이트 테마 작업, "화면 예쁘게", "UI 바꿔줘", "페이지 추가" 같은 요청에 사용한다. Use when building or restyling any page, section or component of this Streamlit app.
---

# Frontend Page — Semi Insight 화면 규칙

이 저장소의 화면은 `app.py` 하나에 있는 Streamlit 앱이다. 스타일은 Streamlit 기본 테마가 아니라
`app.py`의 `_CSS` 문자열을 `_inject_css()`로 주입해서 만든다. 새 화면도 이 체계 안에서 만든다.

## 1. 작업 전에 읽을 곳

- `app.py`의 `get_theme()`: 다크/라이트 색 토큰 (키: `bg, surface, surface2, line, line2, text, text2, muted, accent, accent_ink, accent_soft, shadow`)
- `app.py`의 `_FONT`, `_CSS`, `_inject_css()`: 폰트 로드, CSS 변수, 컴포넌트 클래스
- 이미 있는 `si-` 클래스(`si-hero`, `si-panel`, `si-stats`, `si-chapter`, `si-body`, `si-refs`, `si-foot` 등)를 먼저 찾아서 재사용한다. 새 클래스는 그다음이다.

## 2. 디자인 원칙 (lunar-grey-bronze)

- **색:** 인터페이스의 90% 이상은 무채색이다. 포인트 색은 브론즈 `--accent` 하나뿐이다. 두 번째 브랜드 색, 그라데이션 배경, 네온은 쓰지 않는다.
- **색 값:** CSS에 hex를 직접 쓰지 않는다. 항상 `var(--ink)`, `var(--muted)`, `var(--accent)` 같은 변수를 쓴다. 새 색이 정말 필요하면 `get_theme()`의 **다크와 라이트 양쪽**에 같은 키를 추가한다.
- **폰트:**
  - 본문·제목: `var(--f-text)` (Manrope + Pretendard)
  - 날짜·수치·메타 정보: `var(--f-mono)` (JetBrains Mono, 13px/500, `--muted`)
- **제목:** 큰 제목은 `font-weight: 600`, 음수 자간(`-0.02em` ~ `-0.04em`), `clamp()`로 크기를 정한다.
- **한글:** 제목과 본문에는 `word-break: keep-all`을 넣는다. 본문 폭은 `max-width: 62ch ~ 68ch`로 제한한다.
- **모서리:** `--r-lg`(20px, 패널), `--r-md`(12px, 타일·팝오버), `--r-sm`(8px, 입력창)만 쓴다.
- **구분:** 섹션은 1px `var(--line)` 선과 넉넉한 여백(72–96px)으로 나눈다. 그림자는 hover 때의 `var(--shadow)` 하나만 쓴다.
- **레이아웃:** 큰 섹션은 12열 그리드(`grid-template-columns: repeat(12, minmax(0,1fr)); column-gap: 24px`)로 짜고, 왼쪽은 제목, 오른쪽은 내용으로 나눈다.
- **모션:** `var(--ease)`, 0.18–0.9s 사이만 쓴다. 등장은 `si-enter`를 재사용한다. `prefers-reduced-motion` 규칙은 이미 있으니 지우지 않는다.
- **포커스:** 인터랙션 요소에는 `:focus-visible` 아웃라인(`--accent`)이 보여야 한다.

## 3. 구현 규칙 (Streamlit 함정)

1. **`_CSS` 안에 빈 줄을 넣지 않는다.** `_inject_css()`가 빈 줄을 지우긴 하지만, 별도로 `st.markdown("<style>…")`를 만들 때도 빈 줄이 있으면 Streamlit 마크다운이 스타일 블록을 끊어버린다.
2. **`_CSS` 안의 `{키}` 형식은 테마 값으로 치환된다.** 토큰 이름과 같은 `{bg}` 같은 문자열을 다른 용도로 쓰지 않는다.
3. **HTML 블록은 `st.markdown(html, unsafe_allow_html=True)`로 그린다.** 넣는 데이터(기사 제목, URL 등)는 반드시 `html.escape()` 처리한다.
4. **Streamlit 기본 스타일을 덮어쓸 때:** 제목 태그는 `.stMarkdown .si-xxx { … !important }` 형태로 써야 적용된다. 기존 `si-h1`/`si-h2`를 참고한다.
5. **Streamlit 위젯(버튼, 입력창)에 스타일을 줄 때:** 위젯에 `key=`를 주고 `.st-key-<key>` 선택자로 지정한다. 예시는 아카이브 날짜 타일(`st-key-day-*`)이다.
6. **반응형은 기존 `@media (max-width: 900px)`, `(max-width: 640px)` 블록에 추가한다.** 900px 이하에서는 12열 그리드를 한 열(`grid-column: 1 / -1`)로 접는다.
7. **새 클래스는 `si-` 접두사**를 붙이고, `_CSS` 안에서 관련 섹션 주석(`/* ── … ── */`) 아래에 둔다.
8. 데이터, 수집, AI 로직은 건드리지 않는다. 화면 작업은 렌더링 코드와 `_CSS` 범위에서 끝낸다.

## 4. 확인

작업이 끝나면 앱을 띄워 다크/라이트 두 모드와 데스크톱/모바일 폭에서 직접 확인한다.

```bash
cd /home/user/semi_info
pip install -q -r requirements.txt
streamlit run app.py --server.headless true --server.port 8501 &
```

```js
// node로 실행: 스크린샷 확인용 (Playwright는 사전 설치되어 있음)
// OUT은 세션 스크래치패드 디렉터리로 바꾼다 (저장소 안에 저장하지 않는다)
const OUT = process.env.OUT || "/tmp";
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  for (const [name, w] of [['desktop', 1440], ['mobile', 390]]) {
    const p = await b.newPage({ viewport: { width: w, height: 900 } });
    await p.goto('http://localhost:8501', { waitUntil: 'networkidle' });
    await p.waitForTimeout(4000);
    await p.screenshot({ path: `${OUT}/shot-${name}.png`, fullPage: true });
  }
  await b.close();
})();
```

체크리스트:
- [ ] 다크·라이트 양쪽에서 글자 대비가 충분하고, 하드코딩된 색이 없다
- [ ] 브론즈 외의 포인트 색, 그라데이션, 불필요한 그림자가 없다
- [ ] 900px / 640px 이하에서 겹침이나 가로 스크롤이 없다
- [ ] 한글 줄바꿈이 단어 중간에서 끊기지 않는다
- [ ] 수치와 날짜가 mono 폰트로 표시된다
- [ ] 끝나면 띄워 둔 streamlit 프로세스를 종료한다

## 참고

`apple.md`는 다른 회사 웹사이트의 디자인을 분석한 참고 문서다. 여백 리듬이나 절제된 UI 같은 원칙만 참고하고,
그 회사의 색, 폰트, 로고, 문구를 이 앱에 그대로 가져오지 않는다. 이 앱의 기준은 위 2장의 lunar-grey-bronze 체계다.

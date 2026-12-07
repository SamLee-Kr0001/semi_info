/** 회의에서 자주 쓰는 언어 (코드 → 한국어 이름) */
export const LANGUAGES = {
  ko: '한국어',
  en: '영어',
  ja: '일본어',
  zh: '중국어',
  es: '스페인어',
  fr: '프랑스어',
  de: '독일어',
  vi: '베트남어',
  th: '태국어',
  id: '인도네시아어',
  ru: '러시아어',
  pt: '포르투갈어',
  it: '이탈리아어',
  ar: '아랍어',
  hi: '힌디어',
};

export const languageName = (code) => (code ? LANGUAGES[code] ?? code.toUpperCase() : '감지 중');

"""파이프라인 단계 사이에서 주고받는 데이터 계약.

각 단계는 여기 정의된 모델만 입력/출력으로 사용한다. 필드를 추가하는 것은 괜찮지만
기존 필드의 의미나 이름을 바꾸면 모든 단계가 영향을 받으므로 피한다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Region = Literal["kr", "global"]
SourceKind = Literal["news", "blog", "official"]

# 차트·표 하단 출처 표기에 쓰는 데이터 제공처 이름
PROVIDER_NAMES = {"yahoo": "Yahoo Finance", "fred": "FRED", "treasury": "미 재무부", "ecos": "한국은행 ECOS", "sample": "샘플 데이터"}


# ---------------------------------------------------------------- 수집 / 분류


class Source(BaseModel):
    """config/sources.yaml 의 한 항목."""

    id: str
    name: str
    url: str
    region: Region
    kind: SourceKind = "news"
    lang: str = "ko"
    collector: str = "rss"


class Article(BaseModel):
    """수집한 기사 한 건. 원문 본문은 저장하지 않고 제목·요약·링크만 담는다."""

    source_id: str
    source_name: str
    region: Region
    kind: SourceKind
    lang: str
    title: str
    url: str
    summary: str = ""
    published: datetime | None = None


class ClassifiedArticle(BaseModel):
    article: Article
    topic: str
    importance: float = Field(ge=0.0, le=1.0)
    is_duplicate: bool = False


# ---------------------------------------------------------------- 시장 데이터


class SeriesSpec(BaseModel):
    """config/series.yaml 의 한 항목."""

    key: str
    label: str
    provider: str
    id: str
    unit: str = ""
    category: str = ""
    params: dict[str, str] = Field(default_factory=dict)


class Series(BaseModel):
    spec: SeriesSpec
    dates: list[date]
    values: list[float]

    @property
    def last(self) -> float | None:
        return self.values[-1] if self.values else None

    @property
    def prev(self) -> float | None:
        return self.values[-2] if len(self.values) >= 2 else None

    @property
    def last_date(self) -> date | None:
        return self.dates[-1] if self.dates else None

    @property
    def change(self) -> float | None:
        if self.last is None or self.prev is None:
            return None
        return self.last - self.prev

    @property
    def change_pct(self) -> float | None:
        if self.change is None or not self.prev:
            return None
        return self.change / self.prev * 100

    def last_days(self, days: int) -> "Series":
        """마지막 날짜 기준 최근 days 일(달력 기준) 구간."""
        if not self.dates:
            return self
        cutoff = self.dates[-1] - timedelta(days=days)
        pairs = [(d, v) for d, v in zip(self.dates, self.values) if d >= cutoff]
        return Series(spec=self.spec, dates=[d for d, _ in pairs], values=[v for _, v in pairs])


class Quote(BaseModel):
    """시리즈의 마지막 값과 전일 대비 변화. 본문 표와 '오늘 시장 한눈에' 상자에 쓴다."""

    key: str
    label: str
    unit: str
    category: str
    provider: str
    as_of: date
    last: float
    change: float | None = None
    change_pct: float | None = None


class MarketSnapshot(BaseModel):
    as_of: date
    series: dict[str, Series] = Field(default_factory=dict)
    errors: dict[str, str] = Field(default_factory=dict)

    def get(self, key: str) -> Series | None:
        return self.series.get(key)

    def quotes(self) -> dict[str, Quote]:
        out: dict[str, Quote] = {}
        for key, s in self.series.items():
            if s.last is None or s.last_date is None:
                continue
            out[key] = Quote(
                key=key, label=s.spec.label, unit=s.spec.unit, category=s.spec.category,
                provider=s.spec.provider, as_of=s.last_date, last=s.last,
                change=s.change, change_pct=s.change_pct,
            )
        return out


# ---------------------------------------------------------------- 차트


class ChartSpec(BaseModel):
    """settings.yaml 의 charts 항목."""

    key: str
    type: str
    title: str
    series: list[str]
    days: int = 90
    note: str = ""
    position: Literal["cover", "lead", "body"] = "body"  # cover 는 맨 위 대표 이미지. 나머지는 글쓴이가 고른 소제목 끝, 안 고르면 「지금 수치」 아래
    # 시장 데이터가 아닌 고정 숫자 차트(share_bar)만 쓴다: 항목 → 값(%), 출처 (예: 달러인덱스 구성 통화 비중)
    values: dict[str, float] = Field(default_factory=dict)
    source: str = ""


class Chart(BaseModel):
    key: str
    title: str
    path: Path
    alt_text: str
    source_note: str
    position: Literal["cover", "lead", "body"] = "body"
    url: str | None = None  # 공개 주소에 올렸으면 그 주소 (없으면 본문에 업로드 안내 상자)
    shared: bool = False  # 날짜와 상관없이 매번 같은 이미지(고정 썸네일). 공개 레포 shared/ 에 한 번만 올린다


# ---------------------------------------------------------------- 초안 (LLM 출력 스키마)


class PostSection(BaseModel):
    heading: str = Field(description="소제목. 독자가 궁금해할 질문형 (예: \"연준은 왜 또 금리를 올렸을까?\"). "
                                     "\"해외 시장\", \"이슈 1\" 같은 이름표는 쓰지 않는다.")
    paragraphs: list[str] = Field(description="문단 3~5개. 문단마다 2~3문장.")
    charts: list[str] = Field(default_factory=list, description="이 소제목 끝에 넣을 자동 차트 키. 프롬프트의 「본문에 자동으로 "
                                                                "들어가는 요소」에 있는 키만 쓴다. 없으면 [].")
    reference_urls: list[str] = Field(default_factory=list,
                                      description="이 소제목에서 참고한 기사 URL. 입력으로 받은 URL만 그대로 쓴다. 없으면 [].")


class WatchPoint(BaseModel):
    item: str = Field(description="앞으로 확인할 일정·지표 이름 (짧게).")
    why: str = Field(description="왜 보는지 1~2문장.")


class PostContent(BaseModel):
    """글쓴이(Writer)가 만들어야 하는 시황 글 본문. 레이아웃은 templates/ 가 담당한다.

    필드 순서가 곧 LLM 이 쓰는 순서이므로, 글의 흐름대로 둔다. 경제 공부 글(GuidePost)과 같은 형식이다 (2026-12-10).
    흐름: 인사 도입 → 질문형 소제목(문단 + 차트) → 지금 수치(표) → 앞으로 확인할 일정 → 마치며 → 키워드 줄
    """

    title: str = Field(description="글 제목. 작성 요청에 적힌 형식(질문 한 줄 | 날짜 연재 머리말)을 그대로 따른다.")
    lead: list[str] = Field(description="도입 문단 2개. 첫 문단은 인사와 밤사이 핵심 흐름, 둘째 문단은 가장 눈에 띄는 숫자와 독자의 질문.")
    sections: list[PostSection] = Field(description="본문 소제목 5~6개. 미국 시장 → 금리·달러 → 국내 시장 → 이슈 → 오늘 국내 증시에서 볼 것.")
    now_comment: str = Field(description="'지금 수치로 보면?' 표 아래 2~3문장. 눈에 띄는 숫자 두세 개가 어떻게 이어지는지.")
    watch_points: list[WatchPoint] = Field(description="앞으로 확인할 일정·지표 3~4개.")
    closing: str = Field(description="'마치며' 소제목 아래 맺음 문단 3~5문장. 제목의 질문에 답하는 핵심 → 어제 숫자의 특징 → 독자 돈에 주는 영향 "
                                     "예시 → '읽어 주셔서 감사합니다.' 순서. '마음에 걸립니다' 같은 걱정 문장, '가장 먼저 보려고 합니다' 같은 문장은 쓰지 않는다.")
    tags: list[str] = Field(description="네이버 블로그 태그 5~10개. 띄어쓰기 없는 짧은 단어.")
    keywords: list[str] = Field(default_factory=list,
                                description="글 맨 끝 키워드 줄에 넣을 검색어 5~8개. 사람들이 검색창에 칠 법한 말 (띄어쓰기 가능).")


class Draft(BaseModel):
    kind: Literal["daily"] = "daily"
    date: date
    content: PostContent
    charts: list[Chart] = Field(default_factory=list)
    quotes: dict[str, Quote] = Field(default_factory=dict)
    references: list[Article] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- 경제 공부 글 (오래 읽히는 개념 설명)


class GuideTopic(BaseModel):
    """config/guides.yaml 의 한 항목."""

    id: str
    keyword: str            # 검색 키워드이자 대표 이미지의 큰 글자 (예: 장단기 금리차)
    subtitle: str           # 대표 이미지 아래 줄 (예: 금리 역전은 왜 경기침체 신호일까)
    angle: str              # 글에서 꼭 다룰 내용
    series: list[str] = Field(default_factory=list)   # 본문에 '지금 수치'로 넣을 시리즈
    charts: list[ChartSpec] = Field(default_factory=list)


class GuideTable(BaseModel):
    """소제목 아래 간단한 비교표 (2~3열). 개념 비교용이며 시장 수치를 넣지 않는다."""

    columns: list[str] = Field(description="열 이름 2~3개. 예: [\"구분\", \"뜻\", \"시장에 주는 영향\"]")
    rows: list[list[str]] = Field(description="2~5줄. 줄마다 columns 개수만큼 짧은 칸 (칸마다 25자 안팎).")


class DiagramBox(BaseModel):
    label: str = Field(description="상자 큰 글씨. 12자 안팎 (예: \"미국 금리 상승\").")
    note: str = Field(default="", description="상자 작은 글씨. 16자 안팎 (예: \"달러 빚 갚기가 무거워짐\"). 없으면 빈 문자열.")


class GuideDiagram(BaseModel):
    """글에서 말로 설명한 원인 → 결과 흐름을 상자와 화살표 그림으로 그린다 (그림은 코드가 그린다)."""

    title: str = Field(description="그림 제목 20자 안팎 (예: \"달러 강세가 퍼지는 길\").")
    subtitle: str = Field(default="", description="제목 아래 줄. 제목으로 충분하면 빈 문자열. 괄호 단서(\"늘 그런 것은 아님\")나 \"~을 나타냄\" 같은 명사형 끝맺음은 쓰지 않는다.")
    chain: list[DiagramBox] = Field(description="왼쪽에서 오른쪽으로 이어지는 원인 → 결과 상자 2~4개. 마지막 상자가 강조된다.")
    branches: list[DiagramBox] = Field(default_factory=list, description="chain 마지막 상자에서 갈라지는 결과 0~3개.")


class GuideSection(BaseModel):
    heading: str = Field(description="소제목. 독자가 검색창에 칠 법한 질문형 (예: \"~란?\", \"~하면 어떻게 될까?\").")
    paragraphs: list[str] = Field(description="문단 3~5개. 문단마다 2~3문장.")
    table: GuideTable | None = Field(default=None, description="이 소제목 내용을 정리하는 간단한 표. 표가 어울리지 않으면 null.")
    charts: list[str] = Field(default_factory=list, description="이 소제목 끝(표 아래)에 넣을 자동 차트 키. 프롬프트의 「본문에 자동으로 들어가는 요소」에 있는 키만 쓴다. 없으면 [].")
    diagram: GuideDiagram | None = Field(default=None, description="이 소제목에서 말로 설명한 원인 → 결과 흐름 그림. 글 전체에서 1개, 어울리지 않으면 null.")


class GuideMyth(BaseModel):
    myth: str = Field(description="사람들이 흔히 하는 오해 한 문장 (예: \"환율이 오르면 무조건 주가가 빠진다\").")
    fact: str = Field(description="실제로는 어떤지 2~3문장.")


class GuidePost(BaseModel):
    """경제 공부 글 본문. 필드 순서가 곧 LLM 이 쓰는 순서다.

    흐름: 인사 도입 → 질문형 소제목(문단 + 간단한 표 + 차트·개념도) → 지금 수치 → 흔히 하는 오해 → 마치며 → 키워드 줄
    """

    title: str = Field(description="'키워드 정리｜질문형 부제' 형식 (40자 안팎).")
    lead: list[str] = Field(description="도입 문단 2개. 독자가 왜 이 글을 찾았을지 짚고, 글에서 무엇을 다루는지와 "
                                        "마지막에 흔히 하는 오해까지 정리한다는 것을 말한다.")
    sections: list[GuideSection] = Field(description="본문 소제목 5~6개. 첫 소제목은 뜻을 설명하는 \"~란?\".")
    now_comment: str = Field(description="'지금 수치' 데이터를 근거로 현재 상황을 해석하는 3~4문장.")
    myths: list[GuideMyth] = Field(description="흔히 하는 오해 3~4개.")
    closing: str = Field(description="'마치며' 소제목 아래 맺음 문단 4~6문장. 본문 핵심 한두 문장 → 지금 수치의 특징 → 독자 돈에 주는 영향 예시 → '읽어 주셔서 감사합니다.' 순서. 다음 글 예고·교훈·방법 안내·'마음에 걸립니다' 같은 걱정 문장은 쓰지 않는다.")
    tags: list[str] = Field(description="네이버 블로그 태그 5~10개. 띄어쓰기 없는 짧은 단어.")
    keywords: list[str] = Field(description="글 맨 끝 키워드 줄에 넣을 검색어 5~8개 (띄어쓰기 가능).")


class NowRow(BaseModel):
    """경제 공부 글의 '지금 수치' 한 줄. 수집한 데이터에서 계산한 문자열."""

    key: str
    label: str
    as_of: str
    value: str
    year_ago: str
    range: str
    low_on: str = ""    # 최근 5년 최저·최고였던 날 (글쓴이 프롬프트에만 쓴다)
    high_on: str = ""


class GuideDraft(BaseModel):
    kind: Literal["guide"] = "guide"
    date: date
    topic: GuideTopic
    content: GuidePost
    charts: list[Chart] = Field(default_factory=list)
    now_rows: list[NowRow] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class RenderedPost(BaseModel):
    draft: Draft | GuideDraft
    html: str                 # 네이버 블로그 붙여넣기용 naver.html (브라우저로 열어 전체 복사). 메일 본문도 이것
    output_dir: Path


class SentenceFix(BaseModel):
    """말투 검사에 걸린 문장 하나를 고친 결과."""

    number: int = Field(description="고칠 문장 목록의 번호 (1부터)")
    text: str = Field(description="고쳐 쓴 문장")


class StyleFixes(BaseModel):
    """말투 고쳐 쓰기 단계의 출력 (write/polish.py)."""

    fixes: list[SentenceFix]

"""Draft 를 네이버 블로그용 HTML(naver.html)로 만든다.

브라우저로 열어 전체 복사해 스마트에디터에 붙여넣는다. 메일 본문도 이 HTML 에 안내 상자를 얹은 것이다.
이미지는 공개 주소에 올린 그림을 쓰고, 올리지 못했으면 [사진] 안내 줄을 넣는다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup, escape

from econblog.charts.diagram import diagram_key
from econblog.charts.study import josa
from econblog.config import Settings
from econblog.models import PROVIDER_NAMES, Article, Chart, Draft, GuideDraft, RenderedPost
from econblog.render.quotes import build_table


class RefLink(NamedTuple):
    url: str
    title: str
    source_name: str


def ref_link(a: Article) -> RefLink:
    """구글 뉴스 RSS 는 제목 끝에 ' - 언론사' 가 붙어 있다. 출처를 'Google 뉴스' 대신 실제 언론사로 표시한다."""
    if a.source_id.startswith("gnews") and " - " in a.title:
        title, publisher = a.title.rsplit(" - ", 1)
        if title.strip() and publisher.strip():
            return RefLink(a.url, title.strip(), publisher.strip())
    return RefLink(a.url, a.title, a.source_name)


def _cited_references(draft: Draft) -> list[RefLink]:
    """소제목에서 실제로 인용한 기사만 참고 자료로 남긴다 (등장 순서 유지)."""
    by_url = {a.url: a for a in draft.references}
    seen: list[RefLink] = []
    for sec in draft.content.sections:
        for url in sec.reference_urls:
            article = by_url.get(url)
            if article and (link := ref_link(article)) not in seen:
                seen.append(link)
    return seen


_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def rich(text: str) -> Markup:
    """LLM 문장의 **강조** 를 <strong> 으로 바꾼다. 나머지는 모두 이스케이프한다."""
    return Markup(_BOLD_RE.sub(lambda m: f"<strong>{m.group(1)}</strong>", str(escape(text))))


def plain(text: str) -> str:
    return text.replace("**", "")


def _env(settings: Settings) -> Environment:
    env = Environment(
        loader=FileSystemLoader(settings.templates_dir),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["rich"] = rich
    env.filters["plain"] = plain
    return env


def _render(template, draft: Draft | GuideDraft, out_dir: Path, common: dict) -> RenderedPost:
    html = template.render(**common).strip() + "\n"
    return RenderedPost(draft=draft, html=html, output_dir=out_dir)


def render_post(settings: Settings, draft: Draft, out_dir: Path) -> RenderedPost:
    template = _env(settings).get_template("post.html.j2")
    post = settings.post
    section_charts, now_charts = place_post_charts(draft)
    common = dict(
        draft=draft,
        c=draft.content,
        cover=next((ch for ch in draft.charts if ch.position == "cover"), None),
        section_charts=section_charts,
        body_charts=now_charts,
        global_table=build_table(draft.quotes, post.global_table),
        korea_table=build_table(draft.quotes, post.korea_table),
        references=_cited_references(draft),
    )
    return _render(template, draft, out_dir, common)


def render_guide(settings: Settings, draft: GuideDraft, out_dir: Path) -> RenderedPost:
    """경제 공부 글. 공통 부품은 시황 글과 같다 (templates/_blog.html.j2)."""
    template = _env(settings).get_template("guide.html.j2")
    section_charts, now_charts = place_guide_charts(draft)
    specs = {s.key: s for s in settings.series}
    sources = sorted({PROVIDER_NAMES.get(specs[k].provider, specs[k].provider)
                      for k in draft.topic.series if k in specs})
    common = dict(
        draft=draft,
        c=draft.content,
        cover=next((ch for ch in draft.charts if ch.position == "cover"), None),
        section_charts=section_charts,
        body_charts=now_charts,
        now_rows=draft.now_rows,
        now_as_of=guide_as_of_note(draft.now_rows, specs),
        source_note="자료: " + ", ".join(sources) if sources else "자료: Yahoo Finance, FRED, 한국은행 ECOS",
    )
    return _render(template, draft, out_dir, common)


def guide_as_of_note(rows, specs) -> str:
    """'지금 수치' 표 아래 기준일. 월간 지표(실업률 등)는 날짜 대신 그 달로 따로 적는다."""
    monthly = [r for r in rows if r.key in specs and specs[r.key].params.get("fill") == "daily"]
    daily = [r for r in rows if r not in monthly]
    month = lambda r: f"{r.as_of[:4]}년 {int(r.as_of[5:7])}월"
    if not daily:
        return "기준 " + ", ".join(f"{r.label} {month(r)}" for r in monthly)
    note = "기준일 " + max(r.as_of for r in daily)
    if monthly:
        note += " (단, " + ", ".join(f"{r.label}{josa(r.label, '은', '는')} {month(r)}" for r in monthly) + ")"
    return note


def place_post_charts(draft: Draft) -> tuple[list[list[Chart]], list[Chart]]:
    """시황 글 차트 자리: 글쓴이가 sections[].charts 에 키를 적은 차트는 그 소제목 끝, 나머지는 「지금 수치」 표 아래."""
    body = [ch for ch in draft.charts if ch.position != "cover"]
    by_key = {ch.key: ch for ch in body}
    used: set[str] = set()
    placed = []
    for sec in draft.content.sections:
        here = [by_key[k] for k in dict.fromkeys(sec.charts) if k in by_key and k not in used]
        used.update(ch.key for ch in here)
        placed.append(here)
    return placed, [ch for ch in body if ch.key not in used]


def place_guide_charts(draft: GuideDraft) -> tuple[list[list[Chart]], list[Chart]]:
    """차트 자리: 글쓴이가 sections[].charts 에 키를 적은 차트와 그 소제목의 개념도는 그 소제목 끝,
    나머지는 「지금 수치」 표 아래. 키는 주제 아이디를 붙인 이름과 뗀 이름 모두 받는다."""
    prefix = f"{draft.topic.id}_"
    body = [ch for ch in draft.charts if ch.position != "cover"]
    by_key = {k: ch for ch in body for k in (ch.key, ch.key.removeprefix(prefix))}
    diagrams = {ch.key for ch in body if ch.key.startswith(prefix + "diagram")}
    used: set[str] = set()
    placed = []
    for i, sec in enumerate(draft.content.sections, 1):
        here = []
        for key in [*sec.charts, diagram_key(draft.topic.id, i)]:
            ch = by_key.get(key)
            if ch is not None and ch.key not in used:
                here.append(ch)
                used.add(ch.key)
        placed.append(here)
    rest = [ch for ch in body if ch.key not in used and ch.key not in diagrams]
    return placed, rest

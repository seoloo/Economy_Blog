"""단계 조립만 담당한다. 각 단계의 세부 로직은 해당 패키지에 둔다."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from econblog.charts import build_charts
from econblog.charts.cover import fixed_thumbnail, guide_cover
from econblog.charts.diagram import draw_diagrams
from econblog.charts.publish import publish_charts
from econblog.charts.study import guide_specs
from econblog.classify import classify_and_select
from econblog.collect import collect_all
from econblog.config import Settings
from econblog.deliver import deliver_all
from econblog.guard.copyright import find_copied_passages
from econblog.guard.freshness import find_stale_series
from econblog.guard.style import find_ai_phrases
from econblog.market import build_snapshot
from econblog.models import Draft, GuideDraft, GuideTopic, RenderedPost
from econblog.render.html import render_guide, render_post
from econblog.write import write_post
from econblog.write.base import GuideContext, WriteContext
from econblog.write.guide import write_guide
from econblog.write.polish import polish
from econblog.write.prompting import guide_rows

log = logging.getLogger(__name__)


def today(settings: Settings) -> date:
    return datetime.now(ZoneInfo(settings.timezone)).date()


def run(
    settings: Settings,
    run_date: date | None = None,
    offline: bool = False,
    deliver_methods: list[str] | None = None,
    prepare: bool = False,
    context: WriteContext | None = None,
) -> RenderedPost | None:
    """시황 글 초안을 만들어 전달한다.

    prepare: 차트까지만 만들고 글 재료(context.json)를 남긴 뒤 멈춘다 (손으로 글을 쓸 때, write/hand.py).
    context: prepare 가 남긴 재료로 글쓰기부터 이어 간다 (수집·데이터·차트를 다시 하지 않는다).
    """
    run_date = context.date if context else (run_date or today(settings))
    out_dir = settings.resolve_output_dir() / run_date.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("=== %s 실행 (offline=%s) → %s", run_date, offline, out_dir)
    if context is not None:
        thumb = fixed_thumbnail(settings, "daily", out_dir / "charts")
        ctx, selected, snapshot = context, context.articles, context.snapshot
        charts = ([thumb] if thumb else []) + context.charts
        # 본문 차트는 prepare 가 올린 주소가 context 에 있지만, 썸네일은 여기서 새로 만들었으니 다시 올려 주소를 채운다
        publish_warnings = publish_charts(settings, [thumb] if thumb else [], run_date, offline=offline)
    else:
        ctx, selected, snapshot, charts, publish_warnings = _prepare(settings, run_date, offline, out_dir)
        if prepare:
            return None
    return _finish(settings, run_date, offline, out_dir, ctx, selected, snapshot, charts, publish_warnings,
                   deliver_methods)


def _prepare(settings: Settings, run_date: date, offline: bool, out_dir):
    # 1. 수집
    since = datetime.now(timezone.utc) - timedelta(hours=settings.collect.lookback_hours)
    articles = collect_all(settings, since, offline=offline)
    log.info("수집 합계 %d건", len(articles))

    # 2. 분류·선별
    selected = classify_and_select(settings, articles, offline=offline)
    log.info("선별 %d건", len(selected))

    # 3. 시장 데이터
    snapshot = build_snapshot(settings, run_date, offline=offline)
    log.info("시장 데이터 %d개 (실패 %d개)", len(snapshot.series), len(snapshot.errors))

    # 4. 차트 (시황 고정 썸네일이 있으면 데이터 표지 대신 맨 위에 넣는다)
    thumb = fixed_thumbnail(settings, "daily", out_dir / "charts")
    specs = [s for s in settings.charts if not (thumb and s.position == "cover")]
    charts = ([thumb] if thumb else []) + build_charts(settings, snapshot, out_dir / "charts", specs)
    log.info("차트 %d개", len(charts))
    publish_warnings = publish_charts(settings, charts, run_date, offline=offline)

    body_charts = [c for c in charts if c.position != "cover"]
    ctx = WriteContext(date=run_date, articles=selected, snapshot=snapshot, charts=body_charts)
    (out_dir / "context.json").write_text(ctx.model_dump_json(), encoding="utf-8")
    return ctx, selected, snapshot, charts, publish_warnings


def _finish(settings, run_date, offline, out_dir, ctx, selected, snapshot, charts, publish_warnings,
            deliver_methods) -> RenderedPost:
    # 5. 초안
    content, warnings = write_post(settings, ctx, offline=offline)
    content = polish(settings, content, offline=offline)   # 말투 검사에 걸린 문장만 다시 쓴다

    # 6. 저작권 검사
    references = [c.article for c in selected]
    warnings += find_copied_passages(content, references, settings.guard.max_shared_chars)
    warnings += find_ai_phrases(content, settings.guard.ai_phrases)
    warnings += publish_warnings
    warnings += find_stale_series(snapshot)
    if snapshot.errors:
        warnings.append("데이터 수집 실패: " + ", ".join(sorted(snapshot.errors)))

    # 7. 렌더링·전달
    draft = Draft(date=run_date, content=content, charts=charts, quotes=snapshot.quotes(),
                  references=references, warnings=warnings)
    post = render_post(settings, draft, out_dir)
    for line in deliver_all(settings, post, deliver_methods):
        log.info("전달: %s", line)
    if warnings:
        log.warning("검토 필요 %d건: %s", len(warnings), " | ".join(warnings))
    return post


# ---------------------------------------------------------------- 경제 공부 글


def pick_topic(settings: Settings, run_date: date) -> GuideTopic | None:
    """자동 실행일(guide.weekdays)마다 다음 주제로 넘어간다.

    상태를 저장하지 않고, start_date 부터 run_date 까지 지난 실행일 수로 몇 번째 주제인지 계산한다.
    run_date 가 실행일이 아니거나 주제를 다 썼으면 None.
    """
    g = settings.guide
    if g.start_date is None or run_date < g.start_date or run_date.weekday() not in g.weekdays:
        return None
    slots = sum(1 for i in range((run_date - g.start_date).days + 1)
                if (g.start_date + timedelta(days=i)).weekday() in g.weekdays)
    index = g.start_index + slots - 1
    return settings.guides[index] if index < len(settings.guides) else None


def find_topic(settings: Settings, topic_id: str) -> GuideTopic:
    for t in settings.guides:
        if t.id == topic_id:
            return t
    raise KeyError(f"주제 '{topic_id}' 가 config/guides.yaml 에 없음")


def run_guide(
    settings: Settings,
    topic: GuideTopic | None,
    run_date: date | None = None,
    offline: bool = False,
    deliver_methods: list[str] | None = None,
    prepare: bool = False,
    context: GuideContext | None = None,
) -> RenderedPost | None:
    """prepare·context 는 run() 과 같다 (손으로 글을 쓸 때)."""
    if context is not None:
        topic, run_date = context.topic, context.date
    run_date = run_date or today(settings)
    out_dir = settings.resolve_output_dir() / f"{run_date.isoformat()}-guide-{topic.id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("=== 경제 공부 %s: %s (offline=%s) → %s", run_date, topic.keyword, offline, out_dir)
    chart_dir = out_dir / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)
    if context is not None:
        ctx, snapshot, warnings = context, context.snapshot, []
        cover = fixed_thumbnail(settings, "guide", chart_dir) or guide_cover(
            settings, topic.keyword, topic.subtitle, chart_dir / f"{topic.id}_cover.png")
        charts = [cover] + context.charts
        warnings = publish_charts(settings, [cover], run_date, offline=offline)
    else:
        ctx, snapshot, charts, warnings = _prepare_guide(settings, topic, run_date, offline, out_dir, chart_dir)
        if prepare:
            return None
    return _finish_guide(settings, topic, run_date, offline, out_dir, ctx, snapshot, charts, warnings, deliver_methods)


def _prepare_guide(settings, topic, run_date, offline, out_dir, chart_dir):

    # 1. 시장 데이터 (주제에 필요한 시리즈만, 장기 차트용으로 길게)
    keys = sorted(set(topic.series) | {k for c in topic.charts for k in c.series})
    snapshot = build_snapshot(settings, run_date, offline=offline, keys=keys,
                              lookback_days=settings.guide.lookback_days)
    log.info("시장 데이터 %d개 (실패 %d개)", len(snapshot.series), len(snapshot.errors))

    # 2. 차트: 대표 이미지(경제 공부 고정 썸네일, 없으면 키워드 카드) + 자동 차트·주제별 차트 (charts/study.py)
    specs = guide_specs(settings, topic)
    cover = fixed_thumbnail(settings, "guide", chart_dir) or guide_cover(
        settings, topic.keyword, topic.subtitle, chart_dir / f"{topic.id}_cover.png")
    charts = [cover]
    charts += build_charts(settings, snapshot, chart_dir, specs)
    log.info("차트 %d개", len(charts))
    warnings = publish_charts(settings, charts, run_date, offline=offline)

    ctx = GuideContext(date=run_date, topic=topic, snapshot=snapshot, charts=charts[1:])
    (out_dir / "context.json").write_text(ctx.model_dump_json(), encoding="utf-8")
    return ctx, snapshot, charts, warnings


def _finish_guide(settings, topic, run_date, offline, out_dir, ctx, snapshot, charts, warnings,
                  deliver_methods) -> RenderedPost:
    # 3. 초안
    content, write_warnings = write_guide(settings, ctx, offline=offline)
    content = polish(settings, content, offline=offline)
    warnings = write_warnings + warnings

    # 개념도: 글쓴이가 소제목에 적은 원인 → 결과 상자를 그려 올린다
    diagrams = draw_diagrams(settings, topic.id, content, out_dir / "charts")
    warnings += publish_charts(settings, diagrams, run_date, offline=offline)
    charts = charts + diagrams

    # 4. 말투 검사 (참고 기사가 없으므로 원문 복사 검사는 하지 않는다)
    warnings += find_ai_phrases(content, settings.guard.ai_phrases)
    if snapshot.errors:
        warnings.append("데이터 수집 실패: " + ", ".join(sorted(snapshot.errors)))

    # 5. 렌더링·전달
    draft = GuideDraft(date=run_date, topic=topic, content=content, charts=charts,
                       now_rows=guide_rows(ctx), warnings=warnings)
    post = render_guide(settings, draft, out_dir)
    for line in deliver_all(settings, post, deliver_methods):
        log.info("전달: %s", line)
    if warnings:
        log.warning("검토 필요 %d건: %s", len(warnings), " | ".join(warnings))
    return post

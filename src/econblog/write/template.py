"""LLM 없이 데이터만으로 뼈대 초안을 만든다 (--dry-run, 또는 Claude 실패 시 대체).

이 초안은 그대로 발행하지 않는다. 사람이 분석을 채워 넣어야 한다.
"""

from __future__ import annotations

from econblog.models import PostContent, PostSection, Series, WatchPoint
from econblog.write.base import WriteContext, Writer
from econblog.write.prompting import title_tail


def _move(s: Series | None) -> str | None:
    if s is None or s.change_pct is None or s.change is None:
        return None
    direction = "상승" if s.change > 0 else "하락" if s.change < 0 else "보합"
    if s.spec.unit == "%":  # 금리는 %p 변화로 쓴다
        return f"{s.spec.label}은(는) {s.last:.2f}%로 전일 대비 {s.change:+.2f}%p {direction}"
    return f"{s.spec.label}은(는) {s.last:,.2f}{s.spec.unit}로 전일 대비 {s.change_pct:+.2f}% {direction}"


class TemplateWriter(Writer):
    def write(self, ctx: WriteContext) -> PostContent:
        snap = ctx.snapshot
        by_cat: dict[str, list[str]] = {}
        for spec in self.settings.series:
            line = _move(snap.get(spec.key))
            if line:
                by_cat.setdefault(spec.category, []).append(line)

        def para(*cats: str) -> list[str]:
            lines = [x for c in cats for x in by_cat.get(c, [])]
            return [", ".join(lines) + "했습니다."] if lines else ["(데이터 없음)"]

        issues = [
            PostSection(
                heading=f"[검토 필요] {x.article.title}",
                paragraphs=[f"({x.article.source_name}) {x.article.summary or '요약 없음'}", "→ 분석을 직접 작성하세요."],
                reference_urls=[x.article.url],
            )
            for x in ctx.articles[:3]
        ]
        top = ctx.articles[0].topic if ctx.articles else "시장"
        return PostContent(
            title=f"[템플릿 초안] {top} 정리 | {title_tail(self.settings, ctx.date)}",
            lead=[f"안녕하세요, {self.settings.blog_name}입니다.",
                  "LLM 없이 데이터로만 만든 뼈대 초안입니다. 도입부와 분석을 직접 채워 넣어야 합니다."],
            sections=[
                PostSection(heading="밤사이 미국 시장은 어땠을까?", paragraphs=para("index_global", "rates", "commodity")),
                PostSection(heading="어제 국내 증시는 어땠을까?", paragraphs=para("index_kr", "fx")),
                *issues,
                PostSection(heading="오늘 국내 증시에서는 무엇을 볼까?",
                            paragraphs=["(해외 흐름이 오늘 국내 증시에 줄 영향을 직접 작성하세요)"]),
            ],
            now_comment="(표에서 눈에 띄는 숫자를 직접 해석하세요)",
            watch_points=[WatchPoint(item="(직접 작성)", why="(왜 보는지 직접 작성)")],
            closing="(마치며 문단을 직접 작성하세요) 읽어 주셔서 감사합니다.",
            tags=["미국증시", "코스피", "경제", "시황", "환율", "금리"],
        )

"""경제 공부 글에 넣는 차트: 5년 범위 위치, 1년 비교선, 1년 변화율 사분면, 구성 비중 막대.

모든 주제에 자동으로 넣는 차트는 settings.yaml 의 guide.auto_charts 로 켜고 끈다 (guide_specs).
구성 비중처럼 고정 숫자가 필요한 차트는 config/guides.yaml 주제의 charts 에 values 와 source 를 적는다.
"""

from __future__ import annotations

import bisect
from datetime import date, timedelta
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt

from econblog.charts import style
from econblog.charts.base import ChartBuilder
from econblog.config import Settings
from econblog.models import Chart, ChartSpec, GuideTopic, MarketSnapshot, Series

PAST_DOT = "#b5b3ab"   # 사분면의 지난 달 점
OTHER_BAR = "#c4c2ba"  # 비중 막대에서 강조하지 않는 막대


# ---------------------------------------------------------------- 공통 도우미


def josa(word: str, with_final: str, without_final: str) -> str:
    """마지막 글자 받침에 맞는 조사 (환율과 / 달러인덱스와)."""
    last = word.strip()[-1:]
    if "가" <= last <= "힣":
        return with_final if (ord(last) - 0xAC00) % 28 else without_final
    if last.isdigit():
        return with_final if last in "013678" else without_final  # 영·일·삼·육·칠·팔
    return without_final


def fmt_value(v: float, unit: str) -> str:
    if unit == "%":
        return f"{v:.2f}%"
    suffix = unit if unit in ("원", "달러") else ""
    return f"{v:,.0f}{suffix}" if abs(v) >= 1000 else f"{v:,.2f}{suffix}"


def value_at(s: Series, day: date, tolerance: int = 10) -> float | None:
    """day 이전 마지막 값. 그 사이가 tolerance 일보다 벌어지면(데이터 없음) None."""
    i = bisect.bisect_right(s.dates, day) - 1
    if i < 0 or (day - s.dates[i]).days > tolerance:
        return None
    return s.values[i]


def period_name(days: int) -> str:
    return f"{round(days / 365)}년" if days >= 360 else f"{round(days / 30)}개월"


def _change(v: float, v0: float, unit: str) -> float:
    """금리(%)는 %p 차이, 나머지는 등락률(%)."""
    return v - v0 if unit == "%" else (v / v0 - 1) * 100


def _change_unit(unit: str) -> str:
    return "%p" if unit == "%" else "%"


def _ym(d: date) -> str:
    return f"{d.year}년 {d.month}월"


# ---------------------------------------------------------------- 차트


class RangeChart(ChartBuilder):
    """시리즈마다 최근 N년 최저~최고 막대 위에 1년 전(빈 점)과 지금(파란 점)을 찍는다."""

    def build(self, spec: ChartSpec, snapshot: MarketSnapshot, out_dir: Path) -> Chart | None:
        rows = []
        for s in self.collect_series(spec, snapshot):
            window = s.last_days(spec.days)
            if len(window.values) < 2 or max(window.values) <= min(window.values):
                continue
            ago = value_at(s, s.last_date - timedelta(days=365))
            rows.append((s, min(window.values), max(window.values), ago, s.last))
        if not rows:
            return None

        n = len(rows)
        years = period_name(spec.days)
        style.apply()
        fig, ax = plt.subplots(figsize=(style.FIGSIZE[0], style.FIGSIZE[1] + 1.5 * max(0, n - 2)))
        fig.subplots_adjust(left=0.07, right=0.93, top=0.80, bottom=0.10)
        ax.set_xlim(-0.04, 1.04)
        ax.set_ylim(n - 1 + 0.55, -0.75)  # 첫 시리즈가 위
        ax.axis("off")

        def put(text, x, y, dy, ha="center", va="center", **kw):
            ax.annotate(text, xy=(x, y), xytext=(0, dy), textcoords="offset points", ha=ha, va=va, **kw)

        for y, (s, lo, hi, ago, now) in enumerate(rows):
            unit = s.spec.unit
            pos = lambda v: (v - lo) / (hi - lo)  # noqa: E731
            edge = lambda x: "left" if x < 0.08 else "right" if x > 0.92 else "center"  # noqa: E731
            put(s.spec.label, 0, y, 30, ha="left", va="bottom", fontsize=12, color=style.INK,
                fontproperties=style.bold_font())
            ax.plot([0, 1], [y, y], color=style.NEUTRAL_FILL, lw=12, solid_capstyle="round", zorder=1)
            put(f"{years} 최저 {fmt_value(lo, unit)}", 0, y, -30, ha="left", va="top", fontsize=8.5, color=style.MUTED)
            put(f"{years} 최고 {fmt_value(hi, unit)}", 1, y, -30, ha="right", va="top", fontsize=8.5,
                color=style.MUTED)
            if ago is not None:
                if abs(pos(now) - pos(ago)) > 0.02:
                    ax.annotate("", xy=(pos(now), y), xytext=(pos(ago), y), zorder=2,
                                arrowprops=dict(arrowstyle="-|>", color=style.INK_2, lw=1.3, shrinkA=7, shrinkB=9))
                ax.scatter([pos(ago)], [y], s=70, facecolor=style.SURFACE, edgecolor=style.INK_2, lw=1.6, zorder=3)
                put(f"1년 전 {fmt_value(ago, unit)}", pos(ago), y, -10, ha=edge(pos(ago)), va="top", fontsize=9,
                    color=style.INK_2)
            ax.scatter([pos(now)], [y], s=120, color=style.SERIES[0], edgecolor=style.SURFACE, lw=2, zorder=4)
            put(f"지금 {fmt_value(now, unit)}", pos(now), y, 10, ha=edge(pos(now)), va="bottom", fontsize=10,
                color=style.INK, fontproperties=style.bold_font())

        series = [r[0] for r in rows]
        as_of = max(s.last_date for s in series)
        style.decorate(fig, spec.title, f"회색 막대는 최근 {years} 최저~최고 · 화살표는 1년 동안 움직인 방향 · 기준 {as_of}",
                       self.source_note(series), self.settings.blog_name)
        path = out_dir / f"{spec.key}.png"
        style.save(fig, path)
        alt = "; ".join(
            f"{s.spec.label} 지금 {fmt_value(now, s.spec.unit)}"
            + (f", 1년 전 {fmt_value(ago, s.spec.unit)}" if ago is not None else "")
            + f", {years} 범위 {fmt_value(lo, s.spec.unit)}~{fmt_value(hi, s.spec.unit)}"
            for s, lo, hi, ago, now in rows)
        return Chart(key=spec.key, title=spec.title, path=path, alt_text=f"{spec.title}: {alt}",
                     source_note=self.source_note(series))


class IndexedChart(ChartBuilder):
    """두 개 이상 시리즈를 기간 첫날 = 100 으로 맞춰 한 축에 그린다 (단위가 달라도 같은 축에서 비교)."""

    def build(self, spec: ChartSpec, snapshot: MarketSnapshot, out_dir: Path) -> Chart | None:
        lines = []
        for s in self.collect_series(spec, snapshot):
            base = value_at(s, s.last_date - timedelta(days=spec.days))
            window = s.last_days(spec.days)
            if base and len(window.values) >= 2:
                lines.append((s, window.dates, [v / base * 100 for v in window.values]))
        if len(lines) < 2:
            return None

        period = period_name(spec.days)
        names = [s.spec.label for s, _, _ in lines]
        end_labels = [f"{s.spec.label} {ys[-1]:.1f}" for s, _, ys in lines]
        style.apply()
        fig, ax = plt.subplots(figsize=style.FIGSIZE)
        right = max(0.70, 0.95 - 0.0125 * max(len(t) for t in end_labels))
        fig.subplots_adjust(left=0.07, right=right, top=0.74, bottom=0.13)
        for i, (s, xs, ys) in enumerate(lines):
            ax.plot(xs, ys, color=style.SERIES[i % len(style.SERIES)], lw=2, label=s.spec.label)
        ax.axhline(100, color=style.MUTED, lw=1, ls=(0, (4, 3)))

        # 끝 값 라벨: 서로 겹치지 않게 아래에서부터 최소 간격을 둔다
        lo, hi = ax.get_ylim()
        gap = (hi - lo) * 0.065
        label_y: dict[int, float] = {}
        prev = None
        for y, i in sorted((ys[-1], i) for i, (_, _, ys) in enumerate(lines)):
            y = y if prev is None or y - prev >= gap else prev + gap
            label_y[i] = prev = y
        for i, (s, xs, ys) in enumerate(lines):
            ax.annotate(end_labels[i], xy=(xs[-1], label_y[i]), xytext=(6, 0), textcoords="offset points",
                        va="center", fontsize=9.5, color=style.INK, annotation_clip=False)
        ax.grid(axis="x", visible=False)
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2 if spec.days <= 400 else 6))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%y.%m"))
        fig.legend(loc="upper left", bbox_to_anchor=(0.012, 0.865), ncols=len(lines))

        series = [s for s, _, _ in lines]
        as_of = max(s.last_date for s in series)
        title = spec.title or f"{' · '.join(names)}, {period} 전을 100으로 놓고 보면"
        sub = f"{period} 전 = 100으로 맞춘 값 · 기준 {as_of}"
        if any(s.spec.key == "usdkrw" for s in series):
            sub += " · 환율이 내리면 원화 강세"
        style.decorate(fig, title, sub, self.source_note(series), self.settings.blog_name)
        path = out_dir / f"{spec.key}.png"
        style.save(fig, path)
        return Chart(key=spec.key, title=title, path=path,
                     alt_text=f"{title}: {period} 전 = 100 기준 " + ", ".join(end_labels),
                     source_note=self.source_note(series))


class QuadrantChart(ChartBuilder):
    """앞의 두 시리즈의 1년 변화율을 매달 점으로 찍는다 (가로 = 첫째, 세로 = 둘째). 네 칸마다 몇 번이었는지 센다."""

    def build(self, spec: ChartSpec, snapshot: MarketSnapshot, out_dir: Path) -> Chart | None:
        series = self.collect_series(spec, snapshot)
        if len(series) < 2:
            return None
        a, b = series[:2]
        end = min(a.last_date, b.last_date)
        first = max(a.dates[0], b.dates[0]) + timedelta(days=365)
        pts = []
        m = end
        while m >= first and (end - m).days <= spec.days:
            year_ago = m - timedelta(days=365)
            va, va0, vb, vb0 = value_at(a, m), value_at(a, year_ago), value_at(b, m), value_at(b, year_ago)
            if None not in (va, va0, vb, vb0) and va0 and vb0:
                pts.append((m, _change(va, va0, a.spec.unit), _change(vb, vb0, b.spec.unit)))
            m -= timedelta(days=30)
        pts.reverse()
        if len(pts) < 12:
            return None

        A, B = a.spec.label, b.spec.label
        ua, ub = _change_unit(a.spec.unit), _change_unit(b.spec.unit)
        count = {"++": 0, "+-": 0, "-+": 0, "--": 0}
        for _, x, y in pts:
            count[("+" if x >= 0 else "-") + ("+" if y >= 0 else "-")] += 1
        n = len(pts)
        same = count["++"] + count["--"]

        style.apply()
        fig, ax = plt.subplots(figsize=style.FIGSIZE)
        fig.subplots_adjust(left=0.10, right=0.96, top=0.74, bottom=0.14)
        past, recent = pts[:-3], pts[-3:]
        ax.scatter([p[1] for p in past], [p[2] for p in past], s=26, color=PAST_DOT, zorder=2,
                   label=f"지난 {len(past)}개월 (매달)")
        ax.scatter([p[1] for p in recent], [p[2] for p in recent], s=60, color=style.SERIES[0],
                   edgecolor=style.SURFACE, lw=1.5, zorder=3, label="최근 석 달")
        ax.axhline(0, color=style.MUTED, lw=1)
        ax.axvline(0, color=style.MUTED, lw=1)
        lim_x = max(abs(p[1]) for p in pts) * 1.15 or 1.0
        lim_y = max(abs(p[2]) for p in pts) * 1.55 or 1.0
        ax.set_xlim(-lim_x, lim_x)
        ax.set_ylim(-lim_y, lim_y)
        _, x, y = pts[-1]
        right_side = x < lim_x * 0.35
        ax.annotate(f"지금 {x:+.1f}{ua}, {y:+.1f}{ub}", xy=(x, y), xytext=(10 if right_side else -10, -2),
                    textcoords="offset points", ha="left" if right_side else "right", va="top", fontsize=9.5,
                    color=style.INK, zorder=4,
                    bbox=dict(boxstyle="round,pad=0.25", facecolor=style.SURFACE, edgecolor="none", alpha=0.9))
        corners = [((0.98, 0.97, "right", "top"), "둘 다 상승", count["++"]),
                   ((0.02, 0.97, "left", "top"), f"{A} 하락 · {B} 상승", count["-+"]),
                   ((0.02, 0.03, "left", "bottom"), "둘 다 하락", count["--"]),
                   ((0.98, 0.03, "right", "bottom"), f"{A} 상승 · {B} 하락", count["+-"])]
        for (qx, qy, ha, va), name, k in corners:
            ax.text(qx, qy, f"{name}\n{n}개월 중 {k}번", transform=ax.transAxes, ha=ha, va=va, fontsize=9,
                    color=style.INK_2, linespacing=1.4)
        ax.set_xlabel(f"{A} 1년 변화 ({ua})", fontsize=9)
        ax.set_ylabel(f"{B} 1년 변화 ({ub})", fontsize=9)
        fig.legend(loc="upper left", bbox_to_anchor=(0.012, 0.865), ncols=2)

        if same >= n - same:
            title = spec.title or f"{A}{josa(A, '과', '와')} {B}, {n}개월 중 {same}번은 같은 방향"
        else:
            title = spec.title or f"{A}{josa(A, '과', '와')} {B}, {n}개월 중 {n - same}번은 반대 방향"
        sub = f"매달 기준 1년 변화 · {_ym(pts[0][0])}~{_ym(end)} · 파란 점은 최근 석 달"
        if "usdkrw" in (a.spec.key, b.spec.key):
            sub += " · 환율이 오르면 원화 약세"
        style.decorate(fig, title, sub, self.source_note([a, b]), self.settings.blog_name)
        path = out_dir / f"{spec.key}.png"
        style.save(fig, path)
        alt = (f"{title}: 둘 다 상승 {count['++']}번, {A} 하락·{B} 상승 {count['-+']}번, 둘 다 하락 {count['--']}번, "
               f"{A} 상승·{B} 하락 {count['+-']}번. 지금 {A} {x:+.1f}{ua}, {B} {y:+.1f}{ub}")
        return Chart(key=spec.key, title=title, path=path, alt_text=alt, source_note=self.source_note([a, b]))


class ShareBarChart(ChartBuilder):
    """구성 비중처럼 고정된 숫자(spec.values, 단위 %)를 가로 막대로. 가장 큰 항목만 강조한다."""

    def build(self, spec: ChartSpec, snapshot: MarketSnapshot, out_dir: Path) -> Chart | None:
        items = list(spec.values.items())
        if not items:
            return None
        top = max(v for _, v in items)
        style.apply()
        fig, ax = plt.subplots(figsize=style.FIGSIZE)
        fig.subplots_adjust(left=0.17, right=0.93, top=0.78, bottom=0.12)
        ys = list(range(len(items)))[::-1]
        ax.barh(ys, [v for _, v in items], height=0.62,
                color=[style.SERIES[0] if v == top else OTHER_BAR for _, v in items])
        for y, (_, v) in zip(ys, items):
            ax.text(v + top * 0.014, y, f"{v:.1f}%", va="center", fontsize=10, color=style.INK)
        ax.set_yticks(ys, [k for k, _ in items], fontsize=10.5, color=style.INK)
        ax.set_xticks([])
        ax.set_xlim(0, top * 1.12)
        ax.tick_params(axis="y", length=0)
        ax.grid(False)
        ax.spines["bottom"].set_visible(False)
        source = f"자료: {spec.source}" if spec.source else "자료: 공개 자료"
        style.decorate(fig, spec.title, spec.note, source, self.settings.blog_name)
        path = out_dir / f"{spec.key}.png"
        style.save(fig, path)
        alt = ", ".join(f"{k} {v:.1f}%" for k, v in items)
        return Chart(key=spec.key, title=spec.title, path=path, alt_text=f"{spec.title}: {alt}", source_note=source)


# ---------------------------------------------------------------- 주제별 차트 목록


RANGE_TITLE = "지금 수치는 최근 5년 중 어디쯤일까"


def guide_specs(settings: Settings, topic: GuideTopic) -> list[ChartSpec]:
    """경제 공부 글에 넣을 차트 목록. 순서: 범위 위치 → 주제별 차트 → 비교선 → 사분면.

    파일 이름이 시황 차트와 겹치지 않게 키 앞에 주제 아이디를 붙인다.
    """
    auto = settings.guide.auto_charts
    units = {s.key: s.unit for s in settings.series}
    keys = list(topic.series)
    specs: list[ChartSpec] = []
    if "range" in auto and keys:
        specs.append(ChartSpec(key="range", type="range", title=RANGE_TITLE, series=keys, days=1825))
    specs += topic.charts
    levels = [k for k in keys if units.get(k) != "%"]  # 금리는 100 으로 맞추면 뜻이 이상해서 뺀다
    if "indexed" in auto and len(levels) >= 2:
        specs.append(ChartSpec(key="compare", type="indexed", title="", series=levels, days=365))
    if "quadrant" in auto and len(keys) >= 2:
        specs.append(ChartSpec(key="quadrant", type="quadrant", title="", series=keys[:2], days=1825))
    return [s.model_copy(update={"key": f"{topic.id}_{s.key}"}) for s in specs]

"""차트 생성 단계. 새 차트 종류는 BUILDERS 에 등록하고 settings.yaml 의 charts 에 추가한다."""

from __future__ import annotations

import logging
from pathlib import Path

from econblog import registry
from econblog.config import Settings
from econblog.models import Chart, ChartSpec, MarketSnapshot

log = logging.getLogger(__name__)

BUILDERS: dict[str, str] = {
    "change_bar": "econblog.charts.builders:ChangeBarChart",
    "line": "econblog.charts.builders:LineChart",
    "spread": "econblog.charts.builders:SpreadChart",
    "cover": "econblog.charts.cover:CoverChart",
    # 경제 공부 글 (charts/study.py)
    "range": "econblog.charts.study:RangeChart",
    "indexed": "econblog.charts.study:IndexedChart",
    "quadrant": "econblog.charts.study:QuadrantChart",
    "share_bar": "econblog.charts.study:ShareBarChart",
}


def build_charts(
    settings: Settings, snapshot: MarketSnapshot, out_dir: Path, specs: list[ChartSpec] | None = None
) -> list[Chart]:
    """specs 가 없으면 settings.yaml 의 charts 를 그린다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    charts: list[Chart] = []
    for spec in settings.charts if specs is None else specs:
        try:
            chart = registry.load(BUILDERS, spec.type)(settings).build(spec, snapshot, out_dir)
        except Exception as e:  # noqa: BLE001
            log.warning("차트 실패 %s: %s", spec.key, e)
            continue
        if chart is None:
            log.warning("차트 건너뜀 %s: 데이터 부족", spec.key)
            continue
        chart.position = spec.position
        charts.append(chart)
    return charts

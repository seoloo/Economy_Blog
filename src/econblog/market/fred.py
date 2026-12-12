"""FRED API (세인트루이스 연은). 미국 금리 등. FRED_API_KEY 필요."""

from __future__ import annotations

from datetime import date, timedelta

import requests

from econblog.config import env
from econblog.market.base import MarketDataProvider
from econblog.models import Series, SeriesSpec

API_URL = "https://api.stlouisfed.org/fred/series/observations"


def parse_observations(spec: SeriesSpec, payload: dict) -> Series:
    dates: list[date] = []
    values: list[float] = []
    for row in payload.get("observations", []):
        if row.get("value") in (None, "", "."):  # FRED 는 휴장일을 "." 로 표기
            continue
        dates.append(date.fromisoformat(row["date"]))
        values.append(float(row["value"]))
    if spec.params.get("fill") == "daily":
        dates, values = _fill_daily(dates, values)
    return Series(spec=spec, dates=dates, values=values)


def _fill_daily(dates: list[date], values: list[float]) -> tuple[list[date], list[float]]:
    """월간 지표(실업률 등)를 다음 발표 전날까지 같은 값으로 채운다.

    차트는 일별 데이터를 전제로 '그날 이전 10일 안의 값'을 찾으므로, 월초 날짜 하나만 있으면
    1년 전 값이나 매달 점을 못 찾는다. 마지막 값은 늘리지 않아 기준일은 그 달 그대로 남는다.
    """
    out_d: list[date] = []
    out_v: list[float] = []
    for i, (d, v) in enumerate(zip(dates, values)):
        nxt = dates[i + 1] if i + 1 < len(dates) else d + timedelta(days=1)
        while d < nxt:
            out_d.append(d)
            out_v.append(v)
            d += timedelta(days=1)
    return out_d, out_v


class FredProvider(MarketDataProvider):
    def __init__(self, settings):
        super().__init__(settings)
        self.api_key = env("FRED_API_KEY")
        if not self.api_key:
            raise RuntimeError("FRED_API_KEY 가 설정되지 않음")

    def fetch(self, spec: SeriesSpec, start: date, end: date) -> Series:
        resp = requests.get(
            API_URL,
            params={
                "series_id": spec.id,
                "api_key": self.api_key,
                "file_type": "json",
                "observation_start": start.isoformat(),
                "observation_end": end.isoformat(),
            },
            timeout=30,
        )
        resp.raise_for_status()
        return parse_observations(spec, resp.json())

from datetime import date

from econblog.charts import build_charts
from econblog.charts.study import fmt_value, guide_specs, josa
from econblog.market import build_snapshot
from econblog.models import DiagramBox, GuideDiagram, GuideSection
from econblog.pipeline import find_topic, run_guide


def test_josa_and_value_format():
    assert josa("원/달러 환율", "과", "와") == "과"
    assert josa("달러인덱스", "과", "와") == "와"
    assert josa("미 국채 10년", "과", "와") == "과"
    assert josa("S&P 500", "과", "와") == "과"  # 영
    assert josa("닛케이225", "과", "와") == "와"  # 오
    assert fmt_value(1320.11, "원") == "1,320원"
    assert fmt_value(4.123, "%") == "4.12%"
    assert fmt_value(104.78, "pt") == "104.78"


def test_guide_specs_pick_charts_by_series(settings):
    keys = lambda tid: [s.key for s in guide_specs(settings, find_topic(settings, tid))]  # noqa: E731
    # 범위 위치 → 주제 차트 → 비교선 → 사분면 (키 앞에 주제 아이디)
    assert keys("dollar_index") == ["dollar_index_range", "dollar_index_dxy", "dollar_index_weights",
                                    "dollar_index_compare", "dollar_index_quadrant"]
    # 금리 둘(% 단위)은 100 으로 맞춘 비교선을 그리지 않는다
    assert keys("yield_curve") == ["yield_curve_range", "yield_curve_spread", "yield_curve_quadrant"]
    settings.guide.auto_charts = []
    assert keys("dollar_index") == ["dollar_index_dxy", "dollar_index_weights"]


def test_study_charts_draw_from_offline_data(settings, tmp_path):
    snapshot = build_snapshot(settings, date(2026, 11, 6), offline=True,
                              lookback_days=settings.guide.lookback_days)
    specs = guide_specs(settings, find_topic(settings, "dollar_index"))
    charts = {c.key: c for c in build_charts(settings, snapshot, tmp_path, specs)}
    assert set(charts) == {s.key for s in specs}
    assert all(c.path.exists() for c in charts.values())
    assert "1년 전" in charts["dollar_index_range"].alt_text
    assert "유로 57.6%" in charts["dollar_index_weights"].alt_text
    assert charts["dollar_index_weights"].source_note.startswith("자료: ICE")
    assert "같은 방향" in charts["dollar_index_quadrant"].title or "반대 방향" in charts["dollar_index_quadrant"].title
    # 시리즈 셋: 범위 차트 줄도 셋
    three = guide_specs(settings, find_topic(settings, "us_indices"))
    drawn = build_charts(settings, snapshot, tmp_path, three[:1])
    assert drawn and drawn[0].alt_text.count("5년 범위") == 3


def test_guide_places_charts_and_diagram_under_sections(settings, monkeypatch):
    from econblog.write import guide as g

    base = g.TemplateGuideWriter.write

    def write(self, ctx):
        post = base(self, ctx)
        post.sections[0].charts = ["weights", "없는키"]
        post.sections.append(GuideSection(
            heading="원/달러 환율과는 어떻게 다를까?", paragraphs=["아래 그림처럼 늘 같이 움직이지는 않습니다."],
            charts=["quadrant", "dollar_index_compare"],
            diagram=GuideDiagram(title="달러 강세가 퍼지는 길", subtitle="늘 이렇게 되는 것은 아님",
                                 chain=[DiagramBox(label="미국 금리 상승"), DiagramBox(label="달러인덱스 상승")],
                                 branches=[DiagramBox(label="신흥국 통화 약세", note="달러 빚 갚기가 무거워짐")])))
        return post

    monkeypatch.setattr(g.TemplateGuideWriter, "write", write)
    post = run_guide(settings, find_topic(settings, "dollar_index"), run_date=date(2026, 11, 6), offline=True,
                     deliver_methods=["local"])
    assert (post.output_dir / "charts" / "dollar_index_diagram2.png").exists()
    html = (post.output_dir / "naver.html").read_text(encoding="utf-8")
    order = ["달러인덱스란?", "[사진] dollar_index_weights.png", "지금 수치로 보면?", "[사진] dollar_index_range.png",
             "[사진] dollar_index_dxy.png", "원/달러 환율과는", "[사진] dollar_index_quadrant.png",
             "[사진] dollar_index_compare.png", "[사진] dollar_index_diagram2.png", "흔히 하는 오해</h3>"]
    pos = [html.index(t) for t in order]
    assert pos == sorted(pos), order
    assert html.count("[사진] dollar_index_weights.png") == 1
    # 개념도 아래 설명은 제목만 (보고서식 단서·출처 줄 없음)
    assert "달러 강세가 퍼지는 길</figcaption>" in html and "나타냄" not in html
    # '지금 수치' 표 출처는 차트가 아니라 시리즈에서 (ICE 가 섞이지 않게)
    assert "· 자료: Yahoo Finance</p>" in html

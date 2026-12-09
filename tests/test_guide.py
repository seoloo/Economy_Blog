from datetime import date

from econblog.deliver.email import build_message
from econblog.pipeline import find_topic, pick_topic, run_guide


def test_guides_yaml_refers_to_known_series_and_unique_ids(settings):
    keys = {s.key for s in settings.series}
    ids = [t.id for t in settings.guides]
    assert len(ids) == len(set(ids)) and len(ids) >= 10
    for t in settings.guides:
        assert set(t.series) <= keys, (t.id, set(t.series) - keys)
        for c in t.charts:
            assert set(c.series) <= keys, (t.id, c.key)


def test_pick_topic_moves_on_each_scheduled_day(settings):
    g = settings.guide
    g.start_date, g.weekdays, g.start_index = date(2026, 11, 11), [2, 5], 0  # 수·토
    first, second, third = settings.guides[:3]
    assert pick_topic(settings, date(2026, 11, 11)).id == first.id     # 수
    assert pick_topic(settings, date(2026, 11, 14)).id == second.id    # 토
    assert pick_topic(settings, date(2026, 11, 18)).id == third.id     # 다음 수
    assert pick_topic(settings, date(2026, 11, 12)) is None            # 목: 실행일 아님
    assert pick_topic(settings, date(2026, 11, 7)) is None             # 시작 전
    g.start_index = 2  # 수동으로 두 편을 먼저 만든 경우
    assert pick_topic(settings, date(2026, 11, 11)).id == third.id


def test_guide_dry_run_end_to_end(settings):
    topic = find_topic(settings, "yield_curve")
    post = run_guide(settings, topic, run_date=date(2026, 11, 6), offline=True, deliver_methods=["local"])
    out = post.output_dir
    assert out.name == "2026-11-06-guide-yield_curve"
    assert (out / "charts" / "thumb_study.jpg").exists()  # 경제 공부 고정 썸네일
    assert not (out / "charts" / "yield_curve_cover.png").exists()
    assert (out / "charts" / "yield_curve_spread.png").exists()

    html = (out / "naver.html").read_text(encoding="utf-8")
    # 참고 글 구성: 인사 도입 → 제목 소제목 + 대표 이미지 → 질문형 소제목(표) → 지금 수치 → 흔히 하는 오해 → 마치며 → 끝
    order = ["흔히 하는 오해도", "<h2", "[사진] thumb_study.jpg", "장단기 금리차란?", "<table",
             "지금 수치로 보면?", "최근 5년 범위", "미 국채 10년", "흔히 하는 오해</h3>", "① ", "마치며</h3>",
             "※ 이 글은", "키워드: 장단기 금리차"]
    pos = [html.index(t) for t in order]
    assert pos == sorted(pos), order
    assert "#장단기금리차" not in html and "마무리" not in html and "정리하면" not in html
    # 붙여넣을 본문만: 제목(h1)·안내 상자·표 머리(th) 없음, 공개 주소가 없으면 그림 대신 [사진] 안내 줄
    assert "<h1" not in html and "<th" not in html and "<img" not in html and "네이버 블로그 초안" not in html

    msg = build_message(post, "me@example.com", "me@example.com")
    assert msg["Subject"].startswith("[네이버 블로그 초안·경제 공부]")
    body = next(p.get_content() for p in msg.walk() if p.get_content_type() == "text/html" and not p.get_filename())
    assert "카테고리를 &#x27;경제 공부&#x27;로" in body and 'src="cid:thumb_study"' in body
    types = {p.get_filename(): p.get_content_type() for p in msg.iter_attachments()}
    assert types["thumb_study.jpg"] == "image/jpeg" and types["yield_curve_spread.png"] == "image/png"
    assert types["naver.html"] == "text/html"


def test_guide_without_thumbnail_draws_keyword_cover(settings):
    settings.thumbnails = {}
    post = run_guide(settings, find_topic(settings, "vix"), run_date=date(2026, 11, 6), offline=True,
                     deliver_methods=["local"])
    html = (post.output_dir / "naver.html").read_text(encoding="utf-8")
    assert html.index("[사진] vix_cover.png") < html.index("<h3")

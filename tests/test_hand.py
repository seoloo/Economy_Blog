"""손으로 쓴 글 받기 (write/hand.py): API 없이 프롬프트를 뽑고, 답을 받아 이어 가는지."""

import json
from datetime import date

from econblog.models import Issue, PostContent
from econblog.pipeline import run
from econblog.write import write_post
from econblog.write.hand import export_prompts, load_context

POST = PostContent(title="젠슨 황 복귀에 나스닥 6% | 11월 24일(화) 미국증시·코스피 시황", lead="도입",
                   summary_line="한 줄", global_market=["해외"], korea_market=["국내"], korea_checkpoints=["체크"],
                   issues=[Issue(title="이슈", paragraphs=["분석"], reference_urls=[])], watch_points=["CPI"],
                   closing="정리", tags=["코스피"])


def _prepared(settings):
    assert run(settings, run_date=date(2026, 11, 24), offline=True, deliver_methods=["local"], prepare=True) is None
    path = settings.resolve_output_dir() / "2026-11-24" / "context.json"
    assert path.exists()
    assert not (path.parent / "naver.html").exists()   # prepare 는 글을 쓰지 않는다
    return path


def test_prepare_then_prompts_follow_answers(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("HAND_PROMPTS", str(tmp_path / "prompts"))
    ctx = load_context(_prepared(settings))
    assert [p.stem for p in export_prompts(settings, ctx, {})] == ["post"]
    text = (tmp_path / "prompts" / "post.md").read_text(encoding="utf-8")
    assert "PostContent JSON 스키마" in text
    # 본문 답이 있으면 더 뽑을 프롬프트가 없다 (네이버판 다시 쓰기·인스타 카드 단계는 없앴다)
    assert export_prompts(settings, ctx, {"post": POST.model_dump()}) == []


def test_hand_writer_uses_answer_or_falls_back(settings, tmp_path, monkeypatch):
    monkeypatch.setenv("HAND_PROMPTS", str(tmp_path / "prompts"))
    settings.write.provider = "hand"
    ctx = load_context(_prepared(settings))
    monkeypatch.setenv("HAND_ANSWERS", json.dumps({"post": POST.model_dump()}, ensure_ascii=False))
    content, warnings = write_post(settings, ctx)
    assert content.title == POST.title and warnings == []

    answers = tmp_path / "answers.json"   # 경로로 줘도 된다
    answers.write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setenv("HAND_ANSWERS", str(answers))
    content, warnings = write_post(settings, ctx)
    assert content.title.startswith("[템플릿 초안]") and "손으로 쓴 답이 없음: post" in warnings[0]
    assert (tmp_path / "prompts" / "post.md").exists()


def test_run_from_context_skips_collection(settings, monkeypatch):
    path = _prepared(settings)
    import econblog.pipeline as pipeline

    def boom(*a, **k):
        raise AssertionError("재료를 받았으면 다시 모으지 않는다")

    monkeypatch.setattr(pipeline, "collect_all", boom)
    monkeypatch.setattr(pipeline, "build_snapshot", boom)
    post = run(settings, offline=True, deliver_methods=["local"], context=load_context(path))
    assert (post.output_dir / "naver.html").exists()

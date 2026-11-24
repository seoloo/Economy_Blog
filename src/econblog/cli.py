"""명령행 진입점.

    python -m econblog run                 # 실제 실행 (API 키 필요)
    python -m econblog run --dry-run       # 샘플 데이터로 전체 흐름 확인, 외부 호출 없음
    python -m econblog run --date 2026-11-06 --deliver local
    python -m econblog run --cards-only     # 블로그 초안 메일 없이 인스타 카드만 메일로
    python -m econblog insta-intro --examples output/2026-11-08   # 그 카드를 예시로 계정 소개 게시물 만들기
    python -m econblog check-sources       # RSS 소스가 살아 있는지 점검
    python -m econblog guide --list        # 경제 공부 글 주제 목록과 오늘 차례
    python -m econblog guide --topic yield_curve --dry-run
    python -m econblog guide --scheduled   # 오늘이 자동 실행일이면 차례인 주제로 작성

    # 손으로 글 쓰기 (API 크레딧 없이, write/hand.py)
    python -m econblog run --prepare                                   # 차트·재료(context.json)까지만
    python -m econblog hand-prompts --context output/2026-11-24/context.json --answers answers.json
    HAND_ANSWERS=answers.json python -m econblog run --context output/2026-11-24/context.json
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timedelta, timezone

from econblog.config import load_settings


def _cmd_run(args: argparse.Namespace) -> int:
    from econblog.pipeline import run

    settings = load_settings()
    if args.no_publish or args.test:  # 카드만 만들어 메일로 받고, 확인한 뒤 insta-post 로 올린다
        settings.instagram.publish = False
    if args.test:  # 같은 날 다시 돌려도 이미 올린 글이 쓰는 공개 그림을 덮어쓰지 않는다 (그림은 메일 안에 넣는다)
        settings.publish.repo = ""
    methods = args.deliver.split(",") if args.deliver else (["local"] if args.dry_run else None)
    card_methods = None
    if args.cards_only:  # 블로그 초안은 로컬에만 두고 인스타 카드만 메일로 받는다 (카드 점검용)
        card_methods = methods or settings.deliver.methods
        methods = ["local"]
    post = run(
        settings,
        run_date=date.fromisoformat(args.date) if args.date else None,
        offline=args.dry_run,
        deliver_methods=methods,
        card_methods=card_methods,
        prepare=args.prepare,
        context=_load_context(args.context),
    )
    print(f"완료: {post.output_dir}" if post else "재료 준비 완료 (context.json)")
    return 0


def _cmd_guide(args: argparse.Namespace) -> int:
    """경제 공부 글 초안. --topic 으로 고르거나 --scheduled 로 오늘 차례 주제를 쓴다."""
    from econblog.pipeline import find_topic, pick_topic, run_guide, today

    settings = load_settings()
    run_date = date.fromisoformat(args.date) if args.date else today(settings)
    methods = args.deliver.split(",") if args.deliver else (["local"] if args.dry_run else None)
    if args.context:
        post = run_guide(settings, None, offline=args.dry_run, deliver_methods=methods,
                         context=_load_context(args.context))
        print(f"완료: {post.output_dir}")
        return 0
    if args.list:
        current = pick_topic(settings, run_date)
        for i, t in enumerate(settings.guides):
            mark = "  ← 오늘 차례" if current and current.id == t.id else ""
            print(f"{i:>2}. {t.id:<16} {t.keyword}{mark}")
        return 0
    if args.topic:
        topic = find_topic(settings, args.topic)
    elif args.scheduled:
        topic = pick_topic(settings, run_date)
        if topic is None:
            print(f"{run_date}: 경제 공부 글 실행일이 아니거나 남은 주제가 없음")
            return 0
    else:
        print("--topic 아이디, --scheduled, --list 중 하나를 지정하세요")
        return 2
    post = run_guide(settings, topic, run_date=run_date, offline=args.dry_run, deliver_methods=methods,
                     prepare=args.prepare)
    print(f"완료: {post.output_dir}" if post else "재료 준비 완료 (context.json)")
    return 0


def _load_context(path):
    if not path:
        return None
    from econblog.write.hand import load_context

    return load_context(path)


def _cmd_hand_prompts(args: argparse.Namespace) -> int:
    """prepare 가 남긴 재료로, 아직 답이 없는 단계의 프롬프트를 파일로 뽑는다 (API 호출 없음)."""
    import json
    import os
    from pathlib import Path

    from econblog.write.hand import export_prompts, load_context, prompt_dir

    settings = load_settings()
    if args.out:
        os.environ["HAND_PROMPTS"] = args.out
    answers = json.loads(Path(args.answers).read_text(encoding="utf-8")) if args.answers else {}
    saved = export_prompts(settings, load_context(args.context), answers)
    print(f"답 {sorted(answers)} / 새로 뽑은 프롬프트 {[p.stem for p in saved]} → {prompt_dir(settings)}")
    return 0


def _cmd_check_sources(args: argparse.Namespace) -> int:
    from econblog import registry
    from econblog.collect import COLLECTORS

    settings = load_settings()
    since = datetime.now(timezone.utc) - timedelta(hours=args.hours)
    failed = 0
    for source in settings.sources:
        try:
            n = len(registry.load(COLLECTORS, source.collector)(settings).collect(source, since))
            print(f"OK   {source.id:<24} {n:>3}건")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"FAIL {source.id:<24} {e}")
    return 1 if failed else 0


def _cmd_insta_check(args: argparse.Namespace) -> int:
    """인스타 계정 토큰 점검 (게시하지 않음). 토큰이 없는 계정은 건너뛴다."""
    from econblog.config import env
    from econblog.deliver.cards import check_account

    settings = load_settings()
    failed = 0
    for account in settings.instagram.active_accounts:
        if not env(account.token_env):
            print(f"{account.key}: 토큰 없음, 건너뜀")
            continue
        ok, line = check_account(settings, account)
        failed += not ok
        print(("OK   " if ok else "FAIL ") + line)
    print(f"instagram.publish = {settings.instagram.publish}")
    return 1 if failed else 0


def _cmd_insta_post(args: argparse.Namespace) -> int:
    """이미 만든 카드 묶음(output/<날짜>/insta/<계정>)을 그대로 인스타에 올린다."""
    from econblog.deliver.cards import publish_saved

    settings = load_settings()
    if args.dir:
        card_dir = args.dir
    else:
        found = sorted(settings.resolve_output_dir().glob(f"*/insta/{args.account}/meta.json"))
        if not found:
            print(f"output/ 에서 {args.account} 카드를 찾지 못함")
            return 1
        card_dir = found[-1].parent
    cs = publish_saved(settings, card_dir)
    print(f"게시 완료: {cs.account} {len(cs.images)}장, 게시물 ID {cs.media_id}")
    return 0


def _cmd_naver_mail(args: argparse.Namespace) -> int:
    """이미 만든 초안 폴더의 naver.html 을 네이버용 메일로 다시 보낸다."""
    from pathlib import Path

    from econblog.config import env
    from econblog.deliver import email

    settings = load_settings()
    if args.dir:
        out_dir = Path(args.dir)
    else:
        found = sorted(settings.resolve_output_dir().glob("*/naver.html"))
        if not found:
            print("output/ 에서 naver.html 을 찾지 못함")
            return 1
        out_dir = found[-1].parent
    if not email.is_configured():
        print("메일 설정(SMTP_*, MAIL_TO)이 없어 보내지 못함")
        return 1
    email.send(email.build_naver_message_from_dir(out_dir, env("SMTP_USER"), env("MAIL_TO")))
    print(f"네이버용 메일 발송 완료: {out_dir.name}")
    return 0


def _latest_card_dir(settings, account: str):
    found = sorted(settings.resolve_output_dir().glob(f"*/insta/{account}/meta.json"))
    return found[-1].parent if found else None


def _cmd_insta_edit(args: argparse.Namespace) -> int:
    """만들어 둔 카드 묶음에서 문장만 고쳐 그 장을 다시 찍는다. 고친 카드는 insta-post 로 올린다.

    --edits 또는 CARD_EDITS 환경변수: [["찾을 문장", "바꿀 문장"], ...] 형식의 JSON
    """
    import json
    import os

    from econblog.deliver.cards import apply_edits
    from econblog.render.cards import chrome_path, screenshot

    settings = load_settings()
    card_dir = args.dir or _latest_card_dir(settings, args.account)
    if card_dir is None:
        print(f"output/ 에서 {args.account} 카드를 찾지 못함")
        return 1
    edits = json.loads(args.edits or os.environ.get("CARD_EDITS") or "[]")
    changed = apply_edits(card_dir, edits)
    chrome = chrome_path()
    for html in changed:
        screenshot(chrome, html, html.with_suffix(".jpg"))
    print(f"고친 문장 {len(edits)}개, 다시 찍은 카드 {[h.stem for h in changed]}")
    # 릴스는 카드 그림을 이어 붙인 것이라, 카드를 고쳤으면 릴스도 다시 만든다 (안 그러면 고치기 전 숫자가 영상에 남는다)
    from econblog.deliver.cards import load_saved

    cs = load_saved(card_dir)
    account = next(a for a in settings.instagram.accounts if a.key == cs.account)
    if changed and cs.reel and not cs.reel_media_id and settings.instagram.reels_on(account):
        cs.reel.unlink(missing_ok=True)
        cs.reel = None
        _build_saved_reel(settings, account, cs, card_dir)
        print(f"릴스 다시 만듦: {cs.reel}")
    return 0


def _build_saved_reel(settings, account, cs, card_dir) -> None:
    import json
    from pathlib import Path

    from econblog.deliver.cards import save_local
    from econblog.render.reels import build_reel

    saved = Path(card_dir) / "slides.json"
    kinds = ([x["kind"] for x in json.loads(saved.read_text(encoding="utf-8"))] if saved.exists()
             else list(account.slides))   # 예전 카드: 설정의 카드 순서로 어림한다
    cs.reel, track = build_reel(settings, account, cs.images, kinds, cs.output_dir, cs.date)
    cs.reel_music = f"{track.title} – {track.artist}" if track else ""
    save_local(cs)


def _cmd_insta_reel(args: argparse.Namespace) -> int:
    """만들어 둔 카드 묶음으로 릴스 영상을 만들고(없으면), --post 면 릴스만 게시한다."""
    from econblog.deliver.cards import _publish_reel, load_saved, save_local

    settings = load_settings()
    card_dir = args.dir or _latest_card_dir(settings, args.account)
    if card_dir is None:
        print(f"output/ 에서 {args.account} 카드를 찾지 못함")
        return 1
    cs = load_saved(card_dir)
    account = next(a for a in settings.instagram.accounts if a.key == cs.account)
    if not settings.instagram.reels_on(account):
        print(f"{cs.account} 계정은 릴스를 올리지 않도록 설정돼 있음 (settings.yaml instagram.accounts.reels)")
        return 1
    if not cs.reel:
        _build_saved_reel(settings, account, cs, card_dir)
    print(f"릴스 영상: {cs.reel} (음악: {cs.reel_music or '없음'})")
    if args.post:
        if cs.reel_media_id:
            print(f"이미 게시됨: {cs.reel_media_id}")
            return 0
        cs.reel_media_id = _publish_reel(settings, account, cs)
        save_local(cs)
        print(f"릴스 게시 완료: {cs.account}, 게시물 ID {cs.reel_media_id}")
    return 0


def _cmd_insta_intro(args: argparse.Namespace) -> int:
    """프로필에 고정할 계정 소개 게시물을 만든다 (게시하지 않음). 확인 후 insta-post 로 올린다."""
    from pathlib import Path

    from econblog.pipeline import run_intro

    settings = load_settings()
    found = sorted(Path(args.examples).glob(f"**/insta/{args.account}/meta.json"))
    if not found:
        print(f"{args.examples} 에서 {args.account} 예시 카드를 찾지 못함")
        return 1
    methods = args.deliver.split(",") if args.deliver else None
    cs = run_intro(settings, args.account, found[-1].parent, methods=methods)
    print(f"소개 게시물 {len(cs.images)}장: {cs.output_dir}")
    return 0


def _cmd_classify(args: argparse.Namespace) -> int:
    """수집·분류만 실행해 선택 결과를 확인한다. 글 작성·메일 발송은 하지 않는다."""
    from econblog.classify import classify_and_select
    from econblog.collect import collect_all

    settings = load_settings()
    since = datetime.now(timezone.utc) - timedelta(hours=settings.collect.lookback_hours)
    articles = collect_all(settings, since, offline=args.dry_run)
    selected = classify_and_select(settings, articles, offline=args.dry_run)
    print(f"수집 {len(articles)}건 → 선택 {len(selected)}건")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="econblog")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="오늘 글 초안 생성")
    p_run.add_argument("--dry-run", action="store_true", help="샘플 데이터 사용, 외부 API 호출 없음")
    p_run.add_argument("--date", help="기준 날짜 YYYY-MM-DD (기본: 오늘, KST)")
    p_run.add_argument("--deliver", help="전달 방식 쉼표 구분 (예: local,email)")
    p_run.add_argument("--cards-only", action="store_true", help="블로그 초안 메일 없이 인스타 카드만 보낸다")
    p_run.add_argument("--no-publish", action="store_true", help="인스타에 올리지 않고 카드만 만든다")
    p_run.add_argument("--test", action="store_true", help="시험 실행: 인스타 게시와 공개 그림 올리기 없이 메일만 보낸다")
    p_run.add_argument("--prepare", action="store_true", help="차트·글 재료(context.json)까지만 만들고 멈춘다")
    p_run.add_argument("--context", help="prepare 가 남긴 context.json 으로 글쓰기부터 이어 간다")
    p_run.set_defaults(func=_cmd_run)

    p_gd = sub.add_parser("guide", help="경제 공부 글 초안 생성")
    p_gd.add_argument("--topic", help="config/guides.yaml 의 주제 아이디")
    p_gd.add_argument("--scheduled", action="store_true", help="오늘이 자동 실행일이면 차례인 주제로 작성")
    p_gd.add_argument("--list", action="store_true", help="주제 목록과 오늘 차례 보기")
    p_gd.add_argument("--dry-run", action="store_true", help="샘플 데이터 사용, 외부 API 호출 없음")
    p_gd.add_argument("--date", help="기준 날짜 YYYY-MM-DD (기본: 오늘, KST)")
    p_gd.add_argument("--deliver", help="전달 방식 쉼표 구분 (예: local,email)")
    p_gd.add_argument("--prepare", action="store_true", help="차트·글 재료(context.json)까지만 만들고 멈춘다")
    p_gd.add_argument("--context", help="prepare 가 남긴 context.json 으로 글쓰기부터 이어 간다")
    p_gd.set_defaults(func=_cmd_guide)

    p_hp = sub.add_parser("hand-prompts", help="손으로 쓸 글의 프롬프트·출력 형식 뽑기 (API 호출 없음)")
    p_hp.add_argument("--context", required=True, help="prepare 가 남긴 context.json")
    p_hp.add_argument("--answers", help="지금까지 쓴 답 JSON (있으면 그다음 단계 프롬프트도 뽑는다)")
    p_hp.add_argument("--out", help="프롬프트를 둘 폴더 (기본: output/prompts)")
    p_hp.set_defaults(func=_cmd_hand_prompts)

    p_cls = sub.add_parser("classify", help="수집·분류만 실행 (글 작성·발송 없음)")
    p_cls.add_argument("--dry-run", action="store_true")
    p_cls.set_defaults(func=_cmd_classify)

    p_ig = sub.add_parser("insta-check", help="인스타 계정 토큰 점검 (게시하지 않음)")
    p_ig.set_defaults(func=_cmd_insta_check)

    p_igp = sub.add_parser("insta-post", help="이미 만든 카드 묶음을 그대로 인스타에 게시")
    p_igp.add_argument("--account", default="kr", help="settings.yaml instagram.accounts 의 key")
    p_igp.add_argument("--dir", help="카드 폴더 (기본: output/ 에서 가장 최근 것)")
    p_igp.set_defaults(func=_cmd_insta_post)

    p_ige = sub.add_parser("insta-edit", help="만들어 둔 카드 묶음의 문장을 고쳐 다시 찍기")
    p_ige.add_argument("--account", default="kr")
    p_ige.add_argument("--dir", help="카드 폴더 (기본: output/ 에서 가장 최근 것)")
    p_ige.add_argument("--edits", help='[["찾을 문장", "바꿀 문장"], ...] JSON (없으면 CARD_EDITS 환경변수)')
    p_ige.set_defaults(func=_cmd_insta_edit)

    p_igr = sub.add_parser("insta-reel", help="만들어 둔 카드로 릴스 영상 만들기 (--post 면 릴스만 게시)")
    p_igr.add_argument("--account", default="kr")
    p_igr.add_argument("--dir", help="카드 폴더 (기본: output/ 에서 가장 최근 것)")
    p_igr.add_argument("--post", action="store_true", help="릴스를 인스타에 게시한다")
    p_igr.set_defaults(func=_cmd_insta_reel)

    p_igi = sub.add_parser("insta-intro", help="프로필에 고정할 계정 소개 게시물 만들기 (게시하지 않음)")
    p_igi.add_argument("--account", default="kr")
    p_igi.add_argument("--examples", default="examples", help="예시로 보여 줄, 실제로 올린 카드 묶음이 있는 폴더")
    p_igi.add_argument("--deliver", help="전달 방식 쉼표 구분 (예: local,email)")
    p_igi.set_defaults(func=_cmd_insta_intro)

    p_nm = sub.add_parser("naver-mail", help="이미 만든 초안의 네이버판을 메일로 다시 보내기 (글을 새로 쓰지 않음)")
    p_nm.add_argument("--dir", help="초안 폴더 (기본: output/ 에서 가장 최근 것)")
    p_nm.set_defaults(func=_cmd_naver_mail)

    p_chk = sub.add_parser("check-sources", help="RSS 소스 점검")
    p_chk.add_argument("--hours", type=int, default=72)
    p_chk.set_defaults(func=_cmd_check_sources)

    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    for noisy in ("httpx", "urllib3", "matplotlib", "yfinance", "peewee"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

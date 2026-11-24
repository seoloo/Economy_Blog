"""손으로 쓴 글을 받는 작성기 (API 를 부르지 않는다).

2026-11-24 소유자 결정: Anthropic API 크레딧을 쓰지 않는다. 글은 에이전트가 대화에서 직접 쓰고,
파이프라인은 그 글(JSON)을 받아 검사·렌더링·발송만 한다.

흐름:
1. `run --prepare` (또는 `guide --prepare`): 수집·분류·시장 데이터·차트까지만 하고 context.json 을 남긴다.
2. `hand-prompts --context .../context.json [--answers answers.json]`: 그 재료로 각 단계의 프롬프트와
   출력 형식(JSON 스키마)을 파일로 뽑는다. 답이 있는 단계 다음 단계(네이버판·카드)도 이어서 뽑는다.
3. `run --context .../context.json` + HAND_ANSWERS(JSON): 같은 재료로 답을 넣어 끝까지 돌린다.

답 JSON 은 단계 이름을 키로 둔다: post, naver, cards-<계정 key>, guide.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from econblog.config import Settings, env
from econblog.models import CardCopy, GuidePost, PostContent
from econblog.write.base import CardContext, GuideContext, WriteContext, Writer
from econblog.write.prompting import (
    cards_system_prompt,
    cards_user_prompt,
    guide_system_prompt,
    guide_user_prompt,
    system_prompt,
    user_prompt,
)

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class MissingAnswer(RuntimeError):
    pass


def load_answers() -> dict:
    """HAND_ANSWERS 환경변수: 답 JSON 문자열, 또는 그 JSON 파일 경로."""
    raw = (env("HAND_ANSWERS") or "").strip()
    if not raw:
        return {}
    if not raw.startswith("{"):
        raw = Path(raw).read_text(encoding="utf-8")
    return json.loads(raw)


def prompt_dir(settings: Settings) -> Path:
    return Path(env("HAND_PROMPTS") or settings.resolve_output_dir() / "prompts")


def save_prompt(settings: Settings, key: str, system: str, user: str, output_format: type[BaseModel]) -> Path:
    out = prompt_dir(settings)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{key}.md"
    schema = json.dumps(output_format.model_json_schema(), ensure_ascii=False, indent=1)
    path.write_text(f"# {key}: system\n\n{system}\n\n# {key}: user\n\n{user}\n\n"
                    f"# {key}: 출력 형식 ({output_format.__name__} JSON 스키마)\n\n{schema}\n", encoding="utf-8")
    return path


def answer(settings: Settings, key: str, system: str, user: str, output_format: type[T],
           answers: dict | None = None) -> T:
    """답이 있으면 스키마로 검사해 돌려주고, 없으면 프롬프트를 파일로 남기고 MissingAnswer 를 낸다."""
    answers = load_answers() if answers is None else answers
    if key not in answers:
        path = save_prompt(settings, key, system, user, output_format)
        raise MissingAnswer(f"손으로 쓴 답이 없음: {key} (프롬프트: {path})")
    log.info("손으로 쓴 답 사용: %s", key)
    return output_format.model_validate(answers[key])


class HandWriter(Writer):
    def write(self, ctx: WriteContext) -> PostContent:
        return answer(self.settings, "post", system_prompt(self.settings), user_prompt(self.settings, ctx), PostContent)


class HandCardWriter:
    def __init__(self, settings: Settings):
        self.settings = settings

    def write(self, ctx: CardContext) -> CardCopy:
        return answer(self.settings, f"cards-{ctx.account.key}", cards_system_prompt(self.settings, ctx),
                      cards_user_prompt(self.settings, ctx), CardCopy)


class HandGuideWriter:
    def __init__(self, settings: Settings):
        self.settings = settings

    def write(self, ctx: GuideContext) -> GuidePost:
        return answer(self.settings, "guide", guide_system_prompt(self.settings), guide_user_prompt(self.settings, ctx),
                      GuidePost)


def load_context(path: Path) -> WriteContext | GuideContext:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return GuideContext.model_validate(data) if "topic" in data else WriteContext.model_validate(data)


def export_prompts(settings: Settings, ctx: WriteContext | GuideContext, answers: dict) -> list[Path]:
    """답이 채워진 단계까지 따라가며, 아직 답이 없는 단계의 프롬프트를 파일로 남긴다."""
    from econblog.write.naver import naver_prompt

    saved: list[Path] = []

    def step(key, system, user, fmt):
        try:
            return answer(settings, key, system, user, fmt, answers)
        except MissingAnswer:
            saved.append(prompt_dir(settings) / f"{key}.md")
            return None

    if isinstance(ctx, GuideContext):
        post = step("guide", guide_system_prompt(settings), guide_user_prompt(settings, ctx), GuidePost)
    else:
        post = step("post", system_prompt(settings), user_prompt(settings, ctx), PostContent)
    if post is None:
        return saved
    step("naver", *naver_prompt(settings, post), type(post))
    if isinstance(ctx, WriteContext) and settings.instagram.enabled:
        for account in settings.instagram.active_accounts:
            cctx = CardContext(date=ctx.date, account=account, articles=ctx.articles, snapshot=ctx.snapshot, post=post)
            step(f"cards-{account.key}", cards_system_prompt(settings, cctx), cards_user_prompt(settings, cctx), CardCopy)
    return saved

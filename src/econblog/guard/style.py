"""AI 가 쓴 티가 나는 표현이 너무 자주 나오는지 검사한다.

settings.yaml guard.ai_phrases 에 표현과 허용 횟수를 둔다. 넘으면 경고로 남겨 사람이 다듬게 한다.
"""

from __future__ import annotations

from econblog.guard.copyright import post_texts
from econblog.models import GuidePost, PostContent


def over_limit(content: PostContent | GuidePost, limits: dict[str, int]) -> dict[str, tuple[int, int]]:
    """허용 횟수를 넘긴 표현 → (나온 횟수, 허용 횟수)."""
    text = "\n".join(post_texts(content))
    counts = {phrase: (text.count(phrase), allowed) for phrase, allowed in limits.items()}
    return {phrase: v for phrase, v in counts.items() if v[0] > v[1]}


def find_ai_phrases(content: PostContent | GuidePost, limits: dict[str, int]) -> list[str]:
    over = [f"「{phrase}」 {count}회(허용 {allowed})" for phrase, (count, allowed) in over_limit(content, limits).items()]
    return ["AI 말투 표현이 많음: " + ", ".join(over)] if over else []

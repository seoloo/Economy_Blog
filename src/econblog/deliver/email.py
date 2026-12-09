"""SMTP 로 네이버 블로그 초안 메일을 한 통 보낸다.

본문: 안내 상자(제목·태그·발행 순서·검토 경고) + 네이버에 붙여넣을 글 그대로.
첨부: naver.html, 차트 PNG. 첨부를 열지 않아도 메일 본문에서 바로 읽고 복사할 수 있다.
"""

from __future__ import annotations

import html as html_lib
import re
import smtplib
from email.message import EmailMessage
from pathlib import Path

from econblog.config import env
from econblog.deliver.base import Deliverer
from econblog.models import RenderedPost

REQUIRED = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_TO")

PHOTO_LINE = r"<p[^>]*>\[사진\] {name} — [^<]*</p>"
IMG_STYLE = "max-width:100%;height:auto;"

STEPS = [
    "이 상자 아래부터 끝까지 복사해 스마트에디터 본문에 붙여넣기 (첨부한 naver.html 을 브라우저로 열어 전체 복사해도 같다)",
    "제목 칸·태그 칸에 위 제목과 태그 붙여넣기",
    "그림이 같이 옮겨지지 않았으면 그 자리에 첨부한 이미지를 올리고, 맨 위 그림을 대표 사진으로 지정하기",
]
CHECK = {
    "daily": "수치와 사실을 다시 확인하고, 내 의견 한두 문장 덧붙이기",
    "guide": "카테고리를 '경제 공부'로 지정하고, 설명이 정확한지 다시 확인한 뒤 내 경험이나 의견 한두 문장 덧붙이기",
}


def _subtype(path: Path) -> str:
    return "jpeg" if path.suffix.lower() in (".jpg", ".jpeg") else "png"


def _fill_photos(naver_html: str, images: list[Path]) -> tuple[str, list[Path]]:
    """[사진] 안내 줄(공개 주소에 못 올린 그림)을 메일 안에 넣은 그림으로 바꾼다. 메일 안에 넣을 그림 목록도 돌려준다."""
    inline = []
    for path in images:
        line = re.compile(PHOTO_LINE.format(name=re.escape(path.name)))
        if not line.search(naver_html):
            continue
        inline.append(path)
        tag = f'<img src="cid:{path.stem}" alt="" style="{IMG_STYLE}">'
        naver_html = line.sub(lambda m, tag=tag: tag, naver_html)
    return naver_html, inline


def build_message(post: RenderedPost, sender: str, recipients: str) -> EmailMessage:
    draft = post.draft
    content = draft.content
    flag = f"[검토 {len(draft.warnings)}건] " if draft.warnings else ""
    kind = "네이버 블로그 초안·경제 공부" if draft.kind == "guide" else "네이버 블로그 초안"
    msg = EmailMessage()
    msg["Subject"] = f"[{kind}] {flag}{draft.date:%m/%d} {content.title}"
    msg["From"] = sender
    msg["To"] = recipients

    esc = html_lib.escape
    copy = "background:#ffffff;border:1px solid #dddddd;padding:8px 10px;margin:4px 0 10px;font-size:15px;"
    steps = "".join(f"<li>{esc(s)}</li>" for s in [*STEPS, CHECK[draft.kind]])
    warn = ""
    if draft.warnings:
        items = "".join(f"<li>{esc(w)}</li>" for w in draft.warnings)
        warn = (f'<p style="margin:12px 0 0;color:#d03b3b;"><b>⚠ 검토 필요 {len(draft.warnings)}건</b></p>'
                f'<ul style="margin:4px 0 0 18px;padding:0;color:#d03b3b;">{items}</ul>')
    box = ('<div style="background:#eaf7ee;border:1px solid #b7dfc2;padding:14px 16px;margin:0 0 24px;font-size:14px;line-height:1.7;">'
           "<b>네이버 블로그 초안</b> <span style=\"color:#7d8593;\">(칸을 세 번 클릭하면 그 칸만 선택돼요)</span>"
           f'<div style="margin-top:8px;color:#7d8593;">제목</div><div style="{copy}">{esc(content.title.replace("**", ""))}</div>'
           f'<div style="color:#7d8593;">태그</div><div style="{copy}">{esc(", ".join(t.replace(" ", "") for t in content.tags))}</div>'
           f'<ol style="margin:8px 0 0 18px;padding:0;">{steps}</ol>{warn}</div>')

    images = [c.path for c in draft.charts]
    shown, inline = _fill_photos(post.html, images)
    body = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + box, shown, count=1)
    msg.set_content(f"{content.title}\n\nHTML 메일을 지원하는 메일 앱에서 확인하세요. 붙여넣기용 naver.html 이 첨부되어 있습니다.")
    msg.add_alternative(body, subtype="html")
    html_part = msg.get_payload()[1]
    for path in inline:
        html_part.add_related(path.read_bytes(), "image", _subtype(path), cid=f"<{path.stem}>")
    msg.add_attachment(post.html.encode("utf-8"), maintype="text", subtype="html", filename="naver.html")
    for path in images:
        msg.add_attachment(path.read_bytes(), maintype="image", subtype=_subtype(path), filename=path.name)
    return msg


class EmailDeliverer(Deliverer):
    def is_configured(self) -> bool:
        return is_configured()

    def deliver(self, post: RenderedPost) -> str:
        send(build_message(post, env("SMTP_USER"), env("MAIL_TO")))
        return "메일 발송 완료"


def is_configured() -> bool:
    return all(env(k) for k in REQUIRED)


def send(msg: EmailMessage) -> None:
    with smtplib.SMTP(env("SMTP_HOST"), int(env("SMTP_PORT") or 587), timeout=60) as smtp:
        smtp.starttls()
        smtp.login(env("SMTP_USER"), env("SMTP_PASSWORD"))
        smtp.send_message(msg)

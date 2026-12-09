"""경제 공부 글의 개념도. 글쓴이가 쓴 원인 → 결과 상자(GuideSection.diagram)를 그림으로 그린다.

시장 데이터가 아니라 글의 설명을 그린 그림이므로 숫자를 넣지 않고 출처 줄도 비운다.
그림 아래 설명은 제목만 나간다. "~을 단순하게 나타냄" 같은 단서는 AI 글처럼 읽혀서 붙이지 않는다 (2026-12-09 지적).
"""

from __future__ import annotations

import logging
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

from econblog.charts import style
from econblog.config import Settings
from econblog.models import Chart, DiagramBox, GuideDiagram, GuidePost

log = logging.getLogger(__name__)

SOURCE_NOTE = ""
TINT = "#e3eefb"       # 강조 상자 바탕
BORDER = "#c4c2ba"     # 보통 상자 테두리
AXES = (0.02, 0.98, 0.80, 0.08)  # left, right, top, bottom


def _text_width(text: str, size: float) -> float:
    """글자 폭 어림값 (인치). 한글은 글자 크기만큼, 영문·숫자·띄어쓰기는 그 절반쯤."""
    return sum((0.55 if c.isascii() else 0.95) * size for c in text) / 72


def _fit(text: str, width: float, size: float = 11) -> tuple[str, float]:
    """상자 폭(인치)에 맞게 글자를 줄이고, 그래도 넘치면 가운데 가까운 띄어쓰기에서 두 줄로 나눈다."""
    for s in (size, size - 1, size - 2):
        if _text_width(text, s) <= width * 0.86:
            return text, s
    spaces = [i for i, c in enumerate(text) if c == " "]
    if spaces:
        cut = min(spaces, key=lambda i: abs(i - len(text) / 2))
        text = text[:cut] + "\n" + text[cut + 1:]
    return text, size - 2


class _Canvas:
    def __init__(self):
        left, right, top, bottom = AXES
        self.fig, self.ax = plt.subplots(figsize=style.FIGSIZE)
        self.fig.subplots_adjust(left=left, right=right, top=top, bottom=bottom)
        self.width_in = style.FIGSIZE[0] * (right - left)
        ax = self.ax
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.axis("off")

    def box(self, x0: float, x1: float, yc: float, h: float, b: DiagramBox, strong: bool = False) -> None:
        ax = self.ax
        ax.add_patch(FancyBboxPatch((x0, yc - h / 2), x1 - x0, h, boxstyle="round,pad=0,rounding_size=0.02",
                                    facecolor=TINT if strong else style.SURFACE,
                                    edgecolor=style.SERIES[0] if strong else BORDER, lw=1.6 if strong else 1.2))
        label, size = _fit(b.label, (x1 - x0) * self.width_in)
        note, note_size = _fit(b.note, (x1 - x0) * self.width_in, 9) if b.note else ("", 9)
        label_h = (label.count("\n") + 1) * size * 1.3
        note_h = (note.count("\n") + 1) * note_size * 1.3 if note else 0
        total = label_h + (4 + note_h if note else 0)
        cx = (x0 + x1) / 2
        ax.annotate(label, xy=(cx, yc), xytext=(0, total / 2 - label_h / 2), textcoords="offset points",
                    ha="center", va="center", fontsize=size, fontproperties=style.bold_font(), color=style.INK,
                    linespacing=1.15)
        if note:
            ax.annotate(note, xy=(cx, yc), xytext=(0, -total / 2 + note_h / 2), textcoords="offset points",
                        ha="center", va="center", fontsize=note_size, color=style.INK_2, linespacing=1.15)

    def arrow(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                         arrowprops=dict(arrowstyle="-|>", color=style.INK_2, lw=1.4, shrinkA=2, shrinkB=2))


def draw_flow(settings: Settings, diagram: GuideDiagram, key: str, path: Path) -> Chart:
    """왼쪽 → 오른쪽 원인·결과 상자 (최대 4개), 마지막 상자에서 갈라지는 결과 (최대 3개)."""
    chain, branches = diagram.chain[:4], diagram.branches[:3]
    style.apply()
    c = _Canvas()

    gap = 0.05
    x0, x1 = (0.01, 0.66) if branches else (0.01, 0.99)
    w = (x1 - x0 - gap * (len(chain) - 1)) / len(chain)
    wraps = any("\n" in _fit(b.label, w * c.width_in)[0] for b in chain)
    h = 0.16 + (0.07 if wraps else 0) + (0.06 if any(b.note for b in chain) else 0)
    for i, b in enumerate(chain):
        left = x0 + i * (w + gap)
        c.box(left, left + w, 0.5, h, b, strong=i == len(chain) - 1)
        if i:
            c.arrow(left - gap, 0.5, left, 0.5)
    last_right = x0 + len(chain) * w + (len(chain) - 1) * gap
    centers = {1: [0.5], 2: [0.72, 0.28], 3: [0.84, 0.5, 0.16]}.get(len(branches), [])
    for yc, b in zip(centers, branches):
        c.box(0.73, 0.99, yc, 0.2, b)
        c.arrow(last_right, 0.5, 0.73, yc)

    style.decorate(c.fig, diagram.title, diagram.subtitle, SOURCE_NOTE, settings.blog_name)
    style.save(c.fig, path)
    alt = " → ".join(b.label for b in chain)
    if branches:
        alt += " → " + ", ".join(b.label for b in branches)
    return Chart(key=key, title=diagram.title, path=path, alt_text=f"{diagram.title}: {alt}", source_note=SOURCE_NOTE)


def draw_diagrams(settings: Settings, topic_id: str, content: GuidePost, out_dir: Path) -> list[Chart]:
    """소제목마다 diagram 이 있으면 그린다. 키는 '{주제}_diagram{소제목 번호}' (본문에서 그 소제목 끝에 들어간다)."""
    charts = []
    for i, sec in enumerate(content.sections, 1):
        if not (sec.diagram and sec.diagram.chain):
            continue
        key = diagram_key(topic_id, i)
        try:
            charts.append(draw_flow(settings, sec.diagram, key, out_dir / f"{key}.png"))
        except Exception as e:  # noqa: BLE001
            log.warning("개념도 실패 %s: %s", key, e)
    return charts


def diagram_key(topic_id: str, section_no: int) -> str:
    return f"{topic_id}_diagram{section_no}"

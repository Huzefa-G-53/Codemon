"""Strict Pydantic schema for Coordinated Beat-Based Teach lessons and visual states."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ArrayStateStep(BaseModel):
    label: str = Field(..., min_length=1, max_length=120)
    groups: list[list[int | str]] = Field(default_factory=list)
    highlight_indices: list[int] = Field(default_factory=list)

    @field_validator("groups", mode="before")
    @classmethod
    def _coerce_groups(cls, v: object) -> list[list[int | str]]:
        if not isinstance(v, list):
            return []
        out: list[list[int | str]] = []
        for grp in v:
            if isinstance(grp, list):
                out.append([x if isinstance(x, int) else str(x) for x in grp])
        return out


class TraceTableRow(BaseModel):
    step: str
    state: str
    action: str


class BeatVisual(BaseModel):
    type: Literal[
        "concept_card",
        "array_states",
        "code_snippet",
        "trace_table",
        "pitfall_card",
        "comparison_table",
    ]
    heading: str = Field(..., min_length=1, max_length=180)
    body_markdown: str | None = None
    language: str | None = None
    code: str | None = None
    array_steps: list[ArrayStateStep] | None = None
    columns: list[str] | None = None
    rows: list[list[str]] | None = None
    pitfalls: list[dict[str, str]] | None = None

    @field_validator("pitfalls", mode="before")
    @classmethod
    def _coerce_pitfalls(cls, v: object) -> list[dict[str, str]] | None:
        if v is None:
            return None
        if not isinstance(v, list):
            return None
        out: list[dict[str, str]] = []
        for item in v:
            if isinstance(item, dict):
                title = str(item.get("title") or item.get("label") or "Pitfall").strip()
                detail = str(item.get("detail") or item.get("description") or "").strip()
                out.append({"title": title, "detail": detail})
            elif isinstance(item, str) and item.strip():
                out.append({"title": item.strip(), "detail": ""})
        return out

    @field_validator("rows", mode="before")
    @classmethod
    def _coerce_rows(cls, v: object) -> list[list[str]] | None:
        if v is None:
            return None
        if not isinstance(v, list):
            return None
        out: list[list[str]] = []
        for row in v:
            if isinstance(row, list):
                out.append([str(cell) for cell in row])
            elif isinstance(row, dict):
                out.append([str(val) for val in row.values()])
        return out


class LessonBeat(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=160)
    speech: str = Field(..., min_length=1, max_length=1600)
    emotion: Literal[
        "neutral",
        "curious",
        "encouraging",
        "reassuring",
        "patient",
        "excited",
        "playfully_impressed",
    ] = "encouraging"
    pace: Literal["slightly_slow", "natural", "energetic"] = "natural"
    visual: BeatVisual

    @field_validator("emotion", mode="before")
    @classmethod
    def _coerce_emotion(cls, v: object) -> str:
        allowed = {
            "neutral",
            "curious",
            "encouraging",
            "reassuring",
            "patient",
            "excited",
            "playfully_impressed",
        }
        s = str(v or "encouraging").strip().lower()
        return s if s in allowed else "encouraging"

    @field_validator("pace", mode="before")
    @classmethod
    def _coerce_pace(cls, v: object) -> str:
        allowed = {"slightly_slow", "natural", "energetic"}
        s = str(v or "natural").strip().lower()
        return s if s in allowed else "natural"


class LessonCheckIn(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    suggested_replies: list[str] = Field(default_factory=list)

    @field_validator("suggested_replies", mode="before")
    @classmethod
    def _coerce_replies(cls, v: object) -> list[str]:
        if not isinstance(v, list):
            return []
        return [str(x).strip()[:90] for x in v if str(x).strip()][:3]


class CoordinatedLessonPlan(BaseModel):
    lesson_title: str = Field(..., min_length=1, max_length=200)
    active_subtopic: str = Field(..., min_length=1, max_length=200)
    subtopics_remaining: list[str] = Field(default_factory=list)
    beats: list[LessonBeat] = Field(..., min_length=1, max_length=6)
    check_in: LessonCheckIn | None = None


def render_lesson_plan_markdown(plan: CoordinatedLessonPlan) -> str:
    """Render a CoordinatedLessonPlan into clean fallback/history Markdown."""
    sections: list[str] = [f"## {plan.lesson_title}", f"**Subtopic:** {plan.active_subtopic}"]
    for idx, beat in enumerate(plan.beats, start=1):
        vis = beat.visual
        parts: list[str] = [f"### {idx}. {vis.heading or beat.title}"]
        if vis.body_markdown:
            parts.append(vis.body_markdown.strip())
        if vis.array_steps:
            step_lines = [
                f"- **{step.label}:** "
                + " | ".join("[" + ", ".join(str(x) for x in grp) + "]" for grp in step.groups)
                for step in vis.array_steps
            ]
            parts.append("\n".join(step_lines))
        if vis.code:
            lang = (vis.language or "text").strip().lower()
            parts.append(f"```{lang}\n{vis.code.rstrip()}\n```")
        if vis.columns and vis.rows:
            header = "| " + " | ".join(vis.columns) + " |"
            sep = "| " + " | ".join("---" for _ in vis.columns) + " |"
            body = "\n".join("| " + " | ".join(r[: len(vis.columns)]) + " |" for r in vis.rows)
            parts.append("\n".join([header, sep, body]))
        if vis.pitfalls:
            pit_lines = [
                f"{p_idx}. **{p.get('title', 'Pitfall')}**: {p.get('detail', '')}".rstrip(": ")
                for p_idx, p in enumerate(vis.pitfalls, start=1)
            ]
            parts.append("\n".join(pit_lines))
        sections.append("\n\n".join(parts))

    if plan.check_in and plan.check_in.question.strip():
        sections.append(f"**Check-In:** {plan.check_in.question.strip()}")
    return "\n\n".join(sections).strip()

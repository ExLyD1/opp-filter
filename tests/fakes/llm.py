"""Scripted Anthropic stand-in. Records calls and token counts. Never hits the network."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass
class FakeUsage:
    input_tokens: int = 100
    output_tokens: int = 40
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class FakeTextBlock:
    text: str
    type: str = "text"


@dataclass
class FakeResponse:
    content: list[FakeTextBlock]
    usage: FakeUsage = field(default_factory=FakeUsage)
    stop_reason: str = "end_turn"


@dataclass
class FakeCall:
    stage_hint: str
    model: str
    system: Any
    content: Any
    max_tokens: int


class FakeAnthropic:
    """Returns scripted JSON keyed by stage. Default scripts cover extract/rank/profile/translate."""

    def __init__(self) -> None:
        self.calls: list[FakeCall] = []
        self.scripts: dict[str, str] = {
            "extract": '[{"i": 1, "op": false}]',
            "rank": '[{"i": 1, "keep": true, "why": "fits"}]',
            "profile": json.dumps(
                {
                    "birth_year": 2006,
                    "interest_tags": ["startups"],
                    "summary": "student",
                    "format_preference": "any",
                }
            ),
            "translate": '[{"i": 1, "en": "English description"}]',
        }
        self.fail_stages: set[str] = set()
        self.auto = False
        self.messages = self
        self.batches = self
        self.script_queue: dict[str, list[tuple[str, str]]] = {}

    def queue_script(self, stage: str, payload: str, stop_reason: str = "end_turn") -> None:
        self.script_queue.setdefault(stage, []).append((payload, stop_reason))

    def set_script(self, stage: str, payload: str) -> None:
        self.scripts[stage] = payload

    def fail(self, stage: str) -> None:
        self.fail_stages.add(stage)

    def _stage_of(self, system: Any, content: Any) -> str:
        blob = f"{system} {content}".lower()
        # Unique prompt prefixes first: the profile prompt mentions "translate".
        if "you extract structured data" in blob:
            return "extract"
        if "you build a structured profile" in blob:
            return "profile"
        if "you translate short ukrainian" in blob:
            return "translate"
        if "personal curator" in blob or "shortlist" in blob:
            return "rank"
        tokens = set(blob.replace(",", " ").split())
        for stage in ("translate", "rank", "profile", "extract"):
            if stage in tokens:
                return stage
        if "keep" in blob:
            return "rank"
        if "interest_tags" in blob or "birth_year" in blob:
            return "profile"
        return "extract"

    async def create(self, **kwargs: Any) -> FakeResponse:
        system = kwargs.get("system")
        content = kwargs.get("messages", [{}])[0].get("content")
        stage = self._stage_of(system, content)
        self.calls.append(
            FakeCall(
                stage_hint=stage,
                model=kwargs.get("model", ""),
                system=system,
                content=content,
                max_tokens=kwargs.get("max_tokens", 0),
            )
        )
        if stage in self.fail_stages:
            raise ConnectionError("anthropic down")
        stop_reason = "end_turn"
        queued = self.script_queue.get(stage)
        if queued:
            text, stop_reason = queued.pop(0)
        else:
            text = self.scripts.get(stage, "{}")
            if self.auto:
                text = self._auto_payload(stage, content) or text
        return FakeResponse(content=[FakeTextBlock(text=text)], stop_reason=stop_reason)

    def _auto_payload(self, stage: str, content: Any) -> str | None:
        blob = content if isinstance(content, str) else str(content)
        if stage == "extract":
            n = blob.count("MESSAGE ")
            if n <= 0:
                return None
            rows = []
            for i in range(1, n + 1):
                chunk = blob.split(f"MESSAGE {i}:", 1)[-1]
                age_min = 16 if "AGE16" in chunk else None
                age_max = 18 if "AGE16" in chunk else None
                rows.append(
                    {
                        "i": i,
                        "op": True,
                        "kind": "Стажування",
                        "title": f"Opportunity {i}",
                        "starts": None,
                        "deadline": None,
                        "fmt": "online",
                        "loc": None,
                        "age_min": age_min,
                        "age_max": age_max,
                        "elig": None,
                        "tags": ["startups"],
                        "desc": "Опис можливості",
                        "url": None,
                    }
                )
            return json.dumps(rows)
        if stage == "rank":
            n = blob.count("\n\n")  # fallback
            marker = "SHORTLIST ("
            if marker in blob:
                try:
                    n = int(blob.split(marker, 1)[1].split(" ", 1)[0])
                except ValueError:
                    n = 1
            rows = [{"i": i, "keep": True, "why": "fits"} for i in range(1, max(n, 1) + 1)]
            return json.dumps(rows)
        if stage == "profile":
            return self.scripts.get("profile")
        if stage == "translate":
            n = blob.count("\n")
            rows = [
                {"i": i, "en": f"English description {i}"} for i in range(1, max(n, 1) + 1)
            ]
            return json.dumps(rows)
        return None

    def calls_for(self, stage: str) -> list[FakeCall]:
        return [c for c in self.calls if c.stage_hint == stage]

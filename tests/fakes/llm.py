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
        self.messages = self
        self.batches = self

    def set_script(self, stage: str, payload: str) -> None:
        self.scripts[stage] = payload

    def fail(self, stage: str) -> None:
        self.fail_stages.add(stage)

    def _stage_of(self, system: Any, content: Any) -> str:
        blob = f"{system} {content}".lower()
        if "translate" in blob or ("english" in blob and "description" in blob):
            return "translate"
        if "shortlist" in blob or "keep" in blob:
            return "rank"
        if "interest_tags" in blob or "birth_year" in blob or "cv" in blob:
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
        text = self.scripts.get(stage, "{}")
        return FakeResponse(content=[FakeTextBlock(text=text)])

    def calls_for(self, stage: str) -> list[FakeCall]:
        return [c for c in self.calls if c.stage_hint == stage]

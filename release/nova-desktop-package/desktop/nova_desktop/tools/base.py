"""Tool abstractions and registry for the Nova agent loop."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any, Optional

from ..agent.approval import ToolRisk


class NovaTool(ABC):
    """Base class for all desktop agent tools."""

    name: str
    description: str
    risk: ToolRisk = ToolRisk.READ
    parameters: dict[str, Any]

    def to_json_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }

    def describe_action(self, arguments: dict[str, Any]) -> str:
        """Human-readable one-sentence summary shown on Approval cards."""
        return f"Jalankan {self.name} dengan argumen {json.dumps(arguments, ensure_ascii=False)}"

    @abstractmethod
    async def execute(self, arguments: dict[str, Any], *, user_id: str) -> dict[str, Any]:
        """Execute tool action and return structured JSON-serializable result."""


class ToolRegistry:
    """Lookup table and schema exporter for registered Nova tools."""

    def __init__(self) -> None:
        self._tools: dict[str, NovaTool] = {}

    def register(self, tool: NovaTool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[NovaTool]:
        return self._tools.get(name)

    def all_tools(self) -> list[NovaTool]:
        return list(self._tools.values())

    def json_schemas(self) -> list[dict[str, Any]]:
        return [t.to_json_schema() for t in self._tools.values()]

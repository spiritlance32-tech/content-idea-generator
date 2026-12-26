"""Base class for all specialist agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from core.llm import LLMClient
from core.models import CampaignState


class BaseAgent(ABC):
    name: str = "BaseAgent"
    system_prompt: str = ""

    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    @abstractmethod
    def run(self, state: CampaignState, feedback: Optional[List[str]] = None) -> Dict[str, Any]:
        """Execute this agent step, update state, and return its structured output."""

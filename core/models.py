"""Shared structured data models passed between agents."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class BrandBrief:
    brand_name: str
    industry: str
    location: str
    objective: str
    target_audience: str
    platforms: List[str]
    brand_voice: str
    budget_tier: str
    duration_weeks: int = 4
    differentiators: List[str] = field(default_factory=list)
    constraints: List[str] = field(default_factory=list)
    cta_goal: str = "DM / WhatsApp enquiry"
    start_date: str = ""
    sprint_focus: str = ""
    avoid_history: List[str] = field(default_factory=list)
    reel_duration_seconds: int = 60

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BrandBrief":
        return cls(
            brand_name=data["brand_name"],
            industry=data["industry"],
            location=data.get("location", "Global"),
            objective=data["objective"],
            target_audience=data["target_audience"],
            platforms=data.get("platforms", ["Instagram"]),
            brand_voice=data.get("brand_voice", "Warm, sharp, authentic"),
            budget_tier=data.get("budget_tier", "Organic-first / low paid boost"),
            duration_weeks=int(data.get("duration_weeks", 4)),
            differentiators=data.get("differentiators", []),
            constraints=data.get("constraints", []),
            cta_goal=data.get("cta_goal", "DM / WhatsApp enquiry"),
            start_date=data.get("start_date", ""),
            sprint_focus=data.get("sprint_focus", ""),
            avoid_history=data.get("avoid_history", []),
            reel_duration_seconds=max(30, min(300, int(data.get("reel_duration_seconds", 60)))),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CampaignState:
    brief: BrandBrief
    research: Dict[str, Any] = field(default_factory=dict)
    concepts: List[Dict[str, Any]] = field(default_factory=list)
    platform_plan: Dict[str, Any] = field(default_factory=dict)
    copy_kit: Dict[str, Any] = field(default_factory=dict)
    production_pack: Dict[str, Any] = field(default_factory=dict)
    content_calendar: List[Dict[str, Any]] = field(default_factory=list)
    growth_plan: Dict[str, Any] = field(default_factory=dict)
    critique: Dict[str, Any] = field(default_factory=dict)
    revision_count: int = 0
    trace: List[Dict[str, Any]] = field(default_factory=list)

    def log(self, agent_name: str, summary: str) -> None:
        self.trace.append(
            {
                "step": len(self.trace) + 1,
                "agent": agent_name,
                "revision": self.revision_count,
                "summary": summary,
            }
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "brief": self.brief.to_dict(),
            "research": self.research,
            "concepts": self.concepts,
            "platform_plan": self.platform_plan,
            "copy_kit": self.copy_kit,
            "production_pack": self.production_pack,
            "content_calendar": self.content_calendar,
            "growth_plan": self.growth_plan,
            "critique": self.critique,
            "revision_count": self.revision_count,
            "trace": self.trace,
        }

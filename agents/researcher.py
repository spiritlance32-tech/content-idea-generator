"""Agent 1: Audience & Market Research Strategist."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from agents.base import BaseAgent
from core.models import CampaignState


class AudienceResearchAgent(BaseAgent):
    name = "AudienceResearchAgent"
    system_prompt = (
        "You are a senior social media strategist and consumer insights researcher. "
        "Analyze the brand brief and output valid JSON with keys: "
        "core_insight (string), audience_triggers (list of 4-5 sharp psychological/cultural triggers), "
        "content_pillars (list of 3-4 objects with name, mix_pct, purpose), "
        "competitive_whitespace (string)."
    )

    def run(self, state: CampaignState, feedback: Optional[List[str]] = None) -> Dict[str, Any]:
        b = state.brief
        user_prompt = (
            f"Brand: {b.brand_name}\nIndustry: {b.industry}\nLocation: {b.location}\n"
            f"Objective: {b.objective}\nTarget Audience: {b.target_audience}\n"
            f"Platforms: {', '.join(b.platforms)}\nDifferentiators: {', '.join(b.differentiators)}\n"
            f"Constraints: {', '.join(b.constraints)}"
        )

        def demo() -> Dict[str, Any]:
            return {
                "core_insight": (
                    f"{b.target_audience} scroll past polished ads but stop for relatable proof, "
                    f"behind-the-scenes energy, and a low-friction first step."
                ),
                "audience_triggers": [
                    "Fear of feeling awkward or out of place as a beginner",
                    f"Desire for an authentic community experience in {b.location}",
                    "Curiosity sparked by transformation stories and real people",
                    "Convenience: knowing exactly what to do next in one tap",
                ],
                "content_pillars": [
                    {"name": "Discovery & Entertainment", "mix_pct": 40, "purpose": "Earn reach, shares, and saves from non-followers"},
                    {"name": "Proof & Community", "mix_pct": 30, "purpose": "Build trust with real faces, reactions, and results"},
                    {"name": "Education & Myths", "mix_pct": 15, "purpose": "Remove beginner hesitation and position authority"},
                    {"name": "Conversion & Offer", "mix_pct": 15, "purpose": f"Drive {b.cta_goal} with clear next steps"},
                ],
                "competitive_whitespace": (
                    "Most competitors post static flyers and promo captions; winning brands own "
                    "personality-led short-form storytelling paired with conversational DM/WhatsApp funnels."
                ),
            }

        result = self.llm.generate_json(self.system_prompt, user_prompt, demo_factory=demo, temperature=0.5)
        state.research = result
        state.log(self.name, f"Identified core insight and {len(result.get('content_pillars', []))} content pillars.")
        return result

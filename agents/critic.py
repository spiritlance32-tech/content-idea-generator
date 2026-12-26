"""Agent 6: Brand Critic & QA Reviewer (drives the self-improvement loop)."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from agents.base import BaseAgent
from core.models import CampaignState


class BrandCriticAgent(BaseAgent):
    name = "BrandCriticAgent"
    system_prompt = (
        "You are a ruthless yet constructive Chief Marketing Officer reviewing a social media campaign draft. "
        "Score 5 dimensions out of 10: Hook Strength, Brand Voice Fit, Funnel Clarity, Originality, Feasibility. "
        "Return valid JSON with keys: overall_score (float 0-10), verdict (string), "
        "scores (list of {dimension, score, note}), revision_instructions (list of specific fixes if score < 8.0)."
    )

    def run(self, state: CampaignState, feedback: Optional[List[str]] = None) -> Dict[str, Any]:
        user_prompt = (
            f"Brand Brief:\n{json.dumps(state.brief.to_dict(), indent=2)}\n\n"
            f"Concepts:\n{json.dumps(state.concepts, indent=2)}\n\n"
            f"Copy Kit:\n{json.dumps(state.copy_kit, indent=2)}\n\n"
            f"Growth Plan:\n{json.dumps(state.growth_plan, indent=2)}"
        )

        def demo() -> Dict[str, Any]:
            if state.revision_count == 0:
                return {
                    "overall_score": 7.1,
                    "verdict": "Solid foundation, but hooks and CTAs feel too generic for cold scroll traffic.",
                    "scores": [
                        {"dimension": "Hook Strength", "score": 6.5, "note": "Opening lines ask broad questions instead of creating tension or contrast."},
                        {"dimension": "Brand Voice Fit", "score": 7.5, "note": "Warm tone is present, needs sharper specificity."},
                        {"dimension": "Funnel Clarity", "score": 7.0, "note": "Add a concrete DM/comment keyword trigger to reduce booking friction."},
                        {"dimension": "Originality", "score": 7.0, "note": "Concept titles read slightly standard; sharpen POV framing."},
                        {"dimension": "Feasibility", "score": 7.5, "note": "Easy to shoot on a smartphone with minimal crew."},
                    ],
                    "revision_instructions": [
                        "Rewrite hooks using tension, contrast, and first-person POV instead of generic questions.",
                        "Sharpen campaign titles and taglines so they feel memorable and unmistakably human.",
                        "Embed specific comment/DM keyword triggers in conversion captions and Story frames.",
                    ],
                }

            return {
                "overall_score": 8.8,
                "verdict": "Approved — sharp hooks, cohesive funnel arc, and low-friction conversion path.",
                "scores": [
                    {"dimension": "Hook Strength", "score": 9.0, "note": "Immediate tension and relatable POV contrast in line 1."},
                    {"dimension": "Brand Voice Fit", "score": 8.8, "note": "Grounded, human, and free of corporate filler."},
                    {"dimension": "Funnel Clarity", "score": 8.7, "note": "Clear keyword DM path from Stories and pinned Reel."},
                    {"dimension": "Originality", "score": 8.5, "note": "Distinct emotional framing compared to standard promo flyers."},
                    {"dimension": "Feasibility", "score": 9.0, "note": "Fully executable on phone camera within weekly cadence."},
                ],
                "revision_instructions": [],
            }

        result = self.llm.generate_json(self.system_prompt, user_prompt, demo_factory=demo, temperature=0.3)
        state.critique = result
        state.log(self.name, f"Scored draft {result.get('overall_score', 0):.1f}/10 — {result.get('verdict', '')}")
        return result

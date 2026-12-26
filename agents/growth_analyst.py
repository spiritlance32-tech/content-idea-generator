"""Agent 5: Growth, KPI & Experimentation Analyst."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from agents.base import BaseAgent
from core.models import CampaignState


class GrowthAnalystAgent(BaseAgent):
    name = "GrowthAnalystAgent"
    system_prompt = (
        "You are a performance and organic growth analyst for social media campaigns. "
        "Define realistic funnel KPIs and testable A/B experiments without fabricating fake benchmarks. "
        "Return valid JSON with keys: kpis (list of {stage, metric, why_it_matters}), "
        "ab_tests (list of {variable, variant_a, variant_b, success_metric}), "
        "distribution_tips (list of strings)."
    )

    def run(self, state: CampaignState, feedback: Optional[List[str]] = None) -> Dict[str, Any]:
        b = state.brief
        user_prompt = (
            f"Objective: {b.objective}\nBudget Tier: {b.budget_tier}\n"
            f"Platforms: {', '.join(b.platforms)}\n"
            f"Concepts:\n{json.dumps(state.concepts, indent=2)}"
        )

        def demo() -> Dict[str, Any]:
            return {
                "kpis": [
                    {"stage": "Top-of-Funnel", "metric": "3-Second Hold Rate & Non-Follower Reach", "why_it_matters": "Proves the opening hook stops cold scrollers."},
                    {"stage": "Mid-Funnel", "metric": "Saves + Shares per 1,000 Views", "why_it_matters": "Strongest organic signal for algorithmic expansion and intent."},
                    {"stage": "Bottom-of-Funnel", "metric": f"DM / Keyword Replies & {b.cta_goal}", "why_it_matters": "Connects content output directly to real enquiries."},
                ],
                "ab_tests": [
                    {
                        "variable": "Opening Hook (0–3s)",
                        "variant_a": "Vulnerable POV text overlay",
                        "variant_b": "Direct question to camera",
                        "success_metric": "3-second hold rate & average watch time",
                    },
                    {
                        "variable": "CTA Placement",
                        "variant_a": "Comment keyword automation",
                        "variant_b": "Bio link + WhatsApp tap",
                        "success_metric": "Qualified enquiry rate per 1,000 reach",
                    },
                ],
                "distribution_tips": [
                    "Reply to every comment in the first 60 minutes with a question to double thread depth.",
                    "Boost only the top 10% organic winners after 48 hours of proof — never boost untested posts.",
                    "Pin the single highest-converting Reel to the top row of the profile grid for the full campaign.",
                ],
            }

        result = self.llm.generate_json(self.system_prompt, user_prompt, demo_factory=demo, temperature=0.4)
        state.growth_plan = result
        state.log(self.name, f"Defined {len(result.get('kpis', []))} funnel KPIs and {len(result.get('ab_tests', []))} A/B tests.")
        return result

"""Agent 3: Platform & Format Architect."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from agents.base import BaseAgent
from core.models import CampaignState


class PlatformArchitectAgent(BaseAgent):
    name = "PlatformArchitectAgent"
    system_prompt = (
        "You are a platform-native social media architect. Map the approved campaign concepts "
        "into channel-specific formats, cadences, visual direction, and a weekly rollout schedule. "
        "Return valid JSON with keys: platforms (list of objects with platform, role, cadence, "
        "formats: list of {format, visual_direction}) and weekly_rollout (list of {week, theme, focus})."
    )

    def run(self, state: CampaignState, feedback: Optional[List[str]] = None) -> Dict[str, Any]:
        b = state.brief
        user_prompt = (
            f"Brand: {b.brand_name}\nPlatforms: {', '.join(b.platforms)}\n"
            f"Duration: {b.duration_weeks} weeks\n"
            f"Concepts:\n{json.dumps(state.concepts, indent=2)}"
        )

        def demo() -> Dict[str, Any]:
            platform_entries = []
            for p in b.platforms:
                platform_entries.append(
                    {
                        "platform": p,
                        "role": "Primary reach, trust-building, and direct enquiry capture"
                        if p.lower() == "instagram"
                        else "Searchable repurposing and authority expansion",
                        "cadence": "4 feed posts + daily Stories per week"
                        if p.lower() == "instagram"
                        else "2–3 repurposed clips or posts per week",
                        "formats": [
                            {
                                "format": "Short-Form Vertical Video (9:16)",
                                "visual_direction": "Fast 1.5s cuts, natural ambient audio under hook text, high-contrast clean typography.",
                            },
                            {
                                "format": "Swipeable Carousel (4:5)",
                                "visual_direction": "Bold editorial cover slide, 1 idea per slide, final slide with single clear CTA.",
                            },
                        ],
                    }
                )

            rollout = [
                {"week": 1, "theme": "Pattern Interrupt & Awareness", "focus": "Launch Top-of-Funnel Reels and spark curiosity polls on Stories."},
                {"week": 2, "theme": "Proof & Objection Handling", "focus": "Publish behind-the-scenes stories, myths carousel, and community highlights."},
                {"week": 3, "theme": "Interactive Community", "focus": "Run Q&A stickers, duet/reaction clips, and spotlight regulars."},
                {"week": 4, "theme": "Conversion Sprint", "focus": f"Stack social proof with urgency reminders driving {b.cta_goal}."},
            ][: max(1, b.duration_weeks)]

            return {"platforms": platform_entries, "weekly_rollout": rollout}

        result = self.llm.generate_json(self.system_prompt, user_prompt, demo_factory=demo, temperature=0.6)
        state.platform_plan = result
        state.log(self.name, f"Mapped execution across {len(result.get('platforms', []))} platform(s) and {len(result.get('weekly_rollout', []))} week(s).")
        return result

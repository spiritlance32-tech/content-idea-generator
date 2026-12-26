"""Agent 2: Creative Concept Director."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from agents.base import BaseAgent
from core.models import CampaignState


class CreativeDirectorAgent(BaseAgent):
    name = "CreativeDirectorAgent"
    system_prompt = (
        "You are an award-winning social media creative director. "
        "Using the brand brief and research insight, generate 3 distinct campaign concepts "
        "covering Top-of-Funnel (Awareness), Mid-Funnel (Community/Consideration), and "
        "Bottom-of-Funnel (Conversion). Return valid JSON with key 'concepts' containing "
        "a list of objects: title, funnel_stage, big_idea, tagline, rationale, hero_format."
    )

    def run(self, state: CampaignState, feedback: Optional[List[str]] = None) -> Dict[str, Any]:
        b = state.brief
        sprint_block = f"\n\nSPRINT FOCUS (prioritize this theme/angle): {b.sprint_focus}" if b.sprint_focus else ""
        avoid_block = (
            "\n\nDO NOT REPEAT these recent concepts/hooks/scripts from previous 14-day sprints:\n- "
            + "\n- ".join(b.avoid_history)
            if b.avoid_history
            else ""
        )
        feedback_block = ""
        if feedback:
            feedback_block = f"\n\nRevise concepts to address critic feedback:\n- " + "\n- ".join(feedback)

        user_prompt = (
            f"Brand Brief:\n{json.dumps(b.to_dict(), indent=2)}\n\n"
            f"Research:\n{json.dumps(state.research, indent=2)}{sprint_block}{avoid_block}{feedback_block}"
        )

        def demo() -> Dict[str, Any]:
            if feedback:
                return {
                    "concepts": [
                        {
                            "title": "POV: First 5 Minutes",
                            "funnel_stage": "Top-of-Funnel (Awareness)",
                            "big_idea": (
                                "Unscripted micro-story Reels contrasting nervous arrival with "
                                "laughing breakthrough 5 minutes in — zero perfectionism, pure human warmth."
                            ),
                            "tagline": "Walk in curious. Walk out hooked.",
                            "rationale": "Sharpens emotional contrast in the first 3 seconds to lift completion and shares.",
                            "hero_format": "15–25s handheld POV Reel with on-screen timestamp overlays",
                        },
                        {
                            "title": "People Behind the Brand",
                            "funnel_stage": "Mid-Funnel (Community)",
                            "big_idea": (
                                "60-second creator-style mini-interviews asking regulars one honest question: "
                                "'What almost stopped you from starting?'"
                            ),
                            "tagline": "Real stories. No scripts.",
                            "rationale": "Directly neutralizes beginner objections using peer proof instead of brand claims.",
                            "hero_format": "Carousel + talking-head Reel clip with native subtitles",
                        },
                        {
                            "title": "48-Hour First-Step Pass",
                            "funnel_stage": "Bottom-of-Funnel (Conversion)",
                            "big_idea": (
                                "Monthly sprint combining Story polls, FAQ stickers, and a keyword DM trigger "
                                "that routes warm leads directly to booking."
                            ),
                            "tagline": "One message gets you in the room.",
                            "rationale": f"Tightens conversion path straight to {b.cta_goal} with clear urgency.",
                            "hero_format": "5-frame Story sequence + pinned Reel with DM keyword automation",
                        },
                    ]
                }

            return {
                "concepts": [
                    {
                        "title": "First-Timer Diaries",
                        "funnel_stage": "Top-of-Funnel (Awareness)",
                        "big_idea": "Short-form clips following first-timers experiencing the brand for the very first time.",
                        "tagline": "Everyone starts somewhere.",
                        "rationale": "High relatability for cold audiences.",
                        "hero_format": "Instagram Reel / Short",
                    },
                    {
                        "title": "Inside the Room",
                        "funnel_stage": "Mid-Funnel (Community)",
                        "big_idea": "Behind-the-scenes culture snapshots highlighting energy, craft, and regulars.",
                        "tagline": "Feel the vibe before you arrive.",
                        "rationale": "Builds affinity and saves.",
                        "hero_format": "Photo carousel + voiceover Reel",
                    },
                    {
                        "title": "This Week's Open Slot",
                        "funnel_stage": "Bottom-of-Funnel (Conversion)",
                        "big_idea": "Direct weekly invitation highlighting upcoming slots and simple booking.",
                        "tagline": "Save your spot this week.",
                        "rationale": f"Drives {b.cta_goal} cleanly.",
                        "hero_format": "Story sequence + reminder post",
                    },
                ]
            }

        result = self.llm.generate_json(self.system_prompt, user_prompt, demo_factory=demo, temperature=0.9)
        state.concepts = result.get("concepts", [])
        state.log(self.name, f"Generated {len(state.concepts)} campaign concepts" + (" (revised)." if feedback else "."))
        return result

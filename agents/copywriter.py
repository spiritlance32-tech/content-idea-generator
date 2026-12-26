"""Agent 4: Copywriting & Hook Specialist."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from agents.base import BaseAgent
from core.models import CampaignState


class CopywriterAgent(BaseAgent):
    name = "CopywriterAgent"
    system_prompt = (
        "You are an expert social media copywriter. Write sharp, human, scroll-stopping copy "
        "matching the brand voice with zero fluff or cringe buzzwords. Return valid JSON with keys: "
        "hooks (list of {angle, line}), captions (list of {concept, format, caption, cta}), "
        "story_sequence (list of {frame, sticker, copy}), hashtags (dict mapping cluster name to tag list)."
    )

    def run(self, state: CampaignState, feedback: Optional[List[str]] = None) -> Dict[str, Any]:
        b = state.brief
        sprint_block = f"\n\nSPRINT FOCUS: {b.sprint_focus}" if b.sprint_focus else ""
        avoid_block = (
            "\n\nDO NOT REPEAT these recent hooks/angles from past sprints:\n- "
            + "\n- ".join(b.avoid_history)
            if b.avoid_history
            else ""
        )
        feedback_block = ""
        if feedback:
            feedback_block = f"\n\nApply these critic revisions:\n- " + "\n- ".join(feedback)

        user_prompt = (
            f"Brand Voice: {b.brand_voice}\nCTA Goal: {b.cta_goal}\n"
            f"Concepts:\n{json.dumps(state.concepts, indent=2)}\n\n"
            f"Platform Plan:\n{json.dumps(state.platform_plan, indent=2)}{sprint_block}{avoid_block}{feedback_block}"
        )

        def demo() -> Dict[str, Any]:
            city_tag = "".join(ch for ch in b.location.split(",")[0] if ch.isalnum())
            brand_tag = "".join(ch for ch in b.brand_name if ch.isalnum())
            if feedback:
                return {
                    "hooks": [
                        {"angle": "Pattern Interrupt", "line": "I almost walked right back out the door. Then minute 5 happened."},
                        {"angle": "Myth Buster", "line": "You don't need to be 'ready' to try this — you just need to show up once."},
                        {"angle": "Local Curiosity", "line": f"The most underrated evening plan in {b.location} isn't another café."},
                        {"angle": "Direct Proof", "line": "3 questions every beginner asks before booking (and the honest answers)."},
                    ],
                    "captions": [
                        {
                            "concept": "POV: First 5 Minutes",
                            "format": "Reel",
                            "caption": (
                                "Every regular here once stood at the doorway wondering if they picked the wrong day. "
                                "Five minutes later, they forgot why they hesitated."
                            ),
                            "cta": f"Comment 'START' or tap our bio to trigger {b.cta_goal}.",
                        },
                        {
                            "concept": "People Behind the Brand",
                            "format": "Carousel",
                            "caption": (
                                "No polished testimonials — just the exact moments that turned first-timers into "
                                "people who never miss a week."
                            ),
                            "cta": "Save this for the week you finally decide to go, or send it to a friend who owes you a plan.",
                        },
                        {
                            "concept": "48-Hour First-Step Pass",
                            "format": "Pinned Reel / Post",
                            "caption": (
                                f"We're opening a limited batch of first-timer spots this week at {b.brand_name}. "
                                "Zero pressure, beginner-friendly from minute one."
                            ),
                            "cta": f"DM 'PASS' now to lock your {b.cta_goal}.",
                        },
                    ],
                    "story_sequence": [
                        {"frame": 1, "sticker": "Poll", "copy": "Be honest — are you waiting for a sign to try something new this week? [Yes / Already in]"},
                        {"frame": 2, "sticker": "Video Clip", "copy": "Real clip from inside the room: 10 seconds of energy, no narration."},
                        {"frame": 3, "sticker": "Question Box", "copy": "What's the #1 thing holding you back? Ask anonymously."},
                        {"frame": 4, "sticker": "Link / DM", "copy": f"Spots open for this week. Tap to complete {b.cta_goal} in under 30 seconds."},
                    ],
                    "hashtags": {
                        "Local Discovery": [f"#{city_tag}", f"#{city_tag}Life", f"#ThingsToDoIn{city_tag}"],
                        "Brand & Community": [f"#{brand_tag}", "#FirstTimerFriendly", "#CommunityVibes"],
                        "Niche Intent": [f"#{''.join(w.title() for w in b.industry.split()[:2])}", "#WeekendPlans", "#TrySomethingNew"],
                    },
                }

            return {
                "hooks": [
                    {"angle": "Curiosity", "line": f"Looking for something new in {b.location}?"},
                    {"angle": "Relatable", "line": "POV: You finally stopped scrolling and tried it."},
                ],
                "captions": [
                    {
                        "concept": "First-Timer Diaries",
                        "format": "Reel",
                        "caption": f"Here's what your first visit to {b.brand_name} actually looks like.",
                        "cta": f"Reach out for {b.cta_goal}.",
                    }
                ],
                "story_sequence": [
                    {"frame": 1, "sticker": "Poll", "copy": "Ready to try something new this week?"},
                ],
                "hashtags": {
                    "Core": [f"#{brand_tag}", f"#{city_tag}"],
                },
            }

        result = self.llm.generate_json(self.system_prompt, user_prompt, demo_factory=demo, temperature=0.85)
        state.copy_kit = result
        state.log(
            self.name,
            f"Drafted {len(result.get('hooks', []))} hooks and {len(result.get('captions', []))} captions"
            + (" (revised)." if feedback else "."),
        )
        return result

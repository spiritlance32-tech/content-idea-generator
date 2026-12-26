"""Agent 5: Production Specialist (14-Day Plan, Max 12 Posts, Complete Reel Scripts & Carousels)."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from agents.base import BaseAgent
from core.models import CampaignState

MAX_PLAN_DAYS = 14
MAX_POSTS = 12


def _format_duration(seconds: int) -> str:
    sec = max(30, min(300, int(seconds)))
    mins, rem = divmod(sec, 60)
    if mins == 0:
        return f"{rem} sec"
    if rem == 0:
        return f"{mins} min"
    return f"{mins} min {rem} sec"


class ContentProducerAgent(BaseAgent):
    name = "ContentProducerAgent"
    system_prompt = (
        "You are a senior social media creative producer and content calendar manager. "
        "Create a focused 14-day (2-week) campaign calendar with AT MOST 12 posts total (Day 1 to Day 14). "
        "Return valid JSON with keys:\n"
        "- content_calendar: list of 8-12 post objects covering ONLY Day 1 through Day 14 (Week 1 and Week 2), "
        "each with {day, week, platform, format, pillar, funnel_stage, concept, hook, caption, cta, hashtags, status}. "
        "Set hashtags to a single space-separated string.\n"
        "- reel_scripts: ONE complete shot-by-shot script object for EVERY Reel/Short/Video entry in content_calendar "
        "(never skip any Reel/Short/Video day). Include exact matching {day, title, concept, duration, hook_timing, "
        "audio_vibe, shots: list of 3-4 objects {time, visual, audio, on_screen_text}}.\n"
        "- carousels: ONE complete slide-by-slide outline for EVERY Carousel entry in content_calendar "
        "(never skip any Carousel day). Include exact matching {day, title, concept, slide_count, "
        "slides: list of 4-5 objects {slide_no, role, headline, body, visual_note}}."
    )

    def run(self, state: CampaignState, feedback: Optional[List[str]] = None) -> Dict[str, Any]:
        b = state.brief
        sprint_block = f"\nSprint Focus (prioritize this theme): {b.sprint_focus}" if b.sprint_focus else ""
        avoid_block = (
            "\nDO NOT REPEAT these recent scripts, carousels, or hooks:\n- "
            + "\n- ".join(b.avoid_history)
            if b.avoid_history
            else ""
        )
        user_prompt = (
            f"Brand: {b.brand_name}\nIndustry: {b.industry}\nLocation: {b.location}\n"
            f"Platforms: {', '.join(b.platforms)}\n"
            f"Schedule Cap: 14-day plan (Day 1 to Day 14), MAX {MAX_POSTS} posts total.\n"
            f"Target Reel Script Length: {_format_duration(b.reel_duration_seconds)} ({b.reel_duration_seconds}s) — "f"scale shots and timestamps to match this exact duration.\n"
            f"CTA Goal: {b.cta_goal}\nConstraints: {', '.join(b.constraints)}\n\n"
            f"Concepts:\n{json.dumps(state.concepts, indent=2)}\n\n"
            f"Copy Kit:\n{json.dumps(state.copy_kit, indent=2)}{sprint_block}{avoid_block}"
        )

        def demo() -> Dict[str, Any]:
            primary = b.platforms[0] if b.platforms else "Instagram"
            target_dur = _format_duration(b.reel_duration_seconds)
            secondary = b.platforms[1] if len(b.platforms) > 1 else primary
            city_tag = "".join(ch for ch in b.location.split(",")[0] if ch.isalnum())
            brand_tag = "".join(ch for ch in b.brand_name if ch.isalnum())
            tags = f"#{brand_tag} #{city_tag} #FirstTimerFriendly"

            calendar = [
                {"day": "Day 1", "week": "Week 1", "platform": primary, "format": "Reel", "pillar": "Discovery & Entertainment", "funnel_stage": "Top-of-Funnel", "concept": "POV: First 5 Minutes", "hook": "I almost walked back out the door. Then minute 5 happened.", "caption": "Every regular once stood at the doorway unsure. Five minutes later, they forgot why they hesitated.", "cta": f"Comment 'START' for {b.cta_goal}.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 2", "week": "Week 1", "platform": primary, "format": "Stories (4 frames)", "pillar": "Education & Myths", "funnel_stage": "Mid-Funnel", "concept": "People Behind the Brand", "hook": "Waiting for a sign to try something new?", "caption": "Poll + 10s raw room clip + Q&A box + DM link sticker.", "cta": f"Tap sticker for {b.cta_goal}.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 4", "week": "Week 1", "platform": primary, "format": "Carousel (5 slides)", "pillar": "Proof & Community", "funnel_stage": "Mid-Funnel", "concept": "People Behind the Brand", "hook": "Still hesitant to try your first session?", "caption": "Slide-by-slide breakdown from Minute 0 to Minute 30.", "cta": f"Save or DM 'START' for {b.cta_goal}.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 5", "week": "Week 1", "platform": secondary, "format": "Reel / Short", "pillar": "Discovery & Entertainment", "funnel_stage": "Top-of-Funnel", "concept": "POV: First 5 Minutes", "hook": f"Most underrated evening plan in {b.location}?", "caption": "Fast 15s cut turning nervous arrival into pure energy.", "cta": "Save for your next evening out.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 7", "week": "Week 1", "platform": primary, "format": "Stories (3 frames)", "pillar": "Proof & Community", "funnel_stage": "Mid-Funnel", "concept": "People Behind the Brand", "hook": "Ask us anything anonymously before you book.", "caption": "Answer top beginner FAQs with warm short video replies.", "cta": f"DM 'PASS' for {b.cta_goal}.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 8", "week": "Week 2", "platform": primary, "format": "Reel", "pillar": "Education & Myths", "funnel_stage": "Mid-Funnel", "concept": "People Behind the Brand", "hook": "3 myths stopping beginners (busted in 18s).", "caption": "You don't need prior experience or a partner to start.", "cta": f"DM 'PASS' for {b.cta_goal}.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 10", "week": "Week 2", "platform": primary, "format": "Carousel (5 slides)", "pillar": "Education & Myths", "funnel_stage": "Mid-Funnel", "concept": "48-Hour First-Step Pass", "hook": "Waiting for a friend to commit?", "caption": "Solo vs. With Friends — why half our newcomers arrive solo.", "cta": f"Comment 'PASS' for {b.cta_goal}.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 11", "week": "Week 2", "platform": secondary, "format": "Reel / Short", "pillar": "Proof & Community", "funnel_stage": "Top-of-Funnel", "concept": "POV: First 5 Minutes", "hook": "Real reaction after 10 minutes inside the room.", "caption": "Candid community clip with natural sound and zero script.", "cta": "Send to someone who needs this plan.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 13", "week": "Week 2", "platform": primary, "format": "Reel", "pillar": "Conversion & Offer", "funnel_stage": "Bottom-of-Funnel", "concept": "48-Hour First-Step Pass", "hook": f"Limited first-timer spots open at {b.brand_name}.", "caption": "Zero-pressure invite detailing what happens and how to book in 30 seconds.", "cta": f"DM 'PASS' now for {b.cta_goal}.", "hashtags": tags, "status": "Planned"},
                {"day": "Day 14", "week": "Week 2", "platform": primary, "format": "Stories (4 frames)", "pillar": "Conversion & Offer", "funnel_stage": "Bottom-of-Funnel", "concept": "48-Hour First-Step Pass", "hook": "Final call for this 2-week beginner batch.", "caption": "Countdown sticker + quick proof screenshot + one-tap booking link.", "cta": f"Tap now for {b.cta_goal}.", "hashtags": tags, "status": "Planned"},
            ]

            reel_scripts = [
                {
                    "day": "Day 1",
                    "title": "POV: Your First 5 Minutes",
                    "concept": "POV: First 5 Minutes",
                    "duration": target_dur,
                    "hook_timing": "0–3s (doorway motion + text contrast)",
                    "audio_vibe": "Ambient room audio fading into upbeat instrumental",
                    "shots": [
                        {"time": "0–3s", "visual": "Handheld doorway shot stepping inside, quick push-in", "audio": "Natural ambience + beat drop at 2.5s", "on_screen_text": "Minute 0: 'Almost walked back out.'"},
                        {"time": "3–8s", "visual": "Whip-pan to host/instructor smiling and welcoming newcomer", "audio": "Music lifts to 40%", "on_screen_text": "Minute 2: 'Wait, everyone is chill.'"},
                        {"time": "8–15s", "visual": "3 quick cuts of laughing, learning, trying the first step", "audio": "Keep real laughter audible", "on_screen_text": "Minute 5: Forgot why I hesitated."},
                        {"time": "15–20s", "visual": "Wide smiling group frame + minimal end card", "audio": "Clean fade-out", "on_screen_text": f"Comment 'START' for {b.cta_goal}"},
                    ],
                },
                {
                    "day": "Day 5",
                    "title": "Most Underrated Evening Plan",
                    "concept": "POV: First 5 Minutes",
                    "duration": target_dur,
                    "hook_timing": "0–2s (quick cut + local callout)",
                    "audio_vibe": "Punchy percussive beat synced to cuts",
                    "shots": [
                        {"time": "0–3s", "visual": "Quick clip scrolling past boring café pics, snap to real energy", "audio": "Snap sound + beat starts", "on_screen_text": f"Not another café in {b.location}"},
                        {"time": "3–10s", "visual": "4 rapid 1.5s cuts showing energy, smiles, movement", "audio": "Rhythmic upbeat groove", "on_screen_text": "Your new after-work reset."},
                        {"time": "10–15s", "visual": "Clean wide frame with subtle CTA overlay", "audio": "Beat lands cleanly", "on_screen_text": "Save for your next evening out"},
                    ],
                },
                {
                    "day": "Day 8",
                    "title": "3 Beginner Myths (Busted in 18s)",
                    "concept": "People Behind the Brand",
                    "duration": target_dur,
                    "hook_timing": "0–3s (eye contact + strike-through text)",
                    "audio_vibe": "Direct voiceover + light lo-fi groove",
                    "shots": [
                        {"time": "0–3s", "visual": "Tight chest-up frame straight to camera", "audio": "Voice: 'You don't need to be ready first.'", "on_screen_text": "3 Myths Stopping You"},
                        {"time": "3–8s", "visual": "B-roll of real beginners laughing & pacing smoothly", "audio": "Voice: 'Myth 1 — everyone is already a pro.'", "on_screen_text": "MYTH 1: Need experience"},
                        {"time": "8–13s", "visual": "Clip of friendly newcomers chatting after class", "audio": "Voice: 'Myth 2 — you need to bring a crew.'", "on_screen_text": "MYTH 2: Can't come solo"},
                        {"time": "13–18s", "visual": "Host points to clean minimal end text", "audio": f"Voice: 'DM PASS for {b.cta_goal}.'", "on_screen_text": "DM 'PASS' to try once"},
                    ],
                },
                {
                    "day": "Day 11",
                    "title": "10 Minutes Inside the Room",
                    "concept": "POV: First 5 Minutes",
                    "duration": target_dur,
                    "hook_timing": "0–2.5s (raw reaction smile)",
                    "audio_vibe": "Authentic room sound with light backing track",
                    "shots": [
                        {"time": "0–3s", "visual": "Candid close-up reaction mid-laugh", "audio": "Natural laugh + light beat", "on_screen_text": "10 mins in. Zero awkwardness."},
                        {"time": "3–11s", "visual": "Tracking shot across the room showing real people engaged", "audio": "Subtle rising groove", "on_screen_text": "Real energy, no scripts."},
                        {"time": "11–16s", "visual": "Warm closing frame with send-to-a-friend cue", "audio": "Clean fade-out", "on_screen_text": "Send to someone who owes you a plan"},
                    ],
                },
                {
                    "day": "Day 13",
                    "title": "First-Timer Spots Open This Week",
                    "concept": "48-Hour First-Step Pass",
                    "duration": target_dur,
                    "hook_timing": "0–3s (direct invite + crisp subtitle)",
                    "audio_vibe": "Warm confident voiceover + soft upbeat bed",
                    "shots": [
                        {"time": "0–3s", "visual": "Host smiling at studio entrance", "audio": f"Voice: 'We opened a few first-timer spots at {b.brand_name}.'", "on_screen_text": "New beginner spots open"},
                        {"time": "3–10s", "visual": "Quick montage: arrival, first step, smiling finish", "audio": "Voice: 'Guided from zero, friendly room, no pressure.'", "on_screen_text": "Beginner-friendly from minute 1"},
                        {"time": "10–15s", "visual": "Phone screen mockup showing 1-tap DM", "audio": "Voice: 'Just DM PASS — takes 30 seconds.'", "on_screen_text": "DM 'PASS'"},
                        {"time": "15–20s", "visual": "Clean minimal end frame with logo", "audio": "Music resolves cleanly", "on_screen_text": f"Book via {b.cta_goal}"},
                    ],
                },
            ]

            carousels = [
                {
                    "day": "Day 4",
                    "title": "What Your First Session Actually Feels Like",
                    "concept": "People Behind the Brand",
                    "slide_count": 5,
                    "slides": [
                        {"slide_no": 1, "role": "Cover Hook", "headline": "Still hesitant to try your first session?", "body": "Here's what actually happens in the first 30 minutes.", "visual_note": "Clean minimal cover, warm candid hero shot"},
                        {"slide_no": 2, "role": "Empathy", "headline": "Minute 0: A little awkward.", "body": "Every regular stood at the door wondering the exact same thing.", "visual_note": "Minimal icon + doorway photo"},
                        {"slide_no": 3, "role": "Proof", "headline": "Minute 10: Basics click.", "body": "Guided step-by-step from zero — zero experience expected.", "visual_note": "Action frame with generous whitespace"},
                        {"slide_no": 4, "role": "Community", "headline": "Minute 30: Phone forgotten.", "body": "Laughing, unwinding, and meeting new people after work.", "visual_note": "Wide candid group moment"},
                        {"slide_no": 5, "role": "CTA Slide", "headline": "Ready for your first evening?", "body": f"Save this post or DM 'START' for {b.cta_goal}.", "visual_note": "Clean solid card + single CTA"},
                    ],
                },
                {
                    "day": "Day 10",
                    "title": "Solo vs. With Friends — Which Is Better?",
                    "concept": "48-Hour First-Step Pass",
                    "slide_count": 5,
                    "slides": [
                        {"slide_no": 1, "role": "Cover Hook", "headline": "Waiting for a friend to commit?", "body": "Swipe before you push it to next month again.", "visual_note": "Bold minimal 2-color editorial cover"},
                        {"slide_no": 2, "role": "Comparison", "headline": "Coming Solo", "body": "Meet people faster, zero scheduling friction, pick your own evening.", "visual_note": "Clean left-aligned card"},
                        {"slide_no": 3, "role": "Comparison", "headline": "Coming With a Friend", "body": "Instant inside jokes, built-in accountability, fun weekend plan.", "visual_note": "Clean twin card"},
                        {"slide_no": 4, "role": "Takeaway", "headline": "Truth: Both work.", "body": "Over half of newcomers arrive solo — and leave knowing names.", "visual_note": "Bold pull-quote slide"},
                        {"slide_no": 5, "role": "CTA Slide", "headline": "Save your spot this week", "body": f"Comment 'PASS' for {b.cta_goal}.", "visual_note": "Minimal CTA + brand mark"},
                    ],
                },
            ]

            return {"content_calendar": calendar, "reel_scripts": reel_scripts, "carousels": carousels}

        result = self.llm.generate_json(self.system_prompt, user_prompt, demo_factory=demo, temperature=0.8)
        raw_cal = (result.get("content_calendar") or [])[:MAX_POSTS]
        cal, reels, cars = _link_schedule_and_assets(
            calendar=raw_cal,
            reel_scripts=result.get("reel_scripts", []),
            carousels=result.get("carousels", []),
            start_date_str=b.start_date,
        )
        state.production_pack = {"reel_scripts": reels, "carousels": cars}
        state.content_calendar = cal
        state.log(
            self.name,
            f"Built 14-day plan with {len(cal)} post(s), {len(reels)} Reel script(s), and {len(cars)} carousel(s).",
        )
        return result


def _parse_start_date(raw: str) -> date:
    if raw:
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            pass
    return date.today() + timedelta(days=1)


def _extract_day_number(day_label: str, fallback: int) -> int:
    m = re.search(r"(\d+)", str(day_label))
    num = int(m.group(1)) if m else fallback
    return max(1, min(MAX_PLAN_DAYS, num))


def _link_schedule_and_assets(
    calendar: List[Dict[str, Any]],
    reel_scripts: List[Dict[str, Any]],
    carousels: List[Dict[str, Any]],
    start_date_str: str,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Assign deterministic Post IDs, 14-day dates, and match scripts/carousels by day first."""
    start_dt = _parse_start_date(start_date_str)

    # Cap to Day 1..14 and at most 12 posts
    calendar = calendar[:MAX_POSTS]
    for idx, row in enumerate(calendar, start=1):
        day_num = _extract_day_number(row.get("day", ""), fallback=min(MAX_PLAN_DAYS, idx))
        pub_dt = start_dt + timedelta(days=day_num - 1)
        row["post_id"] = row.get("post_id") or f"POST-{idx:02d}"
        row["day"] = f"Day {day_num}"
        row["week"] = "Week 1" if day_num <= 7 else "Week 2"
        row["publish_date"] = pub_dt.strftime("%Y-%m-%d (%a)")
        row["linked_asset"] = row.get("linked_asset", "—")

    # Match Reel scripts by exact day first, then concept, then next open Reel slot
    used_reel_posts: set[str] = set()
    for idx, reel in enumerate(reel_scripts, start=1):
        asset_id = f"REEL-{idx:02d}"
        reel["asset_id"] = asset_id
        reel_day = str(reel.get("day", "")).strip().lower()
        reel_concept = str(reel.get("concept", "")).lower()

        candidates = [
            row for row in calendar
            if row["post_id"] not in used_reel_posts
            and any(k in str(row.get("format", "")).lower() for k in ("reel", "short", "video"))
        ]
        target = next(
            (row for row in candidates if reel_day and reel_day == str(row.get("day", "")).strip().lower()),
            next(
                (row for row in candidates if reel_concept and reel_concept in str(row.get("concept", "")).lower()),
                candidates[0] if candidates else None,
            ),
        )
        if target:
            used_reel_posts.add(target["post_id"])
            reel["post_id"] = target["post_id"]
            reel["day"] = target["day"]
            reel["publish_date"] = target["publish_date"]
            reel["platform"] = target.get("platform", "")
            target["linked_asset"] = asset_id
        else:
            reel.setdefault("post_id", "—")
            reel.setdefault("day", "TBD")
            reel.setdefault("publish_date", "Unscheduled")
            reel.setdefault("platform", "")

    # Match Carousels by exact day first, then concept, then next open Carousel slot
    used_car_posts: set[str] = set()
    for idx, car in enumerate(carousels, start=1):
        asset_id = f"CAR-{idx:02d}"
        car["asset_id"] = asset_id
        car_day = str(car.get("day", "")).strip().lower()
        car_concept = str(car.get("concept", "")).lower()

        candidates = [
            row for row in calendar
            if row["post_id"] not in used_car_posts
            and "carousel" in str(row.get("format", "")).lower()
        ]
        target = next(
            (row for row in candidates if car_day and car_day == str(row.get("day", "")).strip().lower()),
            next(
                (row for row in candidates if car_concept and car_concept in str(row.get("concept", "")).lower()),
                candidates[0] if candidates else None,
            ),
        )
        if target:
            used_car_posts.add(target["post_id"])
            car["post_id"] = target["post_id"]
            car["day"] = target["day"]
            car["publish_date"] = target["publish_date"]
            car["platform"] = target.get("platform", "")
            target["linked_asset"] = asset_id
        else:
            car.setdefault("post_id", "—")
            car.setdefault("day", "TBD")
            car.setdefault("publish_date", "Unscheduled")
            car.setdefault("platform", "")

    return calendar, reel_scripts, carousels

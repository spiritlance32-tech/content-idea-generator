"""Streamlit web UI for the 7-agent Social Media Campaign Builder."""

from __future__ import annotations

import json
from datetime import date, timedelta
import os
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

try:
    from dotenv import load_dotenv
    load_dotenv(override=True)
except ImportError:
    pass

from core.exporters import build_calendar_csv, build_calendar_xlsx
from core.history import (
    delete_campaign,
    format_history_label,
    get_recent_avoid_list,
    get_storage_backend,
    list_campaigns,
    load_campaign,
    save_campaign,
    state_from_dict,
)
from core.llm import AVAILABLE_MODELS, LLMClient
from core.models import BrandBrief, CampaignState
from core.orchestrator import CampaignOrchestrator
from core.renderer import render_markdown

# ---------------------------------------------------------------------------
# Page config & minimal styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Campaign Agent",
    page_icon="📣",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        overflow-y: auto !important;
        -webkit-overflow-scrolling: touch;
      }
      .block-container { padding-top: 1.5rem; padding-bottom: 6rem; max-width: 1280px; }
      div[data-testid="stMetric"] {
        border: 1px solid rgba(128,128,128,0.22);
        border-radius: 10px;
        padding: 12px 16px;
        background: rgba(128,128,128,0.04);
      }
      .card {
        border: 1px solid rgba(128,128,128,0.22);
        border-radius: 12px;
        padding: 16px 18px;
        margin-bottom: 12px;
        background: rgba(128,128,128,0.03);
      }
      .card-label {
        font-size: 0.72rem;
        font-weight: 600;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        opacity: 0.65;
        margin-bottom: 4px;
      }
      .card-title { font-size: 1.1rem; font-weight: 700; margin: 0 0 6px 0; }
      .tagline { font-style: italic; opacity: 0.85; margin: 0 0 10px 0; }
      .chip {
        display: inline-block;
        padding: 3px 10px;
        margin: 2px 4px 2px 0;
        border-radius: 999px;
        font-size: 0.8rem;
        border: 1px solid rgba(128,128,128,0.28);
        background: rgba(128,128,128,0.08);
      }
      .stTabs [data-baseweb="tab-list"] { gap: 4px; flex-wrap: wrap; }
      .stTabs [data-baseweb="tab"] { padding: 8px 14px; font-weight: 500; }
      [data-testid="stCodeBlock"] pre, [data-testid="stCodeBlock"] code {
        white-space: pre-wrap !important;
        word-break: break-word !important;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Secrets & env bridge (safe locally when secrets.toml doesn't exist)
# ---------------------------------------------------------------------------
try:
    if "GEMINI_API_KEY" in st.secrets:
        os.environ["GEMINI_API_KEY"] = str(st.secrets["GEMINI_API_KEY"])
    if "GEMINI_MODEL" in st.secrets:
        os.environ["GEMINI_MODEL"] = str(st.secrets["GEMINI_MODEL"])
    if "SUPABASE_URL" in st.secrets:
        os.environ["SUPABASE_URL"] = str(st.secrets["SUPABASE_URL"])
    if "SUPABASE_KEY" in st.secrets:
        os.environ["SUPABASE_KEY"] = str(st.secrets["SUPABASE_KEY"])
    if "LLM_PROVIDER" in st.secrets:
        os.environ["LLM_PROVIDER"] = str(st.secrets["LLM_PROVIDER"])
    if "GROQ_API_KEY" in st.secrets:
        os.environ["GROQ_API_KEY"] = str(st.secrets["GROQ_API_KEY"])
    if "GROQ_MODEL" in st.secrets:
        os.environ["GROQ_MODEL"] = str(st.secrets["GROQ_MODEL"])
except (StreamlitSecretNotFoundError, FileNotFoundError):
    pass


def render_chip_group(items: list[str]) -> None:
    st.markdown("".join(f'<span class="chip">{item}</span>' for item in items), unsafe_allow_html=True)


def generate_quick_caption(
    llm: LLMClient,
    brief: BrandBrief,
    research: dict,
    idea_text: str,
    platform: str,
    fmt: str,
    tone: str,
    length: str,
    cta: str,
    variations: int = 4,
    avoid_lines: list[str] | None = None,
    single_angle: str | None = None,
    active_offer: str = "",
    proof_stats: str = "",
    banned_words: str = "",
    reference_examples: str = "",
) -> list[dict]:
    """Single fast LLM call generating at least 4 sharp, brand-grounded caption variations."""
    count = 1 if single_angle else max(4, int(variations))
    core_insight = research.get("core_insight", "")
    triggers = research.get("audience_triggers", [])
    diffs = brief.differentiators or []
    constraints = brief.constraints or []

    if single_angle:
        angles = [f"{single_angle} (take a completely fresh hook, scene, and phrasing)"]
    else:
        angles = [
            "Contrarian / Pattern Interrupt (challenge a common myth or excuse in line 1)",
            "Micro-Story / Relatable Scene (open with a vivid real-life moment, time, or setting)",
            "Tactical / Value-First (concrete breakdown of what to expect, tips, or steps)",
            "Community / Social Proof (highlight real belonging, peer energy, and specific outcome)",
            "Direct Problem-Solution (name the friction, show the fix, crisp frictionless CTA)",
            "Conversation Starter / Question (built specifically to spark comments and saves)",
        ][:count]

    system_prompt = (
        "You are a senior direct-response and brand copywriter who writes like a sharp human "
        "social media manager — NOT a generic AI. Every caption must be concrete, punchy, and "
        "anchored in the brand's actual facts, locations, and audience triggers.\n\n"
        "STRICT RULES:\n"
        "1. NEVER use generic AI filler or clichés such as: 'unlock your potential', 'elevate', "
        "'unleash', 'take it to the next level', 'step out of your comfort zone', 'transform your life', "
        "'dive into', 'game-changer', 'whether you're a beginner or a pro', 'don't miss out', "
        "'join us on this journey', 'magic happens', or 'link in bio to learn more'.\n"
        + (f"1b. CLIENT BANNED WORDS/PHRASES (STRICTLY FORBIDDEN): {banned_words}\n" if banned_words.strip() else "")
        + "2. Weave in specific details from the brand facts, city/neighborhoods, or post topic "
        "instead of abstract hype.\n"
        "3. Write crisp, scannable line breaks. The FIRST line ('hook') must earn the 'more' tap "
        "in under 12 words.\n"
        "4. Return ONLY valid JSON with key 'variations': a list of EXACTLY the requested number "
        "of objects, each with: 'angle' (string), 'hook' (string), 'caption' (full ready-to-post "
        "caption string including the hook and clean line breaks), 'cta' (string), "
        "'why_it_works' (1 short sentence), and 'hashtags' (list of 5-8 specific, non-spammy tags)."
    )

    angles_block = "\n".join(f"{i}. {a}" for i, a in enumerate(angles, start=1))
    user_prompt = (
        f"BRAND CONTEXT:\n"
        f"- Brand: {brief.brand_name} ({brief.industry})\n"
        f"- Location: {brief.location}\n"
        f"- Audience: {brief.target_audience}\n"
        f"- Differentiators: {' | '.join(diffs) if diffs else 'None listed'}\n"
        f"- Constraints: {' | '.join(constraints) if constraints else 'None'}\n"
        f"- Core Discovery Insight: {core_insight or 'N/A'}\n"
        f"- Audience Triggers: {' | '.join(str(t) for t in triggers) if triggers else 'N/A'}\n"
        f"- Sprint Focus: {brief.sprint_focus or 'N/A'}\n"
        f"- Active Offer: {active_offer.strip() or 'None specified'}\n"
        f"- Proof / Stats to weave in: {proof_stats.strip() or 'None specified'}\n"
        + (
            f"\nREFERENCE HOOKS / CAPTIONS TO MATCH IN RHYTHM & VOICE (do NOT copy verbatim — mirror cadence, bluntness, formatting, and specificity):\n{reference_examples.strip()}\n\n"
            if reference_examples.strip()
            else "\n"
        )
        + f"POST BRIEF:\n"
        f"- Platform: {platform}\n"
        f"- Format: {fmt}\n"
        f"- Tone/Voice: {tone}\n"
        f"- Target Length: {length}\n"
        f"- CTA Goal: {cta}\n"
        f"- Topic / Discovery:\n{idea_text}\n\n"
        f"Write EXACTLY {count} distinct captions — one for each angle below:\n{angles_block}"
        + (
            "\n\nDO NOT REPEAT OR CLOSELY PARAPHRASE THESE PREVIOUS HOOKS/OPENINGS:\n"
            + "\n".join(f"- {line}" for line in (avoid_lines or []) if line)
            if avoid_lines
            else ""
        )
    )

    def _demo_factory() -> dict:
        return {
            "variations": [
                {
                    "angle": angle.split(" (")[0],
                    "hook": f"Still telling yourself you'll try it 'next weekend' in {brief.location}?",
                    "caption": (
                        f"Still telling yourself you'll try it 'next weekend' in {brief.location}?\n\n"
                        f"Topic: {idea_text[:140]}\n\n"
                        f"Pick one slot, show up as you are, and judge it after 60 minutes."
                    ),
                    "cta": cta,
                    "why_it_works": "Names a real hesitation instead of pushing generic hype.",
                    "hashtags": ["#BengaluruLife", "#AfterWork", "#CommunityVibes", "#TrySomethingNew", "#ReelsIndia"],
                }
                for angle in angles
            ]
        }

    data = llm.generate_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        demo_factory=_demo_factory,
        temperature=0.9 if (avoid_lines or single_angle) else 0.82,
    )
    items = data.get("variations", [])
    return items if isinstance(items, list) else []




def _infer_shoot_group(text: str) -> str:
    low = (text or "").lower()
    if any(k in low for k in ("outdoor", "street", "exterior", "walk", "commute", "cafe", "terrace", "parking")):
        return "Outdoor / Entrance / Street"
    if any(k in low for k in ("close-up", "closeup", "hands", "product", "desk", "flatlay", "table", "screen", "macro")):
        return "Close-Up / Tabletop / Product"
    if any(k in low for k in ("talking head", "speak", "to camera", "selfie", "founder", "coach", "stylist", "doctor", "mentor", "q&a")):
        return "Talking-Head / Founder / Staff"
    if any(k in low for k in ("class", "floor", "studio", "gym", "salon", "plant", "factory", "showroom", "campus", "group", "community", "behind the scenes", "bts")):
        return "Main Space / Floor / BTS Action"
    return "Main Space / Flexible Setup"


def build_shoot_checklist(state: CampaignState) -> list[dict]:
    """Auto-group all Reels & Carousels into a filmable 2-hour batch shoot list."""
    pack = state.production_pack or {}
    grouped: dict[str, list[dict]] = {}

    for reel in pack.get("reel_scripts", []):
        shots = reel.get("shots", [])
        visuals = " ".join(str(s.get("visual", "")) for s in shots)
        first_visual = shots[0].get("visual", "") if shots else ""
        bucket = _infer_shoot_group(f"{reel.get('title', '')} {visuals}")
        grouped.setdefault(bucket, []).append({
            "asset_id": reel.get("asset_id", "REEL"),
            "post_id": reel.get("post_id", "—"),
            "publish_date": reel.get("publish_date", "—"),
            "type": "Reel",
            "title": reel.get("title", "Reel"),
            "duration_or_slides": reel.get("duration", "60s"),
            "framing": f"9:16 vertical · Start frame: {first_visual[:90]}" if first_visual else "9:16 vertical smartphone",
            "audio": reel.get("audio_vibe", "Original / trending audio"),
            "shot_count": len(shots),
        })

    for car in pack.get("carousels", []):
        slides = car.get("slides", [])
        notes = " ".join(str(sl.get("visual_note", "")) for sl in slides)
        first_note = slides[0].get("visual_note", "") if slides else ""
        bucket = _infer_shoot_group(f"{car.get('title', '')} {notes}")
        grouped.setdefault(bucket, []).append({
            "asset_id": car.get("asset_id", "CAR"),
            "post_id": car.get("post_id", "—"),
            "publish_date": car.get("publish_date", "—"),
            "type": "Carousel",
            "title": car.get("title", "Carousel"),
            "duration_or_slides": f"{car.get('slide_count', len(slides))} slides",
            "framing": f"4:5 vertical photos/templates · Cover: {first_note[:90]}" if first_note else "4:5 vertical clean stills",
            "audio": "N/A (static stills / graphic slides)",
            "shot_count": len(slides),
        })

    return [{"location_group": k, "items": v} for k, v in grouped.items()]


def render_shoot_list_md(state: CampaignState, groups: list[dict]) -> str:
    lines = [
        f"# Shoot-Day Batch Checklist — {state.brief.brand_name}",
        f"Start Date: {state.brief.start_date or 'TBD'} | Location: {state.brief.location}",
        "",
    ]
    for g in groups:
        lines.append(f"## {g['location_group']} ({len(g['items'])} assets)")
        for it in g["items"]:
            lines.append(
                f"- [ ] **{it['asset_id']} ({it['post_id']})** — {it['type']}: {it['title']} "
                f"({it['duration_or_slides']}, publish {it['publish_date']})"
            )
            lines.append(f"  - Framing: {it['framing']}")
            lines.append(f"  - Audio: {it['audio']}")
        lines.append("")
    return "\n".join(lines)


def generate_dm_scripts(
    llm: LLMClient,
    brief: BrandBrief,
    research: dict,
    calendar_rows: list[dict],
    active_offer: str = "",
    proof_stats: str = "",
    banned_words: str = "",
) -> list[dict]:
    """Single fast LLM call generating 3-message WhatsApp/DM conversion flows for lead-gen posts."""
    lead_posts = [
        row for row in calendar_rows
        if any(k in str(row.get("funnel_stage", "")).lower() for k in ("bottom", "mid", "convert", "lead", "consider", "bofu", "mofu"))
        or any(k in str(row.get("cta", "")).lower() for k in ("dm", "whatsapp", "book", "quote", "enquir", "trial", "visit", "call"))
    ]
    if not lead_posts:
        lead_posts = calendar_rows[:5]
    lead_posts = lead_posts[:6]

    posts_summary = "\n".join(
        f"- {r.get('post_id', 'POST')} ({r.get('format', '')}, {r.get('platform', '')}): "
        f"Hook='{r.get('hook', '')}' | CTA='{r.get('cta', '')}'"
        for r in lead_posts
    )

    system_prompt = (
        "You are a sharp WhatsApp & Instagram DM conversion specialist. "
        "Write concise, human, non-pushy 3-message follow-up sequences that convert warm enquiries "
        "into bookings/orders/site visits without sounding robotic or salesy. "
        "Never use clichés or banned words. "
        "Return ONLY valid JSON with key 'scripts': a list of objects each containing: "
        "'post_id' (string), 'trigger_keyword' (string, e.g. 'TRIAL' or 'PRICE'), "
        "'post_angle' (short string), "
        "'msg_1_instant' (string — warm reply within 2 min that delivers value + asks 1 easy question), "
        "'msg_2_qualify' (string — removes main objection + offers 2 concrete slots/options), "
        "'msg_3_nudge' (string — friendly 24h follow-up if no reply), "
        "and 'closing_tip' (1 short sentence)."
    )

    banned_note = f"\nBANNED WORDS: {banned_words}" if banned_words.strip() else ""
    user_prompt = (
        f"Brand: {brief.brand_name} ({brief.industry})\n"
        f"Location: {brief.location}\n"
        f"Audience: {brief.target_audience}\n"
        f"Voice: {brief.brand_voice}\n"
        f"Primary CTA Goal: {brief.cta_goal}\n"
        f"Active Offer: {active_offer.strip() or 'None specified'}\n"
        f"Proof / Stats: {proof_stats.strip() or 'None specified'}\n"
        f"Core Insight: {research.get('core_insight', '')}"
        f"{banned_note}\n\n"
        f"Lead-gen posts to write DM/WhatsApp flows for:\n{posts_summary}"
    )

    def _demo_factory() -> dict:
        return {
            "scripts": [
                {
                    "post_id": row.get("post_id", f"POST-{idx:02d}"),
                    "trigger_keyword": "INFO",
                    "post_angle": row.get("format", "Reel"),
                    "msg_1_instant": (
                        f"Hey! Thanks for messaging {brief.brand_name}. "
                        f"{'We currently have: ' + active_offer + '. ' if active_offer else ''}"
                        "Quick question so I share the right slot—are you looking for weekdays or weekends?"
                    ),
                    "msg_2_qualify": (
                        "Awesome, we keep it super simple for first-timers. "
                        "I can hold either Tue 7 PM or Sat 11 AM for you—which works better?"
                    ),
                    "msg_3_nudge": (
                        "Hey, just checking in before we close this week's slots—want me to save one for you, "
                        "or should I ping you next week?"
                    ),
                    "closing_tip": "Give 2 specific time choices instead of an open-ended 'let me know'.",
                }
                for idx, row in enumerate(lead_posts, start=1)
            ]
        }

    data = llm.generate_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        demo_factory=_demo_factory,
        temperature=0.65,
    )
    items = data.get("scripts", [])
    return items if isinstance(items, list) else []

# ---------------------------------------------------------------------------
# Sidebar controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Settings")
    has_any_key = bool(os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY"))
    demo_mode = st.toggle(
        "Demo mode (no API key)",
        value=not has_any_key,
        help="Uses built-in mock responses so you can preview the full UI without spending API quota.",
    )
    env_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
    if env_provider == "groq" or (os.getenv("GROQ_API_KEY") and not os.getenv("GEMINI_API_KEY")):
        default_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    else:
        default_model = os.getenv("GEMINI_MODEL", AVAILABLE_MODELS[0])
    model_options = list(AVAILABLE_MODELS)
    if default_model not in model_options:
        model_options.insert(0, default_model)
    model_name = st.selectbox(
        "AI Model (Groq / Gemini)",
        options=model_options,
        index=model_options.index(default_model),
        help="Models with '/' route to Groq (needs GROQ_API_KEY). Gemini models automatically fail over on 503/429 spikes.",
    )
    active_provider = "Groq" if ("/" in model_name or env_provider == "groq") else "Gemini"
    st.caption(f"Provider: **{'Demo (mock)' if demo_mode else active_provider}**")
    threshold = st.slider("QA Pass Score", 5.0, 9.5, 8.0, 0.5)
    max_revisions = st.number_input("Max Revisions", min_value=0, max_value=4, value=2)
    avoid_repeats = st.toggle(
        "Avoid repeating past campaigns",
        value=True,
        help="Reads your last 3 saved runs for this brand from Supabase/SQLite and steers the next 14-day plan toward fresh ideas.",
    )

    if st.session_state.get("campaign_state"):
        st.divider()
        if st.button("New Brief / Reset", use_container_width=True):
            st.session_state.pop("campaign_state", None)
            st.session_state.pop("active_history_id", None)
            st.rerun()

    st.divider()
    st.subheader("Saved History")
    st.caption(f"Storage: **{get_storage_backend()}**")
    try:
        history_rows = list_campaigns(limit=25)
    except Exception as exc:
        st.error(f"History connection error: {exc}")
        history_rows = []
    if history_rows:
        labels = {row["id"]: format_history_label(row) for row in history_rows}
        selected_id = st.selectbox(
            "Past campaigns",
            options=list(labels.keys()),
            format_func=lambda cid: labels[cid],
            label_visibility="collapsed",
        )
        hc1, hc2 = st.columns(2)
        if hc1.button("Load", use_container_width=True):
            loaded = load_campaign(selected_id)
            if loaded:
                st.session_state["campaign_state"] = loaded
                st.session_state["active_history_id"] = selected_id
                st.rerun()
        if hc2.button("Delete", use_container_width=True):
            delete_campaign(selected_id)
            if st.session_state.get("active_history_id") == selected_id:
                st.session_state.pop("campaign_state", None)
                st.session_state.pop("active_history_id", None)
            st.rerun()
    else:
        st.caption("Generated campaigns will appear here automatically.")

    uploaded_json = st.file_uploader("Restore from JSON backup", type=["json"], label_visibility="collapsed")
    if uploaded_json is not None:
        file_key = f"{uploaded_json.name}:{uploaded_json.size}"
        if st.session_state.get("last_imported_file") != file_key:
            try:
                restored = state_from_dict(json.loads(uploaded_json.getvalue().decode("utf-8")))
                new_id = save_campaign(restored, mode="IMPORTED")
                st.session_state["campaign_state"] = restored
                st.session_state["active_history_id"] = new_id
                st.session_state["last_imported_file"] = file_key
                st.rerun()
            except Exception as exc:
                st.error(f"Could not import JSON: {exc}")


# ---------------------------------------------------------------------------
# Industry / Category Presets (auto-fills the brief form when switched)
# ---------------------------------------------------------------------------
CATEGORY_PRESETS: dict[str, dict] = {
    "Dance School / Performing Arts": {
        "audiences": [
            "Working professionals (22–38) looking for after-work social hobbies",
            "Complete beginners (18–35) nervous about dancing with zero experience",
            "College students & young adults (18–26) seeking weekend community & fun",
            "Couples & engaged pairs (24–40) wanting date-night or wedding dance prep",
            "Fitness-curious adults (25–45) bored of regular gym workouts",
        ],
        "objectives": [
            "Increase reach, engagement, and trial class enquiries",
            "Fill upcoming beginner evening & weekend batches",
            "Drive attendance for weekend socials & workshops",
            "Boost referrals, renewals & student community pride",
            "Generate corporate team-building & private event enquiries",
        ],
        "brand_name": "",
        "industry": "Dance Studio / Performing Arts",
        "location": "",
        "platforms": ["Instagram", "YouTube Shorts"],
        "objective": "Increase reach, engagement, and trial class enquiries",
        "target_audience": "Working professionals (22–38) looking for after-work social hobbies",
        "brand_voice": "Energetic, welcoming, confident, community-first",
        "cta_goal": "WhatsApp or DM trial class booking",
        "sprint_focus": "e.g., Promote evening beginner batches, weekend workshops, or open-house trials",
        "differentiators": (
            "e.g., Beginner-friendly structured curriculum\n"
            "Styles taught (list your dance forms)\n"
            "Branch locations & flexible batch timings"
        ),
        "constraints": "Shootable on smartphone\nClean, minimal visuals",
    },
    "Salon / Spa / Grooming": {
        "audiences": [
            "Men & women (20–45) looking for trusted haircuts, hair color, skin & bridal care",
            "Working professionals (24–40) needing quick weekday grooming & hair-spa care",
            "Brides, grooms & families (22–45) planning weddings or festive events",
            "College students & young adults (18–26) chasing fresh styles & budget combos",
            "Local residents (28–55) prioritizing hygiene, senior stylists & consistent service",
        ],
        "objectives": [
            "Drive local awareness, service bookings, and repeat visits",
            "Fill slow weekday grooming & hair-spa slots",
            "Generate bridal, pre-bridal & party makeup enquiries",
            "Promote keratin, color & skin transformation packages",
            "Build neighborhood trust through stylist expertise & hygiene",
        ],
        "brand_name": "",
        "industry": "Unisex Salon & Grooming",
        "location": "Bengaluru, India",
        "platforms": ["Instagram", "YouTube Shorts"],
        "objective": "Drive local awareness, service bookings, and repeat visits",
        "target_audience": "Men & women (20–45) looking for trusted haircuts, hair color, skin & bridal care",
        "brand_voice": "Modern, reassuring, stylish, approachable",
        "cta_goal": "Book an appointment via WhatsApp or call",
        "sprint_focus": "e.g., Weekday grooming combos, keratin/hair-spa transformations & bridal trials",
        "differentiators": (
            "Trained senior stylists & hygienic workstations\n"
            "Transparent pricing with personalized consultations\n"
            "Walk-ins and easy WhatsApp slot booking"
        ),
        "constraints": "Before/after visuals in natural lighting\nSmartphone-shootable reels",
    },
    "Gym / Fitness Studio": {
        "audiences": [
            "Students & working professionals (18–45) focused on fat loss, strength, and consistency",
            "Complete gym beginners (20–38) who feel intimidated lifting alone",
            "Busy corporate professionals (26–45) wanting structured 45–60 min sessions",
            "Women (22–45) seeking safe, supportive strength & mobility coaching",
            "Experienced lifters & athletes (20–40) looking for serious equipment & PT",
        ],
        "objectives": [
            "Generate free trial walk-ins, PT enquiries, and annual memberships",
            "Fill morning & off-peak strength/conditioning batches",
            "Sell high-ticket 1-on-1 personal training packages",
            "Build trust with real member transformations & form tips",
            "Drive renewals & friend-referral sign-ups",
        ],
        "brand_name": "",
        "industry": "Gym & Strength Training Studio",
        "location": "Bengaluru, India",
        "platforms": ["Instagram", "YouTube Shorts"],
        "objective": "Generate free trial walk-ins, PT enquiries, and annual memberships",
        "target_audience": "Students & working professionals (18–45) focused on fat loss, strength, and consistency",
        "brand_voice": "Direct, motivating, disciplined, no-nonsense",
        "cta_goal": "Book a free trial session via WhatsApp",
        "sprint_focus": "e.g., Beginner strength coaching, morning batch energy & transformation stories",
        "differentiators": (
            "Dedicated strength, cardio & functional zones\n"
            "Certified floor trainers who correct form\n"
            "Community-driven vibe with beginner-friendly plans"
        ),
        "constraints": "Real member clips over stock footage\nClear on-screen form cues",
    },
    "Regular School / K–12 & Education": {
        "audiences": [
            "Parents (28–48) seeking strong academics, values, sports, and holistic development",
            "Young parents (25–36) exploring pre-primary, kindergarten & early learning",
            "Relocating & IT-corridor families (30–46) comparing safe nearby campuses",
            "Parents of teens (38–52) focused on board prep, STEM labs & career readiness",
            "Alumni & local community families looking at extracurricular & summer programs",
        ],
        "objectives": [
            "Build parent trust, showcase student life, and drive admission enquiries",
            "Fill upcoming academic year admissions & campus tour slots",
            "Highlight STEM labs, arts, sports & holistic achievements",
            "Share parent testimonials & teacher credibility stories",
            "Boost awareness for summer camps & open-house events",
        ],
        "brand_name": "",
        "industry": "K–12 School / Educational Institution",
        "location": "Bengaluru, India",
        "platforms": ["Instagram", "YouTube Shorts", "LinkedIn"],
        "objective": "Build parent trust, showcase student life, and drive admission enquiries",
        "target_audience": "Parents (28–48) seeking strong academics, values, sports, and holistic development",
        "brand_voice": "Warm, credible, thoughtful, future-ready",
        "cta_goal": "Schedule a campus tour / admission enquiry",
        "sprint_focus": "e.g., Admissions open 2026–27, STEM labs, sports achievements & parent testimonials",
        "differentiators": (
            "Balanced focus on academics, arts, and athletics\n"
            "Experienced faculty & low student-teacher ratio\n"
            "Safe, modern campus with active parent communication"
        ),
        "constraints": "Keep tone respectful and reassuring for parents\nPrioritize real campus moments",
    },
    "E-Commerce / D2C Brand": {
        "audiences": [
            "Online shoppers (20–40) comparing quality, reviews, and everyday value",
            "Value-conscious Gen Z & millennials (18–30) discovering products via Reels",
            "Busy urban professionals (25–42) willing to pay for convenience & reliability",
            "Gift buyers (22–45) shopping for birthdays, anniversaries & festive hampers",
            "Repeat customers & brand fans looking for bundles, refills & early drops",
        ],
        "objectives": [
            "Drive product discovery, website traffic, saves, and checkout conversions",
            "Push bestseller problem-solution demos & unboxing reels",
            "Launch a new product drop or seasonal/festive bundle",
            "Build trust with real customer reviews & UGC proof",
            "Retarget & convert warm followers into first-time buyers",
        ],
        "brand_name": "",
        "industry": "E-Commerce / Direct-to-Consumer",
        "location": "India",
        "platforms": ["Instagram", "YouTube Shorts"],
        "objective": "Drive product discovery, website traffic, saves, and checkout conversions",
        "target_audience": "Online shoppers (20–40) comparing quality, reviews, and everyday value",
        "brand_voice": "Crisp, witty, product-obsessed, transparent",
        "cta_goal": "Shop via link in bio / DM for product link",
        "sprint_focus": "e.g., Bestseller problem-solution demos, unboxing reels & festive bundle offers",
        "differentiators": (
            "Fast pan-India shipping & easy returns\n"
            "High repeat-customer rating & honest ingredients/specs\n"
            "Direct pricing without retail middlemen"
        ),
        "constraints": "Hook in first 2 seconds with product in frame\nClear price/offer callouts",
    },
    "Apparel & Clothing Brand": {
        "audiences": [
            "Style-conscious shoppers (18–38) looking for versatile, well-fitted outfits",
            "Young professionals (23–35) wanting clean workwear-to-weekend silhouettes",
            "Gen Z trendsetters (18–26) shopping seasonal drops & streetwear aesthetics",
            "Festive & occasion buyers (22–48) seeking quality fabrics & thoughtful tailoring",
            "Minimalist shoppers (25–42) who prefer durable basics over fast-fashion clutter",
        ],
        "objectives": [
            "Grow brand desire, collection saves, and online/in-store orders",
            "Build hype & waitlist for an upcoming seasonal drop",
            "Drive styling saves with '1 piece styled 3 ways' content",
            "Clear slow-moving inventory with bundle or weekend offers",
            "Showcase fabric quality, fit, and inclusive sizing trust",
        ],
        "brand_name": "",
        "industry": "Apparel & Fashion Brand",
        "location": "India",
        "platforms": ["Instagram", "YouTube Shorts"],
        "objective": "Grow brand desire, collection saves, and online/in-store orders",
        "target_audience": "Style-conscious shoppers (18–38) looking for versatile, well-fitted outfits",
        "brand_voice": "Minimal, editorial, confident, trend-aware",
        "cta_goal": "Shop the drop / DM 'LOOK' for the link",
        "sprint_focus": "e.g., 1 piece styled 3 ways, fabric close-ups & new seasonal drop countdown",
        "differentiators": (
            "Breathable fabrics tailored for Indian weather\n"
            "Inclusive sizing & clean, repeatable silhouettes\n"
            "Small-batch drops with consistent fit"
        ),
        "constraints": "Clean, minimal art direction\nShow fabric drape, fit & movement",
    },
    "Manufacturing / Industrial B2B": {
        "audiences": [
            "Procurement heads, OEM buyers, engineers, and factory owners (30–55)",
            "Supply-chain & sourcing managers evaluating reliable ISO-certified vendors",
            "Product engineers & R&D teams needing custom tooling, tolerances & samples",
            "Distributors, wholesalers & industrial dealers seeking bulk supply partners",
            "MSME founders & plant managers upgrading machinery or reducing defects",
        ],
        "objectives": [
            "Build authority, showcase factory capability, and generate B2B RFQ leads",
            "Attract OEM buyers, procurement heads & distributor partners",
            "Showcase ISO quality checks, machinery & production scale",
            "Drive spec-sheet downloads & sample-order requests",
            "Build pre-event & post-event buzz for trade expos",
        ],
        "brand_name": "",
        "industry": "Manufacturing & Industrial B2B",
        "location": "Bengaluru, India",
        "platforms": ["LinkedIn", "YouTube Shorts", "Instagram"],
        "objective": "Build authority, showcase factory capability, and generate B2B RFQ leads",
        "target_audience": "Procurement heads, OEM buyers, engineers, and factory owners (30–55)",
        "brand_voice": "Authoritative, precise, reliable, engineering-first",
        "cta_goal": "Request a quote / DM or email for spec sheet",
        "sprint_focus": "e.g., Inside-the-plant process reels, quality checks, tolerances & client case studies",
        "differentiators": (
            "Consistent ISO-grade quality & on-time dispatch\n"
            "In-house tooling, testing & custom batch capability\n"
            "Decades of reliable B2B supply track record"
        ),
        "constraints": "Focus on real machines, QC tests & specs\nZero hype — lead with proof",
    },
    "Hardware / Tools & Building Supplies": {
        "audiences": [
            "Contractors, architects, carpenters, builders, and DIY homeowners (25–55)",
            "Site supervisors & procurement leads needing urgent ready-stock bulk orders",
            "Interior designers & architects sourcing durable fittings & reliable brands",
            "Electricians, plumbers & technicians comparing pro-grade tool durability",
            "First-time homeowners & DIYers (26–48) planning renovations or repairs",
        ],
        "objectives": [
            "Drive showroom footfall, contractor bulk orders, and product enquiries",
            "Generate WhatsApp price-list & dealer-pricing requests",
            "Educate builders/DIY buyers with durability & A-vs-B tests",
            "Promote new arrivals, power-tool demos & site-ready stock",
            "Build architect, carpenter & contractor referral trust",
        ],
        "brand_name": "",
        "industry": "Hardware, Tools & Building Supplies",
        "location": "Bengaluru, India",
        "platforms": ["Instagram", "YouTube Shorts", "LinkedIn"],
        "objective": "Drive showroom footfall, contractor bulk orders, and product enquiries",
        "target_audience": "Contractors, architects, carpenters, builders, and DIY homeowners (25–55)",
        "brand_voice": "Practical, straightforward, knowledgeable, dependable",
        "cta_goal": "WhatsApp for price list / Visit showroom",
        "sprint_focus": "e.g., Tool durability tests, comparison reels (A vs B) & bulk contractor deals",
        "differentiators": (
            "Authorized dealer with genuine warranty products\n"
            "Ready stock for urgent site requirements\n"
            "Honest sizing & installation guidance"
        ),
        "constraints": "Demo products in real hands/workplaces\nAlways include use-case & spec",
    },
    "Real Estate / Developers & Brokers": {
        "audiences": [
            "First-time homebuyers, families, and NRIs/investors (28–55)",
            "IT professionals & dual-income couples (27–40) upgrading near work corridors",
            "NRIs & long-term investors (32–60) evaluating appreciation, RERA & rental yield",
            "Growing families (32–50) looking for 3BHK+, schools & safe gated communities",
            "Business owners & founders seeking commercial offices or retail spaces",
        ],
        "objectives": [
            "Generate qualified site-visit bookings and buyer/investor enquiries",
            "Drive 'DM BROCHURE' leads for an active project launch",
            "Educate first-time buyers on location, commute & floor plans",
            "Build NRI & long-term investor trust with market data",
            "Sell ready-to-move or limited remaining inventory units",
        ],
        "brand_name": "",
        "industry": "Real Estate & Property Advisory",
        "location": "Bengaluru, India",
        "platforms": ["Instagram", "YouTube Shorts", "LinkedIn"],
        "objective": "Generate qualified site-visit bookings and buyer/investor enquiries",
        "target_audience": "First-time homebuyers, families, and NRIs/investors (28–55)",
        "brand_voice": "Trustworthy, calm, consultative, transparent",
        "cta_goal": "Book a private site visit / DM 'BROCHURE'",
        "sprint_focus": "e.g., Honest walkthrough reels, neighborhood commute reality & floor-plan breakdowns",
        "differentiators": (
            "RERA-registered & clear legal documentation\n"
            "Hyper-local knowledge of pricing & upcoming infra\n"
            "Zero-pressure guided site visits"
        ),
        "constraints": "Lead with exact location, config & practical trade-offs\nAvoid clickbait claims",
    },
    "Cafe / Restaurant / Bakery": {
        "audiences": [
            "Food lovers, remote workers, couples & friend groups (18–40)",
            "Remote workers & freelancers (22–36) searching for quiet Wi-Fi & good coffee",
            "Weekend friend groups & college crowds (18–30) hunting aesthetic hangouts",
            "Families & couples (26–50) booking dinners, celebrations & custom cakes",
            "Local office teams (24–45) ordering lunch combos, desserts & catering",
        ],
        "objectives": [
            "Drive weekend footfall, table reservations, and delivery orders",
            "Promote signature dishes, new seasonal menu & chef specials",
            "Fill weekday afternoons with work-from-cafe & combo offers",
            "Generate custom cake, catering & group-booking enquiries",
            "Turn local foodies into repeat regulars & UGC sharers",
        ],
        "brand_name": "",
        "industry": "Cafe / Restaurant & F&B",
        "location": "Bengaluru, India",
        "platforms": ["Instagram", "YouTube Shorts"],
        "objective": "Drive weekend footfall, table reservations, and delivery orders",
        "target_audience": "Food lovers, remote workers, couples & friend groups (18–40)",
        "brand_voice": "Warm, sensory, playful, appetizing",
        "cta_goal": "Reserve a table / Order via link in bio",
        "sprint_focus": "e.g., Signature dish pours, kitchen prep ASMR, weekend specials & work-from-cafe spots",
        "differentiators": (
            "Freshly prepared signature menu made in-house\n"
            "Inviting ambience great for hangouts or work\n"
            "Consistent taste & attentive service"
        ),
        "constraints": "Close-up natural-light food shots\nKeep captions short & craving-led",
    },
    "Clinic / Dental / Healthcare": {
        "audiences": [
            "Local families & working adults (24–60) looking for ethical, gentle care",
            "Working professionals (25–42) putting off routine check-ups & cleanings",
            "Parents (28–45) seeking reassuring pediatric, dental & preventive family care",
            "Adults (22–45) exploring cosmetic upgrades like aligners, whitening or skin care",
            "Seniors & caregivers (50–75) prioritizing clear diagnosis & minimal wait times",
        ],
        "objectives": [
            "Build patient trust, educate on treatments, and drive consultation bookings",
            "Generate enquiries for preventive check-ups & dental cleanings",
            "Myth-bust common treatment fears with calm doctor Q&As",
            "Promote high-value care (aligners, implants, skin/hair consults)",
            "Showcase clinic hygiene, modern equipment & gentle care",
        ],
        "brand_name": "",
        "industry": "Clinic / Dental & Healthcare",
        "location": "Bengaluru, India",
        "platforms": ["Instagram", "YouTube Shorts", "LinkedIn"],
        "objective": "Build patient trust, educate on treatments, and drive consultation bookings",
        "target_audience": "Local families & working adults (24–60) looking for ethical, gentle care",
        "brand_voice": "Calm, empathetic, clear, medically grounded",
        "cta_goal": "Book a consultation via WhatsApp or call",
        "sprint_focus": "e.g., Myth-busting doctor Q&As, hygiene walkthroughs & simple preventive care tips",
        "differentiators": (
            "Qualified specialists with modern diagnostic gear\n"
            "Transparent treatment plans & gentle approach\n"
            "Strict sterilization & minimal wait times"
        ),
        "constraints": "No exaggerated medical claims or fear-mongering\nEducational, reassuring tone",
    },
    "Tech / SaaS / Agency": {
        "audiences": [
            "Founders, product managers, marketers, and SMB operators (24–48)",
            "Early-stage startup founders looking to ship faster with lean teams",
            "Marketing & growth leads tired of slow manual workflows & low ROI",
            "Product & engineering leaders evaluating reliable tools & tech partners",
            "Local business owners (28–55) ready to modernize websites, leads & automation",
        ],
        "objectives": [
            "Build thought leadership, inbound DMs, and demo/discovery calls",
            "Generate qualified leads with teardown & 'DM AUDIT' posts",
            "Showcase product demos, workflows & measurable client ROI",
            "Launch a new feature, integration, or free lead magnet",
            "Build founder trust & hire top engineering/design talent",
        ],
        "brand_name": "",
        "industry": "Tech / B2B SaaS / Digital Agency",
        "location": "Global / India",
        "platforms": ["LinkedIn", "X", "Instagram"],
        "objective": "Build thought leadership, inbound DMs, and demo/discovery calls",
        "target_audience": "Founders, product managers, marketers, and SMB operators (24–48)",
        "brand_voice": "Sharp, insightful, direct, fluff-free",
        "cta_goal": "Book a 15-min demo / DM 'AUDIT'",
        "sprint_focus": "e.g., Teardowns, before/after workflow demos, contrarian takes & real metrics",
        "differentiators": (
            "Saves hours of manual work with measurable ROI\n"
            "Simple onboarding & real human support\n"
            "Proven client case studies"
        ),
        "constraints": "Lead with concrete outcomes & numbers\nAvoid buzzwords",
    },
    "Custom (Start Fresh)": {
        "audiences": [
            "Working professionals (22–40) in urban India",
            "Local families & homeowners (28–55)",
            "Students & young adults (18–26)",
            "Business owners, founders & B2B decision-makers (28–55)",
            "Online shoppers comparing quality, reviews & value",
        ],
        "objectives": [
            "Increase brand awareness, reach, and engagement",
            "Generate qualified enquiries / WhatsApp or DM leads",
            "Drive website traffic, bookings, or direct sales",
            "Launch a new product, service, or seasonal offer",
            "Build customer trust, reviews & repeat referrals",
        ],
        "brand_name": "",
        "industry": "",
        "location": "",
        "platforms": ["Instagram", "YouTube Shorts"],
        "objective": "",
        "target_audience": "",
        "brand_voice": "",
        "cta_goal": "",
        "sprint_focus": "e.g., New launch, seasonal offer, or specific product/service focus",
        "differentiators": "",
        "constraints": "",
    },
}

# ---------------------------------------------------------------------------
# Header & Brief Form
# ---------------------------------------------------------------------------
st.title("Social Media Campaign Builder")
st.caption("7-agent team · Strategy → Concepts → Calendar → Reel Scripts & Carousels → Copy → KPIs → QA Critic")

has_result = "campaign_state" in st.session_state

with st.expander("Campaign Brief", expanded=False):
    _preset_keys = list(CATEGORY_PRESETS.keys())
    _default_preset_idx = _preset_keys.index("Custom (Start Fresh)") if "Custom (Start Fresh)" in _preset_keys else 0
    preset_name = st.selectbox(
        "Business Category Preset (auto-fills starter brief below)",
        options=_preset_keys,
        index=_default_preset_idx,
        key="category_preset",
    )
    preset = CATEGORY_PRESETS[preset_name]
    pkey = "".join(ch.lower() if ch.isalnum() else "_" for ch in preset_name)

    with st.form("brief_form"):
        col1, col2 = st.columns(2)
        with col1:
            brand_name = st.text_input(
                "Brand Name",
                value=preset["brand_name"],
                placeholder="Enter your brand / business name",
                key=f"brand_{pkey}",
            )
            industry = st.text_input(
                "Industry / Niche",
                value=preset["industry"],
                placeholder="e.g., Unisex Salon, Powerlifting Gym, D2C Skincare",
                key=f"industry_{pkey}",
            )
            location = st.text_input(
                "Location / Market",
                value=preset["location"],
                placeholder="e.g., Bengaluru, India / Pan-India / Global",
                key=f"location_{pkey}",
            )
            platforms = st.multiselect(
                "Platforms",
                ["Instagram", "YouTube Shorts", "LinkedIn", "X"],
                default=preset["platforms"],
                key=f"platforms_{pkey}",
            )
        with col2:
            obj_choices = list(preset.get("objectives", [preset["objective"]])) + ["Custom (type your own)"]
            selected_obj = st.selectbox(
                "Objective (pick preset or choose Custom)",
                options=obj_choices,
                index=0,
                key=f"objective_sel_{pkey}",
            )
            custom_obj = st.text_input(
                "Custom Objective (used only when 'Custom' is selected above)",
                value="",
                placeholder="Type your specific campaign goal...",
                key=f"objective_custom_{pkey}",
            )
            objective = custom_obj.strip() if selected_obj == "Custom (type your own)" else selected_obj
            aud_choices = list(preset.get("audiences", [preset["target_audience"]])) + ["Custom (type your own)"]
            selected_aud = st.selectbox(
                "Target Audience (pick preset or choose Custom)",
                options=aud_choices,
                index=0,
                key=f"audience_sel_{pkey}",
            )
            custom_aud = st.text_input(
                "Custom Target Audience (used only when 'Custom' is selected above)",
                value="",
                placeholder="Describe who you want to reach...",
                key=f"audience_custom_{pkey}",
            )
            target_audience = custom_aud.strip() if selected_aud == "Custom (type your own)" else selected_aud
            brand_voice = st.text_input(
                "Brand Voice",
                value=preset["brand_voice"],
                placeholder="e.g., Friendly, bold, trustworthy, minimal",
                key=f"voice_{pkey}",
            )
            cta_goal = st.text_input(
                "CTA Goal",
                value=preset["cta_goal"],
                placeholder="e.g., WhatsApp booking, Link in bio, Request a quote",
                key=f"cta_{pkey}",
            )

        dcol1, dcol2, dcol3 = st.columns([1.4, 1.4, 1.2])
        dcol1.text_input("Plan Scope", value="14-day plan (max 12 posts)", disabled=True)
        duration_weeks = 2
        reel_duration_seconds = dcol2.slider(
            "Target Reel Length (30s – 5 min)",
            min_value=30,
            max_value=300,
            value=60,
            step=15,
            format="%ds",
        )
        mins, rem = divmod(reel_duration_seconds, 60)
        dcol2.caption(f"Selected: **{mins}m {rem:02d}s**" if mins else f"Selected: **{rem}s**")
        start_date = dcol3.date_input("Campaign Start Date", value=date.today() + timedelta(days=1))

        sp1, sp2 = st.columns(2)
        sprint_focus = sp1.text_input(
            "Sprint Focus / Angle (optional — keeps every 14-day cycle fresh)",
            placeholder=preset["sprint_focus"],
            key=f"sprint_{pkey}",
        )
        winning_post = sp2.text_input(
            "Winning Post from Last Sprint (optional — doubles down on what worked)",
            placeholder="e.g., 30s beginner FAQ Reel got 18 WhatsApp DMs & 420 saves",
            key=f"winning_{pkey}",
        )

        with st.expander("Optional: Offer, Proof/Stats, Banned Words & Guardrails", expanded=False):
            oc1, oc2 = st.columns(2)
            active_offer = oc1.text_input(
                "Active Offer / Lead Magnet",
                value="",
                placeholder="e.g., Free trial class, ₹999 weekday combo, 10% off first bulk order",
                key=f"offer_{pkey}",
            )
            banned_words = oc2.text_input(
                "Banned Words / Phrases (comma-separated)",
                value="",
                placeholder="e.g., cheap, discount, hustle, unleash, elevate",
                key=f"banned_{pkey}",
            )
            proof_stats = st.text_area(
                "Proof / Stats / Credibility (one per line)",
                value="",
                placeholder="e.g., 4.9★ on Google (600+ reviews)\nFounded in 1998\n2,000+ active members",
                height=70,
                key=f"proof_{pkey}",
            )
            reference_examples = st.text_area(
                "Reference Hooks / Captions (optional — paste 1–2 examples whose tone & rhythm you love)",
                value="",
                placeholder="Paste 1–2 real past captions or competitor hooks here to mirror their style (never copied verbatim).",
                height=80,
                key=f"ref_examples_{pkey}",
            )
            diff_text = st.text_area(
                "What makes the brand different? (one per line)",
                value=preset["differentiators"],
                height=90,
                key=f"diff_{pkey}",
            )
            const_text = st.text_area(
                "Constraints / Guardrails (one per line)",
                value=preset["constraints"],
                height=70,
                key=f"const_{pkey}",
            )

        submitted = st.form_submit_button("Generate Campaign", type="primary", use_container_width=True)

if submitted:
    if not brand_name.strip() or not industry.strip():
        st.warning("Please enter at least a **Brand Name** and **Industry / Niche** before generating.")
        st.stop()
    if not objective.strip():
        st.warning("Please pick a predefined **Objective** or type one in **Custom Objective**.")
        st.stop()
    if not target_audience.strip():
        st.warning("Please pick a predefined **Target Audience** or type one in **Custom Target Audience**.")
        st.stop()
    avoid_items: list[str] = []
    if avoid_repeats:
        try:
            avoid_items = get_recent_avoid_list(brand_name.strip(), limit=3)
        except Exception:
            avoid_items = []

    offer_clean = active_offer.strip()
    proof_lines = [line.strip() for line in proof_stats.splitlines() if line.strip()]
    banned_clean = banned_words.strip()

    merged_diffs = [line.strip() for line in diff_text.splitlines() if line.strip()]
    merged_diffs.extend(f"[PROOF] {line}" for line in proof_lines)

    merged_consts = [line.strip() for line in const_text.splitlines() if line.strip()]
    ref_clean = reference_examples.strip()
    if banned_clean:
        merged_consts.append(f"NEVER USE THESE WORDS OR PHRASES: {banned_clean}")
    if ref_clean:
        merged_consts.append(
            f"REFERENCE VOICE EXAMPLES (match cadence & punch, do not copy verbatim): {ref_clean}"
        )

    merged_focus_parts = []
    if offer_clean:
        merged_focus_parts.append(f"ACTIVE OFFER: {offer_clean}")
    if sprint_focus.strip():
        merged_focus_parts.append(sprint_focus.strip())
    if winning_post.strip():
        merged_focus_parts.append(f"WINNING POST TO DOUBLE DOWN ON: {winning_post.strip()}")

    brief = BrandBrief(
        brand_name=brand_name.strip(),
        industry=industry.strip(),
        location=location.strip(),
        objective=objective.strip(),
        target_audience=target_audience.strip(),
        platforms=platforms or ["Instagram"],
        brand_voice=brand_voice.strip(),
        budget_tier="Organic-first with selective boosting",
        duration_weeks=duration_weeks,
        differentiators=merged_diffs,
        constraints=merged_consts,
        cta_goal=cta_goal.strip(),
        start_date=start_date.isoformat(),
        sprint_focus=" | ".join(merged_focus_parts),
        avoid_history=avoid_items,
        reel_duration_seconds=reel_duration_seconds,
    )
    st.session_state["campaign_copy_controls"] = {
        "active_offer": offer_clean,
        "proof_stats": "\n".join(proof_lines),
        "banned_words": banned_clean,
        "reference_examples": ref_clean,
    }

    with st.status("Building your campaign...", expanded=True) as status:
        if avoid_items:
            st.write(f"Loaded {len(avoid_items)} past concept/hook/script items to avoid repeating.")
        st.write("Running 7 specialist agents + QA critic loop...")
        llm = LLMClient(demo=demo_mode, model=model_name)
        state = CampaignOrchestrator(
            llm=llm,
            quality_threshold=threshold,
            max_revisions=int(max_revisions),
        ).run(brief)
        status.update(
            label=f"Campaign ready — QA score {state.critique.get('overall_score')}/10",
            state="complete",
            expanded=False,
        )

    saved_mode = "DEMO" if llm.demo else "LIVE"
    saved_id = save_campaign(state, mode=saved_mode)
    st.session_state["campaign_state"] = state
    st.session_state["active_history_id"] = saved_id
    st.rerun()


# ---------------------------------------------------------------------------
# Standalone Quick Caption Generator (outside tabs — works anytime!)
# ---------------------------------------------------------------------------
_active_state: CampaignState | None = st.session_state.get("campaign_state")
_qc_brief = (
    _active_state.brief
    if _active_state is not None
    else BrandBrief(
        brand_name=brand_name.strip() or preset["brand_name"] or preset_name,
        industry=industry.strip() or preset["industry"] or preset_name,
        location=location.strip() or preset["location"] or "India",
        objective=objective.strip() or (preset.get("objectives", [""])[0]),
        target_audience=target_audience.strip() or (preset.get("audiences", [""])[0]),
        platforms=platforms or preset["platforms"],
        brand_voice=brand_voice.strip() or preset["brand_voice"],
        budget_tier="Organic-first with selective boosting",
        duration_weeks=2,
        differentiators=[ln.strip() for ln in diff_text.splitlines() if ln.strip()],
        constraints=[ln.strip() for ln in const_text.splitlines() if ln.strip()],
        cta_goal=cta_goal.strip() or preset["cta_goal"],
        sprint_focus=sprint_focus.strip(),
    )
)
_qc_research = _active_state.research if _active_state is not None else {}
_qc_calendar = _active_state.content_calendar if _active_state is not None else []
_qc_concepts = _active_state.concepts if _active_state is not None else []

with st.expander(
    "Quick Caption Generator (4–6 sharp captions in 1 click)",
    expanded=False,
):
    st.caption(
        "Works anytime—before or after generating a full campaign. Automatically uses your active campaign discovery or the selected category preset."
    )

    source_options = ["Custom discovery / topic"]
    source_map: dict[str, str] = {}
    for row in _qc_calendar:
        label = f"{row.get('post_id', 'POST')} · {row.get('day', '')} · {row.get('format', '')} — {row.get('hook', '')[:50]}"
        source_options.append(label)
        source_map[label] = (
            f"Post: {row.get('post_id', '')} ({row.get('format', '')} on {row.get('platform', '')})\n"
            f"Pillar: {row.get('pillar', '')} | Funnel: {row.get('funnel_stage', '')}\n"
            f"Existing hook: {row.get('hook', '')}\n"
            f"Existing draft: {row.get('caption', '')}"
        )
    for idx, c in enumerate(_qc_concepts, start=1):
        label = f"Concept {idx} · {c.get('title', 'Concept')} ({c.get('funnel_stage', '')})"
        source_options.append(label)
        source_map[label] = (
            f"Concept: {c.get('title', '')}\n"
            f"Tagline: {c.get('tagline', '')}\n"
            f"Big Idea: {c.get('big_idea', '')}"
        )

    picked_source = st.selectbox("Start from a discovery, post, or custom idea", source_options, key="qc_source")
    default_idea = source_map.get(picked_source, "")

    with st.form("quick_caption_form"):
        qc_idea = st.text_area(
            "What is this post about?",
            value=default_idea,
            placeholder="e.g., Specific offer, product feature, branch highlight, transformation, or event angle for this post.",
            height=100,
        )
        qc1, qc2, qc3 = st.columns(3)
        qc_platform = qc1.selectbox("Platform", ["Instagram", "YouTube Shorts", "LinkedIn", "X"], key="qc_platform")
        qc_format = qc2.selectbox("Format", ["Reel", "Carousel", "Static Post", "Story"], key="qc_format")
        qc_length = qc3.selectbox(
            "Caption Length",
            ["Short & punchy (2–3 lines)", "Medium (4–6 lines)", "Storytelling (7–10 lines)"],
            key="qc_length",
        )
        qc4, qc5, qc6 = st.columns([2, 2, 1])
        qc_tone = qc4.text_input("Tone / Voice", value=_qc_brief.brand_voice, key="qc_tone")
        qc_cta = qc5.text_input("CTA", value=_qc_brief.cta_goal, key="qc_cta")
        qc_vars = qc6.selectbox("Variations", [4, 5, 6], index=0, key="qc_vars")

        copy_ctrl = st.session_state.get("campaign_copy_controls", {})
        derived_offer = copy_ctrl.get("active_offer", "")
        if not derived_offer and "ACTIVE OFFER:" in (_qc_brief.sprint_focus or ""):
            derived_offer = _qc_brief.sprint_focus.split("ACTIVE OFFER:", 1)[1].split("|", 1)[0].strip()
        derived_proof = copy_ctrl.get("proof_stats", "")
        if not derived_proof:
            derived_proof = "\n".join(
                d.replace("[PROOF]", "").strip() for d in (_qc_brief.differentiators or []) if d.startswith("[PROOF]")
            )
        derived_banned = copy_ctrl.get("banned_words", "")
        if not derived_banned:
            for c_item in (_qc_brief.constraints or []):
                if "NEVER USE THESE WORDS OR PHRASES:" in c_item:
                    derived_banned = c_item.split("NEVER USE THESE WORDS OR PHRASES:", 1)[1].strip()
                    break
        derived_ref = copy_ctrl.get("reference_examples", "")
        if not derived_ref:
            for c_item in (_qc_brief.constraints or []):
                if "REFERENCE VOICE EXAMPLES" in c_item and ":" in c_item:
                    derived_ref = c_item.split(":", 1)[1].strip()
                    break

        qco1, qco2 = st.columns(2)
        qc_offer = qco1.text_input("Active Offer (optional)", value=derived_offer, key="qc_offer")
        qc_banned = qco2.text_input("Banned Words (comma-separated)", value=derived_banned, key="qc_banned")
        qc_proof = st.text_input("Proof / Stats (optional)", value=derived_proof.replace("\n", " | "), key="qc_proof")
        qc_ref = st.text_area(
            "Reference Hooks / Captions (optional — paste 1–2 examples to match tone & rhythm)",
            value=derived_ref,
            placeholder="Paste 1–2 hooks or captions you love — the AI will mirror their punch and cadence without copying.",
            height=70,
            key="qc_ref",
        )

        qc_submit = st.form_submit_button("Generate Captions", type="primary", use_container_width=True)

    if qc_submit:
        if not qc_idea.strip():
            st.warning("Add a short topic or pick a post/concept above first.")
        else:
            with st.spinner("Writing captions..."):
                qc_llm = LLMClient(demo=demo_mode, model=model_name)
                results = generate_quick_caption(
                    llm=qc_llm,
                    brief=_qc_brief,
                    research=_qc_research,
                    idea_text=qc_idea.strip(),
                    platform=qc_platform,
                    fmt=qc_format,
                    tone=qc_tone.strip() or _qc_brief.brand_voice,
                    length=qc_length,
                    cta=qc_cta.strip() or _qc_brief.cta_goal,
                    variations=int(qc_vars),
                    active_offer=qc_offer.strip(),
                    proof_stats=qc_proof.strip(),
                    banned_words=qc_banned.strip(),
                    reference_examples=qc_ref.strip(),
                )
            st.session_state["quick_captions"] = results
            st.session_state["qc_last_params"] = {
                "idea_text": qc_idea.strip(),
                "platform": qc_platform,
                "fmt": qc_format,
                "tone": qc_tone.strip() or _qc_brief.brand_voice,
                "length": qc_length,
                "cta": qc_cta.strip() or _qc_brief.cta_goal,
                "variations": int(qc_vars),
                "active_offer": qc_offer.strip(),
                "proof_stats": qc_proof.strip(),
                "banned_words": qc_banned.strip(),
                "reference_examples": qc_ref.strip(),
            }
            st.session_state["qc_seen_hooks"] = [x.get("hook", "") for x in results if x.get("hook")]

    qc_results = st.session_state.get("quick_captions", [])
    if qc_results:
        hcol, rcol, ccol = st.columns([3, 1.5, 0.9])
        hcol.subheader(f"Generated Captions ({len(qc_results)})")
        regen_all = rcol.button("Regenerate Fresh Batch", use_container_width=True, key="qc_regen_all")
        if ccol.button("Clear", use_container_width=True, key="qc_clear"):
            st.session_state.pop("quick_captions", None)
            st.session_state.pop("qc_seen_hooks", None)
            st.session_state.pop("qc_last_params", None)
            st.rerun()

        if regen_all and st.session_state.get("qc_last_params"):
            lp = st.session_state["qc_last_params"]
            seen = st.session_state.get("qc_seen_hooks", [])
            with st.spinner("Writing a fresh batch (avoiding previous hooks)..."):
                qc_llm = LLMClient(demo=demo_mode, model=model_name)
                fresh = generate_quick_caption(
                    llm=qc_llm,
                    brief=_qc_brief,
                    research=_qc_research,
                    idea_text=lp["idea_text"],
                    platform=lp["platform"],
                    fmt=lp["fmt"],
                    tone=lp["tone"],
                    length=lp["length"],
                    cta=lp["cta"],
                    variations=lp["variations"],
                    avoid_lines=seen[-16:],
                    active_offer=lp.get("active_offer", ""),
                    proof_stats=lp.get("proof_stats", ""),
                    banned_words=lp.get("banned_words", ""),
                    reference_examples=lp.get("reference_examples", ""),
                )
            if fresh:
                st.session_state["quick_captions"] = fresh
                st.session_state["qc_seen_hooks"] = (seen + [x.get("hook", "") for x in fresh if x.get("hook")])[-24:]
                st.rerun()

        grid_cols = st.columns(2)
        for i, item in enumerate(qc_results, start=1):
            with grid_cols[(i - 1) % 2]:
                with st.container(border=True):
                    st.markdown(f"**Option {i} · {item.get('angle', 'Caption')}**")
                    if item.get("hook"):
                        st.markdown(f"**Hook:** {item['hook']}")
                    st.code(item.get("caption", ""), language=None, wrap_lines=True)
                    if item.get("cta"):
                        st.markdown(f"**CTA:** {item['cta']}")
                    if item.get("why_it_works"):
                        st.caption(f"Why this angle works: {item['why_it_works']}")
                    raw_tags = item.get("hashtags", [])
                    tag_list = raw_tags if isinstance(raw_tags, list) else str(raw_tags).split()
                    if tag_list:
                        render_chip_group(tag_list)
                    if _qc_calendar:
                        target_labels = [
                            f"{row.get('post_id', f'POST-{j+1:02d}')} · {row.get('day', '')} · {row.get('format', '')}"
                            for j, row in enumerate(_qc_calendar)
                        ]
                        target_idx = st.selectbox(
                            "Apply to post",
                            options=range(len(_qc_calendar)),
                            format_func=lambda idx: target_labels[idx],
                            key=f"qc_target_{i}",
                            label_visibility="collapsed",
                        )
                    b1, b2 = st.columns(2)
                    if _qc_calendar and b2.button("Save to Calendar", key=f"qc_apply_{i}", use_container_width=True):
                        tgt = _active_state.content_calendar[target_idx]
                        if item.get("hook"):
                            tgt["hook"] = item["hook"]
                        if item.get("caption"):
                            tgt["caption"] = item["caption"]
                        if item.get("cta"):
                            tgt["cta"] = item["cta"]
                        if tag_list:
                            tgt["hashtags"] = tag_list
                        st.session_state["campaign_state"] = _active_state
                        st.success(f"Saved Option {i} → {tgt.get('post_id', 'post')}!")
                    if b1.button("Regenerate", key=f"qc_regen_one_{i}", use_container_width=True):
                        lp = st.session_state.get("qc_last_params")
                        if lp:
                            seen = st.session_state.get("qc_seen_hooks", [])
                            with st.spinner(f"Rewriting Option {i}..."):
                                qc_llm = LLMClient(demo=demo_mode, model=model_name)
                                replacement = generate_quick_caption(
                                    llm=qc_llm,
                                    brief=_qc_brief,
                                    research=_qc_research,
                                    idea_text=lp["idea_text"],
                                    platform=lp["platform"],
                                    fmt=lp["fmt"],
                                    tone=lp["tone"],
                                    length=lp["length"],
                                    cta=lp["cta"],
                                    variations=1,
                                    avoid_lines=seen[-16:],
                                    single_angle=item.get("angle", "Fresh alternative"),
                                    active_offer=lp.get("active_offer", ""),
                                    proof_stats=lp.get("proof_stats", ""),
                                    banned_words=lp.get("banned_words", ""),
                                    reference_examples=lp.get("reference_examples", ""),
                                )
                            if replacement:
                                new_item = replacement[0]
                                st.session_state["quick_captions"][i - 1] = new_item
                                if new_item.get("hook"):
                                    st.session_state["qc_seen_hooks"] = (seen + [new_item["hook"]])[-24:]
                                st.rerun()

# ---------------------------------------------------------------------------
# Tabbed Campaign Output View
# ---------------------------------------------------------------------------
if "campaign_state" not in st.session_state:
    st.info("Fill out your brand brief above and click **Generate Campaign** to open the tabbed campaign workspace.")
    st.stop()

state: CampaignState = st.session_state["campaign_state"]
b = state.brief
r = state.research
crit = state.critique
gp = state.growth_plan
pack = state.production_pack

# Top summary KPI strip
m1, m2, m3, m4 = st.columns(4)
m1.metric("QA Score", f"{crit.get('overall_score', 'N/A')}/10")
m2.metric("Calendar Posts", len(state.content_calendar))
m3.metric("Reel Scripts", len(pack.get("reel_scripts", [])))
m4.metric("Carousels", len(pack.get("carousels", [])))

# Export bar (Excel + CSV ready for Google Sheets, plus Markdown & JSON)
ex1, ex2, ex3, ex4 = st.columns(4)
ex1.download_button(
    "Download Excel (.xlsx)",
    build_calendar_xlsx(state),
    file_name="campaign_content_calendar.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    use_container_width=True,
    type="primary",
)
ex2.download_button(
    "Download CSV (Sheets)",
    build_calendar_csv(state),
    file_name="campaign_content_calendar.csv",
    mime="text/csv",
    use_container_width=True,
)
ex3.download_button(
    "Download Markdown",
    render_markdown(state),
    file_name="campaign_blueprint.md",
    use_container_width=True,
)
ex4.download_button(
    "Download JSON",
    json.dumps(state.to_dict(), indent=2, ensure_ascii=False),
    file_name="campaign_raw.json",
    mime="application/json",
    use_container_width=True,
)

st.write("")

(
    tab_strategy,
    tab_concepts,
    tab_calendar,
    tab_scripts,
    tab_shoot,
    tab_copy,
    tab_dm_scripts,
    tab_kpis,
    tab_qa,
) = st.tabs([
    "Strategy",
    "Concepts",
    "Content Calendar",
    "Reel Scripts & Carousels",
    "Shoot List",
    "Hooks & Copy",
    "DM Scripts",
    "KPIs",
    "QA Scorecard",
])

# --- Tab 1: Strategy ---
with tab_strategy:
    st.subheader("Core Insight")
    st.info(r.get("core_insight", "—"))

    left, right = st.columns(2)
    with left:
        st.subheader("Audience Triggers")
        for trig in r.get("audience_triggers", []):
            st.markdown(f"- {trig}")

        if r.get("competitive_whitespace"):
            st.subheader("Whitespace Opportunity")
            st.markdown(r["competitive_whitespace"])

    with right:
        st.subheader("Content Pillar Mix")
        pillars = r.get("content_pillars", [])
        if pillars:
            st.dataframe(
                [
                    {
                        "Pillar": p.get("name", ""),
                        "Mix %": float(p.get("mix_pct", 0)),
                        "Purpose": p.get("purpose", ""),
                    }
                    for p in pillars
                ],
                hide_index=True,
                use_container_width=True,
                column_config={
                    "Mix %": st.column_config.ProgressColumn(
                        "Mix %", format="%.0f%%", min_value=0, max_value=100
                    )
                },
            )

# --- Tab 2: Concepts ---
with tab_concepts:
    st.subheader("3 Funnel-Aligned Campaign Concepts")
    cols = st.columns(max(1, len(state.concepts)))
    for col, c in zip(cols, state.concepts):
        with col:
            st.markdown(
                f"""
                <div class="card">
                  <div class="card-label">{c.get('funnel_stage', 'Concept')}</div>
                  <div class="card-title">{c.get('title', '')}</div>
                  <div class="tagline">"{c.get('tagline', '')}"</div>
                  <p><strong>Big Idea:</strong> {c.get('big_idea', '')}</p>
                  <p><strong>Hero Format:</strong> {c.get('hero_format', '')}</p>
                  <p><strong>Why It Works:</strong> {c.get('rationale', '')}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

# --- Tab 3: Day-by-Day Content Calendar ---
with tab_calendar:
    st.subheader("Day-by-Day Content Calendar")
    cal = state.content_calendar
    if cal:
        f1, f2 = st.columns(2)
        all_plats = sorted({row.get("platform", "") for row in cal if row.get("platform")})
        all_stages = sorted({row.get("funnel_stage", "") for row in cal if row.get("funnel_stage")})
        sel_plats = f1.multiselect("Filter by Platform", all_plats, default=all_plats)
        sel_stages = f2.multiselect("Filter by Funnel Stage", all_stages, default=all_stages)

        filtered = [
            {
                "Post ID": row.get("post_id", ""),
                "Publish Date": row.get("publish_date", ""),
                "Day": row.get("day", ""),
                "Platform": row.get("platform", ""),
                "Format": row.get("format", ""),
                "Linked Script": row.get("linked_asset", "—"),
                "Funnel": row.get("funnel_stage", ""),
                "Pillar": row.get("pillar", ""),
                "Hook": row.get("hook", ""),
                "Caption": row.get("caption", ""),
                "CTA": row.get("cta", ""),
                "Status": row.get("status", "Planned"),
            }
            for row in cal
            if row.get("platform") in sel_plats and row.get("funnel_stage") in sel_stages
        ]
        st.dataframe(filtered, hide_index=True, use_container_width=True, height=440)
        st.caption("Use **Download Excel (.xlsx)** or **Download CSV (Sheets)** above to import straight into Google Sheets (includes Reel Scripts & Carousel Slides tabs in Excel).")
    else:
        st.info("No calendar rows generated yet.")

# --- Tab 4: Reel Scripts & Carousel Slides ---
with tab_scripts:
    st.subheader("Shot-by-Shot Reel Scripts")
    for reel in pack.get("reel_scripts", []):
        reel_badge = f"{reel.get('asset_id', 'REEL')} · {reel.get('publish_date', 'Unscheduled')} · {reel.get('post_id', '—')}"
        raw_dur = reel.get("duration", "")
        dur_label = f"{raw_dur}s" if str(raw_dur).isdigit() else str(raw_dur)
        with st.expander(f"🎬 {reel_badge} — {reel.get('title', 'Reel')} ({dur_label})", expanded=True):
            c1, c2, c3 = st.columns(3)
            c1.markdown(f"**Scheduled:** {reel.get('day', 'TBD')} ({reel.get('publish_date', '—')})")
            c2.markdown(f"**Hook Timing:** {reel.get('hook_timing', '0–3s')}")
            c3.markdown(f"**Audio Vibe:** {reel.get('audio_vibe', '')}")
            st.dataframe(
                [
                    {
                        "Time": s.get("time", ""),
                        "Visual": s.get("visual", ""),
                        "Audio Cue": s.get("audio", ""),
                        "On-Screen Text": s.get("on_screen_text", ""),
                    }
                    for s in reel.get("shots", [])
                ],
                hide_index=True,
                use_container_width=True,
            )

    st.subheader("Carousel Slide-by-Slide Copy")
    for car in pack.get("carousels", []):
        car_badge = f"{car.get('asset_id', 'CAR')} · {car.get('publish_date', 'Unscheduled')} · {car.get('post_id', '—')}"
        with st.expander(f"🗂 {car_badge} — {car.get('title', 'Carousel')} ({car.get('slide_count', len(car.get('slides', [])))} slides)", expanded=True):
            st.caption(f"**Scheduled:** {car.get('day', 'TBD')} · {car.get('publish_date', '—')} · **Platform:** {car.get('platform', '—')} · **Concept:** {car.get('concept', '')}")
            st.dataframe(
                [
                    {
                        "Slide": f"#{sl.get('slide_no', '')}",
                        "Role": sl.get("role", ""),
                        "Headline": sl.get("headline", ""),
                        "Body Copy": sl.get("body", ""),
                        "Visual Note": sl.get("visual_note", ""),
                    }
                    for sl in car.get("slides", [])
                ],
                hide_index=True,
                use_container_width=True,
            )


# --- Tab: Shoot-Day Batch Checklist (zero extra API calls) ---
with tab_shoot:
    st.subheader("Shoot-Day Batch Checklist (2-Hour Session)")
    st.caption("All Reels & Carousels auto-grouped by setup/location so you can batch film 2 weeks of content in one sitting.")

    shoot_groups = build_shoot_checklist(state)
    if shoot_groups:
        shoot_md = render_shoot_list_md(state, shoot_groups)
        st.download_button(
            "Download Shoot List (.md)",
            shoot_md,
            file_name="shoot_day_checklist.md",
            mime="text/markdown",
        )
        total_assets = sum(len(g["items"]) for g in shoot_groups)
        checked_count = sum(
            1
            for g in shoot_groups
            for it in g["items"]
            if st.session_state.get(f"shoot_done_{it['asset_id']}_{it['post_id']}", False)
        )
        st.progress(checked_count / max(1, total_assets), text=f"Progress: {checked_count} / {total_assets} assets filmed")

        for g in shoot_groups:
            with st.expander(f"📍 {g['location_group']} ({len(g['items'])} assets)", expanded=True):
                for it in g["items"]:
                    cb_key = f"shoot_done_{it['asset_id']}_{it['post_id']}"
                    st.checkbox(
                        f"**{it['asset_id']}** ({it['post_id']} · {it['publish_date']}) — {it['type']}: {it['title']} ({it['duration_or_slides']})",
                        key=cb_key,
                    )
                    st.caption(f"Framing: {it['framing']} | Audio: {it['audio']}")
    else:
        st.info("No Reel scripts or Carousels found in this campaign yet.")

# --- Tab 5: Hooks & Copy ---
with tab_copy:
    cal = state.content_calendar
    st.subheader(f"Scroll-Stopping Hooks ({len(cal) if cal else len(state.copy_kit.get('hooks', []))})")
    if cal:
        st.dataframe(
            [
                {
                    "Post ID": row.get("post_id", ""),
                    "Publish Date": row.get("publish_date", ""),
                    "Day": row.get("day", ""),
                    "Format": row.get("format", ""),
                    "Opening Hook (0–3s)": row.get("hook", ""),
                }
                for row in cal
            ],
            hide_index=True,
            use_container_width=True,
        )
    else:
        hooks = state.copy_kit.get("hooks", [])
        if hooks:
            st.dataframe(
                [{"Angle": h.get("angle", ""), "Opening Line": h.get("line", "")} for h in hooks],
                hide_index=True,
                use_container_width=True,
            )

    st.subheader(f"Ready-to-Post Captions ({len(cal) if cal else len(state.copy_kit.get('captions', []))})")
    if cal:
        for row in cal:
            linked = f" · {row.get('linked_asset')}" if row.get("linked_asset") not in (None, "", "—") else ""
            title = f"{row.get('post_id', '')} · {row.get('publish_date', '')} ({row.get('day', '')}) · {row.get('format', '')}{linked}"
            with st.expander(title, expanded=True):
                st.code(row.get("caption", ""), language=None, wrap_lines=True)
                st.markdown(f"**CTA:** {row.get('cta', '')}")
                if row.get("hashtags"):
                    tags_val = row["hashtags"]
                    tag_list = tags_val if isinstance(tags_val, list) else str(tags_val).split()
                    render_chip_group(tag_list)
    else:
        for cap in state.copy_kit.get("captions", []):
            with st.expander(f"{cap.get('concept', 'Post')} · {cap.get('format', '')}", expanded=True):
                st.code(cap.get("caption", ""), language=None, wrap_lines=True)
                st.markdown(f"**CTA:** {cap.get('cta', '')}")

    seq = state.copy_kit.get("story_sequence", [])
    if seq:
        st.subheader("Story Sequence")
        st.dataframe(
            [
                {
                    "Frame": f"Frame {s.get('frame', '')}",
                    "Sticker": s.get("sticker", ""),
                    "Copy": s.get("copy", ""),
                }
                for s in seq
            ],
            hide_index=True,
            use_container_width=True,
        )

    if cal:
        st.divider()
        st.subheader("Edit Any Post Inline (updates Excel / CSV / Markdown exports)")
        edit_labels = [
            f"{row.get('post_id', f'POST-{i+1:02d}')} · {row.get('day', '')} · {row.get('format', '')}"
            for i, row in enumerate(cal)
        ]
        chosen_idx = st.selectbox(
            "Select post to edit",
            options=range(len(cal)),
            format_func=lambda idx: edit_labels[idx],
            key="inline_edit_post_idx",
        )
        cur_row = cal[chosen_idx]
        cur_tags = cur_row.get("hashtags", "")
        cur_tags_str = " ".join(cur_tags) if isinstance(cur_tags, list) else str(cur_tags)
        status_opts = ["Planned", "Idea", "Shot", "Edited", "Posted"]
        cur_status = cur_row.get("status", "Planned")
        status_idx = status_opts.index(cur_status) if cur_status in status_opts else 0

        with st.form(f"inline_edit_form_{chosen_idx}"):
            ec1, ec2 = st.columns([3, 1])
            ed_hook = ec1.text_input("Hook", value=str(cur_row.get("hook", "")))
            ed_status = ec2.selectbox("Status", status_opts, index=status_idx)
            ed_caption = st.text_area("Caption", value=str(cur_row.get("caption", "")), height=130)
            ed1, ed2 = st.columns(2)
            ed_cta = ed1.text_input("CTA", value=str(cur_row.get("cta", "")))
            ed_tags = ed2.text_input("Hashtags", value=cur_tags_str)
            if st.form_submit_button("Save Changes to Calendar & Exports", type="primary", use_container_width=True):
                state.content_calendar[chosen_idx]["hook"] = ed_hook.strip()
                state.content_calendar[chosen_idx]["caption"] = ed_caption.strip()
                state.content_calendar[chosen_idx]["cta"] = ed_cta.strip()
                state.content_calendar[chosen_idx]["hashtags"] = ed_tags.split()
                state.content_calendar[chosen_idx]["status"] = ed_status
                st.session_state["campaign_state"] = state
                st.success(f"Updated {cur_row.get('post_id', 'post')}! Download buttons above now include your edits.")
                st.rerun()

    tags = state.copy_kit.get("hashtags", {})
    if tags:
        st.subheader("Hashtag Clusters")
        for cluster, tlist in tags.items():
            st.markdown(f"**{cluster}**")
            render_chip_group(tlist)
            st.write("")


# --- Tab: WhatsApp / DM Conversion Scripts (1 fast call) ---
with tab_dm_scripts:
    st.subheader("WhatsApp & DM Conversion Scripts")
    st.caption("Generate a 3-message human follow-up flow for every lead-gen post so warm enquiries don't go cold.")

    copy_ctrl_dm = st.session_state.get("campaign_copy_controls", {})
    if st.button("Generate WhatsApp / DM Follow-Up Flows", type="primary", key="btn_gen_dm"):
        if not state.content_calendar:
            st.warning("No content calendar rows found.")
        else:
            with st.spinner("Writing 3-message conversion flows..."):
                dm_llm = LLMClient(demo=demo_mode, model=model_name)
                dm_items = generate_dm_scripts(
                    llm=dm_llm,
                    brief=b,
                    research=r,
                    calendar_rows=state.content_calendar,
                    active_offer=copy_ctrl_dm.get("active_offer", ""),
                    proof_stats=copy_ctrl_dm.get("proof_stats", ""),
                    banned_words=copy_ctrl_dm.get("banned_words", ""),
                )
            st.session_state["dm_scripts"] = dm_items

    dm_results = st.session_state.get("dm_scripts", [])
    if dm_results:
        for s in dm_results:
            title = f"{s.get('post_id', 'POST')} · Trigger: '{s.get('trigger_keyword', 'INFO')}' · {s.get('post_angle', '')}"
            with st.expander(title, expanded=True):
                st.markdown("**1. Instant Reply (within 2 mins)**")
                st.code(s.get("msg_1_instant", ""), language=None, wrap_lines=True)
                st.markdown("**2. Qualify & Offer 2 Slots**")
                st.code(s.get("msg_2_qualify", ""), language=None, wrap_lines=True)
                st.markdown("**3. Friendly 24h Nudge (if no reply)**")
                st.code(s.get("msg_3_nudge", ""), language=None, wrap_lines=True)
                if s.get("closing_tip"):
                    st.caption(f"Closing tip: {s['closing_tip']}")
    else:
        st.info("Click **Generate WhatsApp / DM Follow-Up Flows** above to create tailored 3-step replies for your lead-gen posts.")

# --- Tab 7: KPIs & Tests ---
with tab_kpis:
    st.subheader("Funnel KPIs")
    kpis = gp.get("kpis", [])
    if kpis:
        st.dataframe(
            [
                {
                    "Stage": k.get("stage", ""),
                    "Metric": k.get("metric", ""),
                    "Why It Matters": k.get("why_it_matters", ""),
                }
                for k in kpis
            ],
            hide_index=True,
            use_container_width=True,
        )

    st.subheader("A/B Test Backlog")
    tests = gp.get("ab_tests", [])
    if tests:
        st.dataframe(
            [
                {
                    "Variable": t.get("variable", ""),
                    "Variant A": t.get("variant_a", ""),
                    "Variant B": t.get("variant_b", ""),
                    "Success Metric": t.get("success_metric", ""),
                }
                for t in tests
            ],
            hide_index=True,
            use_container_width=True,
        )

    tips = gp.get("distribution_tips", [])
    if tips:
        st.subheader("Distribution Tactics")
        for tip in tips:
            st.markdown(f"- {tip}")

# --- Tab 8: QA Scorecard ---
with tab_qa:
    st.subheader("Brand Critic Verdict")
    verdict = crit.get("verdict", "")
    score = float(crit.get("overall_score", 0))
    if score >= threshold:
        st.success(f"**{score:.1f}/10 — Approved:** {verdict}")
    else:
        st.warning(f"**{score:.1f}/10 — Needs polish:** {verdict}")

    scores = crit.get("scores", [])
    if scores:
        st.dataframe(
            [
                {
                    "Dimension": s.get("dimension", ""),
                    "Score": float(s.get("score", 0)),
                    "Reviewer Note": s.get("note", ""),
                }
                for s in scores
            ],
            hide_index=True,
            use_container_width=True,
            column_config={
                "Score": st.column_config.ProgressColumn(
                    "Score", format="%.1f/10", min_value=0, max_value=10
                )
            },
        )

    with st.expander("Agent Execution Trace (technical log)", expanded=False):
        for step in state.trace:
            st.markdown(
                f"{step['step']}. **{step['agent']}** *(rev {step['revision']})* — {step['summary']}"
            )

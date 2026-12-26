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
      .block-container { padding-top: 1.5rem; padding-bottom: 3rem; max-width: 1220px; }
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
        "2. Weave in specific details from the brand facts, city/neighborhoods, or post topic "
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
        f"- Sprint Focus: {brief.sprint_focus or 'N/A'}\n\n"
        f"POST BRIEF:\n"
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
        "brand_name": "Lourd Vijay's Dance Studio (LVDS India)",
        "industry": "Latin Dance Academy",
        "location": "Bengaluru, India",
        "platforms": ["Instagram", "YouTube Shorts"],
        "objective": "Increase reach, engagement, and trial class enquiries",
        "target_audience": "Working professionals (22–38) looking for after-work social hobbies",
        "brand_voice": "Energetic, welcoming, confident, community-first",
        "cta_goal": "WhatsApp trial class booking",
        "sprint_focus": "e.g., Push evening beginner batches, weekend socials & referral offers",
        "differentiators": (
            "Founded in 1998 — India's First Latin Dance School\n"
            "Salsa, Bachata, Jive, and West Coast Swing\n"
            "Three Bengaluru branches: Vasanth Nagar, Indiranagar, Hennur"
        ),
        "constraints": "Shootable on smartphone\nClean, minimal visuals",
    },
    "Salon / Spa / Grooming": {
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

with st.expander("Campaign Brief", expanded=not has_result):
    preset_name = st.selectbox(
        "Business Category Preset (auto-fills starter brief below)",
        options=list(CATEGORY_PRESETS.keys()),
        index=0,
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
            objective = st.text_input(
                "Objective",
                value=preset["objective"],
                placeholder="e.g., Drive walk-ins, enquiries, website sales, or brand awareness",
                key=f"objective_{pkey}",
            )
            target_audience = st.text_input(
                "Target Audience",
                value=preset["target_audience"],
                placeholder="Who are you talking to?",
                key=f"audience_{pkey}",
            )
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

        sprint_focus = st.text_input(
            "Sprint Focus / Angle (optional — keeps every 14-day cycle fresh)",
            placeholder=preset["sprint_focus"],
            key=f"sprint_{pkey}",
        )

        with st.expander("Optional: Differentiators & Constraints"):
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
    avoid_items: list[str] = []
    if avoid_repeats:
        try:
            avoid_items = get_recent_avoid_list(brand_name.strip(), limit=3)
        except Exception:
            avoid_items = []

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
        differentiators=[line.strip() for line in diff_text.splitlines() if line.strip()],
        constraints=[line.strip() for line in const_text.splitlines() if line.strip()],
        cta_goal=cta_goal.strip(),
        start_date=start_date.isoformat(),
        sprint_focus=sprint_focus.strip(),
        avoid_history=avoid_items,
        reel_duration_seconds=reel_duration_seconds,
    )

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
    tab_copy,
    tab_quick_caption,
    tab_kpis,
    tab_qa,
) = st.tabs([
    "Strategy",
    "Concepts",
    "Content Calendar",
    "Reel Scripts & Carousels",
    "Hooks & Copy",
    "Quick Caption",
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
        with st.expander(f"🎬 {reel_badge} — {reel.get('title', 'Reel')} ({reel.get('duration', '')})", expanded=True):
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
                st.code(row.get("caption", ""), language=None)
                st.markdown(f"**CTA:** {row.get('cta', '')}")
                if row.get("hashtags"):
                    tags_val = row["hashtags"]
                    tag_list = tags_val if isinstance(tags_val, list) else str(tags_val).split()
                    render_chip_group(tag_list)
    else:
        for cap in state.copy_kit.get("captions", []):
            with st.expander(f"{cap.get('concept', 'Post')} · {cap.get('format', '')}", expanded=True):
                st.code(cap.get("caption", ""), language=None)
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

    tags = state.copy_kit.get("hashtags", {})
    if tags:
        st.subheader("Hashtag Clusters")
        for cluster, tlist in tags.items():
            st.markdown(f"**{cluster}**")
            render_chip_group(tlist)
            st.write("")


# --- Tab 6: Quick Caption Generator (post-discovery, 1 fast call) ---
with tab_quick_caption:
    st.subheader("Quick Caption Generator")
    st.caption("Generate fresh, ready-to-post captions in a single call without re-running all 7 agents.")

    source_options = ["Custom discovery / topic"]
    source_map: dict[str, str] = {}
    for row in state.content_calendar:
        label = f"{row.get('post_id', 'POST')} · {row.get('day', '')} · {row.get('format', '')} — {row.get('hook', '')[:50]}"
        source_options.append(label)
        source_map[label] = (
            f"Post: {row.get('post_id', '')} ({row.get('format', '')} on {row.get('platform', '')})\n"
            f"Pillar: {row.get('pillar', '')} | Funnel: {row.get('funnel_stage', '')}\n"
            f"Existing hook: {row.get('hook', '')}\n"
            f"Existing draft: {row.get('caption', '')}"
        )
    for idx, c in enumerate(state.concepts, start=1):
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
            height=110,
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
        qc_tone = qc4.text_input("Tone / Voice", value=b.brand_voice, key="qc_tone")
        qc_cta = qc5.text_input("CTA", value=b.cta_goal, key="qc_cta")
        qc_vars = qc6.selectbox("Variations", [4, 5, 6], index=0, key="qc_vars")

        qc_submit = st.form_submit_button("Generate Caption Only", type="primary", use_container_width=True)

    if qc_submit:
        if not qc_idea.strip():
            st.warning("Add a short topic or pick a post/concept above first.")
        else:
            with st.spinner("Writing caption..."):
                qc_llm = LLMClient(demo=demo_mode, model=model_name)
                results = generate_quick_caption(
                    llm=qc_llm,
                    brief=b,
                    research=r,
                    idea_text=qc_idea.strip(),
                    platform=qc_platform,
                    fmt=qc_format,
                    tone=qc_tone.strip() or b.brand_voice,
                    length=qc_length,
                    cta=qc_cta.strip() or b.cta_goal,
                    variations=int(qc_vars),
                )
            st.session_state["quick_captions"] = results
            st.session_state["qc_last_params"] = {
                "idea_text": qc_idea.strip(),
                "platform": qc_platform,
                "fmt": qc_format,
                "tone": qc_tone.strip() or b.brand_voice,
                "length": qc_length,
                "cta": qc_cta.strip() or b.cta_goal,
                "variations": int(qc_vars),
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
                    brief=b,
                    research=r,
                    idea_text=lp["idea_text"],
                    platform=lp["platform"],
                    fmt=lp["fmt"],
                    tone=lp["tone"],
                    length=lp["length"],
                    cta=lp["cta"],
                    variations=lp["variations"],
                    avoid_lines=seen[-16:],
                )
            if fresh:
                st.session_state["quick_captions"] = fresh
                st.session_state["qc_seen_hooks"] = (seen + [x.get("hook", "") for x in fresh if x.get("hook")])[-24:]
                st.rerun()

        for i, item in enumerate(qc_results, start=1):
            with st.expander(f"Option {i} · {item.get('angle', 'Caption')}", expanded=True):
                if item.get("hook"):
                    st.markdown(f"**Hook:** {item['hook']}")
                st.code(item.get("caption", ""), language=None)
                if item.get("cta"):
                    st.markdown(f"**CTA:** {item['cta']}")
                if item.get("why_it_works"):
                    st.caption(f"Why this angle works: {item['why_it_works']}")
                raw_tags = item.get("hashtags", [])
                tag_list = raw_tags if isinstance(raw_tags, list) else str(raw_tags).split()
                if tag_list:
                    render_chip_group(tag_list)
                if st.button("Regenerate just this option", key=f"qc_regen_one_{i}"):
                    lp = st.session_state.get("qc_last_params")
                    if lp:
                        seen = st.session_state.get("qc_seen_hooks", [])
                        with st.spinner(f"Rewriting Option {i}..."):
                            qc_llm = LLMClient(demo=demo_mode, model=model_name)
                            replacement = generate_quick_caption(
                                llm=qc_llm,
                                brief=b,
                                research=r,
                                idea_text=lp["idea_text"],
                                platform=lp["platform"],
                                fmt=lp["fmt"],
                                tone=lp["tone"],
                                length=lp["length"],
                                cta=lp["cta"],
                                variations=1,
                                avoid_lines=seen[-16:],
                                single_angle=item.get("angle", "Fresh alternative"),
                            )
                        if replacement:
                            new_item = replacement[0]
                            st.session_state["quick_captions"][i - 1] = new_item
                            if new_item.get("hook"):
                                st.session_state["qc_seen_hooks"] = (seen + [new_item["hook"]])[-24:]
                            st.rerun()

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
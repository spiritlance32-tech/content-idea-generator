# Multi-Agent Social Media Campaign Builder

A modular Python multi-agent system that acts like a senior social media marketing team — taking a structured brand brief and orchestrating 6 specialized agents plus a QA revision loop to output a complete, ready-to-execute campaign blueprint (`.md` + `.json`).

## Architecture (6 Specialists + Supervisor Loop)

1. **AudienceResearchAgent** — Extracts the core audience insight, psychological triggers, content pillars, and competitive whitespace.
2. **CreativeDirectorAgent** — Generates 3 distinct campaign concepts across Top-of-Funnel (Awareness), Mid-Funnel (Community), and Bottom-of-Funnel (Conversion).
3. **PlatformArchitectAgent** — Maps concepts into platform-native formats, posting cadences, visual direction, and a weekly rollout.
4. **CopywriterAgent** — Writes scroll-stopping hooks, captions, CTAs, Story sticker sequences, and hashtag clusters.
5. **GrowthAnalystAgent** — Defines funnel KPIs, A/B testing hypotheses, and organic/boost distribution tactics.
6. **BrandCriticAgent** — Scores the draft across 5 rubric dimensions (`Hook Strength`, `Brand Voice Fit`, `Funnel Clarity`, `Originality`, `Feasibility`). If the overall score is below the threshold (default `8.0/10`), **CampaignOrchestrator** automatically loops back to `CreativeDirectorAgent` and `CopywriterAgent` with specific revision instructions.

## Project Structure

```
social_media_campaign_agent/
├── main.py                     # CLI entrypoint
├── requirements.txt            # Minimal dependencies (google-genai, python-dotenv, pydantic)
├── .env.example                # Gemini API key template
├── core/
│   ├── models.py               # BrandBrief & CampaignState dataclasses
│   ├── llm.py                  # Live Gemini wrapper + offline --demo fallback
│   ├── orchestrator.py         # Supervisor pipeline & critic-driven revision loop
│   └── renderer.py             # Markdown blueprint exporter
├── agents/
│   ├── base.py                 # BaseAgent interface
│   ├── researcher.py           # Audience & Market Research
│   ├── creative_director.py    # Creative Concepting
│   ├── platform_architect.py   # Platform & Format Architecture
│   ├── copywriter.py           # Copy & Hooks
│   ├── growth_analyst.py       # KPIs & A/B Tests
│   └── critic.py               # QA Scorecard & Revision Trigger
└── examples/
    ├── lvds_brief.json         # Sample brief for LVDS India
    └── generic_brief.json      # Sample brief for a specialty coffee roaster
```

## Quick Start

### 1. Run Immediately (Offline Demo Mode)

Test the full orchestration and QA revision loop with zero API keys:

```bash
python3 main.py --brief examples/lvds_brief.json --demo
```

Outputs are saved to `outputs/`:
- `outputs/lvds_brief_campaign.md`
- `outputs/lvds_brief_campaign.json`

### 2. Run Live with Gemini API

```bash
pip install -r requirements.txt
cp .env.example .env
# Add your GEMINI_API_KEY inside .env
python3 main.py --brief examples/lvds_brief.json
```

### 3. Customize Your Own Brief

Copy `examples/generic_brief.json`, fill in your brand details, and pass it to `--brief`:

```bash
python3 main.py --brief my_brand_brief.json --threshold 8.5 --max-revisions 2
```

## Extending It

- **Swap or add an LLM provider**: Edit `core/llm.py` (`generate_json`).
- **Add new agents** (e.g., `TrendScoutAgent` with live web search, or `ReelStoryboardAgent` with shot-by-shot camera cues): Subclass `BaseAgent` in `agents/` and register it in `core/orchestrator.py`.
- **Connect to n8n / webhook**: Wrap `CampaignOrchestrator.run()` inside a FastAPI endpoint and trigger it from your existing automation workflow.

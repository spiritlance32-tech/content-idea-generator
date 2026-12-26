"""CLI entrypoint for the Multi-Agent Social Media Campaign Builder."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv() -> bool:  # type: ignore[misc]
        return False

from core.llm import LLMClient
from core.models import BrandBrief
from core.orchestrator import CampaignOrchestrator
from core.renderer import render_markdown


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate social media campaign blueprints using a 6-agent AI team."
    )
    parser.add_argument(
        "--brief",
        type=str,
        default="examples/lvds_brief.json",
        help="Path to the input brand brief JSON file.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run in deterministic demo mode without requiring a GEMINI_API_KEY.",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=8.0,
        help="Minimum Brand Critic QA score (0-10) required before stopping revisions.",
    )
    parser.add_argument(
        "--max-revisions",
        type=int,
        default=2,
        help="Maximum revision loops triggered by the Brand Critic agent.",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default="outputs",
        help="Directory where generated Markdown and JSON campaign files are saved.",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()

    brief_path = Path(args.brief)
    if not brief_path.exists():
        raise FileNotFoundError(f"Brief file not found: {brief_path}")

    brief_data = json.loads(brief_path.read_text(encoding="utf-8"))
    brief = BrandBrief.from_dict(brief_data)

    llm = LLMClient(demo=args.demo)
    mode_label = "DEMO (offline mock)" if llm.demo else f"LIVE ({llm.model})"
    print(f"Running 6-agent campaign pipeline in {mode_label} mode for: {brief.brand_name}")

    orchestrator = CampaignOrchestrator(
        llm=llm,
        quality_threshold=args.threshold,
        max_revisions=args.max_revisions,
    )
    state = orchestrator.run(brief)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = brief_path.stem

    json_path = out_dir / f"{slug}_campaign.json"
    md_path = out_dir / f"{slug}_campaign.md"

    json_path.write_text(json.dumps(state.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_markdown(state), encoding="utf-8")

    print(f"Completed in {state.revision_count} revision(s) | Final QA score: {state.critique.get('overall_score')}/10")
    print(f"Saved Markdown blueprint -> {md_path}")
    print(f"Saved structured JSON   -> {json_path}")


if __name__ == "__main__":
    main()

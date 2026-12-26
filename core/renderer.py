"""Renders CampaignState into a clean, readable Markdown campaign brief."""

from __future__ import annotations

from core.models import CampaignState


def render_markdown(state: CampaignState) -> str:
    b = state.brief
    r = state.research
    crit = state.critique
    lines = [
        f"# Social Media Campaign Blueprint: {b.brand_name}",
        "",
        f"- **Industry:** {b.industry} | **Location:** {b.location}",
        f"- **Objective:** {b.objective}",
        f"- **Audience:** {b.target_audience}",
        f"- **Platforms:** {', '.join(b.platforms)} | **Duration:** {b.duration_weeks} weeks",
        f"- **Brand Voice:** {b.brand_voice}",
        f"- **CTA Goal:** {b.cta_goal}",
        f"- **QA Score:** {crit.get('overall_score', 'N/A')}/10 ({state.revision_count} revision(s))",
        "",
        "## 1. Audience & Market Strategy",
        "",
        f"**Core Insight:** {r.get('core_insight', '')}",
        "",
        "### Pain Points & Desires",
    ]
    for item in r.get("audience_triggers", []):
        lines.append(f"- {item}")

    lines.extend(["", "### Content Pillars"])
    for pillar in r.get("content_pillars", []):
        lines.append(f"- **{pillar.get('name')}** ({pillar.get('mix_pct', '')}%): {pillar.get('purpose', '')}")

    lines.extend(["", "## 2. Campaign Concepts"])
    for idx, c in enumerate(state.concepts, start=1):
        lines.extend(
            [
                "",
                f"### Concept {idx}: {c.get('title')} ({c.get('funnel_stage')})",
                f"- **Big Idea:** {c.get('big_idea')}",
                f"- **Tagline:** \"{c.get('tagline')}\"",
                f"- **Why It Works:** {c.get('rationale')}",
                f"- **Hero Format:** {c.get('hero_format')}",
            ]
        )

    lines.extend(["", "## 3. Platform Execution & Cadence", ""])
    for plat in state.platform_plan.get("platforms", []):
        lines.append(f"### {plat.get('platform')} — {plat.get('cadence')}")
        lines.append(f"- **Primary Role:** {plat.get('role')}")
        for fmt in plat.get("formats", []):
            lines.append(f"- **{fmt.get('format')}:** {fmt.get('visual_direction')}")
        lines.append("")

    lines.append("### Weekly Rollout")
    for wk in state.platform_plan.get("weekly_rollout", []):
        lines.append(f"- **Week {wk.get('week')} ({wk.get('theme')}):** {wk.get('focus')}")

    lines.extend(["", "## 4. Copywriting & Hook Kit", "", "### Scroll-Stopping Hooks"])
    for h in state.copy_kit.get("hooks", []):
        lines.append(f"- **[{h.get('angle')}]** \"{h.get('line')}\"")

    lines.extend(["", "### Ready-to-Post Captions"])
    for cap in state.copy_kit.get("captions", []):
        lines.extend(
            [
                f"- **{cap.get('concept')} ({cap.get('format')}):** {cap.get('caption')}",
                f"  - *CTA:* {cap.get('cta')}",
            ]
        )

    if state.copy_kit.get("story_sequence"):
        lines.extend(["", "### Story Sequence"])
        for step in state.copy_kit["story_sequence"]:
            lines.append(f"- **Frame {step.get('frame')} ({step.get('sticker')}):** {step.get('copy')}")

    lines.extend(["", "### Hashtag Clusters"])
    for cluster, tags in state.copy_kit.get("hashtags", {}).items():
        lines.append(f"- **{cluster}:** {' '.join(tags)}")

    gp = state.growth_plan
    lines.extend(["", "## 5. Growth, KPIs & A/B Tests", "", "### Funnel KPIs"])
    for kpi in gp.get("kpis", []):
        lines.append(f"- **{kpi.get('stage')}:** {kpi.get('metric')} — {kpi.get('why_it_matters')}")

    lines.extend(["", "### Experiment Backlog"])
    for exp in gp.get("ab_tests", []):
        lines.append(f"- **{exp.get('variable')}:** {exp.get('variant_a')} *vs.* {exp.get('variant_b')} (Measure: {exp.get('success_metric')})")

    lines.extend(
        [
            "",
            "## 6. Brand Critic QA Scorecard",
            "",
            f"- **Overall Score:** {crit.get('overall_score')}/10",
            f"- **Verdict:** {crit.get('verdict')}",
            "",
            "| Dimension | Score | Notes |",
            "| :--- | :---: | :--- |",
        ]
    )
    for row in crit.get("scores", []):
        lines.append(f"| {row.get('dimension')} | {row.get('score')}/10 | {row.get('note')} |")

    lines.extend(["", "## 7. Agent Execution Trace", ""])
    for step in state.trace:
        lines.append(
            f"{step['step']}. **{step['agent']}** (rev {step['revision']}): {step['summary']}"
        )

    lines.append("")
    return "\n".join(lines)

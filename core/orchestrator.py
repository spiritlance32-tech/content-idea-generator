"""Supervisor / Orchestrator coordinating the 7-agent campaign pipeline with QA revision loop."""

from __future__ import annotations

from agents.content_producer import ContentProducerAgent
from agents.copywriter import CopywriterAgent
from agents.creative_director import CreativeDirectorAgent
from agents.critic import BrandCriticAgent
from agents.growth_analyst import GrowthAnalystAgent
from agents.platform_architect import PlatformArchitectAgent
from agents.researcher import AudienceResearchAgent
from core.llm import LLMClient
from core.models import BrandBrief, CampaignState


class CampaignOrchestrator:
    """Runs the sequential multi-agent pipeline with critic-driven revision."""

    def __init__(
        self,
        llm: LLMClient,
        quality_threshold: float = 8.0,
        max_revisions: int = 2,
    ) -> None:
        self.llm = llm
        self.quality_threshold = quality_threshold
        self.max_revisions = max_revisions

        self.researcher = AudienceResearchAgent(llm)
        self.creative = CreativeDirectorAgent(llm)
        self.architect = PlatformArchitectAgent(llm)
        self.copywriter = CopywriterAgent(llm)
        self.producer = ContentProducerAgent(llm)
        self.growth = GrowthAnalystAgent(llm)
        self.critic = BrandCriticAgent(llm)

    def run(self, brief: BrandBrief) -> CampaignState:
        state = CampaignState(brief=brief)

        # Stage 1: Research & strategic foundation
        self.researcher.run(state)

        # Stage 2: Creative concepting (initial draft)
        self.creative.run(state)

        # Stage 3: Platform-native architecture & weekly rollout
        self.architect.run(state)

        # Stage 4: Copywriting & hooks
        self.copywriter.run(state)

        # Stage 5: Growth, KPIs & A/B testing
        self.growth.run(state)

        # Stage 6: Brand Critic QA loop (refines concepts & copy)
        while True:
            self.critic.run(state)
            score = float(state.critique.get("overall_score", 0.0))
            if score >= self.quality_threshold or state.revision_count >= self.max_revisions:
                break

            state.revision_count += 1
            feedback = state.critique.get("revision_instructions", [])
            state.log(
                "CampaignDirector",
                f"Score {score:.1f} < {self.quality_threshold:.1f}; triggering revision #{state.revision_count}.",
            )
            self.creative.run(state, feedback=feedback)
            self.copywriter.run(state, feedback=feedback)

        # Stage 7: Final Production Pack (shot-by-shot Reel scripts, Carousel slides, Day-by-Day Calendar)
        self.producer.run(state)

        state.log(
            "CampaignDirector",
            f"Final campaign approved at score {state.critique.get('overall_score', 0):.1f}/10 "
            f"after {state.revision_count} revision(s).",
        )
        return state

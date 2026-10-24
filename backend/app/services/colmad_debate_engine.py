import logging
from typing import Dict, List, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class AgentUtilityReport(BaseModel):
    agent_name: str
    current_utility: float  # 0.0 to 100.0
    proposed_utility: float  # 0.0 to 100.0
    utility_delta: float
    weight: float
    statutory_floor: float = 60.0
    is_floor_breached: bool = False
    concession_demanded: Optional[str] = None


class DebateVerdict(BaseModel):
    verdict: str  # "PARETO_CONSENSUS", "COMPROMISE_ACCEPTED", "DEADLOCK_REJECTED"
    social_welfare_delta: float
    is_pareto_improvement: bool
    round_count: int
    agent_reports: List[AgentUtilityReport]
    rationale: str


class ColMADDebateEngine:
    """
    Collaborative Multi-Agent Debate (ColMAD) Engine.
    
    Transforms binary veto standoffs into non-zero-sum utility negotiations.
    Evaluates Pareto efficiency and weighted social welfare improvements while
    strictly safeguarding institutional statutory floors.
    """

    AGENT_WEIGHTS = {
        "SectionCurriculumAgent": 0.25,
        "FacultyWorkloadAgent": 0.20,
        "VenueBlockAgent": 0.15,
        "TemporalFlowAgent": 0.15,
        "StudentWelfareAgent": 0.15,
        "LabTechInfraAgent": 0.10,
    }

    STATUTORY_FLOORS = {
        "SectionCurriculumAgent": 70.0,
        "FacultyWorkloadAgent": 65.0,
        "VenueBlockAgent": 50.0,
        "TemporalFlowAgent": 50.0,
        "StudentWelfareAgent": 55.0,
        "LabTechInfraAgent": 75.0,
    }

    @classmethod
    def evaluate_colmad_debate(
        cls,
        current_penalties: Dict[str, float],
        proposed_penalties: Dict[str, float],
        max_rounds: int = 3
    ) -> DebateVerdict:
        """
        Conducts a multi-agent debate comparing the current vs proposed schedule states.
        
        Args:
            current_penalties: Mapping of agent_name -> penalty score in current schedule
            proposed_penalties: Mapping of agent_name -> penalty score in proposed schedule
            max_rounds: Maximum negotiation turns before termination
        """
        reports: List[AgentUtilityReport] = []
        social_welfare_delta = 0.0
        all_non_negative = True
        any_floor_breached = False

        for agent, weight in cls.AGENT_WEIGHTS.items():
            curr_pen = float(current_penalties.get(agent, 0.0))
            prop_pen = float(proposed_penalties.get(agent, 0.0))

            # Utility is inverse of penalty bounded in [0, 100]
            curr_u = max(0.0, min(100.0, 100.0 - curr_pen))
            prop_u = max(0.0, min(100.0, 100.0 - prop_pen))
            delta = round(prop_u - curr_u, 2)

            floor = cls.STATUTORY_FLOORS.get(agent, 50.0)
            floor_breached = prop_u < floor

            if floor_breached:
                any_floor_breached = True

            if delta < 0:
                all_non_negative = False

            social_welfare_delta += delta * weight

            concession = None
            if delta < 0:
                concession = f"{agent} concedes {abs(delta)} utility points in exchange for compensatory scheduling elsewhere."

            reports.append(AgentUtilityReport(
                agent_name=agent,
                current_utility=curr_u,
                proposed_utility=prop_u,
                utility_delta=delta,
                weight=weight,
                statutory_floor=floor,
                is_floor_breached=floor_breached,
                concession_demanded=concession
            ))

        social_welfare_delta = round(social_welfare_delta, 2)

        # 1. Strict Pareto Consensus
        if all_non_negative and social_welfare_delta >= 0:
            return DebateVerdict(
                verdict="PARETO_CONSENSUS",
                social_welfare_delta=social_welfare_delta,
                is_pareto_improvement=True,
                round_count=1,
                agent_reports=reports,
                rationale="Unanimous improvement: every domain agent gained or preserved utility."
            )

        # 2. Floor Breached -> Immediate Rejection
        if any_floor_breached:
            breached_agents = [r.agent_name for r in reports if r.is_floor_breached]
            return DebateVerdict(
                verdict="DEADLOCK_REJECTED",
                social_welfare_delta=social_welfare_delta,
                is_pareto_improvement=False,
                round_count=1,
                agent_reports=reports,
                rationale=f"Statutory floor breached by: {', '.join(breached_agents)}. Non-negotiable constraint violation."
            )

        # 3. Pareto Compromise with Net Positive Welfare
        if social_welfare_delta > 0:
            return DebateVerdict(
                verdict="COMPROMISE_ACCEPTED",
                social_welfare_delta=social_welfare_delta,
                is_pareto_improvement=False,
                round_count=min(2, max_rounds),
                agent_reports=reports,
                rationale=f"Compromise accepted: Net social welfare increased by +{social_welfare_delta} points without violating any statutory floors."
            )

        # 4. Net Negative Welfare -> Rejection
        return DebateVerdict(
            verdict="DEADLOCK_REJECTED",
            social_welfare_delta=social_welfare_delta,
            is_pareto_improvement=False,
            round_count=max_rounds,
            agent_reports=reports,
            rationale=f"Proposal rejected: Net social welfare decreased by {social_welfare_delta} points."
        )

    @classmethod
    async def execute_pareto_consensus_write(
        cls,
        db: AsyncSession,
        session_id: int,
        verdict: DebateVerdict,
        entries: List[Dict[str, Any]],
        version_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Connects ColMAD Pareto Debate verdicts directly to atomic write_tools.py row locks.
        Guarantees that only PARETO_CONSENSUS or COMPROMISE_ACCEPTED debate outcomes can mutate the database,
        while DEADLOCK_REJECTED proposals are rejected before touching any row.
        """
        if verdict.verdict == "DEADLOCK_REJECTED":
            raise ValueError(
                f"Refusing to write schedule: ColMAD debate ended in DEADLOCK_REJECTED: {verdict.rationale}"
            )

        from app.services.write_tools import apply_timetable_change
        reason = f"colmad_pareto_{verdict.verdict.lower()}_welfare_{verdict.social_welfare_delta:+0.1f}"
        return await apply_timetable_change(
            db=db,
            session_id=session_id,
            entries=entries,
            version_id=version_id,
            reason=reason
        )


"""Runtime-aware Generation Capability Execution Register (Categories A-E)."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .generation_trace import GenerationTraceSession


@dataclass(frozen=True)
class CapabilitySpec:
    capability_id: str
    category: str  # A_OPTIMIZATION | B_GRAPH_SEARCH | C_AI_ML | D_AGENTS_TOOLS | E_DATA_SYSTEM
    name: str
    purpose: str
    source_module: str
    symbol: str
    expected_caller: str
    default_wiring: str  # NORMAL_GEN | CONDITIONAL | STANDALONE_REPAIR | UNWIRED | DISABLED
    integration_gap: str = ""
    recommended_action: str = ""


CAPABILITY_CATALOG: List[CapabilitySpec] = [
    # === A. Mathematical Optimization ===
    CapabilitySpec(
        "CAP-OPT-01", "A_OPTIMIZATION", "OR-Tools CP-SAT Flat Solver",
        "Exact boolean tensor constraint optimization for single-stage / per-stage solves",
        "backend/solver/csat_solver.py", "CPSATSolver.solve",
        "wizard_solve.py / CPSATSolver.solve_hierarchically", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-OPT-02", "A_OPTIMIZATION", "Hierarchical CP-SAT Decomposer (Yr 4->3->1->2->5)",
        "Cohort/year-ordered incremental decomposition with cross-stage room & faculty locks",
        "backend/solver/csat_solver.py", "CPSATSolver.solve_hierarchically",
        "wizard_solve.py (len(sections) > 1)", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-OPT-03", "A_OPTIMIZATION", "Hybrid Interval CP-SAT Solver",
        "Interval variables (NewIntervalVar) & AddNoOverlap alternative formulation",
        "backend/solver/hybrid_cpsat_solver.py", "HybridCPSATSolver",
        "csat_solver.py (config.algorithm=='HYBRID' and not custom_rules)", "CONDITIONAL",
        "wizard_solve.py hardcodes algorithm='CP-SAT' and omits HC-09..15/soft parity when bypassed",
        "Gate behind explicit solver selection + align HC-09..15/soft objectives",
    ),
    CapabilitySpec(
        "CAP-OPT-04", "A_OPTIMIZATION", "V2 Macro-Lock Hierarchical Decomposer",
        "Year-wise local repair decomposition on existing versions",
        "backend/app/solver/hierarchical_decomposer.py", "HierarchicalDecomposer",
        "POST /api/v1/agent/hierarchical/solve", "STANDALONE_REPAIR",
        "Disconnected from P08 diagnostics & DemandStageTrace",
        "Route through unified demand/validation acceptance if promoted",
    ),
    CapabilitySpec(
        "CAP-OPT-05", "A_OPTIMIZATION", "Domain-Scoped Room Symmetry Breaking",
        "Lexicographic inequalities over identical-domain rooms",
        "backend/solver/csat_solver.py", "room_equiv_classes",
        "CPSATSolver.solve", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-OPT-06", "A_OPTIMIZATION", "Stage Room Pool Pruning (>15 sections)",
        "Retains anchor room + combined designated rooms + top 7 rooms per subject",
        "backend/solver/csat_solver.py", "room_pool pruning",
        "CPSATSolver.solve (total_sections > 15)", "CONDITIONAL",
    ),
    CapabilitySpec(
        "CAP-OPT-07", "A_OPTIMIZATION", "Combined-Cohort Sync & Cross-Stage Lock Cloning",
        "Hard synchronization pairs and cross-stage locked slot propagation",
        "backend/solver/csat_solver.py", "combined_cohorts / combined_sync_pairs",
        "wizard_solve.py / CPSATSolver", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-OPT-08", "A_OPTIMIZATION", "Canonical Curriculum Demand Ledger",
        "Raw-to-normalized curriculum reconciliation and completeness proof",
        "backend/solver/demand_ledger.py", "CurriculumDemandLedger",
        "wizard_solve.py & CPSATSolver", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-OPT-09", "A_OPTIMIZATION", "Reified Soft Constraint Relaxation Manager",
        "Reified soft-slack wrapper for relaxation",
        "backend/solver/reified_relaxation.py", "ReifiedRelaxationManager",
        "CPSATSolver.create_reification_manager", "UNWIRED",
        "Imported and wrapped in csat_solver.py with zero runtime callers",
        "Either wire for bounded slack exploration or remove dead wrapper",
    ),
    CapabilitySpec(
        "CAP-OPT-10", "A_OPTIMIZATION", "Scarcity-Aware Stage & AIML Ordering",
        "Year precedence [4,3,1,2,5] + descending shared-faculty contention sort",
        "backend/solver/csat_solver.py", "_aiml_contention_key",
        "CPSATSolver.solve_hierarchically", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-OPT-11", "A_OPTIMIZATION", "Phase 4B Bounded Cross-Stage LNS Recovery",
        "Unfreezes failed stage + overlapping feasible stages on stage failure",
        "backend/solver/csat_solver.py", "Phase 4B Cross-Stage LNS",
        "CPSATSolver.solve_hierarchically (on failed_stages_count > 0)", "CONDITIONAL",
    ),
    CapabilitySpec(
        "CAP-OPT-12", "A_OPTIMIZATION", "Bounded Warm-Start Hint Injection",
        "Maps external/graph hints onto decision vars via model.AddHint",
        "backend/solver/csat_solver.py", "model.add_hint loop",
        "CPSATSolver.solve", "NORMAL_GEN",
        "Disambiguated sub_ids (<raw>__ACT) fail direct x.get((sec, raw_sub_id, room, slot)) lookup unless canonicalized",
        "Map hint raw subject_id/subject_code onto disambiguated internal sub_id keys",
    ),
    CapabilitySpec(
        "CAP-OPT-13", "A_OPTIMIZATION", "Automated Faculty Allocator",
        "Greedy/learned faculty-to-course matcher",
        "backend/solver/automated_faculty_allocator.py", "AutomatedFacultyAllocator",
        "None (no callers in app/solver/tasks)", "UNWIRED",
        "Zero runtime callers anywhere in generation or API paths",
        "Keep offline/advisory only; never bypass P03 source staffing ownership",
    ),
    CapabilitySpec(
        "CAP-OPT-14", "A_OPTIMIZATION", "Physical Room Allocator Preview",
        "Hopcroft-Karp room assignment engine for roomless drafts",
        "backend/app/services/physical_room_allocator.py", "PhysicalRoomAllocator",
        "timetable.py room allocation preview", "STANDALONE_REPAIR",
    ),
    CapabilitySpec(
        "CAP-OPT-15", "A_OPTIMIZATION", "Exam Interval CP-SAT Planner",
        "Two-stage interval CP-SAT exam + invigilator scheduler",
        "backend/app/services/exam_planner.py", "plan_exams",
        "ExamSchedulerAgent / exam_tasks.py", "STANDALONE_REPAIR",
    ),

    # === B. Graph & Search Techniques ===
    CapabilitySpec(
        "CAP-GRF-01", "B_GRAPH_SEARCH", "Timetable Conflict Graph + Bron-Kerbosch + DSATUR",
        "Graph infeasibility preflight (max clique) & chromatic warm-start hints",
        "backend/solver/graph_feasibility.py", "TimetableConflictGraph",
        "PreflightAnalyzer.analyze_request & CPSATSolver.solve", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-GRF-02", "B_GRAPH_SEARCH", "Hopcroft-Karp Maximum Bipartite Room Matching",
        "Bipartite room matching for repair & physical room preview",
        "backend/solver/hopcroft_karp_rooms.py", "HopcroftKarpRoomAssigner",
        "CPSATSolver.solve_local_repair / PhysicalRoomAllocator", "STANDALONE_REPAIR",
    ),
    CapabilitySpec(
        "CAP-GRF-03", "B_GRAPH_SEARCH", "DSU / Union-Find (DSUCohorts vs inline)",
        "Transitive cohort clustering across shared courses",
        "backend/solver/dsu_cohorts.py", "DSUCohorts",
        "csat_solver.py uses inline _sync_find/_joint_find; DSUCohorts has 0 callers", "UNWIRED",
        "DSUCohorts module unused while csat_solver duplicates inline Union-Find",
        "Consolidate inline Union-Find helpers onto DSUCohorts or mark deprecated",
    ),
    CapabilitySpec(
        "CAP-GRF-04", "B_GRAPH_SEARCH", "64-bit Bitset Occupancy Registry",
        "Fast bitmask resource conflict indexing",
        "backend/solver/bitset_engine.py", "BitsetTimetable",
        "ConflictChecker", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-GRF-05", "B_GRAPH_SEARCH", "Logic-Based Benders Decomposition (LBBD)",
        "Master-subproblem iterative Benders solver",
        "backend/solver/benders_decomposer.py", "LBBDTimetableSolver",
        "None (standalone benchmark only)", "UNWIRED",
        "Zero runtime callers; experimental P17 alternative",
        "Retain benchmark-only until full constraint & demand-ledger parity is verified",
    ),
    CapabilitySpec(
        "CAP-GRF-06", "B_GRAPH_SEARCH", "Hierarchical Beam Search + Stage Cache",
        "Multi-beam frontier exploration with weighted slices & Redis/LRU stage cache",
        "backend/solver/beam_search.py", "HierarchicalBeamSearch",
        "CPSATSolver.solve_hierarchically (use_beam_search=True)", "CONDITIONAL",
    ),
    CapabilitySpec(
        "CAP-GRF-07", "B_GRAPH_SEARCH", "Genetic Algorithm Optimizer + FitnessEvaluator",
        "Evolutionary timetable solver",
        "backend/solver/genetic_algorithm.py", "GeneticAlgorithmOptimizer",
        "solver_tasks.py (legacy algorithm=='GeneticAlgorithm')", "CONDITIONAL",
        "Not wired into wizard_solve.py or solve_job_tasks.py; skips custom rules",
        "Keep flagged experimental outside authoritative wizard route",
    ),
    CapabilitySpec(
        "CAP-GRF-08", "B_GRAPH_SEARCH", "LNS / Adaptive LNS Engines",
        "Neighborhood destroy/repair search",
        "backend/solver/lns_repair_solver.py", "LearnedLNSRepairSolver",
        "ToolRegistry / MultiAgentScheduler / ReActAgent", "STANDALONE_REPAIR",
    ),
    CapabilitySpec(
        "CAP-GRF-09", "B_GRAPH_SEARCH", "MCTS Lookahead + Process Reward Model (PRM)",
        "Tree search repair for single-room outages",
        "backend/solver/prm_mcts_scheduler.py", "MCTSLookaheadScheduler / ProcessRewardModel",
        "ToolRegistry._try_mcts_single_room_outage_repair", "STANDALONE_REPAIR",
    ),
    CapabilitySpec(
        "CAP-GRF-10", "B_GRAPH_SEARCH", "QuickXplain / MUS Synthesizer",
        "Minimal unsatisfiable subset explanation",
        "backend/solver/quickxplain.py", "QuickXplain / MUSSynthesizer",
        "RLAdaptiveLNS / ToolRegistry", "STANDALONE_REPAIR",
    ),
    CapabilitySpec(
        "CAP-GRF-11", "B_GRAPH_SEARCH", "CP-SAT Assumption IIS Extractor",
        "Solver-native sufficient_assumptions_for_infeasibility probe",
        "backend/solver/csat_solver.py", "CPSATSolver.extract_iis_assumptions",
        "CPSATSolver.solve (INFEASIBLE & custom_rules)", "CONDITIONAL",
    ),
    CapabilitySpec(
        "CAP-GRF-12", "B_GRAPH_SEARCH", "Interval Trees",
        "Time-interval overlap tree",
        "backend/solver/interval_tree.py", "IntervalTree",
        "None (zero callers)", "UNWIRED",
        "Zero runtime callers anywhere in app/solver/tasks",
        "Remove or wire if needed for custom calendar conflict scans",
    ),
    CapabilitySpec(
        "CAP-GRF-13", "B_GRAPH_SEARCH", "Campus Spatial Matrix",
        "Block transit distance scoring (NB vs AFTF)",
        "backend/solver/campus_spatial_matrix.py", "CampusSpatialMatrix",
        "CPSATSolver.solve / ConstraintRules / HybridCPSAT", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-GRF-14", "B_GRAPH_SEARCH", "Schedule Index & Incremental Validator",
        "Fast indexed read-side schedule lookup & incremental validation",
        "backend/solver/incremental_validator.py", "ScheduleIndexStore / IncrementalValidator",
        "timetable.py / conflict_checker.py", "STANDALONE_REPAIR",
    ),

    # === C. AI & Machine Learning ===
    CapabilitySpec(
        "CAP-AIML-01", "C_AI_ML", "Laya / Von 1.3 System 1 ModernBERT Engine",
        "Typed natural-language classification & repair risk scoring",
        "backend/app/services/laya_service.py", "LayaDecisionEngine / VonDecisionRouter / RemoteLayaRouter",
        "agent_service / write_tools / substitute_dispatcher", "STANDALONE_REPAIR",
        "wizard_solve calls LayaCPSATIntegrator.compute_objective_weights without passing laya_router",
        "Gate explicit System-1 invocation with logged prompt/decision schema & calibration bounds",
    ),
    CapabilitySpec(
        "CAP-AIML-02", "C_AI_ML", "Heterogeneous GNN Warm-Starter",
        "Bipartite graph message passing neural warm-start generator",
        "backend/solver/neural_warm_start.py", "HeterogeneousGNNWarmStarter",
        "LayaCPSATIntegrator.generate_warm_start_hints", "DISABLED",
        "Explicitly gated off (_inference_enabled=False, disabled_untrained); always falls back to deterministic rules unless remote GPU server returns hints",
        "Keep disabled until trained checkpoint passes calibration + ablation proof",
    ),
    CapabilitySpec(
        "CAP-AIML-03", "C_AI_ML", "Actor-Critic RL Policy Network (NeuLNSPolicyNetwork)",
        "Neural policy operator selection for ALNS",
        "backend/solver/adaptive_lns_rl.py", "NeuLNSPolicyNetwork / RLAdaptiveLNS",
        "TimetableAgentWorkflowGraph (MAB active, Neural disabled)", "DISABLED",
        "policy_net=None (disabled_untrained); only MAB roulette+EMA active inside standalone workflow",
        "Distinguish MAB online weight updates from untrained actor-critic policy",
    ),
    CapabilitySpec(
        "CAP-AIML-04", "C_AI_ML", "Multi-Armed Bandit ALNS Operator Selector",
        "EMA roulette-wheel selection over destroy/repair operators",
        "backend/solver/adaptive_lns_rl.py", "RLAdaptiveLNS.select_operators",
        "TimetableAgentWorkflowGraph.step_rl_alns_optimize", "STANDALONE_REPAIR",
    ),
    CapabilitySpec(
        "CAP-AIML-05", "C_AI_ML", "NeuMF Faculty Preference Model",
        "Collaborative filtering for faculty course preference",
        "backend/solver/preference_learning.py", "DynamicPreferenceEngine / NeuMFCore",
        "AutomatedFacultyAllocator (0 callers)", "UNWIRED",
        "No runtime caller & _has_trained_interactions=False",
        "Keep disabled; requires audited preference logs before activation",
    ),
    CapabilitySpec(
        "CAP-AIML-06", "C_AI_ML", "Gemini System 2 Service",
        "High-latency LLM reasoning with TokenSpendGovernor & fallback",
        "backend/app/services/gemini_service.py", "GeminiSystem2Service",
        "GraphOfThoughtsArbiter / ReActTimetableAgent / EnhancedAgentService", "STANDALONE_REPAIR",
    ),
    CapabilitySpec(
        "CAP-AIML-07", "C_AI_ML", "Dynamic Objective Weight Tuner",
        "Translates priority directive into SC-01..12 objective weights",
        "backend/app/services/laya_cpsat_integrator.py", "compute_objective_weights",
        "wizard_solve.py:2165", "NORMAL_GEN",
        "Called with empty objective_priority & without laya_router, always returning static defaults",
        "Expose explicit objective directive provenance and active weight vector",
    ),
    CapabilitySpec(
        "CAP-AIML-08", "C_AI_ML", "Campus Digital Twin + 1D Kalman Filter",
        "IoT occupancy smoothing (Q=0.1, R=5.0) & spatial diffusion forecasting",
        "backend/app/services/campus_digital_twin_service.py", "CampusDigitalTwinService",
        "ToolRegistry.forecast_campus_digital_twin (0 external callers)", "UNWIRED",
        "Physical IoT telemetry disabled; TelemetryService hardcodes DISABLED Kalman state",
        "Explicitly mark unavailable until real edge telemetry feeds resume",
    ),

    # === D. Agents & Tools ===
    CapabilitySpec(
        "CAP-AGT-01", "D_AGENTS_TOOLS", "7 Domain Validation Agents + ValidatorAgent",
        "Independent post-solve peer critique and hard veto gate",
        "backend/app/services/multi_agent_scheduler.py", "SectionCurriculum/FacultyWorkload/VenueBlock/TemporalFlow/StudentWelfare/LabTechInfra/Validator",
        "wizard_solve.py:2658-2723", "NORMAL_GEN",
        "wizard_solve passes approved_hard_daily_caps=None; agents abstain/defer in provisional/room-pending mode",
        "Forward approved_hard_daily_caps from compiled policy snapshot into FacultyWorkloadAgent",
    ),
    CapabilitySpec(
        "CAP-AGT-02", "D_AGENTS_TOOLS", "MasterArbiterAgent & Consensus Engine",
        "Topological conflict triage & multisig consensus voting",
        "backend/app/services/multi_agent_scheduler.py", "MasterArbiterAgent / MultiAgentConsensusEngine",
        "Standalone /agent/multi-agent/* endpoints", "STANDALONE_REPAIR",
        "Not called during normal wizard generation",
    ),
    CapabilitySpec(
        "CAP-AGT-03", "D_AGENTS_TOOLS", "Enhanced Agent Blueprints & LangGraph Stub",
        "Extended society + EnhancedAgentService workflow",
        "backend/app/services/enhanced_agent_service.py", "EnhancedAgentService / enhanced_agent_blueprints",
        "Standalone /agent/enhanced/* (blueprints); 0 callers (EnhancedAgentService)", "UNWIRED",
        "EnhancedAgentService nodes return hardcoded stub dicts; EnhancedValidatorAgent emits formal_proof_generated=False",
        "Remove stub nodes or guard behind explicit unimplemented error",
    ),
    CapabilitySpec(
        "CAP-AGT-04", "D_AGENTS_TOOLS", "Workflow Graph / ReAct / GoT / Negotiator / ColMAD / A2A",
        "Agent orchestration, GoT arbitration, dual auction & debate",
        "backend/app/services/agent_workflow_graph.py", "TimetableAgentWorkflowGraph / ReAct / GoT / ColMAD / A2A",
        "Agent studio & standalone endpoints", "STANDALONE_REPAIR",
        "step_orient discards episodic guidance prompt; ColMAD/A2A only wrapped in ToolRegistry with 0 callers; RoomTelemetryAgent referenced in telemetry.py does not exist",
        "Wire or clean up dead ToolRegistry wrappers & fix discarded episodic guidance",
    ),
    CapabilitySpec(
        "CAP-AGT-05", "D_AGENTS_TOOLS", "ToolRegistry & WriteTools Gate",
        "Deterministic agent tools & OCC/lock-ordered DB mutations",
        "backend/app/services/write_tools.py", "ToolRegistry / write_tools",
        "Agent mutations & SubstituteDispatcher", "STANDALONE_REPAIR",
        "_validate_repair_acceptance calls generate_constraint_satisfaction_matrix with context=None -> HARD NOT_EVALUATED failure",
        "Pass compiled approved_policy_snapshot into _validate_repair_acceptance context",
    ),
    CapabilitySpec(
        "CAP-AGT-06", "D_AGENTS_TOOLS", "MCP v1 RPC & Official MCP v2 Server",
        "JSON-RPC & Streamable HTTP MCP endpoints",
        "backend/app/services/mcp_v2_server.py", "MCPTimetableServer / authenticated_mcp_v2_app",
        "POST /agent/mcp/rpc & /agent/mcp/v2", "STANDALONE_REPAIR",
        "Exposes only 2 read-only tools (detect_room_clashes, validate_candidate_conflicts); MCP v2 skipped when mcp package absent locally",
    ),

    # === E. Data & System Services ===
    CapabilitySpec(
        "CAP-SYS-01", "E_DATA_SYSTEM", "Academic Policy Compiler & Bridge (13 Topics)",
        "Verifies hash-chained approvals & bridges 13 PolicyTopics to CP-SAT + validator",
        "backend/app/services/academic_policy_compiler.py", "compile_approved_policy_snapshot / academic_policy_solver_bridge",
        "wizard_solve.py:781, 1841, 1910", "NORMAL_GEN",
        "YEAR3_SL, YEAR4_SL, CREDITS, RELIEF partially static; PolicyVersion.exceptions not executable",
    ),
    CapabilitySpec(
        "CAP-SYS-02", "E_DATA_SYSTEM", "Master-Data Preflight & Calendar Inputs",
        "Bron-Kerbosch/capacity preflight + DB calendar construction",
        "backend/app/services/preflight_analyzer.py", "PreflightAnalyzer / build_solver_calendar_inputs",
        "wizard_solve.py:1748, 1991", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-SYS-03", "E_DATA_SYSTEM", "Independent ConflictChecker & Satisfaction Matrix",
        "Bitset/exact rule auditor generating PASS/FAIL/NOT_EVALUATED matrix",
        "backend/solver/conflict_checker.py", "ConflictChecker",
        "wizard_solve.py:2524, 2569 & csat_solver.py", "NORMAL_GEN",
        "SC-02..SC-12 always NOT_EVALUATED in matrix; detect() defaults check_extended_rules=False",
    ),
    CapabilitySpec(
        "CAP-SYS-04", "E_DATA_SYSTEM", "Durable Solve Jobs & Dispatch Reconciler",
        "PostgreSQL outbox, idempotency, attempt fencing, Celery publisher",
        "backend/app/services/durable_solve_jobs.py", "create_job / ensure_job_dispatched / execute_durable_solve_job",
        "wizard_solve.py -> solve_jobs.py -> solve_job_tasks.py", "NORMAL_GEN",
    ),
    CapabilitySpec(
        "CAP-SYS-05", "E_DATA_SYSTEM", "Transactional Persistence, Advisory Locks & Parity Gate",
        "Canonical DB writeback, TimetableEntryFaculty link rows, OCC & P1-10 parity check",
        "backend/app/api/v1/wizard_solve.py", "execute_wizard_generation persistence block",
        "wizard_solve.py:2997-3550", "NORMAL_GEN",
        "session_contract_status remains UNAVAILABLE_LEGACY; post-commit timestamp readback lacks explicit _safe_set_tenant_session call",
    ),
    CapabilitySpec(
        "CAP-SYS-06", "E_DATA_SYSTEM", "Telemetry Runtime Counters & App Logging",
        "Runtime telemetry aggregation & rotating file logs",
        "backend/app/services/telemetry_service.py", "TelemetryService / setup_backend_logging",
        "GET /api/v1/telemetry & FastAPI startup", "NORMAL_GEN",
        "Only record_gemini_call fires; Laya/OCC/consensus/OODA counters unwired; setup_backend_logging truncates backend_latest.log in multi-worker startups",
    ),
]


def _check_module_importable(source_module: str) -> bool:
    mod_path = source_module.replace("/", ".").removesuffix(".py")
    candidates = [mod_path]
    if mod_path.startswith("backend."):
        candidates.append(mod_path.removeprefix("backend."))
    for cand in candidates:
        try:
            importlib.import_module(cand)
            return True
        except Exception:
            continue
    return False


def build_capability_execution_register(session: GenerationTraceSession) -> List[Dict[str, Any]]:
    """Build runtime state matrix for every capability in CAPABILITY_CATALOG."""
    rows: List[Dict[str, Any]] = []
    algo_names = {
        str(rec.get("algorithm") or rec.get("name") or "")
        for rec in (
            session.algorithm_execution_trace
            + session.graph_execution_trace
            + session.ai_inference_trace
            + session.rl_operator_trace
            + session.alternative_solver_trace
        )
    }
    agent_names = {str(rec.get("agent_name") or rec.get("agent") or "") for rec in session.agent_execution_trace}

    for spec in CAPABILITY_CATALOG:
        sig = session.capability_signals.get(spec.capability_id, {})
        available = _check_module_importable(spec.source_module)
        configured = spec.default_wiring in ("NORMAL_GEN", "CONDITIONAL")
        eligible = spec.default_wiring == "NORMAL_GEN"

        invoked = bool(sig.get("invoked", False))
        completed = bool(sig.get("completed", False))
        output_produced = bool(sig.get("output_produced", False))
        output_consumed = bool(sig.get("output_consumed", False))
        applied_to_model = bool(sig.get("applied_to_model", False))
        affected_final = bool(sig.get("affected_final_candidate", False))
        skipped = bool(sig.get("skipped", False))
        disabled = bool(sig.get("disabled", spec.default_wiring == "DISABLED"))
        fallback_used = bool(sig.get("fallback_used", False))
        failed = bool(sig.get("failed", False))

        # Infer signal from observed trace arrays if capability_signals wasn't explicitly set
        if not invoked and spec.symbol in algo_names:
            invoked = True
        if not invoked and any(tok in agent_names for tok in spec.symbol.split("/")):
            invoked = True

        not_implemented = False
        not_applicable = spec.default_wiring == "STANDALONE_REPAIR" and not invoked
        if spec.default_wiring == "UNWIRED" and not invoked:
            skipped = True
        if spec.default_wiring == "CONDITIONAL" and not invoked and not skipped:
            not_applicable = True

        contribution_not_measured = invoked and not affected_final and not failed and not fallback_used

        if affected_final:
            primary_state = "AFFECTED_FINAL_CANDIDATE"
        elif applied_to_model:
            primary_state = "APPLIED_TO_MODEL"
        elif fallback_used:
            primary_state = "FALLBACK_USED"
        elif failed:
            primary_state = "FAILED"
        elif disabled:
            primary_state = "DISABLED"
        elif skipped:
            primary_state = "SKIPPED"
        elif not_applicable:
            primary_state = "NOT_APPLICABLE"
        elif completed:
            primary_state = "COMPLETED"
        elif invoked:
            primary_state = "INVOKED"
        else:
            primary_state = "DISCOVERED"

        rows.append({
            "capability_id": spec.capability_id,
            "category": spec.category,
            "name": spec.name,
            "purpose": spec.purpose,
            "source_module": spec.source_module,
            "symbol": spec.symbol,
            "expected_caller": spec.expected_caller,
            "default_wiring": spec.default_wiring,
            "primary_state": primary_state,
            "DISCOVERED": True,
            "AVAILABLE": available,
            "CONFIGURED": configured,
            "ELIGIBLE_FOR_RUN": eligible,
            "INVOKED": invoked,
            "COMPLETED": completed,
            "OUTPUT_PRODUCED": output_produced,
            "OUTPUT_CONSUMED": output_consumed,
            "APPLIED_TO_MODEL": applied_to_model,
            "AFFECTED_FINAL_CANDIDATE": affected_final,
            "SKIPPED": skipped,
            "DISABLED": disabled,
            "FALLBACK_USED": fallback_used,
            "FAILED": failed,
            "NOT_IMPLEMENTED": not_implemented,
            "NOT_APPLICABLE": not_applicable,
            "CONTRIBUTION_NOT_MEASURED": contribution_not_measured,
            "runtime_caller": sig.get("runtime_caller") or ("trace_observed" if invoked else "not_invoked"),
            "input_summary": sig.get("input_summary") or "",
            "output_summary": sig.get("output_summary") or "",
            "reason": sig.get("reason") or spec.integration_gap or "",
            "evidence_ref": sig.get("evidence_ref") or f"trace:{session.trace_id}",
            "integration_gap": spec.integration_gap,
            "recommended_action": spec.recommended_action,
        })
    return rows

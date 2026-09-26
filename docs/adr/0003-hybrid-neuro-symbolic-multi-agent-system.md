# ADR-0003: Dual-Speed Neuro-Symbolic Multi-Agent Society (Laya System 1 + CP-SAT)

**Date**: 2026-09-20  
**Status**: accepted  
**Deciders**: AI Research Lead, System Architect, Engineering Lead  

## Context
Pure LLM-based scheduling (prompting an LLM to generate or repair a 1,000-cell timetable) suffers from severe mathematical hallucination, token exhaustion, non-deterministic constraint violations, and latency exceeding 30–60 seconds per repair attempt. Conversely, pure constraint solvers (CP-SAT) lack conversational understanding, cannot interpret unstructured policy directives (e.g., "give Dr. Kalpana light Mondays due to doctoral committee duties"), and require explicit mathematical equations for every nuance.

## Decision
We implement a **Dual-Speed Neuro-Symbolic Cognitive Architecture**:
1. **Fast System 1 Path (~33 ms)**: A fine-tuned local `ModernBERT-large` (421M parameter) model (`Laya System 1`) classifies intent, detects conflict topological dependencies, and outputs structured tool calls with confidence scores.
2. **Deterministic Constraint Engine (Symbolic)**: `Google OR-Tools CP-SAT` executes localized repairs (`solve_local_repair()`) and full-scale solver jobs under hard constraint invariants.
3. **Deep System 2 Path (800–2500 ms)**: If System 1 confidence falls below 0.70 or complex multi-step reasoning is required, requests route to `Gemini 1.5 Pro` or `Claude 3.5 Sonnet` via LangGraph stateful checkpoints.
4. **Veto Gate**: All outputs must pass `ConflictChecker.detect()` before persisting to the database.

## Alternatives Considered

### Alternative 1: Pure LLM Agent (GPT-4o / Claude 3.5 Sonnet direct generation)
- **Pros**: Conversational; handles vague requests without custom code.
- **Cons**: Produces 10–30% constraint violations on large grids; expensive API billing; cannot prove zero-clash correctness.
- **Why not**: Institutional academic regulations require strict 100% mathematical zero-clash adherence.

### Alternative 2: Pure Rule-Based Heuristic System
- **Pros**: Fast and completely deterministic.
- **Cons**: Extremely brittle; requires hundreds of hand-coded if/else rules; fails to resolve complex multi-party trade-offs or natural language requests.
- **Why not**: Cannot adapt to dynamic stakeholder constraints, emergency leave substitutions, or natural language administrative directives.

## Consequences

### Positive
- Sub-50ms triage response time for standard schedule queries and repair intents.
- Zero-clash mathematical guarantees via the CP-SAT and ConflictChecker symbolic backbone.
- Natural language and multimodal interface for academic deans and timetable coordinators.
- Cost efficiency: 90%+ of operational queries run locally on the ModernBERT model without cloud LLM API costs.

### Negative
- Requires maintaining the local ModernBERT inference pipeline and ONNX runtime.
- Multi-agent coordination requires strict consensus protocol (FIPA Contract Net + multisig audit logs).

### Risks & Mitigations
- **Risk**: Model drift or misclassification in the System 1 layer.  
  **Mitigation**: Fall back to System 2 when softmax confidence < 0.70, and subject every repair proposal to `ConflictChecker` mathematical validation.

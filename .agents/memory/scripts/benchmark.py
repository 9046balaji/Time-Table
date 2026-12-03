#!/usr/bin/env python3
"""Paired local retrieval benchmark; does not run Codex or measure model tokens."""
from __future__ import annotations

import hashlib
import json
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
import sqlite3
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import project_memory as pm  # noqa: E402
import retrieval  # noqa: E402

REPEATS = 3
MODES = ("minimal", "compact", "standard", "deep", "audit")

# Historical benchmark set retained unchanged. Expected paths are retrieval
# relevance labels, not an exhaustive specification of a development task.
QUERIES = [
    ("tenant transaction scoping", "set_transaction_tenant", "backend/app/core/database.py"),
    ("FastAPI route registration", "api v1 router APIRouter", "backend/app/api/v1/router.py"),
    ("authentication current user", "bearer token current_user", "backend/app/api/v1/auth.py"),
    ("tenant request context", "tenant institution context", "backend/app/core/tenant_context.py"),
    ("backend settings precedence", "Settings environment config", "backend/app/core/config.py"),
    ("ORM institution constraints", "InstitutionConstraintConfig", "backend/app/models/institution_config.py"),
    ("Alembic schema migration", "schema parity migration", "backend/alembic/versions/20261111_schema_parity.py"),
    ("wizard solve endpoint", "generate_from_wizard", "backend/app/api/v1/wizard_solve.py"),
    ("durable solve job API", "solve job idempotency", "backend/app/api/v1/solve_jobs.py"),
    ("background solve worker", "execute_wizard_generation", "backend/tasks/solve_job_tasks.py"),
    ("calendar inputs", "build_solver_calendar_inputs", "backend/app/services/solver_calendar_inputs.py"),
    ("academic policy compiler", "academic policy compile snapshot", "backend/app/services/academic_policy_compiler.py"),
    ("CP SAT solver", "CPSATSolver SolverConfig", "backend/solver/csat_solver.py"),
    ("dynamic constraint compiler", "dynamic constraint compiler", "backend/solver/dynamic_constraint_compiler.py"),
    ("conflict validation", "ConflictChecker conflict", "backend/solver/conflict_checker.py"),
    ("solver acceptance metrics", "acceptance metrics demand integrity", "backend/solver/acceptance_metrics.py"),
    ("canonical session validation", "validate_canonical_session_schedule", "backend/app/services/canonical_session_schedule_validator.py"),
    ("timetable persistence", "timetable service persist", "backend/app/services/timetable_service.py"),
    ("Excel import parser", "parse workbook excel parser", "backend/parser/excel_parser.py"),
    ("Excel export formatter", "excel export workbook", "backend/parser/excel_exporter.py"),
    ("agent workflow graph", "agent workflow graph", "backend/app/services/agent_workflow_graph.py"),
    ("agent execution capability", "capability register", "backend/app/observability/capability_register.py"),
    ("reinforcement learning LNS", "RLAdaptiveLNS", "backend/solver/adaptive_lns_rl.py"),
    ("neural warm start gate", "neural warm start", "backend/solver/neural_warm_start.py"),
    ("frontend API base", "getApiBaseUrl", "frontend/src/lib/api.ts"),
    ("frontend shared API types", "Timetable API types", "frontend/src/lib/types.ts"),
    ("frontend custom constraints", "CustomRuleBuilder room type", "frontend/src/app/constraints/CustomRuleBuilder.tsx"),
    ("onboarding workflow", "InstitutionOnboardingWizard", "frontend/src/components/onboarding/InstitutionOnboardingWizard.tsx"),
    ("Docker compose services", "services postgres redis backend", "docker-compose.yml"),
    ("test and lint workflow", "type-check test lint", "Makefile"),
]

# These query strings were added as an untouched holdout split; they exercise
# additional backend/frontend/config/test areas without using the old expected
# target list to tune retrieval code.
HOLDOUT_QUERIES = [
    ("agent workflow store transitions", "durable agent workflow event state transition", "backend/app/services/agent_workflow_store.py"),
    ("policy solver bridge", "approved academic policy map hard solver rules", "backend/app/services/academic_policy_solver_bridge.py"),
    ("generation trace writer", "generation trace span stage records", "backend/app/observability/generation_trace.py"),
    ("dispatch reconciliation", "celery pending dispatch retry reconciliation", "backend/tasks/dispatch_reconciler.py"),
    ("Excel normalization", "normalize imported workbook labels canonical names", "backend/parser/normalizer.py"),
    ("institution configuration UI", "institution settings constraint configuration editor", "frontend/src/components/sections/InstitutionalConfigurationManager.tsx"),
    ("solve job lifecycle tests", "durable solve cancellation redelivery lifecycle regression", "backend/tests/test_p06_solve_job_lifecycle.py"),
    ("agent workflow lifecycle migration", "agent workflow persistence status lifecycle migration", "backend/alembic/versions/20261116_agent_workflow_lifecycle.py"),
    ("calendar exception contract", "calendar exception policy validation version contract", "backend/app/services/calendar_exception_contract.py"),
    ("worker dispatch durability", "dispatch intent outbox retry transaction", "backend/alembic/versions/20261116_solve_job_dispatch_intent.py"),
]

TASKS = [
    ("backend tenant-auth boundary", "Trace request authentication through tenant-scoped database sessions and identify focused tests.", [
        "backend/app/api/v1/auth.py", "backend/app/core/tenant_context.py", "backend/app/core/database.py", "backend/tests/test_phase1a_tenant_isolation_clone.py"]),
    ("frontend custom-rule change", "Trace the custom rule editor, API/types contract, solver compiler, and regression tests.", [
        "frontend/src/app/constraints/CustomRuleBuilder.tsx", "frontend/src/lib/api.ts", "frontend/src/lib/types.ts", "backend/solver/dynamic_constraint_compiler.py", "backend/tests/test_custom_rule_solver_effects.py"]),
    ("database schema review", "Trace the institution constraint ORM model, migration history, database session behavior, and schema tests.", [
        "backend/app/models/institution_config.py", "backend/alembic/versions/20261111_schema_parity.py", "backend/app/core/database.py", "backend/tests/test_time_slot_calendar_scope_migration.py"]),
    ("timetable generation path", "Trace wizard request through durable job, calendar and policy inputs, solver, validation, persistence, and tests.", [
        "backend/app/api/v1/wizard_solve.py", "backend/app/api/v1/solve_jobs.py", "backend/tasks/solve_job_tasks.py", "backend/app/services/solver_calendar_inputs.py", "backend/app/services/academic_policy_compiler.py", "backend/solver/csat_solver.py", "backend/app/services/canonical_session_schedule_validator.py", "backend/app/services/timetable_service.py", "backend/tests/test_wizard_solve.py"]),
    ("constraint correctness audit", "Follow dynamic rule compilation through conflict checks, acceptance metrics, and custom rule regressions.", [
        "backend/solver/dynamic_constraint_compiler.py", "backend/solver/conflict_checker.py", "backend/solver/acceptance_metrics.py", "backend/tests/test_custom_rule_solver_effects.py", "backend/tests/test_p05_custom_rule_acceptance.py"]),
    ("solver fallback and learned components", "Identify the active CP-SAT path, LNS/RL and warm-start gates, and related tests.", [
        "backend/solver/csat_solver.py", "backend/solver/adaptive_lns_rl.py", "backend/solver/neural_warm_start.py", "backend/app/observability/capability_register.py", "backend/tests/test_neural_warm_start.py"]),
    ("agent workflow invocation", "Trace the API caller to persisted agent workflow graph and capability gates with tests.", [
        "backend/app/api/v1/agent.py", "backend/app/services/agent_workflow_graph.py", "backend/app/services/agent_workflow_store.py", "backend/app/observability/capability_register.py", "backend/tests/test_agent_workflow_graph.py"]),
    ("effective configuration and Compose", "Trace configuration owners and precedence without reading environment values; identify Compose declarations.", [
        "backend/app/core/config.py", "backend/requirements.txt", "frontend/package.json", "docker-compose.yml", "docker-compose.prod.yml"]),
    ("Docker and service health review", "Locate service definitions, container build files, health/readiness owners, and deployment guidance.", [
        "docker-compose.yml", "docker-compose.prod.yml", "backend/Dockerfile", "frontend/Dockerfile", "docs/testing_environments.md"]),
    ("test workflow selection", "Find backend/frontend focused test commands and the wizard and custom-rule test entry points.", [
        "Makefile", "backend/requirements.txt", "frontend/package.json", "backend/tests/test_wizard_solve.py", "frontend/src/app/constraints/__tests__/CustomRuleRoomType.test.tsx"]),
]

RG_EXCLUDES = [
    "!.git/**", "!**/.git/**", "!**/node_modules/**", "!**/.next/**", "!**/.venv/**", "!**/venv/**",
    "!**/.pytest*/**", "!**/verification_artifacts/**", "!**/data/**", "!**/database/**",
    "!**/backups/**", "!**/logs/**", "!**/.env*", "!**/*.log", "!**/*.sqlite*", "!**/*.db",
    "!**/*.xlsx", "!**/*.pdf", "!**/*.pt", "!**/*.pth",
]


def _compile_pattern(query: str) -> str:
    terms = retrieval.tokenize(query)
    return "|".join(re.escape(term) for term in terms[:20]) or r"(?!)"


def _normalize_rg_path(path: str) -> str:
    """Normalize ripgrep's platform-specific `./` or `.\\` prefix to repo paths."""
    if path.startswith("./") or path.startswith(".\\"):
        path = path[2:]
    return path.replace("\\", "/")


def _stage_source_scope(destination: Path) -> dict[str, Any]:
    """Stage exactly the index's safe source file set, with index-equivalent redaction."""
    start = time.perf_counter()
    staged, unreadable, total_bytes = [], [], 0
    for source in pm.source_files():
        rel = source.relative_to(pm.ROOT)
        try:
            raw = source.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            unreadable.append(rel.as_posix())
            continue
        safe_text = pm.redact(text)
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(safe_text, encoding="utf-8", newline="\n")
        staged.append(rel.as_posix())
        total_bytes += len(safe_text.encode("utf-8"))
    return {"files": staged, "file_count": len(staged), "unreadable_excluded": unreadable,
            "bytes_staged": total_bytes, "elapsed_ms": round((time.perf_counter() - start) * 1000, 3)}


def _memory_path_only(query: str, mode: str) -> dict[str, Any]:
    """Rank FTS/symbol candidates without opening source files or building excerpts."""
    terms = retrieval.tokenize(query)
    start = time.perf_counter()
    candidates = retrieval._candidates(query, terms, retrieval.MODE_FILES[mode]) if terms else []
    by_path = {row["path"]: row for row in candidates}
    if mode in {"deep", "audit"} and candidates:
        for test_path, depth in retrieval.find_affected_tests([row["path"] for row in candidates[:retrieval.MODE_FILES[mode]]], limit=retrieval.MODE_FILES[mode]):
            retrieval._add_candidate(by_path, test_path, 7.0 - depth, "affected_test")
        candidates = sorted(by_path.values(), key=lambda row: (-row["score"], row["path"]))
    paths = list(dict.fromkeys(row["path"] for row in candidates))[:retrieval.MODE_FILES[mode]]
    return {"paths": paths, "output_chars": sum(len(path) + 1 for path in paths),
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 3), "source_content_reads": 0}


def _rg_search_dual(query: str, scope_dir: Path, char_budget: int,
                    path_limit: int) -> dict[str, Any]:
    """Run one equivalent-scope rg scan and derive both capped path/context outputs."""
    pattern = _compile_pattern(query)
    command = ["rg", "--hidden", "--no-heading", "--color", "never", "-i", "-e", pattern]
    command.extend(["--line-number", "-m", "1"])
    for glob in RG_EXCLUDES:
        command.extend(["-g", glob])
    command.append(".")
    start = time.perf_counter()
    proc = subprocess.run(command, cwd=scope_dir, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=45)
    elapsed_ms = (time.perf_counter() - start) * 1000
    full = proc.stdout
    records, used = [], 0
    for line in full.splitlines():
        record = _normalize_rg_path(line)
        cost = len(record) + 1
        if used + cost > int(char_budget or 0):
            break
        records.append(record)
        used += cost
    # Derive path ranking from the same complete per-file match stream. Ripgrep's
    # traversal order is preserved; it is not represented as semantic relevance.
    all_paths = list(dict.fromkeys(_normalize_rg_path(line).split(":", 1)[0]
                                   for line in full.splitlines() if line))
    return {
        "path_only": {"paths": all_paths[:path_limit],
                      "output_chars": sum(len(path) + 1 for path in all_paths[:path_limit]),
                      "full_output_chars": len(full), "elapsed_ms": round(elapsed_ms, 3),
                      "exit_code": proc.returncode},
        "source_context": {"paths": list(dict.fromkeys(row.split(":", 1)[0] for row in records)),
                           "records": records, "output_chars": used,
                           "full_output_chars": len(full), "elapsed_ms": round(elapsed_ms, 3),
                           "exit_code": proc.returncode},
    }


def _miss_variant(query: str, case_id: str, repeat: int, run_salt: str) -> str:
    """Punctuation-only suffix changes cache key but leaves tokenize(query) unchanged."""
    bits = hashlib.sha256(f"{run_salt}:{case_id}:{repeat}".encode()).digest()
    suffix = "".join(("!" if byte & 1 else "?") * (1 + ((byte >> 1) % 7)) for byte in bits[:16])
    return f"{query} {suffix}"


def _cached_retrieve(query: str, mode: str, budget: int) -> tuple[dict[str, Any], float, str | None]:
    """Record cache-lock failures and retain source-context retrieval via no-cache fallback."""
    start = time.perf_counter()
    try:
        result = retrieval.retrieve_context(query, mode=mode, budget_tokens=budget, use_cache=True, sync=True)
        return result, round((time.perf_counter() - start) * 1000, 3), None
    except sqlite3.OperationalError as exc:
        if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
            raise
        cache_error = f"{type(exc).__name__}: {exc}"
        try:
            result = retrieval.retrieve_context(query, mode=mode, budget_tokens=budget, use_cache=False, sync=True)
            result["cache_fallback"] = "use_cache=False after cache database lock"
        except sqlite3.OperationalError as retry_exc:
            if "locked" not in str(retry_exc).lower() and "busy" not in str(retry_exc).lower():
                raise
            cache_error += f"; uncached retry failed: {type(retry_exc).__name__}: {retry_exc}"
            result = {"query": query, "mode": mode, "context": "", "items": [], "characters": 0,
                      "estimated_tokens": 0, "source_files_read": 0,
                      "source_read_metrics": {"source_read_attempts": 0, "source_bytes_read": 0,
                                              "source_hash_checks": 0, "db_lock_failure": 1},
                      "cache_hit": False, "branch": None, "revision": None, "source_generation": None,
                      "stale_knowledge_notes": [], "freshness_metrics": {}, "source_read_races": [],
                      "retrieval_failure": "SQLite lock persisted through uncached fallback"}
        return result, round((time.perf_counter() - start) * 1000, 3), cache_error


def _sample_case(label: str, query: str, expected: list[str], mode: str, category: str,
                 split: str, scope_dir: Path, run_salt: str) -> dict[str, Any]:
    expected = list(dict.fromkeys(expected))
    missing = [path for path in expected if not (pm.ROOT / path).is_file()]
    if missing:
        return {"label": label, "category": category, "split": split, "query": query,
                "missing_ground_truth": missing}

    path_memory_samples, path_rg_samples = [], []
    miss_samples, hit_samples, context_rg_samples = [], [], []
    budget = retrieval.MODE_BUDGETS[mode]
    char_cap = budget * 3
    path_k = retrieval.MODE_FILES[mode]
    original_terms = retrieval.tokenize(query)

    for repeat in range(REPEATS):
        memory_path = _memory_path_only(query, mode)
        path_memory_samples.append(memory_path)
        rg_result = _rg_search_dual(query, scope_dir, char_budget=char_cap, path_limit=path_k)
        rg_path = rg_result["path_only"]
        path_rg_samples.append(rg_path)

        variant = _miss_variant(query, label, repeat, run_salt)
        if retrieval.tokenize(variant) != original_terms:
            raise RuntimeError("cache nonce changed query tokens; refusing invalid cold/warm comparison")
        cold, cold_ms, cold_cache_error = _cached_retrieve(variant, mode, budget)
        warm, warm_ms, warm_cache_error = _cached_retrieve(variant, mode, budget)
        notes_fingerprint = lambda result: hashlib.sha256(json.dumps(
            result.get("stale_knowledge_notes", []), sort_keys=True, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        same_generation = cold.get("source_generation") == warm.get("source_generation")
        same_branch = cold.get("branch") == warm.get("branch")
        same_revision = cold.get("revision") == warm.get("revision")
        same_notes = notes_fingerprint(cold) == notes_fingerprint(warm)
        context_equal = cold.get("context") == warm.get("context")
        pair_valid = (not cold_cache_error and not warm_cache_error
                      and not cold.get("cache_fallback") and not warm.get("cache_fallback")
                      and not cold.get("cache_hit") and bool(warm.get("cache_hit"))
                      and same_generation and same_branch and same_revision and same_notes and context_equal)
        pair_diag = {
            "cache_pair_valid": pair_valid,
            "cold_cache_hit": bool(cold.get("cache_hit")), "warm_cache_hit": bool(warm.get("cache_hit")),
            "cold_generation": cold.get("source_generation"), "warm_generation": warm.get("source_generation"),
            "cold_branch": cold.get("branch"), "warm_branch": warm.get("branch"),
            "cold_revision": cold.get("revision"), "warm_revision": warm.get("revision"),
            "cold_stale_modified_note_fingerprint_sha256": notes_fingerprint(cold),
            "warm_stale_modified_note_fingerprint_sha256": notes_fingerprint(warm),
            "cached_context_equal": context_equal,
            "cold_cache_error": cold_cache_error, "warm_cache_error": warm_cache_error,
            "cold_used_no_cache_fallback": bool(cold.get("cache_fallback")),
            "warm_used_no_cache_fallback": bool(warm.get("cache_fallback")),
        }
        miss_samples.append({"cache_state": "query_cache_miss; index synchronization remains warm" if not cold_cache_error else "cache operation failed; uncached retrieval fallback",
                             "elapsed_ms": round(cold_ms, 3), "characters": cold["characters"],
                             "estimated_tokens_not_actual": cold["estimated_tokens"],
                             "unique_paths": list(dict.fromkeys(item["path"] for item in cold["items"])),
                             "reported_source_files_read_internal_counter": cold["source_files_read"],
                             "reported_source_read_metrics_internal_counter": cold.get("source_read_metrics", {}),
                             "source_read_races": cold.get("source_read_races", []),
                             "retrieval_failure": cold.get("retrieval_failure"),
                             "freshness_metrics": cold["freshness_metrics"], **pair_diag})
        hit_samples.append({"cache_state": "query_cache_hit; index synchronization still checked" if not warm_cache_error else "cache operation failed; uncached retrieval fallback",
                            "elapsed_ms": round(warm_ms, 3), "characters": warm["characters"],
                            "reported_source_files_read_internal_counter": warm["source_files_read"],
                            "reported_source_read_metrics_internal_counter": warm.get("source_read_metrics", {}),
                            "source_read_races": warm.get("source_read_races", []),
                            "retrieval_failure": warm.get("retrieval_failure"),
                            "freshness_metrics": warm["freshness_metrics"], **pair_diag})

        context_rg_samples.append(rg_result["source_context"])

    # Report the final sample's actual-ranked path outputs and expected recall;
    # latency distributions use all repeated samples.
    memory_paths = miss_samples[-1]["unique_paths"]
    rg_paths = context_rg_samples[-1]["paths"]
    path_memory_paths = path_memory_samples[-1]["paths"]
    path_rg_paths = path_rg_samples[-1]["paths"]
    return {
        "label": label, "category": category, "split": split, "query": query, "mode": mode,
        "budget_tokens_requested_estimate": budget, "context_character_cap": char_cap,
        "path_only_unique_path_cap": path_k, "expected_paths": expected,
        "path_only": {
            "memory_paths": path_memory_paths,
            "memory_found": sorted(set(expected) & set(path_memory_paths)),
            "memory_recall": len(set(expected) & set(path_memory_paths)) / len(expected),
            "memory_elapsed_ms_samples": [row["elapsed_ms"] for row in path_memory_samples],
            "memory_output_chars": path_memory_samples[-1]["output_chars"],
            "memory_source_content_reads": 0,
            "rg_paths": path_rg_paths,
            "rg_found": sorted(set(expected) & set(path_rg_paths)),
            "rg_recall": len(set(expected) & set(path_rg_paths)) / len(expected),
            "rg_elapsed_ms_samples": [row["elapsed_ms"] for row in path_rg_samples],
            "rg_output_chars": path_rg_samples[-1]["output_chars"],
        },
        "source_context": {
            "memory_query_cache_miss_samples": miss_samples,
            "memory_query_cache_hit_samples": hit_samples,
            "memory_paths_final_miss": memory_paths,
            "memory_found": sorted(set(expected) & set(memory_paths)),
            "memory_recall": len(set(expected) & set(memory_paths)) / len(expected),
            "retrieval_failures": [sample["retrieval_failure"] for sample in miss_samples + hit_samples if sample.get("retrieval_failure")],
            "source_race_count": sum(len(sample.get("source_read_races", [])) for sample in miss_samples + hit_samples),
            "source_refresh_busy_count": sum(int(sample.get("reported_source_read_metrics_internal_counter", {}).get("source_refresh_busy", 0)) for sample in miss_samples + hit_samples),
            "rg_samples": [{"elapsed_ms": row["elapsed_ms"], "output_chars": row["output_chars"],
                            "unique_paths": row["paths"], "exit_code": row["exit_code"]} for row in context_rg_samples],
            "rg_paths_final": rg_paths,
            "rg_found": sorted(set(expected) & set(rg_paths)),
            "rg_recall": len(set(expected) & set(rg_paths)) / len(expected),
        },
        "actual_codex_tokens": "not available; no character-derived estimate is presented as actual usage",
        "task_correctness": "not measured; task cases are retrieval target coverage, not completed development tasks",
    }


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 3) if values else None


def _aggregate(cases: list[dict[str, Any]]) -> dict[str, Any]:
    measured = [row for row in cases if "path_only" in row]
    result: dict[str, Any] = {"case_count_requested": len(cases), "case_count_measured": len(measured)}
    all_pairs = [sample for row in measured for sample in row["source_context"]["memory_query_cache_miss_samples"]]
    result["cache_pair_valid_count"] = sum(sample["cache_pair_valid"] for sample in all_pairs)
    result["cache_pair_invalid_count"] = sum(not sample["cache_pair_valid"] for sample in all_pairs)
    for split in ("development", "holdout"):
        split_cases = [row for row in measured if row["split"] == split]
        if not split_cases:
            continue
        result[split] = {}
        for category in ("query", "development_task"):
            selected = [row for row in split_cases if row["category"] == category]
            if not selected:
                continue
            result[split][category] = {
            "query_count": sum(row["category"] == "query" for row in selected),
            "task_count": sum(row["category"] == "development_task" for row in selected),
            "path_only_memory_mean_recall": round(statistics.mean(row["path_only"]["memory_recall"] for row in selected), 3),
            "path_only_rg_mean_recall": round(statistics.mean(row["path_only"]["rg_recall"] for row in selected), 3),
            "context_memory_mean_recall": round(statistics.mean(row["source_context"]["memory_recall"] for row in selected), 3),
            "context_rg_mean_recall": round(statistics.mean(row["source_context"]["rg_recall"] for row in selected), 3),
            "path_only_memory_median_ms": _median([sample for row in selected for sample in row["path_only"]["memory_elapsed_ms_samples"]]),
            "path_only_rg_median_ms": _median([sample for row in selected for sample in row["path_only"]["rg_elapsed_ms_samples"]]),
            "context_memory_cache_miss_median_ms": _median([sample["elapsed_ms"] for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"] if sample["cache_pair_valid"]]),
            "context_memory_cache_hit_median_ms": _median([sample["elapsed_ms"] for row in selected for sample in row["source_context"]["memory_query_cache_hit_samples"] if sample["cache_pair_valid"]]),
            "valid_cache_pair_count": sum(sample["cache_pair_valid"] for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"]),
            "invalid_cache_pair_count": sum(not sample["cache_pair_valid"] for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"]),
            "context_rg_median_ms": _median([sample["elapsed_ms"] for row in selected for sample in row["source_context"]["rg_samples"]]),
            "context_memory_median_chars": _median([sample["characters"] for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"]]),
            "context_rg_median_chars": _median([sample["output_chars"] for row in selected for sample in row["source_context"]["rg_samples"]]),
            "memory_retrieval_failure_samples": sum(len(row["source_context"]["retrieval_failures"]) for row in selected),
            "source_read_race_observations": sum(row["source_context"]["source_race_count"] for row in selected),
            "source_refresh_busy_observations": sum(row["source_context"]["source_refresh_busy_count"] for row in selected),
            "mean_source_read_attempts_on_cache_miss": round(statistics.mean(
                sample.get("reported_source_read_metrics_internal_counter", {}).get("source_read_attempts", 0)
                for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"]), 3),
            "mean_source_bytes_read_on_cache_miss": round(statistics.mean(
                sample.get("reported_source_read_metrics_internal_counter", {}).get("source_bytes_read", 0)
                for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"]), 3),
        }
    for mode in MODES:
        selected = [row for row in measured if row["mode"] == mode]
        if selected:
            result.setdefault("by_mode", {})[mode] = {
                "case_count": len(selected),
                "path_only_memory_recall": round(statistics.mean(row["path_only"]["memory_recall"] for row in selected), 3),
                "context_memory_recall": round(statistics.mean(row["source_context"]["memory_recall"] for row in selected), 3),
                "context_cache_miss_median_ms": _median([sample["elapsed_ms"] for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"] if sample["cache_pair_valid"]]),
                "context_cache_hit_median_ms": _median([sample["elapsed_ms"] for row in selected for sample in row["source_context"]["memory_query_cache_hit_samples"] if sample["cache_pair_valid"]]),
                "valid_cache_pair_count": sum(sample["cache_pair_valid"] for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"]),
                "invalid_cache_pair_count": sum(not sample["cache_pair_valid"] for row in selected for sample in row["source_context"]["memory_query_cache_miss_samples"]),
            }
    return result


def main() -> int:
    if len(QUERIES) < 30 or len(HOLDOUT_QUERIES) < 10 or len(TASKS) < 10:
        raise RuntimeError("Benchmark requires >=30 development queries, >=10 holdout queries, and >=10 task cases")
    refresh = pm.status()
    if any((refresh["stale_count"], refresh["removed_count"], refresh["generated_maps_stale"], refresh["indexer_stale"], refresh.get("retrieval_stale"), refresh.get("benchmark_stale"), refresh.get("revision_changed"), refresh.get("branch_changed"))):
        pm.update()
    sync_start = time.perf_counter()
    sync_sample = retrieval.ensure_synced()
    sync_elapsed_ms = round((time.perf_counter() - sync_start) * 1000, 3)
    # Freeze one verified index/freshness snapshot for every miss/hit pair. This
    # isolates retrieval-cache timing from repeated Git/stat synchronization and
    # prevents per-query sync races from changing the benchmark generation.
    retrieval.ensure_synced = lambda: sync_sample

    run_salt = hashlib.sha256(f"{time.time_ns()}:{pm.git_head()}".encode()).hexdigest()[:16]
    results = []
    with tempfile.TemporaryDirectory(prefix="codex-memory-benchmark-") as temp_name:
        scope_dir = Path(temp_name)
        staged = _stage_source_scope(scope_dir)
        staged_set = set(staged["files"])
        cases: list[tuple[str, str, list[str], str, str]] = []
        for index, (label, query, target) in enumerate(QUERIES):
            cases.append((label, query, [target], MODES[index % len(MODES)], "query"))
        for index, (label, query, target) in enumerate(HOLDOUT_QUERIES):
            cases.append((label, query, [target], MODES[index % len(MODES)], "query"))
        for label, query, targets in TASKS:
            cases.append((label, query, targets, "audit", "development_task"))

        for label, query, expected, mode, category in cases:
            if any(path not in staged_set for path in expected):
                missing_scope = [path for path in expected if path not in staged_set]
            else:
                missing_scope = []
            split = "development" if category == "development_task" or label not in {row[0] for row in HOLDOUT_QUERIES} else "holdout"
            sample = _sample_case(label, query, expected, mode, category, split, scope_dir, run_salt)
            if missing_scope:
                sample["expected_paths_outside_index_scope"] = missing_scope
            results.append(sample)

    aggregate = _aggregate(results)
    report = {
        "schema_version": 4,
        "supersedes_invalid_schema_versions": [2, 3],
        "date": time.strftime("%Y-%m-%d"),
        "revision": pm.git_head(), "branch": pm.git_branch(),
        "environment": {"platform": platform.platform(), "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
                        "repeats_per_case": REPEATS, "run_salt": run_salt},
        "source_scope": {"definition": "Exact set returned by project_memory.source_files(), staged outside repository with project_memory.redact() applied; both memory index and ripgrep operate on this identical relative-path set.", **staged},
        "method": {
            "development_queries": len(QUERIES), "held_out_queries": len(HOLDOUT_QUERIES), "multi_file_task_queries": len(TASKS),
            "repetitions": REPEATS,
            "path_only": "Memory _candidates rank paths without reading source content. Ripgrep searches the same staged source files and returns up to the same unique-path count, in ripgrep's path order. This compares path discovery, not semantic correctness.",
            "source_context": "Memory uses the selected mode's character cap (3x requested budget estimate). One ensure_synced() snapshot is measured at startup then frozen for the run; each cache miss/hit pair uses that same index generation and source freshness state. Ripgrep runs once per query/repetition and derives both top-K path output and complete-line context under the same character cap from its raw output.",
            "cache_semantics": "The benchmark does not flush OS, SQLite, or index caches and does not claim process-cold performance. 'Miss' and 'hit' refer only to retrieval_cache state. The single initial source/index synchronization snapshot is reused; this intentionally excludes repeated synchronization cost from per-query cache latencies, and reports its cost separately.",
            "initial_warm_sync_sample": {"elapsed_ms": sync_elapsed_ms, "freshness_metrics": sync_sample.get("freshness_metrics", {})},
            "scope_staging": "One temporary staged source snapshot, redacted with the same project function and deleted automatically after the run; staging time is reported separately and excluded from per-query timing.",
            "limitations": "No Codex model invocation, actual tokens, OS-level reads, tool calls, semantic answer correctness, task edits, or application tests are measured. The task cases are target-path retrieval probes, not completed development tasks.",
        },
        "cases": results, "aggregate": aggregate,
    }
    pm.atomic_write(pm.MEMORY / "BENCHMARK.json", json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    lines = [
        "# Retrieval benchmark", "",
        "This local benchmark compares path-only retrieval and source-context retrieval on the same redacted, staged file set. It does not run Codex or measure model tokens/task correctness. Schema v4 invalidates prior v2/v3 results because the older rg path/context methods were not comparable.", "",
        f"Date/revision: {report['date']} / `{report['revision']}`. Environment: {report['environment']['platform']}, Python {report['environment']['python']}, SQLite {report['environment']['sqlite']}; {REPEATS} repetitions.",
        f"Cases: {len(QUERIES)} existing queries, {len(HOLDOUT_QUERIES)} held-out queries, {len(TASKS)} multi-file target-path probes. Source staging: {staged['file_count']} files, {staged['bytes_staged']} bytes, {staged['elapsed_ms']} ms (outside retrieval timings).", "",
        "## Path-only retrieval", "",
        "| Split / case type | Memory mean recall@K | `rg` mean recall@K | Memory median | `rg` median |",
        "|---|---:|---:|---:|---:|",
    ]
    titles = {("development", "query"): "Existing query set", ("development", "development_task"): "Multi-file path probes", ("holdout", "query"): "Held-out queries"}
    for split in ("development", "holdout"):
        for category, m in aggregate.get(split, {}).items():
            title = titles.get((split, category), f"{split} {category}")
            lines.append(f"| {title} | {m['path_only_memory_mean_recall']} | {m['path_only_rg_mean_recall']} | {m['path_only_memory_median_ms']} ms | {m['path_only_rg_median_ms']} ms |")
    lines.extend(["", "## Source-context retrieval", "", "| Split / case type | Memory mean recall | `rg` mean recall | Memory cache miss median | Memory cache hit median | `rg` median | Median chars memory / `rg` |", "|---|---:|---:|---:|---:|---:|---:|"])
    for split in ("development", "holdout"):
        for category, m in aggregate.get(split, {}).items():
            title = titles.get((split, category), f"{split} {category}")
            lines.append(f"| {title} | {m['context_memory_mean_recall']} | {m['context_rg_mean_recall']} | {m['context_memory_cache_miss_median_ms']} ms | {m['context_memory_cache_hit_median_ms']} ms | {m['context_rg_median_ms']} ms | {m['context_memory_median_chars']} / {m['context_rg_median_chars']} |")
    lines.extend(["", "## Interpretation limits", "", f"Valid query-cache miss/hit pairs: {aggregate['cache_pair_valid_count']}; invalid pairs retained with state diagnostics: {aggregate['cache_pair_invalid_count']}. Only valid pairs contribute to cache latency medians. The initial synchronization snapshot took {sync_elapsed_ms} ms and was frozen for retrieval samples. Cache-miss and cache-hit labels refer only to the query-result cache; source/index and operating-system caches are not cleared. Retrieval cache hits are checked for identical context. `rg` runs once per case/repetition and the same result provides both top-K paths and same-character context. Ripgrep path order is not a relevance ranker. Task cases measure target-path recall only, not task completion or correctness. No actual input/cached/output Codex tokens, real Codex tool calls, or OS-level file reads are available here; character/token estimates must not be presented as actual usage.", "", "Full per-case cache state, source read/race counters, and mode breakdown are in `BENCHMARK.json`.", ""])
    pm.atomic_write(pm.MEMORY / "BENCHMARK.md", "\n".join(lines))
    summary = {"cases_measured": aggregate["case_count_measured"], "cases_requested": aggregate["case_count_requested"],
               "aggregate": aggregate, "report": ".agents/memory/BENCHMARK.json"}
    print(json.dumps(summary, indent=2))
    missing = any("missing_ground_truth" in row for row in results)
    return 0 if not missing else 2


if __name__ == "__main__":
    raise SystemExit(main())

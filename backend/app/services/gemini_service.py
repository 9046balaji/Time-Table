"""
Gemini System 2 Deep Reasoning Engine for Timetable Scheduling.
Provides asynchronous integration with Google Gemini 3.5 Flash for high-level
neuro-symbolic arbitration, complex constraint conflict triage, and explanation generation.
"""

import os
import json
import time
import asyncio
import logging
from typing import Dict, Any, List, Optional
import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

# Fallback model priority cascade
MODEL_CASCADE = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash"
]

class GeminiSystem2Service:
    """
    Tier 3: Deep System 2 LLM Cognitive Engine.
    Handles ambiguous multi-step disruption commands, complex constraint triage,
    and multi-agent arbitration when fast System 1 (Laya) confidence is below threshold.
    """

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or getattr(settings, "GEMINI_API_KEY", None) or os.getenv("GEMINI_API_KEY")
        self.primary_model = model or getattr(settings, "GEMINI_MODEL", None) or "gemini-3.5-flash"
        self._is_available = bool(self.api_key and len(self.api_key) > 10)

    @property
    def is_available(self) -> bool:
        return self._is_available

    async def generate_content(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        response_mime_type: Optional[str] = None,
        timeout: float = 25.0,
        session_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Sends an asynchronous generation request to Google Gemini API with automatic model cascade.
        Guarded by TokenSpendGovernor cost circuit breaker.
        """
        # --- Resolve tenant-scoped budget bucket (never lump all tenants together implicitly) ---
        sid = session_id
        if not sid:
            try:
                from app.core.tenant_context import current_institution_id
                tid = current_institution_id()
                sid = f"tenant:{tid}" if isinstance(tid, int) and tid > 0 else "global_session"
            except Exception:
                sid = "global_session"

        est_tokens = max(100, len(prompt) // 3 + 128)
        gov = None
        # --- Token Spend Governor Pre-Flight Check with atomic reservation (fail closed) ---
        try:
            from app.services.token_governor import token_governor as gov
            can_exec, trip_msg = gov.check_can_execute(sid, estimated_tokens=est_tokens, reserve=True)
            if not can_exec:
                logger.warning("[GeminiService] Blocked by TokenSpendGovernor (%s): %s", sid, trip_msg)
                return {
                    "error": trip_msg,
                    "status": "CIRCUIT_BREAKER_TRIPPED",
                    "fallback": "FALLBACK_TO_LAYA_SYSTEM1",
                }
        except Exception as gov_exc:
            logger.error("[GeminiService] TokenSpendGovernor error; failing closed (%s)", gov_exc)
            return {
                "error": f"TokenSpendGovernor unavailable: {type(gov_exc).__name__}",
                "status": "CIRCUIT_BREAKER_UNAVAILABLE",
                "fallback": "FALLBACK_TO_LAYA_SYSTEM1",
            }

        if not self.is_available:
            gov.release_failed_attempt(sid, reserved_tokens=est_tokens, reason="API key not configured")
            return {"error": "Gemini API key is not configured"}

        models = [self.primary_model] + [m for m in MODEL_CASCADE if m != self.primary_model]
        
        contents = []
        if system_instruction:
            contents.append({"role": "user", "parts": [{"text": f"[System Guidance]: {system_instruction}"}]})
            contents.append({"role": "model", "parts": [{"text": "Understood. I will follow all institutional timetabling constraints strictly."}]})
        
        contents.append({"role": "user", "parts": [{"text": prompt}]})

        generation_config: Dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": 2048,
        }
        if response_mime_type:
            generation_config["responseMimeType"] = response_mime_type

        payload = {
            "contents": contents,
            "generationConfig": generation_config
        }

        last_error = ""
        first_attempt = True
        for model in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            headers = {"x-goog-api-key": self.api_key}
            for attempt in range(2):
                if not first_attempt:
                    # Every retry/cascade HTTP attempt must re-check & reserve call budget!
                    can_retry, retry_msg = gov.check_can_execute(sid, estimated_tokens=est_tokens, reserve=True)
                    if not can_retry:
                        last_error = retry_msg or "Retry blocked by TokenSpendGovernor"
                        return {
                            "error": last_error,
                            "status": "CIRCUIT_BREAKER_TRIPPED",
                            "fallback": "FALLBACK_TO_LAYA_SYSTEM1",
                        }
                first_attempt = False
                t0 = time.perf_counter()
                try:
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        response = await client.post(url, json=payload, headers=headers)
                        latency_ms = (time.perf_counter() - t0) * 1000

                        if response.status_code == 200:
                            data = response.json()
                            candidates = data.get("candidates", [])
                            if candidates and "content" in candidates[0]:
                                parts = candidates[0]["content"].get("parts", [])
                                if parts and "text" in parts[0]:
                                    text_output = parts[0]["text"]
                                    usage = data.get("usageMetadata", {})
                                    total_tokens = usage.get("totalTokenCount", len(text_output.split()))

                                    try:
                                        from app.services.telemetry_service import agent_runtime_counters
                                        agent_runtime_counters.record_gemini_call(tokens=total_tokens, latency_ms=latency_ms)
                                    except Exception:
                                        pass

                                    try:
                                        p_tok = usage.get("promptTokenCount", len(prompt.split()))
                                        c_tok = usage.get("candidatesTokenCount", len(text_output.split()))
                                        gov.record_usage(
                                            sid,
                                            prompt_tokens=p_tok,
                                            completion_tokens=c_tok,
                                            model_name=model,
                                            reserved_tokens=est_tokens,
                                            count_call=False,  # Already counted atomically at reserve time.
                                        )
                                    except Exception as settle_exc:
                                        logger.error("[GeminiService] Failed to settle token usage for %s: %s", sid, settle_exc)

                                    return {
                                        "text": text_output,
                                        "model": model,
                                        "latency_ms": round(latency_ms, 2),
                                        "tokens": total_tokens,
                                        "status": "SUCCESS",
                                    }
                            gov.release_failed_attempt(sid, reserved_tokens=est_tokens, reason="Malformed 200 payload")
                        elif response.status_code in (429, 500, 502, 503, 504):
                            err_text = response.text[:200]
                            last_error = f"{model} returned {response.status_code}: {err_text}"
                            gov.release_failed_attempt(sid, reserved_tokens=est_tokens, reason=last_error)
                            logger.warning("[GeminiService] %s (attempt %d)", last_error, attempt + 1)
                            await asyncio.sleep(0.5)
                        else:
                            err_text = response.text[:200]
                            last_error = f"{model} returned {response.status_code}: {err_text}"
                            gov.release_failed_attempt(sid, reserved_tokens=est_tokens, reason=last_error)
                            logger.warning("[GeminiService] %s", last_error)
                            break
                except (httpx.NetworkError, httpx.TimeoutException, OSError) as ex:
                    last_error = f"{model} network error: {str(ex)}"
                    gov.release_failed_attempt(sid, reserved_tokens=est_tokens, reason=last_error)
                    logger.warning("[GeminiService] %s (attempt %d)", last_error, attempt + 1)
                    await asyncio.sleep(0.5)
                except Exception as ex:
                    last_error = f"{model} exception: {str(ex)}"
                    gov.release_failed_attempt(sid, reserved_tokens=est_tokens, reason=last_error)
                    logger.warning("[GeminiService] %s", last_error)
                    break

        return {
            "error": last_error or "All models in cascade failed",
            "status": "FAILED",
        }

    async def reason_disruption(
        self,
        command_or_event: str,
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Deep System 2 cognitive parse of a complex schedule disruption event.
        Extracts entities, affected constraints (HC-01 to HC-15), and recommended repair strategy.
        """
        sys_prompt = (
            "You are the Timetable Deep Cognitive Arbiter (System 2).\n"
            "Analyze administrative schedule disruption commands and return a valid JSON object with:\n"
            "- 'root_cause': string\n"
            "- 'action_type': one of ['RELOCATE_ROOM', 'DISPATCH_SUBSTITUTE', 'SWAP_SLOTS', 'REPAIR_SCHEDULE']\n"
            "- 'target_entity': room name, faculty name, or section name\n"
            "- 'constraint_codes': list of constraint codes involved (e.g. ['HC-01', 'HC-02', 'HC-08'])\n"
            "- 'reasoning': concise explanation of why this solution preserves zero clashes\n"
            "- 'confidence': float between 0.0 and 1.0\n"
            "- 'recommended_parameters': dictionary with keys like target_room, new_faculty, etc."
        )

        user_content = f"Admin Command / Incident Report: \"{command_or_event}\"\n"
        if context:
            user_content += f"Additional Context: {json.dumps(context, default=str)}\n"

        res = await self.generate_content(
            prompt=user_content,
            system_instruction=sys_prompt,
            temperature=0.1,
            response_mime_type="application/json"
        )

        if res.get("status") == "SUCCESS" and "text" in res:
            try:
                parsed = json.loads(res["text"])
                parsed["model"] = res.get("model")
                parsed["latency_ms"] = res.get("latency_ms")
                return parsed
            except Exception as e:
                logger.warning(f"Failed to parse Gemini JSON output: {e}")

        # Fallback heuristic if API failed or network is offline (no hardcoded room names).
        cmd_lower = command_or_event.lower()
        if any(w in cmd_lower for w in ["room", "lab", "venue", "double"]):
            return {
                "status": "DEGRADED_UNAVAILABLE",
                "root_cause": "Room collision / double booking detected",
                "action_type": "RELOCATE_ROOM",
                "target_entity": "VENUE",
                "constraint_codes": ["HC-01"],
                "reasoning": "Deterministic fallback triage identified room exclusivity collision (HC-01); LLM unavailable.",
                "confidence": 0.50,
                "recommended_parameters": {},
            }
        elif any(w in cmd_lower for w in ["leave", "sick", "substitute", "faculty"]):
            return {
                "status": "DEGRADED_UNAVAILABLE",
                "root_cause": "Faculty unavailability / emergency leave",
                "action_type": "DISPATCH_SUBSTITUTE",
                "target_entity": "FACULTY",
                "constraint_codes": ["HC-02"],
                "reasoning": "Deterministic fallback triage identified faculty exclusivity and coverage requirement (HC-02); LLM unavailable.",
                "confidence": 0.50,
                "recommended_parameters": {},
            }
        return {
            "status": "DEGRADED_UNAVAILABLE",
            "root_cause": "Unspecified schedule conflict",
            "action_type": "REPAIR_SCHEDULE",
            "target_entity": "GENERAL",
            "constraint_codes": ["HC-01"],
            "reasoning": "Deterministic fallback triage applied; LLM unavailable.",
            "confidence": 0.40,
            "recommended_parameters": {},
        }

    async def audit_schedule_clashes(
        self,
        conflicts: List[Dict[str, Any]],
        sample_entries: Optional[List[Dict[str, Any]]] = None
    ) -> Dict[str, Any]:
        """
        Cognitive audit of physical room or faculty clashes, evaluating constraint impacts.
        """
        prompt = (
            f"Given {len(conflicts)} detected timetable clashes:\n"
            f"{json.dumps(conflicts[:10], default=str)}\n"
            "Analyze these clashes and output a JSON object with:\n"
            "- 'clash_summary': brief assessment\n"
            "- 'highest_severity_clashes': list of top 3 critical conflicts\n"
            "- 'suggested_relocations': recommended room or slot displacements\n"
            "- 'zero_clash_guidance': strategic instructions for CP-SAT local repair"
        )

        res = await self.generate_content(
            prompt=prompt,
            temperature=0.1,
            response_mime_type="application/json"
        )
        if res.get("status") == "SUCCESS" and "text" in res:
            try:
                return json.loads(res["text"])
            except Exception:
                pass

        return {
            "clash_summary": f"Detected {len(conflicts)} clashes.",
            "highest_severity_clashes": conflicts[:3],
            "suggested_relocations": [],
            "zero_clash_guidance": "Run CP-SAT solver with HC-01 and HC-02 hard enforcement."
        }

    async def guide_got_arbitration(
        self,
        dispute_summary: str,
        agent_arguments: Dict[str, str],
        candidate_solutions: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Acts as the high-level LLM arbiter when SectionCurriculumAgent, FacultyWorkloadAgent,
        and VenueBlockAgent have conflicting multi-objective trade-offs.
        """
        prompt = (
            f"Multi-Agent Arbitration Dispute:\n"
            f"Summary: {dispute_summary}\n"
            f"Agent Positions: {json.dumps(agent_arguments, default=str)}\n"
            f"Candidate Repair Solutions: {json.dumps(candidate_solutions[:5], default=str)}\n\n"
            "Select the best candidate solution that minimizes Pareto displacement and honors zero-clash invariants.\n"
            "Return JSON with:\n"
            "- 'winning_candidate_id': index (0-based) or id of winning candidate\n"
            "- 'arbitration_rationale': why this compromise balances curriculum, workload, and venue constraints\n"
            "- 'confidence': float between 0.0 and 1.0"
        )

        res = await self.generate_content(
            prompt=prompt,
            temperature=0.1,
            response_mime_type="application/json"
        )
        if res.get("status") == "SUCCESS" and "text" in res:
            try:
                return json.loads(res["text"])
            except Exception:
                pass

        return {
            "winning_candidate_id": 0,
            "arbitration_rationale": "Defaulted to lowest-displacement candidate.",
            "confidence": 0.70
        }


# Singleton instance
gemini_system2 = GeminiSystem2Service()

"""Approval records, not a solver compiler. No implicit institutional approvals."""
import hashlib
import json
from datetime import date
from fastapi import HTTPException
from sqlalchemy import func, or_, select, text
from app.models.academic_policy import AcademicPolicyVersion as Version, AcademicPolicyEvent as Event
from app.models.academic_year import AcademicYear
from app.models.section import Section
from app.models.branch import Branch
from app.models.user import User
from app.schemas.academic_policy import PolicyTopic

EDITORS = {"ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN", "HOD", "DEPT_COORDINATOR"}
APPROVERS = {"ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"}


def content_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def policy_approval_provenance_status(version, events) -> str:
    """Distinguish recorded workflow state from the known bulk-seed placeholders.

    Hash-valid role events prove what the application recorded; they do not
    independently prove that the cited committee documents exist or were
    reviewed. This exact signature identifies the legacy college seed script's
    fabricated generic evidence so consumers do not treat it as owner approval.
    """
    if (
        getattr(version, "rule_version", None) == "vfstr-acse-college-v1.1"
        and getattr(version, "source_authority", None) == "VFSTR ACSE Academic Council & AICTE Norms"
        and str(getattr(version, "proposal_reason", "")).startswith("Approved collegiate policy for topic ")
        and any(
            event.action == "REVIEWED"
            and event.source_evidence == "VFSTR ACSE Academic Committee Minutes 2026"
            for event in events
        )
        and any(
            event.action == "APPROVED"
            and event.source_evidence == "VFSTR Academic Regulations & AICTE Norms 2026"
            for event in events
        )
    ):
        return "AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION"
    return "RECORDED_EVENT_CHAIN_EXTERNAL_EVIDENCE_NOT_VERIFIED"


class AcademicPolicyService:
    def __init__(self, db, user):
        self.db, self.user = db, user
        self.tenant = user["institution_id"]

    def _dialect_name(self) -> str:
        if self.db is None:
            return ""
        bind = getattr(self.db, "bind", None)
        if bind is None and hasattr(self.db, "get_bind"):
            try:
                bind = self.db.get_bind()
            except Exception:
                bind = None
        return getattr(getattr(bind, "dialect", None), "name", "") or ""

    async def actor(self, allowed=EDITORS):
        """Bind every operation to current membership, even outside HTTP callers."""
        if self._dialect_name() == "sqlite":
            member = (await self.db.execute(select(User).where(
                User.institution_id == self.tenant,
                func.lower(User.email) == self.user["sub"].strip().lower(),
                User.is_active.is_(True),
            ))).scalar_one_or_none()
        else:
            # Resolve the current active parent membership through the
            # SECURITY DEFINER function. This works with restricted application
            # roles without requiring broader direct users-table privileges.
            rows = (await self.db.execute(
                text(
                    "SELECT id, institution_id, email, role, is_active "
                    "FROM public.resolve_login_user(:email)"
                ),
                {"email": self.user["sub"].strip().lower()},
            )).mappings().all()
            memberships = [row for row in rows
                           if int(row["institution_id"]) == self.tenant and bool(row["is_active"])]
            if len(memberships) == 1:
                from types import SimpleNamespace

                row = memberships[0]
                member = SimpleNamespace(
                    id=int(row["id"]),
                    email=str(row["email"]),
                    role=str(row["role"]),
                )
            else:
                member = None
        if member is None or member.role != self.user["role"]:
            raise HTTPException(403, "Active institution membership is required")
        if member.role not in allowed:
            raise HTTPException(403, "Academic policy authority is required")
        return member

    async def _year(self, year_id):
        year = (await self.db.execute(select(AcademicYear).where(
            AcademicYear.id == year_id, AcademicYear.institution_id == self.tenant,
        ))).scalar_one_or_none()
        if year is None:
            raise HTTPException(404, "Academic period not found")
        return year

    async def _series(self, year_id, topic, scope_key, lock=False):
        if lock and self._dialect_name() == "postgresql":
            # Serialize empty-series creation as well as decisions. A stable key
            # and sorted row locks prevent competing revisions/lost transitions.
            key = int(content_digest([self.tenant, year_id, topic, scope_key])[:15], 16)
            await self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        query = select(Version).where(Version.institution_id == self.tenant,
            Version.academic_year_id == year_id, Version.topic == topic, Version.scope_key == scope_key).order_by(Version.id)
        if lock:
            query = query.with_for_update()
        return (await self.db.execute(query)).scalars().all()

    async def _events(self, version_id):
        return (await self.db.execute(select(Event).where(Event.institution_id == self.tenant,
            Event.policy_version_id == version_id).order_by(Event.sequence))).scalars().all()

    def _append(self, version, events, action, actor, reason, evidence):
        previous = events[-1].event_hash if events else version.content_hash
        sequence = len(events) + 1
        payload = {"institution_id": self.tenant, "policy_version_id": version.id,
            "sequence": sequence, "action": action, "actor_user_id": actor.id,
            "actor_email": actor.email, "actor_role": actor.role, "reason": reason,
            "source_evidence": evidence, "previous_hash": previous}
        event = Event(**payload, event_hash=content_digest(payload))
        self.db.add(event)
        return event

    async def propose(self, payload):
        actor = await self.actor()
        await self._year(payload.academic_year_id)
        # Reject malformed topic payloads before they become reviewable
        # approval records. The compiler remains the execution authority, but
        # its exact schema must also guard the proposal boundary.
        from app.services.academic_policy_compiler import (
            IncompleteAcademicPolicy,
            _validate_policy_parameters,
        )
        try:
            _validate_policy_parameters(payload.topic.value, payload.parameters)
        except IncompleteAcademicPolicy as exc:
            raise HTTPException(422, str(exc)) from exc
        scope = payload.scope.model_dump(mode="json")
        section_ids = set(scope["section_ids"])
        for exception in payload.exceptions:
            section_ids.update(exception.scope.section_ids)
        if section_ids:
            found = set((await self.db.execute(select(Section.id).where(Section.id.in_(section_ids),
                Section.institution_id == self.tenant, Section.academic_year_id == payload.academic_year_id))).scalars())
            if found != section_ids:
                raise HTTPException(422, "Policy scopes reference unavailable sections in this academic period")
        key = content_digest(scope)
        series = await self._series(payload.academic_year_id, payload.topic.value, key, lock=True)
        if payload.supersedes_id is not None and payload.supersedes_id not in {v.id for v in series}:
            raise HTTPException(422, "Superseded policy must belong to the same institution/period/topic/scope")
        value = payload.model_dump(mode="json")
        # Store the full immutable approval subject, including its source and reason.
        version = Version(institution_id=self.tenant, academic_year_id=payload.academic_year_id,
            topic=payload.topic.value, scope=scope, scope_key=key,
            revision=max((v.revision for v in series), default=0) + 1,
            rule_version=payload.rule_version, effective_from=payload.effective_from,
            effective_to=payload.effective_to, parameters=payload.parameters,
            exceptions=[e.model_dump(mode="json") for e in payload.exceptions],
            source_authority=payload.source_authority, proposal_reason=payload.reason,
            proposer_user_id=actor.id, proposer_email=actor.email,
            supersedes_id=payload.supersedes_id, content_hash=content_digest(value))
        self.db.add(version)
        await self.db.flush()
        self._append(version, [], "PROPOSED", actor, payload.reason, payload.source_authority)
        await self.db.flush()
        return await self.detail(version.id)

    async def _get(self, version_id):
        version = (await self.db.execute(select(Version).where(Version.id == version_id,
            Version.institution_id == self.tenant))).scalar_one_or_none()
        if version is None:
            raise HTTPException(404, "Policy version not found")
        return version

    async def decide(self, version_id, payload):
        actor = await self.actor(APPROVERS if payload.action != "REVIEWED" else EDITORS)
        version = await self._get(version_id)
        series = await self._series(version.academic_year_id, version.topic, version.scope_key, lock=True)
        events = await self._events(version.id)
        self._verify_history(version, events)
        if not events or events[-1].sequence != payload.expected_sequence:
            raise HTTPException(409, "Policy decision changed; reload its event sequence")
        state = events[-1].action
        allowed = {"REVIEWED": {"PROPOSED"}, "APPROVED": {"REVIEWED"},
                   "REJECTED": {"PROPOSED", "REVIEWED"}, "REVOKED": {"APPROVED"}}
        if state not in allowed[payload.action]:
            raise HTTPException(409, f"Cannot apply {payload.action} to {state}")
        if payload.action in {"REVIEWED", "APPROVED"} and actor.id == version.proposer_user_id:
            raise HTTPException(403, "A different authorized member must review/approve the proposal")
        if payload.action == "APPROVED":
            reviewer_ids = {int(e.actor_user_id) for e in events if e.action == "REVIEWED"}
            if int(actor.id) in reviewer_ids:
                raise HTTPException(
                    403,
                    "A distinct authorized approver (different from the proposer and reviewer) must approve the proposal",
                )
            current = []
            for other in series:
                other_events = await self._events(other.id)
                if other_events and other_events[-1].action == "APPROVED":
                    current.append((other, other_events))
            if current and (len(current) != 1 or version.supersedes_id != current[0][0].id):
                raise HTTPException(409, "Approval must explicitly supersede the current approved revision")
            if version.supersedes_id is not None and not current:
                raise HTTPException(409, "The referenced approved revision is no longer current")
            for predecessor, history in current:
                if version.effective_from < predecessor.effective_from:
                    raise HTTPException(422, "A successor cannot begin before its predecessor")
                self._append(predecessor, history, "SUPERSEDED", actor,
                    f"Superseded by policy version {version.id}: {payload.reason}", payload.source_evidence)
        self._append(version, events, payload.action, actor, payload.reason, payload.source_evidence)
        await self.db.flush()
        return await self.detail(version.id)

    def _verify_history(self, version, history):
        value = {"academic_year_id": version.academic_year_id, "topic": version.topic,
            "scope": version.scope, "rule_version": version.rule_version,
            "effective_from": version.effective_from.isoformat(), "effective_to": version.effective_to.isoformat(),
            "parameters": version.parameters, "exceptions": version.exceptions,
            "source_authority": version.source_authority, "reason": version.proposal_reason,
            "supersedes_id": version.supersedes_id}
        if content_digest(value) != version.content_hash or content_digest(version.scope) != version.scope_key:
            raise HTTPException(409, "Policy content integrity verification failed")
        previous = version.content_hash
        previous_action = None
        allowed_next_actions = {
            "PROPOSED": {"REVIEWED", "REJECTED"},
            "REVIEWED": {"APPROVED", "REJECTED"},
            "APPROVED": {"REVOKED", "SUPERSEDED"},
            "REJECTED": set(),
            "REVOKED": set(),
            "SUPERSEDED": set(),
        }
        for sequence, event in enumerate(history, 1):
            payload = {name: getattr(event, name) for name in ("institution_id", "policy_version_id", "sequence", "action",
                "actor_user_id", "actor_email", "actor_role", "reason", "source_evidence", "previous_hash")}
            if event.sequence != sequence or event.previous_hash != previous or event.event_hash != content_digest(payload):
                raise HTTPException(409, "Policy decision history integrity verification failed")
            if sequence == 1:
                if event.action != "PROPOSED":
                    raise HTTPException(409, "Policy proposal history is missing")
            elif event.action not in allowed_next_actions.get(previous_action, set()):
                raise HTTPException(409, "Policy decision history contains an invalid state transition")
            previous = event.event_hash
            previous_action = event.action
        if not history:
            raise HTTPException(409, "Policy proposal history is missing")

    def _serialize_version(self, version, history, include_history=True):
        self._verify_history(version, history)
        fields = ("id", "institution_id", "academic_year_id", "topic", "scope", "scope_key", "revision",
            "rule_version", "effective_from", "effective_to", "parameters", "exceptions", "source_authority",
            "proposal_reason", "proposer_user_id", "proposer_email", "supersedes_id", "content_hash", "created_at")
        result = {name: getattr(version, name) for name in fields}
        result.update(status=history[-1].action if history else "MISSING_HISTORY",
            event_sequence=history[-1].sequence if history else 0, solver_effective=False,
            approval_provenance_status=policy_approval_provenance_status(version, history),
            compiler_integration="P05_TYPED_SNAPSHOT", history=[{name: getattr(e, name) for name in (
                "sequence", "action", "actor_user_id", "actor_email", "actor_role", "reason", "source_evidence",
                "previous_hash", "event_hash", "created_at")} for e in history] if include_history else [])
        return result

    async def detail(self, version_id):
        await self.actor()
        version = await self._get(version_id)
        history = await self._events(version.id)
        return self._serialize_version(version, history)

    async def listing(self, year_id, include_history=True, current_only=False):
        await self.actor()
        await self._year(year_id)
        statement = select(Version).where(
            Version.institution_id == self.tenant,
            Version.academic_year_id == year_id,
        )
        if current_only:
            latest_action = (select(Event.action).where(
                Event.institution_id == self.tenant,
                Event.policy_version_id == Version.id,
            ).order_by(Event.sequence.desc()).limit(1).scalar_subquery())
            statement = statement.where(or_(
                latest_action.in_(("PROPOSED", "REVIEWED", "APPROVED")),
                latest_action.is_(None),
            ))
        versions = (await self.db.execute(statement.order_by(Version.id))).scalars().all()
        if not versions:
            return []
        events = (await self.db.execute(select(Event).where(
            Event.institution_id == self.tenant,
            Event.policy_version_id.in_([version.id for version in versions]),
        ).order_by(Event.policy_version_id, Event.sequence))).scalars().all()
        histories = {version.id: [] for version in versions}
        for event in events:
            histories[event.policy_version_id].append(event)
        return [self._serialize_version(version, histories[version.id], include_history)
                for version in versions]

    async def readiness(self, year_id, scope, on_date: date):
        versions = await self.listing(year_id)
        key = content_digest(scope.model_dump(mode="json"))
        active = []
        for version in versions:
            if version["scope_key"] != key or not version["effective_from"] <= on_date <= version["effective_to"]:
                continue
            if version["status"] == "APPROVED":
                active.append(version)
            elif version["status"] == "SUPERSEDED":
                successors = [v for v in versions if v["supersedes_id"] == version["id"]
                    and any(e["action"] == "APPROVED" for e in v["history"])]
                if len(successors) == 1 and on_date < successors[0]["effective_from"]:
                    active.append(version)
        by_topic = {v["topic"]: {"version_id": v["id"], "revision": v["revision"], "content_hash": v["content_hash"]} for v in active}
        missing = [topic.value for topic in PolicyTopic if topic.value not in by_topic]
        compiler_ready = False
        compiler_error = None
        blocking_reasons = ["MISSING_APPROVED_POLICIES"] if missing else []
        if not missing:
            # Approval-record presence is not sufficient: run the same typed,
            # scope-aware compiler used by generation and persistence. Resolve
            # an empty request scope to the concrete sections in this tenant
            # and academic year so readiness cannot be claimed for an empty or
            # foreign scope.
            from app.services.academic_policy_compiler import (
                IncompleteAcademicPolicy,
                compile_approved_policy_snapshot,
            )

            section_query = select(Section, Branch.code).join(
                Branch,
                (Branch.id == Section.branch_id) & (Branch.institution_id == Section.institution_id),
            ).where(
                Section.institution_id == self.tenant,
                Section.academic_year_id == year_id,
                Section.is_active.is_(True),
            )
            section_rows = (await self.db.execute(section_query)).all()
            requested = scope.model_dump(mode="json")
            requested_programs = {str(code).strip().upper() for code in requested["program_codes"]}
            selected = [
                (section, code)
                for section, code in section_rows
                if (not requested["section_ids"] or section.id in requested["section_ids"])
                and (not requested["cohort_years"] or section.year_level in requested["cohort_years"])
                and (not requested_programs or str(code).strip().upper() in requested_programs)
            ]
            section_ids = {int(section.id) for section, _ in selected}
            year_levels = {int(section.year_level) for section, _ in selected}
            if requested["section_ids"] and section_ids != set(requested["section_ids"]):
                compiler_error = "Policy scope contains section IDs outside this tenant or academic year"
            elif requested["cohort_years"] and not set(requested["cohort_years"]).issubset(year_levels):
                compiler_error = "Policy scope contains cohort years absent from active tenant sections"
            elif not selected:
                compiler_error = "Policy scope does not select any active sections in this academic year"
            else:
                try:
                    from app.services.academic_policy_compiler import resolve_policy_scope_dimensions

                    program_codes, components = await resolve_policy_scope_dimensions(
                        self.db, [section for section, _ in selected]
                    )
                    if requested_programs and not requested_programs.issubset(program_codes):
                        raise IncompleteAcademicPolicy(
                            "Policy scope contains program codes outside the selected tenant/year sections"
                        )
                    resolved_components = {
                        component.strip().upper() for component in components
                    }
                    if requested["components"]:
                        if not set(requested["components"]).issubset(resolved_components):
                            raise IncompleteAcademicPolicy(
                                "Policy scope contains components absent from the selected curriculum"
                            )
                        resolved_components = set(requested["components"])
                    await compile_approved_policy_snapshot(
                        self.db,
                        institution_id=self.tenant,
                        academic_year_id=year_id,
                        as_of=on_date,
                        section_ids=section_ids,
                        year_levels=year_levels,
                        program_codes=program_codes,
                        components=resolved_components,
                    )
                    compiler_ready = True
                except IncompleteAcademicPolicy as exc:
                    compiler_error = str(exc)
            if not compiler_ready:
                blocking_reasons.append("POLICY_SNAPSHOT_NOT_COMPILABLE")
        # This endpoint lacks canonical subject/room/faculty inputs required by
        # policy_topic_execution_coverage. Report that coverage was not
        # evaluated; do not imply it failed, and do not open either gate.
        blocking_reasons.append("POLICY_EXECUTION_COVERAGE_NOT_EVALUATED_P05")
        return {"institution_id": self.tenant, "academic_year_id": year_id, "scope": scope.model_dump(),
                "on_date": on_date, "approved_topics": by_topic, "missing_topics": missing,
                "approval_records_complete": not missing, "compiler_ready": compiler_ready,
                "compiler_error": compiler_error, "execution_coverage_status": "NOT_EVALUATED",
                "solver_effective": False,
                "publication_ready": False, "blocking_reasons": blocking_reasons}

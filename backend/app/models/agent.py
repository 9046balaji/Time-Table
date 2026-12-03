from sqlalchemy import Column, String, Text, Integer, JSON, ForeignKey, ForeignKeyConstraint, Boolean, DateTime, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from app.models.base import BaseModel


class AgentSession(BaseModel):
    __tablename__ = "agent_sessions"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    goal = Column(String(200), nullable=False)
    status = Column(String(30), default="active", nullable=False)
    current_step = Column(String(50), default="observe", nullable=False)
    priority = Column(JSON, default=list, nullable=False)
    summary = Column(Text, nullable=True)
    context = Column(JSON, nullable=True)

    # Added Phase 1 & 10 fields for iteration tracking, approval gate state, and resilience
    iteration = Column(Integer, default=1, nullable=False)
    total_iterations = Column(Integer, default=1, nullable=False)
    approval_required = Column(Boolean, default=False, nullable=False)
    approval_status = Column(String(30), default="none", nullable=False)  # "none", "pending_approval", "approved", "rejected"
    completed_actions = Column(JSON, default=list, nullable=False)
    failed_actions = Column(JSON, default=list, nullable=False)
    session_timeout_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("institution_id", "id", name="uq_agent_sessions_inst_id"),
    )

    events = relationship("AgentEvent", back_populates="session", cascade="all, delete-orphan", foreign_keys="AgentEvent.session_id")
    actions = relationship("AgentAction", back_populates="session", cascade="all, delete-orphan", foreign_keys="AgentAction.session_id")
    decisions = relationship("AgentDecision", back_populates="session", cascade="all, delete-orphan", foreign_keys="AgentDecision.session_id")
    approval_requests = relationship("ApprovalRequest", back_populates="session", cascade="all, delete-orphan", foreign_keys="ApprovalRequest.session_id")
    runs = relationship("AgentRun", back_populates="session", cascade="all, delete-orphan", foreign_keys="AgentRun.session_id")


class AgentEvent(BaseModel):
    __tablename__ = "agent_events"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("agent_sessions.id"), nullable=False, index=True)
    sequence_number = Column(Integer, default=1, nullable=False)
    event_type = Column(String(50), nullable=False)
    source = Column(String(30), default="system", nullable=False)
    severity = Column(String(20), default="medium", nullable=False)
    room_code = Column(String(50), nullable=True)
    affected_sections = Column(JSON().with_variant(JSONB, "postgresql"), default=list, nullable=False)
    summary = Column(Text, nullable=True)
    payload = Column(JSON, nullable=True)

    __table_args__ = (
        Index('idx_agent_events_affected_sections_gin', 'affected_sections', postgresql_using='gin', postgresql_ops={'affected_sections': 'jsonb_path_ops'}),
        ForeignKeyConstraint(
            ["institution_id", "session_id"],
            ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_agent_events_session_composite",
            ondelete="CASCADE",
        ),
    )

    session = relationship("AgentSession", back_populates="events", foreign_keys=[session_id])


class AgentAction(BaseModel):
    __tablename__ = "agent_actions"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("agent_sessions.id"), nullable=False, index=True)
    tool_name = Column(String(100), nullable=False)
    arguments = Column(JSON, nullable=True)
    result = Column(JSON, nullable=True)
    status = Column(String(30), default="success", nullable=False)
    execution_time_ms = Column(Integer, default=0, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "session_id"],
            ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_agent_actions_session_composite",
            ondelete="CASCADE",
        ),
    )

    session = relationship("AgentSession", back_populates="actions", foreign_keys=[session_id])


class AgentDecision(BaseModel):
    __tablename__ = "agent_decisions"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("agent_sessions.id"), nullable=False, index=True)
    decision_type = Column(String(50), nullable=False)
    reason_code = Column(String(50), nullable=False)
    selected_option = Column(String(100), nullable=False)
    risk_level = Column(String(20), default="low", nullable=False)
    rationale = Column(Text, nullable=True)
    payload = Column(JSON, nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "session_id"],
            ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_agent_decisions_session_composite",
            ondelete="CASCADE",
        ),
    )

    session = relationship("AgentSession", back_populates="decisions", foreign_keys=[session_id])


class ApprovalRequest(BaseModel):
    __tablename__ = "approval_requests"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("agent_sessions.id"), nullable=False, index=True)
    risk_level = Column(String(20), default="medium", nullable=False)
    status = Column(String(30), default="pending_approval", nullable=False)  # "pending_approval", "approved", "rejected"
    candidate_snapshot_id = Column(Integer, nullable=True)
    rationale = Column(Text, nullable=True)
    payload = Column(JSON, nullable=True)
    responded_at = Column(DateTime, nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "session_id"],
            ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_approval_requests_session_composite",
            ondelete="CASCADE",
        ),
    )

    session = relationship("AgentSession", back_populates="approval_requests", foreign_keys=[session_id])


class AgentRun(BaseModel):
    __tablename__ = "agent_runs"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("agent_sessions.id"), nullable=False, index=True)
    iteration = Column(Integer, default=1, nullable=False)
    objective_score = Column(Integer, default=0, nullable=False)
    hard_violations_count = Column(Integer, default=0, nullable=False)
    soft_penalty_total = Column(Integer, default=0, nullable=False)
    status = Column(String(30), default="completed", nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["institution_id", "session_id"],
            ["agent_sessions.institution_id", "agent_sessions.id"],
            name="fk_agent_runs_session_composite",
            ondelete="CASCADE",
        ),
    )

    session = relationship("AgentSession", back_populates="runs", foreign_keys=[session_id])

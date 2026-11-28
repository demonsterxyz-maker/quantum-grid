"""Persistence models for agent reports, decisions, and recovery plans."""

from __future__ import annotations

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text

from ..database.config import Base


class AgentAnalysisReport(Base):
    """Auditable snapshot of one bounded agent analysis cycle."""

    __tablename__ = "agent_analysis_reports"

    id = Column(Integer, primary_key=True, index=True)
    trigger_time = Column(DateTime(timezone=True), nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    permitted_actions = Column(String, nullable=False, default="none")
    authorization_gate = Column(String, nullable=False, default="disabled")
    report_json = Column(Text, nullable=False)


class AgentDecisionRecord(Base):
    """One recommendation awaiting human review."""

    __tablename__ = "agent_decisions"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(
        Integer,
        ForeignKey("agent_analysis_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False, default="pending_review", index=True)
    summary = Column(String, nullable=False)
    decision_json = Column(Text, nullable=False)

    __table_args__ = (
        Index("ix_agent_decisions_report_created", "report_id", "created_at"),
    )


class AgentRecoveryPlanRecord(Base):
    """A proposed, non-executable recovery plan."""

    __tablename__ = "agent_recovery_plans"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(
        Integer,
        ForeignKey("agent_analysis_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False, index=True)
    plan_json = Column(Text, nullable=False)

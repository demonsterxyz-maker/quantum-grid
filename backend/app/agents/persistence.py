"""Persistence helpers for reports, decisions, and plans."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import (
    AgentAnalysisReport,
    AgentDecisionRecord,
    AgentRecoveryPlanRecord,
)
from .schemas import (
    AgentAnalysisReportResponse,
    AgentDecisionDraft,
    AgentDecisionPage,
    AgentDecisionResponse,
    AgentPlanDraft,
    AgentPlanPage,
    AgentPlanResponse,
    AgentReportDraft,
    AgentReportPage,
    AgentReportSummary,
)


def _json_value(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def _utc_datetime(value: datetime) -> datetime:
    """Make SQLite's timezone-naive timestamps explicit as UTC."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


class AgentPersistence:
    """Store analysis output as one report plus indexed decision and plan rows."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_report(
        self, draft: AgentReportDraft
    ) -> AgentAnalysisReportResponse:
        trigger_time = datetime.now(timezone.utc)
        report_data = draft.model_dump(mode="json")
        decisions = [
            AgentDecisionDraft.model_validate(item)
            for item in report_data.pop("decisions")
        ]
        plans = [
            AgentPlanDraft.model_validate(item)
            for item in report_data.pop("plans")
        ]
        record = AgentAnalysisReport(
            trigger_time=trigger_time,
            status=draft.status,
            permitted_actions="none",
            authorization_gate="disabled",
            report_json=_json_value(report_data),
        )
        self.db.add(record)
        try:
            self.db.flush()
            decision_responses = self._create_decisions(record.id, decisions)
            plan_responses = self._create_plans(record.id, plans)
            complete = AgentAnalysisReportResponse(
                id=record.id,
                trigger_time=trigger_time,
                **report_data,
                decisions=decision_responses,
                plans=plan_responses,
            )
            record.report_json = _json_value(
                complete.model_dump(mode="json", exclude={"id", "trigger_time"})
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        self.db.refresh(record)
        return complete

    def _create_decisions(
        self, report_id: int, drafts: List[AgentDecisionDraft]
    ) -> List[AgentDecisionResponse]:
        responses = []
        for draft in drafts:
            created_at = datetime.now(timezone.utc)
            record = AgentDecisionRecord(
                report_id=report_id,
                created_at=created_at,
                status=draft.status,
                summary=draft.summary,
                decision_json=_json_value(draft.model_dump(mode="json")),
            )
            self.db.add(record)
            self.db.flush()
            responses.append(
                AgentDecisionResponse(
                    id=record.id,
                    report_id=report_id,
                    created_at=created_at,
                    **draft.model_dump(),
                )
            )
        return responses

    def _create_plans(
        self, report_id: int, drafts: List[AgentPlanDraft]
    ) -> List[AgentPlanResponse]:
        responses = []
        for draft in drafts:
            created_at = datetime.now(timezone.utc)
            record = AgentRecoveryPlanRecord(
                report_id=report_id,
                created_at=created_at,
                status=draft.status,
                plan_json=_json_value(draft.model_dump(mode="json")),
            )
            self.db.add(record)
            self.db.flush()
            responses.append(
                AgentPlanResponse(
                    id=record.id,
                    report_id=report_id,
                    created_at=created_at,
                    **draft.model_dump(),
                )
            )
        return responses

    def get_report(self, report_id: int) -> Optional[AgentAnalysisReportResponse]:
        record = (
            self.db.query(AgentAnalysisReport)
            .filter(AgentAnalysisReport.id == report_id)
            .first()
        )
        if record is None:
            return None
        body = json.loads(record.report_json)
        return AgentAnalysisReportResponse(
            id=record.id,
            trigger_time=_utc_datetime(record.trigger_time),
            **body,
        )

    def list_reports(self, limit: int, offset: int) -> AgentReportPage:
        query = self.db.query(AgentAnalysisReport)
        count = query.count()
        records = (
            query.order_by(
                AgentAnalysisReport.trigger_time.desc(),
                AgentAnalysisReport.id.desc(),
            )
            .offset(offset)
            .limit(limit)
            .all()
        )
        report_ids = [record.id for record in records]
        decision_counts = {}
        plan_counts = {}
        if report_ids:
            decision_counts = dict(
                self.db.query(
                    AgentDecisionRecord.report_id,
                    func.count(AgentDecisionRecord.id),
                )
                .filter(AgentDecisionRecord.report_id.in_(report_ids))
                .group_by(AgentDecisionRecord.report_id)
                .all()
            )
            plan_counts = dict(
                self.db.query(
                    AgentRecoveryPlanRecord.report_id,
                    func.count(AgentRecoveryPlanRecord.id),
                )
                .filter(AgentRecoveryPlanRecord.report_id.in_(report_ids))
                .group_by(AgentRecoveryPlanRecord.report_id)
                .all()
            )
        summaries = []
        for record in records:
            report = json.loads(record.report_json)
            summaries.append(
                AgentReportSummary(
                    id=record.id,
                    trigger_time=_utc_datetime(record.trigger_time),
                    status=record.status,
                    risk_count=len(report["risks"]),
                    affected_order_count=len(report["affected_orders"]),
                    decision_count=decision_counts.get(record.id, 0),
                    plan_count=plan_counts.get(record.id, 0),
                    permitted_actions=record.permitted_actions,
                )
            )
        return AgentReportPage(
            count=count,
            limit=limit,
            offset=offset,
            reports=summaries,
        )

    def list_decisions(self, limit: int, offset: int) -> AgentDecisionPage:
        query = self.db.query(AgentDecisionRecord)
        count = query.count()
        records = (
            query.order_by(
                AgentDecisionRecord.created_at.desc(),
                AgentDecisionRecord.id.desc(),
            )
            .offset(offset)
            .limit(limit)
            .all()
        )
        return AgentDecisionPage(
            count=count,
            limit=limit,
            offset=offset,
            decisions=[self._decision_response(record) for record in records],
        )

    def get_decision(self, decision_id: int) -> Optional[AgentDecisionResponse]:
        record = (
            self.db.query(AgentDecisionRecord)
            .filter(AgentDecisionRecord.id == decision_id)
            .first()
        )
        return self._decision_response(record) if record is not None else None

    def get_plan(self, plan_id: int) -> Optional[AgentPlanResponse]:
        record = (
            self.db.query(AgentRecoveryPlanRecord)
            .filter(AgentRecoveryPlanRecord.id == plan_id)
            .first()
        )
        if record is None:
            return None
        return self._plan_response(record)

    def list_plans(self, limit: int, offset: int) -> AgentPlanPage:
        query = self.db.query(AgentRecoveryPlanRecord)
        count = query.count()
        records = (
            query.order_by(
                AgentRecoveryPlanRecord.created_at.desc(),
                AgentRecoveryPlanRecord.id.desc(),
            )
            .offset(offset)
            .limit(limit)
            .all()
        )
        return AgentPlanPage(
            count=count,
            limit=limit,
            offset=offset,
            plans=[self._plan_response(record) for record in records],
        )

    @staticmethod
    def _plan_response(
        record: AgentRecoveryPlanRecord,
    ) -> AgentPlanResponse:
        body = AgentPlanDraft.model_validate_json(record.plan_json)
        return AgentPlanResponse(
            id=record.id,
            report_id=record.report_id,
            created_at=_utc_datetime(record.created_at),
            **body.model_dump(),
        )

    @staticmethod
    def _decision_response(
        record: AgentDecisionRecord,
    ) -> AgentDecisionResponse:
        body = AgentDecisionDraft.model_validate_json(record.decision_json)
        return AgentDecisionResponse(
            id=record.id,
            report_id=record.report_id,
            created_at=_utc_datetime(record.created_at),
            **body.model_dump(),
        )

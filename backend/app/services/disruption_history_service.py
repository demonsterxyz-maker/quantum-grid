"""Persistence helpers for disruption analysis history."""

from __future__ import annotations

import json
from typing import List, Optional

from sqlalchemy.orm import Session

from ..models import DisruptionAnalysisRecord
from ..schemas import DisruptionAnalysisResponse


class DisruptionHistoryService:
    """Store and retrieve immutable snapshots of disruption analyses."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, analysis: DisruptionAnalysisResponse
    ) -> DisruptionAnalysisRecord:
        """Persist a response without changing suppliers, stock, or orders."""
        supplier = analysis.disrupted_supplier
        record = DisruptionAnalysisRecord(
            supplier_id=supplier.id,
            supplier_code=supplier.supplier_code,
            supplier_name=supplier.name,
            created_at=analysis.analysis_timestamp,
            analysis_json=analysis.model_dump_json(),
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def get_all(self, limit: int = 100) -> List[DisruptionAnalysisRecord]:
        """Return the newest stored analyses, bounded for API safety."""
        return (
            self.db.query(DisruptionAnalysisRecord)
            .order_by(
                DisruptionAnalysisRecord.created_at.desc(),
                DisruptionAnalysisRecord.id.desc(),
            )
            .limit(limit)
            .all()
        )

    def get_by_id(self, record_id: int) -> Optional[DisruptionAnalysisRecord]:
        """Return a stored analysis by its record id."""
        return (
            self.db.query(DisruptionAnalysisRecord)
            .filter(DisruptionAnalysisRecord.id == record_id)
            .first()
        )

    @staticmethod
    def deserialize(record: DisruptionAnalysisRecord) -> DisruptionAnalysisResponse:
        """Rehydrate a stored snapshot using the API's response schema."""
        return DisruptionAnalysisResponse.model_validate(
            json.loads(record.analysis_json)
        )

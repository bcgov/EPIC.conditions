"""Service for the documents a Correction Order corrects."""
from sqlalchemy import func, or_
from sqlalchemy.orm import aliased

from condition_api.models.amendment import Amendment
from condition_api.models.condition import Condition
from condition_api.models.db import db
from condition_api.models.document import Document
from condition_api.utils.enums import DocumentType


class CorrectionOrderService:
    """Service for what a Correction Order corrects and which documents can be one."""

    @staticmethod
    def check_type_change(document, new_type_id):
        """Refuse to turn a document that has conditions into a Correction Order, or back."""
        is_order = document.document_type_id == DocumentType.CorrectionOrder
        if is_order == (new_type_id == DocumentType.CorrectionOrder):
            return
        has_conditions = db.session.query(Condition.id).filter(
            or_(Condition.document_id == document.document_id,
                Condition.correction_order_id == document.document_id)
        ).first() is not None
        if has_conditions:
            raise ValueError(
                "The type of a document that has conditions can't be changed to or from Correction Order.")

    @staticmethod
    def get_corrects(order_ids):
        """Return {order_id: [{"document_id", "document_label"}]}, each document once."""
        corrects = {order_id: [] for order_id in order_ids}
        if not order_ids:
            return corrects

        source = aliased(Condition)
        holder_id = source.holding_document_id
        rows = (
            db.session.query(
                Condition.correction_order_id.label("order_id"),
                holder_id.label("document_id"),
                func.coalesce(Amendment.amendment_name, Document.document_label).label("document_label"),
            )
            .join(source, source.id == Condition.source_condition_id)
            .outerjoin(Amendment, Amendment.amended_document_id == holder_id)
            .outerjoin(Document, Document.document_id == holder_id)
            .filter(Condition.correction_order_id.in_(order_ids))
            .group_by(Condition.correction_order_id, holder_id, Amendment.amendment_name, Document.document_label)
            .order_by(Condition.correction_order_id, func.min(Condition.id))
            .all()
        )
        for row in rows:
            corrects[row.order_id].append(
                {"document_id": row.document_id, "document_label": row.document_label})
        return corrects

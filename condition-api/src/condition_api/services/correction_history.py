"""Which Correction Orders are behind a condition, and which came after it."""
from collections import defaultdict, namedtuple

from sqlalchemy import and_
from sqlalchemy.orm import aliased

from condition_api.models.condition import Condition
from condition_api.models.db import db
from condition_api.models.document import Document
from condition_api.utils.condition_number import condition_number_key
from condition_api.utils.enums import ConditionType

AppliedOrder = namedtuple("AppliedOrder", ["label", "date_issued", "condition_id"])


class CorrectionHistory:
    """The Correction Orders in the history of a project's conditions.

    Follows source_condition_id. Amendments have no such link, so they are matched by number.
    """

    def __init__(self, project_id):
        """Load the project's conditions, or nothing when it has no corrections."""
        self._conditions = {}
        self._corrections_of = defaultdict(list)
        self._same_number = defaultdict(list)

        in_project = db.session.query(Condition).join(
            Document, Document.document_id == Condition.document_id
        ).filter(Document.project_id == project_id)
        if in_project.filter(Condition.source_condition_id.isnot(None)).first() is None:
            return

        order = aliased(Document)
        rows = (
            in_project
            .outerjoin(order, and_(order.document_id == Condition.correction_order_id,
                                   Condition.source_condition_id.isnot(None)))
            .with_entities(
                Condition.id,
                Condition.document_id,
                Condition.condition_number,
                Condition.source_condition_id,
                Condition.is_active,
                Condition.amended_document_id,
                Condition.condition_type,
                order.document_label.label("order_label"),
                order.date_issued.label("order_date_issued"),
            )
            .order_by(Condition.id)
            .all()
        )
        for row in rows:
            self._conditions[row.id] = row
            if row.source_condition_id:
                self._corrections_of[row.source_condition_id].append(row)
            if row.condition_number:
                self._same_number[self._number_key(row)].append(row)

    @staticmethod
    def _number_key(row):
        return row.document_id, condition_number_key(row.condition_number)

    @staticmethod
    def _is_amended_version(row):
        return row.amended_document_id is not None and row.condition_type == ConditionType.AMEND

    @staticmethod
    def _applied_order(row):
        return AppliedOrder(row.order_label, row.order_date_issued, row.id)

    def orders_behind(self, condition_id):
        """Return the orders that led to this condition, its own included."""
        orders = []
        row = self._conditions.get(condition_id)
        while row and row.source_condition_id:
            orders.append(self._applied_order(row))
            row = self._conditions.get(row.source_condition_id)

        if row and row.condition_number and self._is_amended_version(row):
            orders.extend(
                self._applied_order(earlier) for earlier in self._same_number[self._number_key(row)]
                if earlier.source_condition_id and earlier.id < row.id and not earlier.is_active
            )
        return orders

    def orders_after(self, condition_id, document_id):
        """Return the orders that later replaced this condition, if it originates from the document."""
        row = self._conditions.get(condition_id)
        if not row or row.document_id != document_id:
            return []

        orders = {}
        seen = {row.id}
        to_visit = [row]
        while to_visit:
            row = to_visit.pop()
            later_versions = self._corrections_of[row.id]
            if not later_versions and not row.is_active and row.condition_number:
                later_versions = [
                    later for later in self._same_number[self._number_key(row)]
                    if later.id > row.id and self._is_amended_version(later)
                ]
            for later in later_versions:
                if later.id in seen:
                    continue
                seen.add(later.id)
                to_visit.append(later)
                if later.source_condition_id:
                    orders[later.id] = self._applied_order(later)
        return list(orders.values())


def join_names(amendment_names, orders):
    """Return the amendment and order names as one string, or None."""
    names = [amendment_names] if amendment_names else []
    names.extend(sorted({order.label for order in orders if order.label}))
    return ", ".join(names) or None


def latest_name(amendment, orders):
    """Return the name of the amendment or order issued last.

    A missing date counts as the latest; on a tie, the newest condition wins.
    """
    candidates = [*orders, amendment] if amendment.label else orders
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda c: (c.date_issued is None, c.date_issued.toordinal() if c.date_issued else 0, c.condition_id)
    ).label

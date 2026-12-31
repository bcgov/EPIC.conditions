"""Correction Order document type and the condition links to it."""

import uuid

import pytest
from sqlalchemy.exc import IntegrityError

from condition_api.models import Condition, db
from condition_api.utils.enums import DocumentType
from tests.utilities.factory_utils import (
    factory_amendment_model,
    factory_correction_order_model,
    factory_document_model,
    factory_project_model,
    get_seeded_document_category,
    get_seeded_document_type,
)


def test_type_is_seeded_in_other_orders_only(session):  # pylint: disable=unused-argument
    """The Correction Order type exists with id 5 and belongs to Other Orders only."""
    doc_type = get_seeded_document_type("Correction Order")
    assert doc_type.id == DocumentType.CorrectionOrder == 5
    assert [c.category_name for c in doc_type.categories] == ["Other Orders"]


def test_factory_builds_a_correction_order_document(session):  # pylint: disable=unused-argument
    """The factory creates a Correction Order document in the Other Orders category."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    order = factory_correction_order_model(project.project_id, label="Correction Order 2", year=2024)
    assert order.document_type_id == DocumentType.CorrectionOrder
    assert order.document_category_id == get_seeded_document_category("Other Orders").id
    assert order.document_label == "Correction Order 2"
    assert order.date_issued.year == 2024


@pytest.mark.parametrize("amended, order, holding, listing, original", [
    (None, None, "doc", "doc", True),
    ("amd", None, "amd", "doc", False),
    (None, "co", "co", "co", False),
])
def test_document_properties(amended, order, holding, listing, original):
    """The python side of the hybrid properties."""
    condition = Condition(document_id="doc", amended_document_id=amended, correction_order_id=order)
    assert (condition.holding_document_id, condition.listing_document_id, condition.is_original) == (
        holding, listing, original)


def _setup(session):  # pylint: disable=unused-argument
    project = factory_project_model(project_id=str(uuid.uuid4()))
    category = get_seeded_document_category("Certificate and Amendments")
    document = factory_document_model(
        project_id=project.project_id,
        document_type_id=get_seeded_document_type("Certificate").id,
        document_category_id=category.id,
    )
    amendment = factory_amendment_model(document)
    order = factory_correction_order_model(project.project_id)
    return project, document, amendment, order


def _condition(project, document, **kwargs):
    condition = Condition(project_id=project.project_id, document_id=document.document_id, **kwargs)
    db.session.add(condition)
    db.session.commit()
    return condition


def test_properties_work_in_sql(session):
    """Each property can be used in a query and agrees with the python side."""
    project, document, amendment, order = _setup(session)
    original = _condition(project, document)
    amended = _condition(project, document, amended_document_id=amendment.amended_document_id)
    corrected = _condition(project, document, correction_order_id=order.document_id)
    ids = [original.id, amended.id, corrected.id]

    def found(expression):
        rows = Condition.query.filter(Condition.id.in_(ids), expression).all()
        return {c.id for c in rows}

    assert found(Condition.is_original) == {original.id}
    assert found(Condition.holding_document_id == amendment.amended_document_id) == {amended.id}
    assert found(Condition.holding_document_id == order.document_id) == {corrected.id}
    assert found(Condition.holding_document_id == document.document_id) == {original.id}
    assert found(Condition.listing_document_id == document.document_id) == {original.id, amended.id}
    assert found(Condition.listing_document_id == order.document_id) == {corrected.id}


def test_source_condition_link(session):
    """A condition can point at the condition it replaces."""
    project, document, _, order = _setup(session)
    source = _condition(project, document)
    replacement = _condition(project, document, correction_order_id=order.document_id,
                             source_condition_id=source.id)
    assert replacement.source_condition_id == source.id
    assert source.source_condition_id is None


def test_condition_cannot_be_in_amendment_and_correction_order(session):
    """A condition may not be held by an amendment and a Correction Order at once."""
    project, document, amendment, order = _setup(session)
    with pytest.raises(IntegrityError):
        _condition(project, document, amended_document_id=amendment.amended_document_id,
                   correction_order_id=order.document_id)
    db.session.rollback()

"""Tests for Correction Order statuses.

None is data entry required, 0 awaiting confirmation, 1 confirmed.
"""

import uuid

import pytest

from condition_api.models.condition import Condition
from condition_api.services.condition_service import ConditionService
from condition_api.services.document_service import DocumentService
from condition_api.services.project_service import ProjectService
from condition_api.utils.enums import ConditionType
from tests.utilities.factory_utils import (
    factory_amendment_model,
    factory_condition_model,
    factory_correction_order_model,
    factory_document_model,
    factory_management_plan_model,
    factory_project_model,
    get_seeded_document_category,
    get_seeded_document_type,
)

CERTIFICATES = "Certificate and Amendments"
OTHER_ORDERS = "Other Orders"
DATA_ENTRY_REQUIRED = None
AWAITING_CONFIRMATION = 0
CONFIRMED = 1


def _document(project, category_name):
    return factory_document_model(
        project_id=project.project_id,
        document_type_id=get_seeded_document_type("Certificate").id,
        document_category_id=get_seeded_document_category(category_name).id,
    )


@pytest.fixture
def status_setup(session):  # pylint: disable=unused-argument
    """A Certificate with one confirmed condition, and an empty Correction Order."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    certificate = _document(project, CERTIFICATES)
    return {
        "project": project,
        "certificate": certificate,
        "order": factory_correction_order_model(project.project_id),
        "source": factory_condition_model(certificate.document_id, project.project_id),
    }


def _replace(session, document_id, source):
    """Correct or amend a condition, as the select-existing-condition modal does."""
    result = ConditionService.create_condition(
        source.project_id,
        document_id,
        {
            "condition_id": str(source.id),
            "condition_number": source.condition_number,
            "condition_name": source.condition_name,
            "condition_type": ConditionType.AMEND,
        },
        allow_duplicate_condition=False,
    )
    return session.get(Condition, result["condition_id"])


def _confirm(session, condition):
    condition.is_approved = True
    condition.is_condition_attributes_approved = True
    condition.is_topic_tags_approved = True
    session.commit()


def _rows(project, category_name):
    """Return the category page's rows by document id."""
    category = get_seeded_document_category(category_name)
    result = DocumentService.get_all_documents_by_category(project.project_id, category.id)
    return {row["document_id"]: row for row in result["documents"]}


def _bucket(project, category_name):
    """Return the project's entry for a category."""
    entry = next(p for p in ProjectService.get_all_projects() if p["project_id"] == project.project_id)
    return next(d for d in entry["documents"] if d["document_category"] == category_name)


def _assert_statuses(setup, order, certificate):
    """Check the order and the Certificate, each on its row and its category."""
    project = setup["project"]
    assert {
        "order row": _rows(project, OTHER_ORDERS)[setup["order"].document_id]["status"],
        "Other Orders": _bucket(project, OTHER_ORDERS)["status"],
        "certificate row": _rows(project, CERTIFICATES)[setup["certificate"].document_id]["status"],
        "Certificates": _bucket(project, CERTIFICATES)["status"],
    } == {
        "order row": order,
        "Other Orders": order,
        "certificate row": certificate,
        "Certificates": certificate,
    }


def test_empty_order_needs_data_entry(status_setup):
    """An order with no conditions needs data entry, and so does Other Orders."""
    _assert_statuses(status_setup, order=DATA_ENTRY_REQUIRED, certificate=CONFIRMED)


def test_pending_correction_status(session, status_setup):
    """A pending correction holds back the order, not the Certificate."""
    s = status_setup
    _replace(session, s["order"].document_id, s["source"])

    _assert_statuses(s, order=AWAITING_CONFIRMATION, certificate=CONFIRMED)


def test_confirmed_correction_status(session, status_setup):
    """Confirming the correction confirms the order and Other Orders."""
    s = status_setup
    _confirm(session, _replace(session, s["order"].document_id, s["source"]))

    _assert_statuses(s, order=CONFIRMED, certificate=CONFIRMED)


def test_unfilled_plan_needs_data_entry(session, status_setup):
    """An unfilled management plan marks the order, not the Certificate."""
    s = status_setup
    corrected = _replace(session, s["order"].document_id, s["source"])
    corrected.requires_management_plan = True
    factory_management_plan_model(corrected.id)

    _assert_statuses(s, order=DATA_ENTRY_REQUIRED, certificate=CONFIRMED)


def test_order_alone_in_bucket(status_setup):
    """An order alone in Other Orders is listed as a main document."""
    s = status_setup

    rows = _rows(s["project"], OTHER_ORDERS)
    bucket = _bucket(s["project"], OTHER_ORDERS)

    assert list(rows) == [s["order"].document_id]
    assert rows[s["order"].document_id].get("parent_document_id") is None
    assert (bucket["amendment_count"], bucket["parent_document_count"]) == (0, 1)


def test_cross_bucket_amendment_leaves_certificates_confirmed(session, status_setup):
    """A pending amendment under Other Orders does not hold back the Certificate category it amends."""
    s = status_setup
    other_order = _document(s["project"], OTHER_ORDERS)
    amendment = factory_amendment_model(other_order)

    _replace(session, amendment.amended_document_id, s["source"])

    rows = _rows(s["project"], OTHER_ORDERS)
    assert rows[amendment.amended_document_id]["status"] == AWAITING_CONFIRMATION
    assert rows[amendment.amended_document_id]["parent_document_id"] == other_order.document_id
    assert _rows(s["project"], CERTIFICATES)[s["certificate"].document_id]["status"] == CONFIRMED
    assert _bucket(s["project"], CERTIFICATES)["status"] == CONFIRMED

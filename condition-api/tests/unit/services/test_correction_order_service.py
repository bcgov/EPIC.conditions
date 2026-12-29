"""Tests for the 'Corrects' links of a Correction Order and the document picker."""

import uuid
from http import HTTPStatus

from condition_api.models.condition import Condition
from condition_api.services.condition_service import ConditionService
from condition_api.services.correction_order_service import CorrectionOrderService
from condition_api.services.document_service import DocumentService
from tests.unit.services.test_correct_condition import (  # noqa: F401  # pylint: disable=unused-import
    _amend, _condition, _correct, _document, auth_header, correct_setup)
from tests.utilities.factory_utils import factory_amendment_model, factory_project_model

CERTIFICATE_CATEGORY = "Certificate and Amendments"


def _ref(document):
    return {"document_id": document.document_id, "document_label": document.document_label}


def _picker(s, document_id=None, document_type=None):
    return DocumentService.get_all_documents_by_project_id(
        s["project"].project_id, document_id, document_type)


def test_corrects_empty(session, correct_setup):  # noqa: F811  # pylint: disable=redefined-outer-name
    """An order that corrects nothing maps to an empty list."""
    order = correct_setup["order_1"]

    assert CorrectionOrderService.get_corrects([order.document_id]) == {order.document_id: []}


def test_corrects_lists_each_document_once(session, correct_setup):  # noqa: F811
    """Two certificate corrections and one amendment correction give two documents."""
    s = correct_setup
    cert_6 = _condition(session, s["certificate"], "6", "Certificate condition 6")
    amended = _amend(session, s["amendment"], s["cert_5"])
    _correct(session, s["order_1"], s["other_5"])
    _correct(session, s["order_1"], cert_6)
    _correct(session, s["order_1"], amended)
    _correct(session, s["order_1"], _condition(session, s["certificate"], "7", "Certificate condition 7"))

    corrects = CorrectionOrderService.get_corrects([s["order_1"].document_id])

    assert corrects[s["order_1"].document_id] == [
        _ref(s["other_order"]),
        _ref(s["certificate"]),
        {"document_id": s["amendment"].amended_document_id, "document_label": s["amendment"].amendment_name},
    ]


def test_corrects_points_to_chosen_order(session, correct_setup):  # noqa: F811
    """Correcting Order 1's own correction lists Order 1, not the certificate."""
    s = correct_setup
    first = _correct(session, s["order_1"], s["cert_5"])
    _correct(session, s["order_2"], first)

    corrects = CorrectionOrderService.get_corrects([s["order_1"].document_id, s["order_2"].document_id])

    assert corrects == {
        s["order_1"].document_id: [_ref(s["certificate"])],
        s["order_2"].document_id: [_ref(s["order_1"])],
    }


def test_corrects_ignores_new_conditions(session, correct_setup):  # noqa: F811
    """A condition added by the order has no source, so it adds nothing."""
    s = correct_setup
    added = ConditionService.create_condition(
        s["project"].project_id, s["order_1"].document_id,
        {"condition_number": "40", "condition_name": "New", "condition_type": "ADD"},
        check_condition_over_project=False)
    assert added["condition_id"]

    assert CorrectionOrderService.get_corrects([s["order_1"].document_id]) == {s["order_1"].document_id: []}


def test_corrects_follows_rename_and_delete(session, correct_setup):  # noqa: F811
    """A renamed document shows its new label, and deleting the only correction drops it."""
    s = correct_setup
    correction = _correct(session, s["order_1"], s["cert_5"])
    s["certificate"].document_label = "Renamed certificate"
    session.commit()

    corrects = CorrectionOrderService.get_corrects([s["order_1"].document_id])
    assert corrects[s["order_1"].document_id] == [
        {"document_id": s["certificate"].document_id, "document_label": "Renamed certificate"}]

    session.delete(session.get(Condition, correction.id))
    session.commit()

    assert CorrectionOrderService.get_corrects([s["order_1"].document_id]) == {s["order_1"].document_id: []}


def test_picker_for_order(session, correct_setup):  # noqa: F811
    """The order picker lists every other active document and amendment."""
    s = correct_setup
    later = factory_amendment_for(s)
    other_project = factory_project_model(project_id=str(uuid.uuid4()))
    foreign = _document(other_project, CERTIFICATE_CATEGORY, "Foreign", 2010)
    inactive = _document(s["project"], CERTIFICATE_CATEGORY, "Inactive", 2012)
    inactive.is_active = False
    session.commit()

    items = _picker(s, s["order_2"].document_id, 5)
    ids = [item["document_id"] for item in items]

    assert s["order_2"].document_id not in ids
    assert inactive.document_id not in ids
    assert foreign.document_id not in ids
    for document in (s["certificate"], s["other_order"], s["order_1"]):
        assert document.document_id in ids
    assert later.amended_document_id in ids
    assert s["amendment"].amended_document_id in ids
    # Category first, then the document with its amendments straight after it
    certificate_at = ids.index(s["certificate"].document_id)
    assert set(ids[certificate_at + 1:certificate_at + 3]) == {
        s["amendment"].amended_document_id, later.amended_document_id}
    assert ids.index(s["other_order"].document_id) < ids.index(s["order_1"].document_id)
    assert certificate_at < ids.index(s["other_order"].document_id)


def factory_amendment_for(s):
    """An amendment of the certificate created after the orders."""
    return factory_amendment_model(s["certificate"])


def test_picker_item_fields(session, correct_setup):  # noqa: F811
    """Every item carries its type and category."""
    s = correct_setup

    by_id = {item["document_id"]: item for item in _picker(s, s["order_2"].document_id, 5)}

    certificate = by_id[s["certificate"].document_id]
    assert certificate["document_type_id"] == s["certificate"].document_type_id
    assert certificate["document_category_id"] == s["certificate"].document_category_id
    assert certificate["document_category"] == CERTIFICATE_CATEGORY
    amendment = by_id[s["amendment"].amended_document_id]
    assert amendment["type"] == "amendment"
    assert amendment["document_type_id"] == s["amendment"].document_type_id
    assert amendment["document_category_id"] == s["certificate"].document_category_id
    assert amendment["document_category"] == CERTIFICATE_CATEGORY
    assert by_id[s["order_1"].document_id]["document_type_id"] == s["order_1"].document_type_id


def test_picker_for_amendment(session, correct_setup):  # noqa: F811
    """The amendment picker includes orders and still leaves out amendments created later."""
    s = correct_setup
    later = factory_amendment_for(s)

    ids = [item["document_id"] for item in _picker(s, s["amendment"].amended_document_id, 3)]

    assert s["order_1"].document_id in ids
    assert s["certificate"].document_id in ids
    assert later.amended_document_id not in ids


def test_responses_include_corrects(client, auth_header, session, correct_setup):  # noqa: F811
    """The list and the details carry corrects for orders only."""
    s = correct_setup
    _correct(session, s["order_1"], s["cert_5"])
    expected = [_ref(s["certificate"])]
    project_id = s["project"].project_id

    listing = client.get(f"/api/document-category/project/{project_id}/category/3", headers=auth_header)
    assert listing.status_code == HTTPStatus.OK
    rows = {row["document_id"]: row for row in listing.json["documents"]}
    assert rows[s["order_1"].document_id]["corrects"] == expected
    assert rows[s["order_2"].document_id]["corrects"] == []
    assert rows[s["order_1"].document_id]["document_type_id"] == s["order_1"].document_type_id
    assert "corrects" not in rows[s["other_order"].document_id]

    details = client.get(f"/api/documents/{s['order_1'].document_id}", headers=auth_header)
    assert details.status_code == HTTPStatus.OK
    assert details.json["corrects"] == expected
    assert details.json["document_type_id"] == s["order_1"].document_type_id

    certificate = client.get(f"/api/documents/{s['certificate'].document_id}", headers=auth_header)
    assert "corrects" not in certificate.json

    category_id = s["certificate"].document_category_id
    cert_list = client.get(f"/api/document-category/project/{project_id}/category/{category_id}", headers=auth_header)
    assert all("corrects" not in row for row in cert_list.json["documents"])


def test_corrects_cannot_be_posted(client, auth_header, session, correct_setup):  # noqa: F811
    """Posting corrects is rejected rather than silently ignored, and a normal post still works."""
    s = correct_setup
    url = f"/api/documents/project/{s['project'].project_id}"
    payload = {"document_label": "New doc", "document_type_id": s["certificate"].document_type_id,
               "is_latest_amendment_added": False}

    rejected = client.post(url, json={**payload, "corrects": [{"document_id": "x", "document_label": "y"}]},
                           headers=auth_header)
    accepted = client.post(url, json=payload, headers=auth_header)

    assert rejected.status_code == HTTPStatus.BAD_REQUEST
    assert accepted.status_code == HTTPStatus.OK

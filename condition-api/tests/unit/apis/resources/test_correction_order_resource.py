"""Creating Correction Order documents through the API."""
import uuid
from http import HTTPStatus

import pytest

from condition_api.models.amendment import Amendment
from condition_api.models.condition import Condition
from condition_api.models.db import db
from condition_api.models.document import Document
from condition_api.models.extraction_request import ExtractionRequest
from condition_api.services.extraction_request_service import ExtractionRequestService
from condition_api.utils.enums import DocumentType as DocumentTypeEnum
from tests.utilities.factory_scenarios import TestJwtClaims
from tests.utilities.factory_utils import (
    factory_auth_header,
    factory_correction_order_model,
    factory_document_model,
    factory_project_model,
    factory_user_model,
    get_seeded_document_category,
    get_seeded_document_type,
)

OTHER_ORDERS = 3


@pytest.fixture
def auth_user(session, jwt):
    """Create an authorized user and return headers."""
    factory_user_model(auth_guid=TestJwtClaims.staff_admin_role['sub'])
    session.flush()
    return factory_auth_header(jwt=jwt, claims=TestJwtClaims.staff_admin_role)


def _payload(**overrides):
    payload = {
        "document_label": "Correction Order 1",
        "document_type_id": DocumentTypeEnum.CorrectionOrder.value,
        "document_category_id": OTHER_ORDERS,
    }
    payload.update(overrides)
    return payload


def _post(client, headers, project, payload):
    return client.post(f"/api/documents/project/{project.project_id}", json=payload, headers=headers)


def test_create_without_latest_amendment_flag(client, auth_user):
    """A Correction Order is created without is_latest_amendment_added and stores none."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    response = _post(client, auth_user, project, _payload())
    assert response.status_code == HTTPStatus.OK
    document = db.session.query(Document).filter_by(document_id=response.get_json()["document_id"]).one()
    assert document.is_latest_amendment_added is None
    assert document.document_type_id == 5
    assert document.document_category_id == OTHER_ORDERS
    assert db.session.query(Amendment).count() == 0


def test_create_ignores_posted_flag(client, auth_user):
    """A posted is_latest_amendment_added is not stored for a Correction Order."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    response = _post(client, auth_user, project, _payload(is_latest_amendment_added=True))
    assert response.status_code == HTTPStatus.OK
    document = db.session.query(Document).filter_by(document_id=response.get_json()["document_id"]).one()
    assert document.is_latest_amendment_added is None


def test_create_leaves_other_documents_alone(client, auth_user):
    """Creating a Correction Order does not touch the project's other documents."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    certificate = factory_document_model(
        project.project_id, get_seeded_document_type("Certificate").id,
        get_seeded_document_category("Certificate and Amendments").id, is_latest=True)
    other_order = factory_document_model(
        project.project_id, get_seeded_document_type("Other Order").id,
        get_seeded_document_category("Other Orders").id, is_latest=False)

    response = _post(client, auth_user, project, _payload())
    assert response.status_code == HTTPStatus.OK
    db.session.refresh(certificate)
    db.session.refresh(other_order)
    assert certificate.is_latest_amendment_added is True
    assert other_order.is_latest_amendment_added is False


def test_create_outside_other_orders_rejected(client, auth_user):
    """A Correction Order in any category other than Other Orders is rejected and not saved."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    response = _post(client, auth_user, project, _payload(document_category_id=1))
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert db.session.query(Document).filter_by(project_id=project.project_id).count() == 0


def test_other_types_still_require_flag(client, auth_user):
    """Other document types still require is_latest_amendment_added."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    payload = _payload(document_type_id=get_seeded_document_type("Certificate").id, document_category_id=1)
    response = _post(client, auth_user, project, payload)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert db.session.query(Document).filter_by(project_id=project.project_id).count() == 0


def test_update_details_clears_flag_for_correction_order(client, auth_user):
    """Updating a Correction Order's details also stores no is_latest_amendment_added."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    order = factory_correction_order_model(project.project_id)
    response = client.patch(f"/api/documents/{order.document_id}/details", json={
        "document_label": "Renamed",
        "document_type_id": 5,
        "document_category_id": OTHER_ORDERS,
        "is_latest_amendment_added": True,
        "is_active": True,
    }, headers=auth_user)
    assert response.status_code == HTTPStatus.OK
    db.session.refresh(order)
    assert order.document_label == "Renamed"
    assert order.is_latest_amendment_added is None


def test_extraction_request_rejected(client, auth_user):
    """Correction Orders cannot be extracted: 400 and nothing written."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    document_id = str(uuid.uuid4())
    response = client.post("/api/extraction-requests", json={
        "project_id": project.project_id,
        "document_id": document_id,
        "document_type_id": 5,
        "document_category_id": OTHER_ORDERS,
        "s3_url": "https://example.com/file.pdf",
    }, headers=auth_user)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert db.session.query(ExtractionRequest).filter_by(project_id=project.project_id).count() == 0
    assert db.session.query(Document).filter_by(document_id=document_id).count() == 0


def test_amendment_under_correction_order_rejected(client, auth_user):
    """A Correction Order can't be amended: 400, nothing written and its flag untouched."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    order = factory_correction_order_model(project.project_id)
    flag = order.is_latest_amendment_added
    response = client.post(f"/api/amendments/document/{order.id}", json={
        "amendment_name": "Amendment 1", "date_issued": "2026-01-01", "is_latest_amendment_added": not flag,
    }, headers=auth_user)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.get_json()["message"] == "A Correction Order can't be amended."
    assert db.session.query(Amendment).filter_by(document_id=order.id).count() == 0
    db.session.refresh(order)
    assert order.is_latest_amendment_added is flag


TYPE_LOCKED = "The type of a document that has conditions can't be changed to or from Correction Order."


def _certificate(project):
    return factory_document_model(
        project.project_id, get_seeded_document_type("Certificate").id,
        get_seeded_document_category("Certificate and Amendments").id)


def _link_condition(project, document, **links):
    db.session.add(Condition(project_id=project.project_id, document_id=document.document_id, **links))
    db.session.commit()


def _patch_type(client, headers, document, type_name, category_id):
    return client.patch(f"/api/documents/{document.document_id}/details", json={
        "document_label": "Renamed",
        "document_type_id": get_seeded_document_type(type_name).id,
        "document_category_id": category_id,
        "is_latest_amendment_added": False,
        "is_active": True,
    }, headers=headers)


@pytest.mark.parametrize("linked_by", ["correction", "addition"])
def test_type_change_from_correction_order_rejected(client, auth_user, linked_by):
    """An order that holds a corrected or added condition stays a Correction Order."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    order = factory_correction_order_model(project.project_id)
    origin = _certificate(project) if linked_by == "correction" else order
    _link_condition(project, origin, correction_order_id=order.document_id)

    response = _patch_type(client, auth_user, order, "Other Order", OTHER_ORDERS)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.get_json()["message"] == TYPE_LOCKED
    db.session.refresh(order)
    assert (order.document_type_id, order.document_label) == (5, "Correction Order 1")


def test_type_change_to_correction_order_rejected(client, auth_user):
    """A certificate with conditions can't become a Correction Order."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    certificate = _certificate(project)
    _link_condition(project, certificate)

    response = _patch_type(client, auth_user, certificate, "Correction Order", OTHER_ORDERS)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.get_json()["message"] == TYPE_LOCKED


def test_other_type_changes_allowed(client, auth_user):
    """The type can change without conditions, or between types other than Correction Order."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    empty = _certificate(project)
    with_condition = _certificate(project)
    _link_condition(project, with_condition)

    assert _patch_type(client, auth_user, empty, "Correction Order", OTHER_ORDERS).status_code == HTTPStatus.OK
    assert _patch_type(client, auth_user, empty, "Other Order", OTHER_ORDERS).status_code == HTTPStatus.OK
    assert _patch_type(client, auth_user, with_condition, "Other Order", OTHER_ORDERS).status_code == HTTPStatus.OK


def test_extraction_request_cannot_change_order_type(client, auth_user):
    """An extraction request for an order that holds conditions is a 400, with nothing written."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    order = factory_correction_order_model(project.project_id)
    _link_condition(project, order, correction_order_id=order.document_id)

    response = client.post("/api/extraction-requests", json={
        "project_id": project.project_id,
        "document_id": order.document_id,
        "document_type_id": get_seeded_document_type("Other Order").id,
        "s3_url": "https://example.com/file.pdf",
    }, headers=auth_user)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.get_json()["message"] == TYPE_LOCKED
    assert db.session.query(ExtractionRequest).filter_by(project_id=project.project_id).count() == 0
    db.session.refresh(order)
    assert order.document_type_id == 5


def _order_with_condition_and_request(status):
    """An order that holds a condition, and an older extraction request of another type for it."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    order = factory_correction_order_model(project.project_id)
    _link_condition(project, order, correction_order_id=order.document_id)
    request = ExtractionRequest(
        project_id=project.project_id, document_id=order.document_id,
        document_type_id=get_seeded_document_type("Certificate").id,
        s3_url="https://example.com/file.pdf", status=status,
        extracted_data={"conditions": [{"condition_number": 1, "condition_name": "Extracted"}]})
    db.session.add(request)
    db.session.commit()
    return order, request


def test_import_cannot_change_order_type(session):  # pylint: disable=unused-argument
    """Importing an older request of another type is refused for an order that holds conditions."""
    order, request = _order_with_condition_and_request("completed")

    with pytest.raises(ValueError, match=TYPE_LOCKED):
        ExtractionRequestService.import_request(request.id)

    db.session.refresh(order)
    db.session.refresh(request)
    assert (order.document_type_id, request.status) == (5, "completed")
    assert db.session.query(Condition).filter_by(project_id=order.project_id).count() == 1


def test_manual_entry_keeps_order_with_conditions(session):  # pylint: disable=unused-argument
    """Manual entry of an older request leaves the order's type alone."""
    order, request = _order_with_condition_and_request("failed")

    ExtractionRequestService.manual_entry_request(request.id)

    db.session.refresh(order)
    db.session.refresh(request)
    assert (order.document_type_id, order.document_category_id) == (5, OTHER_ORDERS)
    assert (order.is_active, request.status) == (True, "manual")


@pytest.mark.parametrize("entered_type, entered_category, expected", [
    ("Correction Order", OTHER_ORDERS, ("Correction Order", OTHER_ORDERS)),
    # Any other type still goes back to the request's own.
    ("Other Order", OTHER_ORDERS, ("Certificate", 1)),
])
def test_manual_entry_after_failed_extraction(client, auth_user, entered_type, entered_category, expected):
    """A Correction Order stays one through the form's manual-entry sequence."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    document_id = str(uuid.uuid4())
    created = client.post("/api/extraction-requests", json={
        "project_id": project.project_id,
        "document_id": document_id,
        "document_type_id": get_seeded_document_type("Certificate").id,
        "document_label": "Uploaded",
        "s3_url": "https://example.com/file.pdf",
    }, headers=auth_user)
    assert created.status_code == HTTPStatus.CREATED
    document = db.session.query(Document).filter_by(document_id=document_id).one()
    assert document.is_active is False
    request = db.session.query(ExtractionRequest).filter_by(document_id=document_id).one()
    request.status = "failed"
    db.session.commit()

    updated = _patch_type(client, auth_user, document, entered_type, entered_category)
    manual = client.patch(f"/api/extraction-requests/{request.id}/manual", headers=auth_user)

    assert (updated.status_code, manual.status_code) == (HTTPStatus.OK, HTTPStatus.OK)
    db.session.refresh(document)
    db.session.refresh(request)
    type_name, category_id = expected
    assert document.document_type_id == get_seeded_document_type(type_name).id
    assert document.document_category_id == category_id
    assert (document.is_active, request.status) == (True, "manual")

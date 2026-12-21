"""Alphanumeric condition numbers: duplicates, amendments and ordering (CR-235)."""

import uuid
from http import HTTPStatus

import pytest

from condition_api.exceptions import ConditionNumberExistsError, ConditionNumberExistsInProjectError
from condition_api.models import Condition, db
from condition_api.services.condition_service import ConditionService
from condition_api.utils.condition_number import CONDITION_NUMBER_ERROR
from condition_api.utils.enums import ConditionType
from tests.utilities.factory_scenarios import TestJwtClaims
from tests.utilities.factory_utils import (
    factory_amendment_model,
    factory_auth_header,
    factory_document_model,
    factory_project_model,
    factory_user_model,
    get_seeded_document_category,
    get_seeded_document_type,
)


@pytest.fixture
def document(session):  # pylint: disable=unused-argument
    """A certificate document in a fresh project."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    doc_type = get_seeded_document_type("Certificate")
    category = get_seeded_document_category("Certificate and Amendments")
    return factory_document_model(
        project_id=project.project_id, document_type_id=doc_type.id, document_category_id=category.id
    )


def _add(document, number, name=None, document_id=None, amended_document_id=None, condition_type=ConditionType.ADD):
    condition = Condition(
        project_id=document.project_id,
        document_id=document_id or document.document_id,
        amended_document_id=amended_document_id,
        condition_number=number,
        condition_name=name or f"Condition {number}",
        condition_type=condition_type,
        is_approved=True,
        is_condition_attributes_approved=True,
        is_topic_tags_approved=True,
        is_active=True,
    )
    db.session.add(condition)
    db.session.commit()
    return condition


def _create(document, number, document_id=None, **kwargs):
    return ConditionService.create_condition(
        document.project_id,
        document_id or document.document_id,
        {"condition_number": number, "condition_name": "New", "condition_type": ConditionType.ADD},
        **kwargs,
    )


def test_duplicate_number_ignores_letter_case(document):
    """A7 and a7 count as the same number in a document."""
    _add(document, "A7")

    with pytest.raises(ConditionNumberExistsError):
        _create(document, "a7")


def test_whole_number_and_alphanumeric_are_different(document):
    """7 and A7 can both exist in one document."""
    _add(document, "A7")

    result = _create(document, "7")

    assert db.session.get(Condition, result["condition_id"]).condition_number == "7"


def test_edit_to_duplicate_number_ignores_letter_case(document):
    """Editing a condition's number to another's in different case is refused."""
    _add(document, "A7")
    other = _add(document, "8")

    with pytest.raises(ConditionNumberExistsError):
        ConditionService.update_condition({"condition_number": "a7"}, other.id, check_condition_exists=True)


def test_project_conflict_warning_ignores_letter_case(document):
    """The project-wide warning fires for a7 when A7 exists, and names it."""
    _add(document, "A7", name="Water Quality")
    other_document = factory_document_model(
        project_id=document.project_id, document_type_id=document.document_type_id,
        document_category_id=document.document_category_id,
    )

    with pytest.raises(ConditionNumberExistsInProjectError):
        _create(document, "a7", document_id=other_document.document_id, check_condition_over_project=True)


def test_amending_a7_replaces_a7_and_leaves_7(document):
    """Amending A7 deactivates the original A7 only."""
    original_a7 = _add(document, "A7")
    original_7 = _add(document, "7")
    amendment = factory_amendment_model(document)

    ConditionService.create_condition(
        document.project_id,
        amendment.amended_document_id,
        {"condition_number": "a7", "condition_name": "Amended", "condition_type": ConditionType.AMEND},
        allow_duplicate_condition=False,
    )

    db.session.refresh(original_a7)
    db.session.refresh(original_7)
    assert original_a7.is_active is False
    assert original_7.is_active is True


def test_amendment_names_attach_case_insensitively(document):
    """A condition lists the amendments made to it even if the case differs."""
    _add(document, "A7")
    _add(document, "7")
    amendment = factory_amendment_model(document)
    _add(document, "a7", amended_document_id=amendment.amended_document_id, condition_type=ConditionType.AMEND)

    result = ConditionService.get_all_conditions(document.project_id, document.document_id)

    by_number = {c["condition_number"]: c["amendment_names"] for c in result["conditions"]}
    assert by_number == {"A7": "Amendment A", "7": None}


SHUFFLED = ["A10", "B1", "10", "A2", "7A", "1", "A1", "7", "2"]
NATURAL = ["1", "2", "7", "7A", "10", "A1", "A2", "A10", "B1"]


def test_document_conditions_sort_naturally(document):
    """Conditions sort as 1, 2, 7, 7A, 10, A1, A2, A10, B1."""
    for number in SHUFFLED:
        _add(document, number)

    result = ConditionService.get_all_conditions(document.project_id, document.document_id)

    assert [c["condition_number"] for c in result["conditions"]] == NATURAL


@pytest.mark.parametrize("user_is_internal", [True, False])
def test_consolidated_conditions_sort_naturally(document, user_is_internal):
    """The consolidated view (and the PDF built from it) uses the same order."""
    for number in SHUFFLED:
        _add(document, number)

    result = ConditionService.get_consolidated_conditions(
        document.project_id, all_conditions=True, user_is_internal=user_is_internal
    )

    assert [c["condition_number"] for c in result["conditions"]] == NATURAL


@pytest.fixture
def auth_header(session, jwt):  # pylint: disable=unused-argument
    """Staff admin headers."""
    factory_user_model(auth_guid=TestJwtClaims.staff_admin_role['sub'])
    return factory_auth_header(jwt=jwt, claims=TestJwtClaims.staff_admin_role)


def test_api_trims_and_saves_alphanumeric_number(client, auth_header, document):
    """Spaces around the number are removed and the number is stored as written."""
    rv = client.post(
        f"/api/conditions/project/{document.project_id}/document/{document.document_id}",
        json={"condition_number": "  a7 ", "condition_name": "Water", "condition_type": "ADD"},
        headers=auth_header,
    )

    assert rv.status_code == HTTPStatus.OK, rv.json
    assert db.session.get(Condition, rv.json["condition_id"]).condition_number == "a7"


@pytest.mark.parametrize("number", ["A-7", "7.1", "A 7", "#7"])
def test_api_rejects_other_characters(client, auth_header, document, number):
    """Anything but letters and numbers is not saved and returns the error message."""
    rv = client.post(
        f"/api/conditions/project/{document.project_id}/document/{document.document_id}",
        json={"condition_number": number, "condition_name": "Water", "condition_type": "ADD"},
        headers=auth_header,
    )

    assert rv.status_code == HTTPStatus.BAD_REQUEST
    assert CONDITION_NUMBER_ERROR in rv.json["message"]
    assert db.session.query(Condition).filter_by(document_id=document.document_id).count() == 0


@pytest.mark.parametrize("path", ["/api/conditions/{id}", "/api/conditions/{id}/edit"])
def test_api_patch_rejects_other_characters(client, auth_header, document, path):
    """Both edit endpoints refuse invalid numbers with a 400, not a 500."""
    condition = _add(document, "7")

    rv = client.patch(path.format(id=condition.id), json={"condition_number": "7-A"}, headers=auth_header)

    assert rv.status_code == HTTPStatus.BAD_REQUEST
    assert CONDITION_NUMBER_ERROR in rv.json["message"]
    db.session.refresh(condition)
    assert condition.condition_number == "7"


def test_api_returns_number_as_string(client, auth_header, document):
    """Numbers come back as written, as strings."""
    _add(document, "A7")
    _add(document, "7")

    rv = client.get(
        f"/api/conditions/project/{document.project_id}/document/{document.document_id}", headers=auth_header
    )

    assert rv.status_code == HTTPStatus.OK
    assert [c["condition_number"] for c in rv.json["conditions"]] == ["7", "A7"]

"""Tests for amending an existing condition from an amendment document.

"Select from Existing Document" lets the user amend a condition from any parent
document in the project (or a preceding amendment), not only the amendment's own
parent document. The amendment must deactivate the condition the user selected and
be attributed to the document that condition came from.
"""

import uuid
from datetime import datetime

import pytest

from condition_api.models.condition import Condition
from condition_api.models.condition_attribute import ConditionAttribute
from condition_api.models.iem_terms import IEMTerms
from condition_api.models.management_plan import ManagementPlan
from condition_api.models.report import Report
from condition_api.services.condition_approval_service import (
    STATUS_AWAITING_CONFIRMATION,
    STATUS_CONFIRMED,
    ConditionApprovalService,
)
from condition_api.services.condition_service import ConditionService
from condition_api.services.document_service import DocumentService
from condition_api.services.project_service import ProjectService
from condition_api.utils.enums import ConditionType
from tests.utilities.factory_utils import (
    factory_amendment_model,
    factory_condition_attribute_model,
    factory_document_model,
    factory_management_plan_model,
    factory_project_model,
    get_seeded_document_category,
    get_seeded_document_type,
)


def _condition(session, document, number, name):
    condition = Condition(
        document_id=document.document_id,
        project_id=document.project_id,
        condition_name=name,
        condition_number=number,
        condition_text=f"{name} text",
        is_active=True,
        is_approved=True,
        is_condition_attributes_approved=True,
        is_topic_tags_approved=True,
    )
    session.add(condition)
    session.commit()
    return condition


def _document(project, type_name, category_name, label, year):
    document = factory_document_model(
        project_id=project.project_id,
        document_type_id=get_seeded_document_type(type_name).id,
        document_category_id=get_seeded_document_category(category_name).id,
    )
    document.document_label = label
    document.date_issued = datetime(year, 1, 1)
    return document


@pytest.fixture
def amend_setup(session):
    """A Certificate with an amendment, and an Other Order; each has a Condition 5."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    certificate = _document(project, "Certificate", "Certificate and Amendments", "Certificate", 2015)
    other_order = _document(project, "Certificate", "Other Orders", "Other Order", 2018)
    session.commit()

    amendment = factory_amendment_model(certificate)
    amendment.amendment_name = "Amendment 1"
    amendment.date_issued = datetime(2022, 1, 1)
    session.commit()

    return {
        "project": project,
        "certificate": certificate,
        "other_order": other_order,
        "amendment": amendment,
        "cert_5": _condition(session, certificate, 5, "Certificate condition"),
        "other_5": _condition(session, other_order, 5, "Other Order condition"),
    }


def _amend(project, amendment, source):
    """Mirror the payload the 'Amend Existing Condition' modal posts."""
    return ConditionService.create_condition(
        project.project_id,
        amendment.amended_document_id,
        {
            "condition_id": source.id,
            "condition_number": source.condition_number,
            "condition_name": source.condition_name,
            "condition_text": source.condition_text,
            "condition_type": ConditionType.AMEND,
        },
        allow_duplicate_condition=False,
        check_condition_over_project=False,
    )["condition_id"]


def _consolidated_by_id(project, latest_amendment_only=False):
    result = ConditionService.get_consolidated_conditions(
        project.project_id,
        all_conditions=True,
        user_is_internal=True,
        latest_amendment_only=latest_amendment_only,
    )
    # The schema dumps condition_id as a string.
    return {int(c["condition_id"]): c for c in result["conditions"]}


def test_amending_condition_from_other_document_deactivates_selected_condition(session, amend_setup):
    """Only the selected condition is deactivated; the parent's same-numbered condition stays active."""
    s = amend_setup
    new_id = _amend(s["project"], s["amendment"], s["other_5"])

    session.refresh(s["cert_5"])
    session.refresh(s["other_5"])
    new_condition = session.get(Condition, new_id)

    assert s["other_5"].is_active is False
    assert s["other_5"].effective_to is not None
    assert s["cert_5"].is_active is True
    assert new_condition.amended_document_id == s["amendment"].amended_document_id
    assert new_condition.document_id == s["other_order"].document_id


def test_amended_in_shows_on_source_document_condition(session, amend_setup):
    """Show 'Amended/Corrected In' on the Other Order's Condition 5, not the Certificate's."""
    s = amend_setup
    _amend(s["project"], s["amendment"], s["other_5"])

    other = ConditionService.get_all_conditions(s["project"].project_id, s["other_order"].document_id)
    cert = ConditionService.get_all_conditions(s["project"].project_id, s["certificate"].document_id)

    assert [c["amendment_names"] for c in other["conditions"]] == ["Amendment 1"]
    assert [c["amendment_names"] for c in cert["conditions"]] == [None]


@pytest.mark.parametrize("latest_amendment_only", [False, True])
def test_consolidated_shows_amended_version_with_source_document_and_year(
        session, amend_setup, latest_amendment_only):
    """Consolidated view (and the PDF, which uses latest_amendment_only) shows the amended version."""
    s = amend_setup
    new_id = _amend(s["project"], s["amendment"], s["other_5"])

    conditions = _consolidated_by_id(s["project"], latest_amendment_only)

    assert s["other_5"].id not in conditions
    amended = conditions[new_id]
    assert amended["source_document"] == "Other Order"
    assert amended["year_issued"] == 2022
    assert amended["amendment_names"] == "Amendment 1"

    certificate_condition = conditions[s["cert_5"].id]
    assert certificate_condition["source_document"] == "Certificate"
    assert certificate_condition["year_issued"] == 2015
    assert certificate_condition["amendment_names"] is None


def test_one_amendment_amends_same_number_from_different_documents(session, amend_setup):
    """Condition 5 from the Certificate and Condition 5 from the Other Order can both be amended."""
    s = amend_setup
    from_cert = _amend(s["project"], s["amendment"], s["cert_5"])
    from_other = _amend(s["project"], s["amendment"], s["other_5"])

    session.refresh(s["cert_5"])
    session.refresh(s["other_5"])
    assert s["cert_5"].is_active is False
    assert s["other_5"].is_active is False

    conditions = _consolidated_by_id(s["project"])
    assert conditions[from_cert]["source_document"] == "Certificate"
    assert conditions[from_other]["source_document"] == "Other Order"


def test_amending_condition_from_parent_document_unchanged(session, amend_setup):
    """Amending the parent document's own condition works as before."""
    s = amend_setup
    new_id = _amend(s["project"], s["amendment"], s["cert_5"])

    session.refresh(s["cert_5"])
    session.refresh(s["other_5"])
    new_condition = session.get(Condition, new_id)

    assert s["cert_5"].is_active is False
    assert s["other_5"].is_active is True
    assert new_condition.document_id == s["certificate"].document_id

    cert = ConditionService.get_all_conditions(s["project"].project_id, s["certificate"].document_id)
    assert [c["amendment_names"] for c in cert["conditions"]] == ["Amendment 1"]


def test_amending_condition_from_another_project_does_not_touch_it(session, amend_setup):
    """A condition id from another project is ignored, not deactivated."""
    s = amend_setup
    foreign_project = factory_project_model(project_id=str(uuid.uuid4()))
    foreign_doc = _document(foreign_project, "Certificate", "Other Orders", "Foreign", 2019)
    session.commit()
    foreign_5 = _condition(session, foreign_doc, 5, "Foreign condition")

    new_id = _amend(s["project"], s["amendment"], foreign_5)

    session.refresh(foreign_5)
    new_condition = session.get(Condition, new_id)
    assert foreign_5.is_active is True
    assert new_condition.document_id == s["certificate"].document_id


@pytest.mark.parametrize("latest_amendment_only", [False, True])
def test_consolidated_amended_in_only_on_amended_document_in_shared_category(
        session, amend_setup, latest_amendment_only):
    """Another document in the same category with its own Condition 5 is not marked as amended."""
    s = amend_setup
    second_order = _document(s["project"], "Certificate", "Other Orders", "Second Order", 2019)
    session.commit()
    second_5 = _condition(session, second_order, 5, "Second Order condition")

    new_id = _amend(s["project"], s["amendment"], s["other_5"])

    conditions = _consolidated_by_id(s["project"], latest_amendment_only)
    assert conditions[new_id]["amendment_names"] == "Amendment 1"
    assert conditions[second_5.id]["amendment_names"] is None
    assert conditions[second_5.id]["year_issued"] == 2019


def test_selected_condition_deactivated_when_posted_number_differs(session, amend_setup):
    """The selected condition is superseded even if the payload renumbers it."""
    s = amend_setup
    ConditionService.create_condition(
        s["project"].project_id,
        s["amendment"].amended_document_id,
        {
            "condition_id": s["other_5"].id,
            "condition_number": 6,
            "condition_name": s["other_5"].condition_name,
            "condition_type": ConditionType.AMEND,
        },
        allow_duplicate_condition=False,
        check_condition_over_project=False,
    )

    session.refresh(s["cert_5"])
    session.refresh(s["other_5"])
    assert s["other_5"].is_active is False
    assert s["cert_5"].is_active is True


def _add_attributes(session, condition):
    """Give a condition a management plan (with an attribute), IEM terms and a report."""
    plan = factory_management_plan_model(condition.id, is_approved=True)
    attribute = factory_condition_attribute_model(condition.id)
    attribute.management_plan_id = plan.id
    session.add_all([
        IEMTerms(condition_id=condition.id, name="Terms A", is_approved=True),
        Report(condition_id=condition.id, report_type="Annual", name="Report A"),
    ])
    condition.requires_management_plan = True
    session.commit()
    return plan


def test_amending_copies_selected_condition_attributes(session, amend_setup):
    """Plans, IEM terms, reports and attributes carry over from the selected condition, unapproved."""
    s = amend_setup
    source_plan = _add_attributes(session, s["other_5"])

    new_id = _amend(s["project"], s["amendment"], s["other_5"])

    plans = session.query(ManagementPlan).filter_by(condition_id=new_id).all()
    assert [(p.name, p.is_approved) for p in plans] == [("Plan A", False)]
    assert plans[0].id != source_plan.id
    attributes = session.query(ConditionAttribute).filter_by(condition_id=new_id).all()
    assert [a.management_plan_id for a in attributes] == [plans[0].id]
    assert [t.name for t in session.query(IEMTerms).filter_by(condition_id=new_id)] == ["Terms A"]
    assert [r.name for r in session.query(Report).filter_by(condition_id=new_id)] == ["Report A"]
    assert session.get(Condition, new_id).requires_management_plan is True


def test_amending_does_not_copy_attributes_from_another_project(session, amend_setup):
    """A condition id from another project is not used as a source of attributes."""
    s = amend_setup
    foreign_project = factory_project_model(project_id=str(uuid.uuid4()))
    foreign_doc = _document(foreign_project, "Certificate", "Other Orders", "Foreign", 2019)
    session.commit()
    foreign_5 = _condition(session, foreign_doc, 5, "Foreign condition")
    _add_attributes(session, foreign_5)

    new_id = _amend(s["project"], s["amendment"], foreign_5)

    assert session.query(ManagementPlan).filter_by(condition_id=new_id).count() == 0
    assert session.query(ConditionAttribute).filter_by(condition_id=new_id).count() == 0
    assert session.query(Report).filter_by(condition_id=new_id).count() == 0


def _new_amendment(session, certificate, name, year):
    amendment = factory_amendment_model(certificate)
    amendment.amendment_name = name
    amendment.date_issued = datetime(year, 1, 1)
    session.commit()
    return amendment


def _amendment_condition(session, amendment, number, name, **fields):
    """Add a condition entered on an amendment (stored under the parent document)."""
    condition = _condition(session, amendment.document, number, name)
    condition.amended_document_id = amendment.amended_document_id
    for key, value in fields.items():
        setattr(condition, key, value)
    session.commit()
    return condition


@pytest.mark.parametrize("latest_amendment_only", [False, True])
def test_consolidated_year_is_each_conditions_own_amendment(session, amend_setup, latest_amendment_only):
    """Two amendments that each add a Condition 1 keep their own years (Red Chris #5 and #6)."""
    s = amend_setup
    later = _new_amendment(session, s["certificate"], "Amendment 2", 2024)
    first_1 = _amendment_condition(session, s["amendment"], "1", "First amendment condition")
    later_1 = _amendment_condition(session, later, "1", "Later amendment condition")

    conditions = _consolidated_by_id(s["project"], latest_amendment_only)

    assert conditions[first_1.id]["year_issued"] == 2022
    assert conditions[later_1.id]["year_issued"] == 2024


def _confirm_information_and_requirements(condition_id):
    """Confirm the condition's information (topic tags) and requirements, as the condition page does."""
    for data in ({"is_topic_tags_approved": True}, {"is_approved": True}):
        ConditionService.update_condition(
            data, condition_id, check_condition_exists=True, check_condition_over_project=True)


def test_amended_condition_awaits_confirmation_until_plan_confirmed(session, amend_setup):
    """Confirming everything except the copied management plan does not confirm the condition."""
    s = amend_setup
    _add_attributes(session, s["other_5"])

    new_id = _amend(s["project"], s["amendment"], s["other_5"])
    assert session.get(Condition, new_id).is_condition_attributes_approved is False

    _confirm_information_and_requirements(new_id)

    new_condition = session.get(Condition, new_id)
    assert new_condition.is_condition_attributes_approved is False
    assert ConditionApprovalService.compute_condition_status(new_condition) == STATUS_AWAITING_CONFIRMATION


def test_amended_condition_independent_attributes_start_unconfirmed(session, amend_setup):
    """Copied attributes that belong to no package still need to be confirmed."""
    s = amend_setup
    factory_condition_attribute_model(s["other_5"].id)

    new_id = _amend(s["project"], s["amendment"], s["other_5"])
    _confirm_information_and_requirements(new_id)

    assert session.get(Condition, new_id).is_condition_attributes_approved is False


def test_amended_condition_without_attributes_can_be_confirmed(session, amend_setup):
    """With no attributes to confirm, confirming the information and requirements is enough."""
    s = amend_setup

    new_id = _amend(s["project"], s["amendment"], s["other_5"])
    _confirm_information_and_requirements(new_id)

    new_condition = session.get(Condition, new_id)
    assert ConditionApprovalService.compute_condition_status(new_condition) == STATUS_CONFIRMED


def _project_page_statuses(project):
    """Return {category name: status} as shown on the project page."""
    page = next(p for p in ProjectService.get_all_projects() if p["project_id"] == project.project_id)
    return {row["document_category"]: row["status"] for row in page["documents"]}


def _category_page_statuses(project, category_name):
    """Return the status of each document listed on a category's own page."""
    category_id = get_seeded_document_category(category_name).id
    page = DocumentService.get_all_documents_by_category(project.project_id, category_id)
    return [row["status"] for row in page["documents"]]


@pytest.mark.parametrize("filed_under, source, filed_category, source_category", [
    ("other_order", "cert_5", "Other Orders", "Certificate and Amendments"),
    ("certificate", "other_5", "Certificate and Amendments", "Other Orders"),
])
def test_amended_condition_counts_toward_category_amendment_is_filed_under(
        session, amend_setup, filed_under, source, filed_category, source_category):
    """An amended condition affects its amendment's category, not its source's."""
    s = amend_setup
    # An amendment with no conditions would read as Data Entry Required.
    _confirm_information_and_requirements(_amend(s["project"], s["amendment"], s["cert_5"]))
    amendment = factory_amendment_model(s[filed_under])
    new_id = _amend(s["project"], amendment, s[source])

    assert _project_page_statuses(s["project"]) == {filed_category: 0, source_category: 1}
    assert 0 in _category_page_statuses(s["project"], filed_category)
    assert set(_category_page_statuses(s["project"], source_category)) == {1}

    _confirm_information_and_requirements(new_id)
    assert _project_page_statuses(s["project"]) == {filed_category: 1, source_category: 1}


def test_amended_condition_data_entry_counts_toward_category_amendment_is_filed_under(session, amend_setup):
    """Data Entry Required follows the amendment's category too."""
    s = amend_setup
    _confirm_information_and_requirements(_amend(s["project"], s["amendment"], s["cert_5"]))
    amendment = factory_amendment_model(s["other_order"])
    new_condition = session.get(Condition, _amend(s["project"], amendment, s["cert_5"]))
    new_condition.requires_management_plan = True
    factory_management_plan_model(new_condition.id)

    assert _project_page_statuses(s["project"]) == {"Other Orders": None, "Certificate and Amendments": 1}


def test_inactive_document_does_not_hold_back_project_page_status(session, amend_setup):
    """The project page skips inactive documents, as the category page does."""
    s = amend_setup
    _confirm_information_and_requirements(_amend(s["project"], s["amendment"], s["cert_5"]))
    inactive = _document(s["project"], "Certificate", "Other Orders", "Inactive Order", 2019)
    inactive.is_active = False
    _condition(session, inactive, 9, "Unconfirmed condition").is_approved = False
    session.commit()

    assert _project_page_statuses(s["project"])["Other Orders"] == 1
    assert _category_page_statuses(s["project"], "Other Orders") == [1]

"""Tests for Correction Orders in condition pages, the consolidated view, Submit and the export."""

import uuid
from datetime import datetime

import pytest

from condition_api.models.condition import Condition
from condition_api.models.iem_terms import IEMTerms
from condition_api.models.management_plan import ManagementPlan
from condition_api.models.report import Report
from condition_api.services.amendment_service import AmendmentService
from condition_api.services.condition_service import ConditionService
from condition_api.utils.enums import ConditionType
from tests.utilities.factory_utils import (
    factory_amendment_model,
    factory_correction_order_model,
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


@pytest.fixture
def view_setup(session):
    """A Certificate (2015) with Condition 5 and an amendment (2022), and two Correction Orders."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    certificate = factory_document_model(
        project_id=project.project_id,
        document_type_id=get_seeded_document_type("Certificate").id,
        document_category_id=get_seeded_document_category("Certificate and Amendments").id,
    )
    certificate.document_label = "Certificate"
    certificate.date_issued = datetime(2015, 1, 1)
    amendment = factory_amendment_model(certificate)
    amendment.amendment_name = "Amendment 1"
    amendment.date_issued = datetime(2022, 1, 1)
    session.commit()

    return {
        "project": project,
        "certificate": certificate,
        "amendment": amendment,
        "order_1": factory_correction_order_model(project.project_id, "Correction Order 1", 2023),
        "order_2": factory_correction_order_model(project.project_id, "Correction Order 2", 2024),
        "cert_5": _condition(session, certificate, "5", "Certificate condition"),
    }


def _replace(project, document_id, source):
    """Correct or amend a condition, as the select-existing-condition modal does."""
    return ConditionService.create_condition(
        project.project_id,
        document_id,
        {
            "condition_id": str(source.id),
            "condition_number": source.condition_number,
            "condition_name": source.condition_name,
            "condition_text": source.condition_text,
            "condition_type": ConditionType.AMEND,
        },
        allow_duplicate_condition=False,
        check_condition_over_project=False,
    )["condition_id"]


def _add_new(order, number):
    return ConditionService.create_condition(
        order.project_id,
        order.document_id,
        {"condition_number": number, "condition_name": "New condition", "condition_type": ConditionType.ADD},
    )["condition_id"]


def _page(document, document_id=None, **kwargs):
    result = ConditionService.get_all_conditions(
        document.project_id, document_id or document.document_id, **kwargs)
    return {c["condition_id"]: c for c in result["conditions"]}


def _consolidated_by_id(project, latest_amendment_only=False):
    result = ConditionService.get_consolidated_conditions(
        project.project_id,
        all_conditions=True,
        user_is_internal=True,
        latest_amendment_only=latest_amendment_only,
    )
    # The schema dumps condition_id as a string.
    return {int(c["condition_id"]): c for c in result["conditions"]}


def _submit_condition_names(project):
    """Return the condition names the external Submit app gets."""
    result = ConditionService.get_consolidated_conditions(project.project_id, include_condition_attributes=True)
    return [c["condition_name"] for c in result["conditions"]] if result else []


def test_order_page_lists_only_its_conditions(view_setup):
    """The order's page lists its correction and its new condition, with the order's year."""
    s = view_setup
    corrected = _replace(s["project"], s["order_1"].document_id, s["cert_5"])
    added = _add_new(s["order_1"], "9")

    page = _page(s["order_1"])

    assert set(page) == {corrected, added}
    assert {c["year_issued"] for c in page.values()} == {2023}
    assert {c["amendment_names"] for c in page.values()} == {None}


def test_source_page_unchanged_but_marked(view_setup):
    """The certificate's page still lists its original only, marked with the order's name."""
    s = view_setup
    _replace(s["project"], s["order_1"].document_id, s["cert_5"])

    page = _page(s["certificate"])

    assert set(page) == {s["cert_5"].id}
    assert page[s["cert_5"].id]["amendment_names"] == "Correction Order 1"
    assert page[s["cert_5"].id]["year_issued"] == 2015


def test_order_page_marks_condition_corrected_by_later_order(session, view_setup):
    """A later correction is marked on the first order's page."""
    s = view_setup
    added = _add_new(s["order_1"], "9")
    corrected = _replace(s["project"], s["order_2"].document_id, session.get(Condition, added))

    assert {i: c["amendment_names"] for i, c in _page(s["order_1"]).items()} == {added: "Correction Order 2"}
    assert {i: c["amendment_names"] for i, c in _page(s["order_2"]).items()} == {corrected: None}


def test_amendment_page_omits_its_corrected_condition(session, view_setup):
    """The amendment's page keeps listing its own version, not the correction of it."""
    s = view_setup
    amended = _replace(s["project"], s["amendment"].amended_document_id, s["cert_5"])
    _replace(s["project"], s["order_1"].document_id, session.get(Condition, amended))

    assert set(_page(s["certificate"], s["amendment"].amended_document_id)) == {amended}


def test_active_only_hides_corrected_source(session, view_setup):
    """Only live conditions are offered for correcting, so the replaced Condition 5 is left out."""
    s = view_setup
    cert_6 = _condition(session, s["certificate"], "6", "Untouched condition")
    corrected = _replace(s["project"], s["order_1"].document_id, s["cert_5"])

    assert set(_page(s["certificate"], active_only=True)) == {cert_6.id}
    assert set(_page(s["order_1"], active_only=True)) == {corrected}


def test_details_by_document_and_by_id(view_setup):
    """Both detail routes describe a corrected condition by its order."""
    s = view_setup
    corrected = _replace(s["project"], s["order_1"].document_id, s["cert_5"])

    by_document = ConditionService.get_condition_details(
        s["project"].project_id, s["order_1"].document_id, corrected)
    by_id = ConditionService.get_condition_details_by_id(corrected)

    for details in (by_document, by_id):
        assert details["document_label"] == "Correction Order 1"
        assert details["document_category"] == "Other Orders"
        assert details["document_category_id"] == s["order_1"].document_category_id
        assert details["condition"]["condition_id"] == corrected
        assert details["condition"]["year_issued"] == 2023
    assert by_id["document_id"] == s["order_1"].document_id


@pytest.mark.parametrize("latest_amendment_only", [False, True])
@pytest.mark.parametrize("number", ["5", None])
def test_consolidated_shows_correction(session, view_setup, latest_amendment_only, number):
    """The correction replaces its source, numbered or not, and names both of its documents."""
    s = view_setup
    source = s["cert_5"]
    source.condition_number = number
    session.commit()
    corrected = _replace(s["project"], s["order_1"].document_id, source)

    conditions = _consolidated_by_id(s["project"], latest_amendment_only)

    assert set(conditions) == {corrected}
    condition = conditions[corrected]
    assert condition["source_document"] == "Certificate"
    assert condition["year_issued"] == 2023
    assert condition["amendment_names"] == "Correction Order 1"
    assert condition["effective_document_id"] == s["order_1"].document_id


@pytest.mark.parametrize("amendment_year, latest_name", [
    (2022, "Correction Order 1"),
    (2024, "Amendment 1"),
    # Issued on the same day: the condition created last wins.
    (2023, "Correction Order 1"),
])
def test_consolidated_names_amendment_and_order(session, view_setup, amendment_year, latest_name):
    """Amended then corrected: both are named, or only the later-issued one for the export."""
    s = view_setup
    s["amendment"].date_issued = datetime(amendment_year, 1, 1)
    session.commit()
    amended = _replace(s["project"], s["amendment"].amended_document_id, s["cert_5"])
    corrected = _replace(s["project"], s["order_1"].document_id, session.get(Condition, amended))

    everything = _consolidated_by_id(s["project"])
    latest = _consolidated_by_id(s["project"], latest_amendment_only=True)

    assert set(everything) == set(latest) == {corrected}
    assert everything[corrected]["amendment_names"] == "Amendment 1, Correction Order 1"
    assert latest[corrected]["amendment_names"] == latest_name
    # The year is always that of the order holding the live condition.
    assert latest[corrected]["year_issued"] == 2023


@pytest.mark.parametrize("latest_amendment_only", [False, True])
def test_consolidated_new_condition_source(view_setup, latest_amendment_only):
    """A condition the order adds comes from the order itself and amends nothing."""
    s = view_setup
    added = _add_new(s["order_1"], "9")

    condition = _consolidated_by_id(s["project"], latest_amendment_only)[added]

    assert condition["source_document"] == "Correction Order 1"
    assert condition["year_issued"] == 2023
    assert condition["amendment_names"] is None
    assert condition["effective_document_id"] == s["order_1"].document_id


def _add_amendment_5(session, setup):
    """Add the amendment's own new Condition 5, live beside the certificate's."""
    condition_id = ConditionService.create_condition(
        setup["project"].project_id,
        setup["amendment"].amended_document_id,
        {"condition_number": "5", "condition_name": "Amendment condition", "condition_type": ConditionType.ADD},
        allow_duplicate_condition=True,
    )["condition_id"]
    return session.get(Condition, condition_id)


def _names(conditions):
    return {condition_id: c["amendment_names"] for condition_id, c in conditions.items()}


@pytest.mark.parametrize("latest_amendment_only", [False, True])
def test_consolidated_does_not_mark_same_numbered_neighbour(session, view_setup, latest_amendment_only):
    """Only the corrected Condition 5 names the order, not another live Condition 5."""
    s = view_setup
    neighbour = _add_amendment_5(session, s)
    corrected = _replace(s["project"], s["order_1"].document_id, s["cert_5"])

    conditions = _consolidated_by_id(s["project"], latest_amendment_only)

    assert _names(conditions) == {corrected: "Correction Order 1", neighbour.id: None}


def test_source_page_does_not_mark_same_numbered_neighbour(session, view_setup):
    """Correcting the amendment's Condition 5 leaves the certificate's page unmarked."""
    s = view_setup
    amendments_own = _add_amendment_5(session, s)
    _replace(s["project"], s["order_1"].document_id, amendments_own)

    assert _names(_page(s["certificate"])) == {s["cert_5"].id: None}


def test_neighbours_name_their_own_order(session, view_setup):
    """Two Condition 5s corrected by different orders each name their own."""
    s = view_setup
    amendments_own = _add_amendment_5(session, s)
    first = _replace(s["project"], s["order_1"].document_id, s["cert_5"])
    second = _replace(s["project"], s["order_2"].document_id, amendments_own)

    assert _names(_consolidated_by_id(s["project"])) == {
        first: "Correction Order 1", second: "Correction Order 2"}
    assert _names(_page(s["certificate"])) == {s["cert_5"].id: "Correction Order 1"}


def test_chain_of_orders_names_all(session, view_setup):
    """Corrected twice: both orders are named, or only the later one for the export."""
    s = view_setup
    first = _replace(s["project"], s["order_1"].document_id, s["cert_5"])
    second = _replace(s["project"], s["order_2"].document_id, session.get(Condition, first))

    both = "Correction Order 1, Correction Order 2"
    assert _names(_page(s["certificate"])) == {s["cert_5"].id: both}
    assert _names(_consolidated_by_id(s["project"])) == {second: both}
    assert _names(_consolidated_by_id(s["project"], latest_amendment_only=True)) == {second: "Correction Order 2"}


def test_chain_through_amendment_names_all(session, view_setup):
    """An amendment keeps no link to what it replaced, but the order before it is still named."""
    s = view_setup
    first = _replace(s["project"], s["order_1"].document_id, s["cert_5"])
    amended = _replace(s["project"], s["amendment"].amended_document_id, session.get(Condition, first))
    assert _names(_consolidated_by_id(s["project"])) == {amended: "Amendment 1, Correction Order 1"}

    second = _replace(s["project"], s["order_2"].document_id, session.get(Condition, amended))

    everything = "Amendment 1, Correction Order 1, Correction Order 2"
    assert _names(_consolidated_by_id(s["project"])) == {second: everything}
    assert _names(_page(s["certificate"])) == {s["cert_5"].id: everything}
    assert _names(_consolidated_by_id(s["project"], latest_amendment_only=True)) == {second: "Correction Order 2"}


def test_amended_original_names_later_order(session, view_setup):
    """Amended, then corrected: the certificate's page names both."""
    s = view_setup
    amended = _replace(s["project"], s["amendment"].amended_document_id, s["cert_5"])
    _replace(s["project"], s["order_1"].document_id, session.get(Condition, amended))

    assert _names(_page(s["certificate"])) == {s["cert_5"].id: "Amendment 1, Correction Order 1"}


def test_source_page_marks_corrected_condition_without_number(session, view_setup):
    """The link marks a corrected condition that has no number to match on."""
    s = view_setup
    s["cert_5"].condition_number = None
    session.commit()
    _replace(s["project"], s["order_1"].document_id, s["cert_5"])

    assert _names(_page(s["certificate"])) == {s["cert_5"].id: "Correction Order 1"}


def _add_package(session, condition, package):
    """Give a condition an approved management plan or IEM terms, or a report."""
    if package == "requires_management_plan":
        factory_management_plan_model(condition.id, is_approved=True)
    elif package == "requires_iem_terms":
        session.add(IEMTerms(condition_id=condition.id, name="Terms A", is_approved=True))
    else:
        session.add(Report(condition_id=condition.id, report_type="Annual", name="Report A"))
    setattr(condition, package, True)
    session.commit()


@pytest.mark.parametrize("package", ["requires_management_plan", "requires_iem_terms", "requires_report"])
def test_submit_hides_both_until_approved(session, view_setup, package):
    """Submit gets neither the source nor the correction until the correction is approved."""
    s = view_setup
    _add_package(session, s["cert_5"], package)
    assert _submit_condition_names(s["project"]) == ["Certificate condition"]

    corrected = _replace(s["project"], s["order_1"].document_id, s["cert_5"])
    session.get(Condition, corrected).condition_name = "Corrected condition"
    session.commit()
    assert _submit_condition_names(s["project"]) == []

    for model in (ManagementPlan, IEMTerms):
        session.query(model).filter_by(condition_id=corrected).update({"is_approved": True})
    ConditionService.update_condition({"is_topic_tags_approved": True}, corrected)
    assert _submit_condition_names(s["project"]) == []

    ConditionService.update_condition({"is_approved": True}, corrected)
    assert _submit_condition_names(s["project"]) == ["Corrected condition"]


def test_export_lists_orders(session, view_setup):
    """The export names the project's amendments and active Correction Orders, sorted."""
    s = view_setup
    inactive = factory_correction_order_model(s["project"].project_id, "Correction Order 0", 2020)
    inactive.is_active = False
    session.commit()
    other_project = factory_project_model(project_id=str(uuid.uuid4()))
    factory_correction_order_model(other_project.project_id, "Foreign Correction Order", 2020)

    names = AmendmentService.get_amendment_names_for_project(s["project"].project_id)

    assert names == ["Amendment 1", "Correction Order 1", "Correction Order 2"]

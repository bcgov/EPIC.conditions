"""Tests for correcting and adding conditions from a Correction Order."""

import threading
import time
import uuid
from datetime import datetime
from http import HTTPStatus

import pytest
from sqlalchemy import text
from sqlalchemy.orm import scoped_session, sessionmaker

from condition_api.exceptions import (
    ConditionHasCorrectionError, ConditionNumberExistsError, ConditionNumberExistsInProjectError)
from condition_api.models.amendment import Amendment
from condition_api.models.condition import Condition
from condition_api.models.condition_attribute import ConditionAttribute
from condition_api.models.iem_terms import IEMTerms
from condition_api.models.management_plan import ManagementPlan
from condition_api.models.report import Report
from condition_api.models.report_phase import ReportPhase
from condition_api.models.report_submission import ReportSubmission
from condition_api.services.condition_service import ConditionService
from condition_api.utils.enums import ConditionType
from tests.utilities.factory_scenarios import TestJwtClaims
from tests.utilities.factory_utils import (
    factory_amendment_model,
    factory_auth_header,
    factory_condition_attribute_model,
    factory_correction_order_model,
    factory_document_model,
    factory_management_plan_model,
    factory_project_model,
    factory_user_model,
    get_seeded_document_category,
    get_seeded_document_type,
)

REPLACED = "This condition has already been replaced. Refresh the page and choose the current version."
ALREADY_CORRECTED = "This condition has already been corrected in this Correction Order."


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


def _document(project, category_name, label, year):
    document = factory_document_model(
        project_id=project.project_id,
        document_type_id=get_seeded_document_type("Certificate").id,
        document_category_id=get_seeded_document_category(category_name).id,
    )
    document.document_label = label
    document.date_issued = datetime(year, 1, 1)
    return document


def _build_setup(session):
    project = factory_project_model(project_id=str(uuid.uuid4()))
    certificate = _document(project, "Certificate and Amendments", "Certificate", 2015)
    other_order = _document(project, "Other Orders", "Other Order", 2018)
    session.commit()

    return {
        "project": project,
        "certificate": certificate,
        "other_order": other_order,
        "amendment": factory_amendment_model(certificate),
        "order_1": factory_correction_order_model(project.project_id, "Correction Order 1", 2023),
        "order_2": factory_correction_order_model(project.project_id, "Correction Order 2", 2024),
        "cert_5": _condition(session, certificate, "5", "Certificate condition"),
        "other_5": _condition(session, other_order, "5", "Other Order condition"),
    }


@pytest.fixture
def correct_setup(session):
    """A Certificate, amendment and Other Order, each with a Condition 5, and two Correction Orders."""
    return _build_setup(session)


@pytest.fixture
def amendment_5(session, correct_setup):
    """The amendment's own new Condition 5, live beside the certificate's."""
    s = correct_setup
    result = ConditionService.create_condition(
        s["project"].project_id,
        s["amendment"].amended_document_id,
        {"condition_number": "5", "condition_name": "Amendment condition", "condition_type": ConditionType.ADD},
        allow_duplicate_condition=True,
    )
    condition = session.get(Condition, result["condition_id"])
    condition.is_approved = condition.is_topic_tags_approved = True
    session.commit()
    return condition


@pytest.fixture
def foreign_5(session):
    """Condition 5 of a document in another project."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    document = _document(project, "Other Orders", "Foreign", 2019)
    session.commit()
    return _condition(session, document, "5", "Foreign condition")


@pytest.fixture
def auth_header(session, jwt):  # pylint: disable=unused-argument
    """Staff admin headers."""
    factory_user_model(auth_guid=TestJwtClaims.staff_admin_role['sub'])
    return factory_auth_header(jwt=jwt, claims=TestJwtClaims.staff_admin_role)


def _replace(project_id, document_id, source, allow_duplicate_condition=False, **overrides):
    """Mirror the payload the select-existing-condition modal posts."""
    return ConditionService.create_condition(
        project_id,
        document_id,
        {
            "condition_id": str(source.id),
            "condition_number": source.condition_number,
            "condition_name": source.condition_name,
            "condition_text": source.condition_text,
            "condition_type": ConditionType.AMEND,
            **overrides,
        },
        allow_duplicate_condition=allow_duplicate_condition,
        check_condition_over_project=False,
    )["condition_id"]


def _correct(session, order, source, **kwargs):
    return session.get(Condition, _replace(order.project_id, order.document_id, source, **kwargs))


def _amend(session, amendment, source):
    return session.get(Condition, _replace(source.project_id, amendment.amended_document_id, source))


def _add_new(session, order, number, check_condition_over_project=False, **data):
    result = ConditionService.create_condition(
        order.project_id,
        order.document_id,
        {"condition_number": number, "condition_name": "New", "condition_type": ConditionType.ADD, **data},
        check_condition_over_project=check_condition_over_project,
    )
    return session.get(Condition, result["condition_id"])


def _live_ids(session, project):
    session.expire_all()
    return {c.id for c in session.query(Condition).filter_by(project_id=project.project_id, is_active=True)}


def _condition_count(session, project):
    return session.query(Condition).filter_by(project_id=project.project_id).count()


def _links(condition):
    return (condition.document_id, condition.amended_document_id,
            condition.correction_order_id, condition.source_condition_id)


def test_correcting_switches_off_source_and_links(session, correct_setup):
    """Only the source goes off, and the correction links to it."""
    s = correct_setup
    amendments_before = session.query(Amendment).count()

    new = _correct(session, s["order_1"], s["cert_5"])

    assert _live_ids(session, s["project"]) == {new.id, s["other_5"].id}
    assert s["cert_5"].effective_to is not None
    assert _links(new) == (s["certificate"].document_id, None, s["order_1"].document_id, s["cert_5"].id)
    assert session.query(Amendment).count() == amendments_before


def test_correcting_ignores_allow_duplicate(session, correct_setup):
    """allow_duplicate_condition does not leave the source live."""
    s = correct_setup

    new = _correct(session, s["order_1"], s["cert_5"], allow_duplicate_condition=True)

    assert _live_ids(session, s["project"]) == {new.id, s["other_5"].id}
    assert s["cert_5"].effective_to is not None
    assert _links(new) == (s["certificate"].document_id, None, s["order_1"].document_id, s["cert_5"].id)


def test_correct_amended_condition(session, correct_setup):
    """Correcting an amendment's condition replaces it and keeps the originating document."""
    s = correct_setup
    amended = _amend(session, s["amendment"], s["cert_5"])

    new = _correct(session, s["order_1"], amended)

    assert _live_ids(session, s["project"]) == {new.id, s["other_5"].id}
    assert _links(new) == (s["certificate"].document_id, None, s["order_1"].document_id, amended.id)


def test_correct_a_correction(session, correct_setup):
    """A second order can correct the first order's correction, leaving one live version."""
    s = correct_setup
    first = _correct(session, s["order_1"], s["cert_5"])

    second = _correct(session, s["order_2"], first)

    assert _live_ids(session, s["project"]) == {second.id, s["other_5"].id}
    assert _links(second) == (s["certificate"].document_id, None, s["order_2"].document_id, first.id)


def test_correcting_replaced_condition_refused(session, correct_setup):
    """A second order can't correct an original that was already replaced."""
    s = correct_setup
    first = _correct(session, s["order_1"], s["cert_5"])
    before = _condition_count(session, s["project"])

    with pytest.raises(ValueError, match=REPLACED):
        _correct(session, s["order_2"], s["cert_5"])

    assert _live_ids(session, s["project"]) == {first.id, s["other_5"].id}
    assert _condition_count(session, s["project"]) == before


@pytest.mark.parametrize("second_order, error, message", [
    ("order_1", ConditionNumberExistsError, ALREADY_CORRECTED),
    ("order_2", ValueError, REPLACED),
])
def test_correcting_replaced_unnumbered_condition_refused(session, correct_setup, second_order, error, message):
    """An unnumbered original can't be corrected again, by the same order or by another one."""
    s = correct_setup
    source = _condition(session, s["certificate"], None, "Unnumbered")
    first = _correct(session, s["order_1"], source)
    before = _condition_count(session, s["project"])

    with pytest.raises(error, match=message):
        _correct(session, s[second_order], source)

    assert _live_ids(session, s["project"]) == {first.id, s["cert_5"].id, s["other_5"].id}
    assert _condition_count(session, s["project"]) == before


def test_correcting_original_renumbered_by_amendment_refused(session, correct_setup):
    """An original that an amendment renumbered can't be corrected."""
    s = correct_setup
    amended_id = _replace(
        s["project"].project_id, s["amendment"].amended_document_id, s["cert_5"], condition_number="6")
    before = _condition_count(session, s["project"])

    with pytest.raises(ValueError, match=REPLACED):
        _correct(session, s["order_1"], s["cert_5"])

    assert _live_ids(session, s["project"]) == {amended_id, s["other_5"].id}
    assert _condition_count(session, s["project"]) == before


def test_api_correcting_replaced_condition_is_bad_request(client, auth_header, session, correct_setup):
    """The API answers 400 and tells the user to refresh when the source has been replaced."""
    s = correct_setup
    first = _correct(session, s["order_1"], s["cert_5"])

    rv = client.post(
        f"/api/conditions/project/{s['project'].project_id}/document/{s['order_2'].document_id}",
        json={"condition_id": str(s["cert_5"].id), "condition_number": "5", "condition_type": "AMEND"},
        headers=auth_header,
    )

    assert rv.status_code == HTTPStatus.BAD_REQUEST
    assert rv.json["message"] == REPLACED
    assert _live_ids(session, s["project"]) == {first.id, s["other_5"].id}


def test_amend_a_corrected_condition(session, correct_setup):
    """Amending a correction replaces it; the new condition belongs to the amendment only."""
    s = correct_setup
    corrected = _correct(session, s["order_1"], s["cert_5"])

    amended = _amend(session, s["amendment"], corrected)

    assert _live_ids(session, s["project"]) == {amended.id, s["other_5"].id}
    assert _links(amended) == (s["certificate"].document_id, s["amendment"].amended_document_id, None, None)


def test_correct_condition_without_number(session, correct_setup):
    """Correcting an unnumbered condition switches off only that one."""
    s = correct_setup
    source = _condition(session, s["certificate"], None, "Unnumbered")
    other_unnumbered = _condition(session, s["certificate"], None, "Another unnumbered")

    new = _correct(session, s["order_1"], source)

    assert new.condition_number is None
    assert _live_ids(session, s["project"]) == {new.id, other_unnumbered.id, s["cert_5"].id, s["other_5"].id}


def test_same_source_twice_in_one_order_refused(session, correct_setup):
    """One order can't correct the same condition twice."""
    s = correct_setup
    first = _correct(session, s["order_1"], s["cert_5"])

    with pytest.raises(ConditionNumberExistsError, match=ALREADY_CORRECTED):
        _correct(session, s["order_1"], s["cert_5"])

    assert _live_ids(session, s["project"]) == {first.id, s["other_5"].id}


def test_same_number_from_two_documents_allowed(session, correct_setup):
    """One order can correct Condition 5 of two documents."""
    s = correct_setup

    from_cert = _correct(session, s["order_1"], s["cert_5"])
    from_other = _correct(session, s["order_1"], s["other_5"])

    assert _live_ids(session, s["project"]) == {from_cert.id, from_other.id}
    assert from_other.document_id == s["other_order"].document_id


def _submit_names(project):
    """The conditions the external Submit app gets."""
    result = ConditionService.get_consolidated_conditions(project.project_id)
    return {c["condition_name"] for c in result["conditions"]}


def test_correcting_amendments_own_condition_keeps_certificates(session, correct_setup, amendment_5):
    """Correcting the 5 an amendment added leaves the certificate's 5 live and in Submit."""
    s = correct_setup
    assert _submit_names(s["project"]) == {"Certificate condition", "Amendment condition", "Other Order condition"}

    new = _correct(session, s["order_1"], amendment_5)

    assert _live_ids(session, s["project"]) == {new.id, s["cert_5"].id, s["other_5"].id}
    assert s["cert_5"].effective_to is None
    assert _submit_names(s["project"]) == {"Certificate condition", "Other Order condition"}


def test_correcting_certificates_condition_keeps_amendments_own(session, correct_setup, amendment_5):
    """Correcting the certificate's 5 leaves the 5 an amendment added live and in Submit."""
    s = correct_setup

    new = _correct(session, s["order_1"], s["cert_5"])

    assert _live_ids(session, s["project"]) == {new.id, amendment_5.id, s["other_5"].id}
    assert amendment_5.effective_to is None
    assert _submit_names(s["project"]) == {"Amendment condition", "Other Order condition"}


def test_one_order_corrects_two_conditions_sharing_document_and_number(session, correct_setup, amendment_5):
    """One order can correct two conditions numbered 5, and either can be edited after."""
    s = correct_setup

    from_cert = _correct(session, s["order_1"], s["cert_5"])
    from_amendment = _correct(session, s["order_1"], amendment_5)

    assert _live_ids(session, s["project"]) == {from_cert.id, from_amendment.id, s["other_5"].id}
    assert from_cert.document_id == from_amendment.document_id
    assert from_cert.condition_number == from_amendment.condition_number == "5"

    updated = ConditionService.update_condition(
        {"condition_number": "5", "condition_name": "Renamed", "condition_text": "New text"},
        from_cert.id, check_condition_exists=True)

    assert (updated.condition_name, updated.condition_text) == ("Renamed", "New text")
    assert _live_ids(session, s["project"]) == {from_cert.id, from_amendment.id, s["other_5"].id}


def test_chain_has_one_live_version_at_each_step(session, correct_setup):
    """Certificate, order 1, amendment, order 2: each step replaces the version before it."""
    s = correct_setup
    version = s["cert_5"]

    for step, holder in ((_correct, "order_1"), (_amend, "amendment"), (_correct, "order_2")):
        version = step(session, s[holder], version)
        assert _live_ids(session, s["project"]) == {version.id, s["other_5"].id}


def _wait_for_lock_or_end(engine, thread):
    """Return once the thread's query is waiting for a row lock, or the thread has ended."""
    deadline = time.monotonic() + 10
    with engine.connect() as conn:
        while thread.is_alive() and time.monotonic() < deadline:
            waiting = conn.execute(text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() AND wait_event_type = 'Lock'")).scalar()
            conn.rollback()
            if waiting:
                return
            time.sleep(0.02)


@pytest.mark.parametrize("second_order, message", [("order_1", ALREADY_CORRECTED), ("order_2", REPLACED)])
def test_simultaneous_corrections_leave_one_live(app, db, monkeypatch, second_order, message):
    """A simultaneous second request waits, then sees the replaced source."""
    # Uses real sessions, one per thread, because both need committed data.
    sessions = scoped_session(sessionmaker(bind=db.engine))
    monkeypatch.setattr(db, "session", sessions)
    s = _build_setup(sessions)
    project_id, source_id = s["project"].project_id, s["cert_5"].id
    order_ids = {name: s[name].document_id for name in ("order_1", "order_2")}
    sessions.remove()

    outcomes = {}
    first_checked = threading.Event()
    second_started = threading.Event()
    switch_off = ConditionService._switch_off

    def pause_first(conditions):
        # The first request has passed its checks and has not committed.
        if threading.current_thread() is first:
            first_checked.set()
            second_started.wait(10)
            _wait_for_lock_or_end(db.engine, second)
        switch_off(conditions)

    def correct(name, order):
        with app.app_context():
            try:
                outcomes[name] = ConditionService.create_condition(
                    project_id, order_ids[order],
                    {"condition_id": source_id, "condition_type": ConditionType.AMEND})
            except ValueError as err:
                outcomes[name] = str(err)
            finally:
                sessions.remove()

    first = threading.Thread(target=correct, args=("first", "order_1"))
    second = threading.Thread(target=correct, args=("second", second_order))
    monkeypatch.setattr(ConditionService, "_switch_off", staticmethod(pause_first))
    try:
        first.start()
        assert first_checked.wait(10)
        second.start()
        second_started.set()
        first.join(20)
        second.join(20)

        live = sessions.query(Condition.id).filter_by(
            project_id=project_id, source_condition_id=source_id, is_active=True).all()
        assert [row.id for row in live] == [outcomes["first"]["condition_id"]]
        assert outcomes["second"] == message
    finally:
        sessions.rollback()
        # Deleting the documents cascades to their conditions and amendments.
        for table in ("documents", "projects"):
            sessions.execute(text(f"DELETE FROM condition.{table} WHERE project_id = :id"), {"id": project_id})
        sessions.commit()
        sessions.remove()


def test_correcting_condition_in_same_order_refused(session, correct_setup):
    """An order can't correct a condition it already holds, whether corrected or added."""
    s = correct_setup
    corrected = _correct(session, s["order_1"], s["cert_5"])
    added = _add_new(session, s["order_1"], "9")
    live = _live_ids(session, s["project"])

    for held in (corrected, added):
        with pytest.raises(ValueError, match="already in this Correction Order"):
            _correct(session, s["order_1"], held)

    assert _live_ids(session, s["project"]) == live


def test_correction_keeps_source_number(session, correct_setup):
    """The source's number is stored, whatever number is posted."""
    s = correct_setup

    new = _correct(session, s["order_1"], s["cert_5"], condition_number="6")

    assert new.condition_number == "5"


def test_copied_packages_start_unapproved(session, correct_setup):
    """The plan, IEM terms and report carry over from the source, none of them approved."""
    s = correct_setup
    source = s["cert_5"]
    plan = factory_management_plan_model(source.id, is_approved=True)
    attribute = factory_condition_attribute_model(source.id)
    attribute.management_plan_id = plan.id
    session.add_all([
        IEMTerms(condition_id=source.id, name="Terms A", is_approved=True),
        Report(
            condition_id=source.id, report_type="Annual", name="Report A",
            submissions=[ReportSubmission(phase=session.query(ReportPhase).first().name, is_approved=True)]),
    ])
    source.requires_management_plan = True
    session.commit()

    new = _correct(session, s["order_1"], source)

    session.refresh(new)
    for model, name in ((ManagementPlan, "Plan A"), (IEMTerms, "Terms A")):
        copies = session.query(model).filter_by(condition_id=new.id).all()
        assert [(c.name, c.is_approved) for c in copies] == [(name, False)]
    report = session.query(Report).filter_by(condition_id=new.id).one()
    assert (report.name, [r.is_approved for r in report.submissions]) == ("Report A", [False])
    assert session.query(ConditionAttribute).filter_by(condition_id=new.id).count() == 1
    assert new.requires_management_plan is True
    assert new.is_approved is False
    assert new.is_condition_attributes_approved is False


def test_source_from_another_project_refused(session, correct_setup, foreign_5):
    """A condition of another project can't be corrected, and nothing changes."""
    s = correct_setup
    before = _condition_count(session, s["project"])

    with pytest.raises(ValueError, match="not found in this project"):
        _correct(session, s["order_1"], foreign_5)

    session.refresh(foreign_5)
    assert foreign_5.is_active is True
    assert _condition_count(session, s["project"]) == before
    assert _live_ids(session, s["project"]) == {s["cert_5"].id, s["other_5"].id}


def test_api_source_from_another_project_is_bad_request(client, auth_header, session, correct_setup, foreign_5):
    """The API answers 400 when the source is not in the project."""
    s = correct_setup

    rv = client.post(
        f"/api/conditions/project/{s['project'].project_id}/document/{s['order_1'].document_id}",
        json={"condition_id": str(foreign_5.id), "condition_number": "5", "condition_type": "AMEND"},
        headers=auth_header,
    )

    assert rv.status_code == HTTPStatus.BAD_REQUEST
    assert "not found in this project" in rv.json["message"]
    assert _live_ids(session, s["project"]) == {s["cert_5"].id, s["other_5"].id}


def test_api_correcting_same_source_twice_is_conflict(client, auth_header, session, correct_setup):
    """Correcting the same source twice is a 409."""
    s = correct_setup
    url = f"/api/conditions/project/{s['project'].project_id}/document/{s['order_1'].document_id}"
    payload = {"condition_id": str(s["cert_5"].id), "condition_number": "5", "condition_type": "AMEND"}

    first = client.post(url, json=payload, headers=auth_header)
    second = client.post(url, json=payload, headers=auth_header)

    assert first.status_code == HTTPStatus.OK
    assert second.status_code == HTTPStatus.CONFLICT
    assert second.json["message"] == ALREADY_CORRECTED
    assert _live_ids(session, s["project"]) == {first.json["condition_id"], s["other_5"].id}


def test_add_new_switches_nothing_off(session, correct_setup):
    """Adding a condition leaves every other condition live, also after renumbering it to 5."""
    s = correct_setup

    new = _add_new(session, s["order_1"], "9", condition_id=str(s["cert_5"].id))

    expected = {new.id, s["cert_5"].id, s["other_5"].id}
    assert _links(new) == (s["order_1"].document_id, None, s["order_1"].document_id, None)
    assert _live_ids(session, s["project"]) == expected

    ConditionService.update_condition({"condition_number": "5"}, new.id, check_condition_exists=True)

    assert new.condition_number == "5"
    assert _live_ids(session, s["project"]) == expected


def test_add_new_duplicate_in_order_refused(session, correct_setup):
    """Two conditions added by one order can't share a number."""
    s = correct_setup
    _add_new(session, s["order_1"], "A9")

    with pytest.raises(ConditionNumberExistsError):
        _add_new(session, s["order_1"], "a9")


def test_project_number_check_applies_to_add_new_only(session, correct_setup):
    """The project-wide check warns for a new condition, not for a correction."""
    s = correct_setup

    with pytest.raises(ConditionNumberExistsInProjectError):
        _add_new(session, s["order_1"], "5", check_condition_over_project=True)

    result = ConditionService.create_condition(
        s["project"].project_id,
        s["order_1"].document_id,
        {"condition_id": s["cert_5"].id, "condition_number": "5", "condition_type": ConditionType.AMEND},
        check_condition_over_project=True,
    )
    updated = ConditionService.update_condition(
        {"condition_number": "5", "condition_name": "Renamed"}, result["condition_id"],
        check_condition_exists=True, check_condition_over_project=True)
    assert updated.condition_name == "Renamed"


def test_correction_does_not_block_number_edits_in_source_document(session, correct_setup):
    """The source document's own duplicate check ignores corrections of its conditions."""
    s = correct_setup
    corrected = _correct(session, s["order_1"], s["cert_5"])

    updated = ConditionService.update_condition(
        {"condition_number": "5", "condition_name": "Renamed"}, s["cert_5"].id, check_condition_exists=True)

    assert updated.condition_name == "Renamed"
    assert corrected.is_active is True


def test_updating_amendment_never_switches_off_correction(session, correct_setup):
    """Editing an amendment's condition switches off the original only, not a correction."""
    s = correct_setup
    amended = _amend(session, s["amendment"], s["cert_5"])
    corrected = _correct(session, s["order_1"], amended)
    # Without the original, the correction is the only non-amendment Condition 5 left.
    session.delete(s["cert_5"])
    session.commit()

    ConditionService.update_condition({"condition_number": "5"}, amended.id)

    assert _live_ids(session, s["project"]) == {corrected.id, s["other_5"].id}


def test_correction_number_locked(session, correct_setup):
    """A correction's number can't change; other edits work."""
    s = correct_setup
    corrected = _correct(session, s["order_1"], s["cert_5"])

    for number in ("6", None):
        with pytest.raises(ValueError, match="number of a corrected condition"):
            ConditionService.update_condition({"condition_number": number}, corrected.id)
    assert corrected.condition_number == "5"

    ConditionService.update_condition({"condition_name": "Name 1"}, corrected.id, check_condition_exists=True)
    assert corrected.condition_name == "Name 1"

    ConditionService.update_condition(
        {"condition_number": "5", "condition_name": "Name 2"}, corrected.id, check_condition_exists=True)
    assert (corrected.condition_number, corrected.condition_name) == ("5", "Name 2")


@pytest.mark.parametrize("path", ["/api/conditions/{id}", "/api/conditions/{id}/edit"])
def test_api_correction_number_locked(client, auth_header, session, correct_setup, path):
    """Both edit endpoints answer 400 when a correction's number is changed."""
    s = correct_setup
    corrected = _correct(session, s["order_1"], s["cert_5"])

    rv = client.patch(path.format(id=corrected.id), json={"condition_number": "6"}, headers=auth_header)

    assert rv.status_code == HTTPStatus.BAD_REQUEST
    session.refresh(corrected)
    assert corrected.condition_number == "5"


def test_new_condition_number_editable(session, correct_setup):
    """The number of a condition the order added can change."""
    s = correct_setup
    new = _add_new(session, s["order_1"], "9")

    ConditionService.update_condition({"condition_number": "10"}, new.id, check_condition_exists=True)

    assert new.condition_number == "10"


def test_delete_corrected_condition_refused(client, auth_header, session, correct_setup):
    """A condition that has been corrected can't be deleted; the API answers 409."""
    s = correct_setup
    _correct(session, s["order_1"], s["cert_5"])

    with pytest.raises(ConditionHasCorrectionError):
        ConditionService.delete_condition(s["cert_5"].id)
    rv = client.delete(f"/api/conditions/{s['cert_5'].id}", headers=auth_header)

    assert rv.status_code == HTTPStatus.CONFLICT
    assert rv.json["message"] == (
        "This condition has been corrected by a Correction Order and can't be deleted.")
    assert session.query(Condition).filter_by(id=s["cert_5"].id).count() == 1


def test_delete_correction_then_source(session, correct_setup):
    """Deleting the correction leaves the source inactive, and the source can then be deleted."""
    s = correct_setup
    source_id = s["cert_5"].id
    corrected_id = _correct(session, s["order_1"], s["cert_5"]).id

    ConditionService.delete_condition(corrected_id)
    assert _live_ids(session, s["project"]) == {s["other_5"].id}

    ConditionService.delete_condition(source_id)
    assert session.query(Condition).filter(Condition.id.in_([source_id, corrected_id])).count() == 0

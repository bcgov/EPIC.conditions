"""Tests for the migration that regroups Red Chris commitments into conditions A-P."""
import importlib.util
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import text

from condition_api.services.condition_service import ConditionService
from condition_api.services.document_service import DocumentService
from condition_api.services.project_service import ProjectService
from tests.utilities.factory_utils import get_seeded_document_category, get_seeded_document_type

MIGRATION_FILE = (
    Path(__file__).resolve().parents[3]
    / "migrations" / "versions" / "b8d4f6a3c0e2_merge_red_chris_lettered_conditions.py"
)


@pytest.fixture(scope="module")
def mig():
    """Load the migration module from its file (migrations are not a package)."""
    spec = importlib.util.spec_from_file_location("merge_lettered_conditions", MIGRATION_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cond(cid, name):
    return {"id": cid, "condition_name": name}


def _sub(sid, identifier=None):
    return {"id": sid, "subcondition_identifier": identifier}


# --- parse_identifier --------------------------------------------------------

@pytest.mark.parametrize("name, expected", [
    ("A1 - Mine Design, Development and Operation", ("A", 1, None, "Mine Design, Development and Operation")),
    ("B10 - Access Road and Powerline Corridor", ("B", 10, None, "Access Road and Powerline Corridor")),
    ("F3-F16 - Water Quality", ("F", 3, 16, "Water Quality")),
    ("M7 - M14 Environmental Management", ("M", 7, 14, "Environmental Management")),
    ("M-15 Environmental Management", ("M", 15, None, "Environmental Management")),
    ("o2 - Permitting", ("O", 2, None, "Permitting")),
])
def test_parse_identifier(mig, name, expected):
    """Every identifier form used in the document is recognized."""
    assert tuple(mig.parse_identifier(name)) == expected


@pytest.mark.parametrize("name", [
    "Compliance Verification and Reporting", "2025 - Annual Plan", "B.C. Hydro", "", None,
])
def test_parse_identifier_ignores_plain_names(mig, name):
    """Names without a letter-number identifier are not part of any group."""
    assert mig.parse_identifier(name) is None


# --- build_merge_plan --------------------------------------------------------

def test_plan_single_sub_is_promoted_multi_is_wrapped(mig):
    """One top-level subcondition becomes the child; several sit under a blank child."""
    conds = [_cond(1, "O1 - Permitting"), _cond(2, "O2 - Permitting")]
    subs = {1: [_sub(10)], 2: [_sub(20), _sub(21, "")]}
    plan = mig.build_merge_plan(conds, subs)
    assert list(plan) == ["O"]
    assert plan["O"].name == "Permitting"
    first, second = plan["O"].children
    assert (first.number, first.source_condition_id, first.promote_sub_id, first.wrap_sub_ids) == (1, 1, 10, None)
    assert (second.number, second.source_condition_id, second.promote_sub_id, second.wrap_sub_ids) == (
        2, 2, None, [20, 21])


def test_plan_condition_without_subs_gets_empty_child(mig):
    """A condition with no subconditions still becomes a (blank) child."""
    plan = mig.build_merge_plan([_cond(1, "I1 - Noise")], {})
    (child,) = plan["I"].children
    assert (child.number, child.promote_sub_id, child.wrap_sub_ids) == (1, None, [])


def test_plan_range_row_expands_labelled_subs(mig):
    """A range row's labelled subconditions each become a child numbered by their digits."""
    conds = [_cond(1, "G1-G2 - Water Quality"), _cond(2, "G3 - Water Quality")]
    subs = {1: [_sub(10, "G1"), _sub(11, "G2")], 2: [_sub(20)]}
    children = mig.build_merge_plan(conds, subs)["G"].children
    assert [(c.number, c.source_condition_id, c.promote_sub_id) for c in children] == [
        (1, 1, 10), (2, 1, 11), (3, 2, 20)]


def test_plan_orders_children_numerically_and_groups_by_letter(mig):
    """A10 comes after A9, and groups come out in letter order."""
    conds = [_cond(3, "B1 - Road"), _cond(1, "A10 - Mine"), _cond(2, "A9 - Mine")]
    plan = mig.build_merge_plan(conds, {1: [_sub(10)], 2: [_sub(20)], 3: [_sub(30)]})
    assert list(plan) == ["A", "B"]
    assert [c.number for c in plan["A"].children] == [9, 10]


def test_plan_names_groups_from_the_document_headings(mig):
    """Group names come from the source document, not the extracted names (G is Water Quantity)."""
    plan = mig.build_merge_plan([_cond(1, "G5 - Water Quality"), _cond(2, "A1 - Something else")],
                                {1: [_sub(10)], 2: [_sub(20)]})
    assert plan["G"].name == "Water Quantity"
    assert plan["A"].name == "Mine Design, Development and Operation"
    assert len(mig.GROUP_NAMES) == 16


def test_plan_rejects_letters_outside_a_to_p(mig):
    """A lettered name outside the 16 groups aborts the merge rather than inventing a group."""
    with pytest.raises(mig.MergeError, match="Q1"):
        mig.build_merge_plan([_cond(1, "Q1 - Quarry")], {1: [_sub(10)]})


def test_plan_rejects_duplicate_numbers(mig):
    """Two conditions claiming the same number in a letter abort the merge."""
    conds = [_cond(1, "A1 - Mine"), _cond(2, "A1 - Mine")]
    with pytest.raises(mig.MergeError, match="A1"):
        mig.build_merge_plan(conds, {1: [_sub(10)], 2: [_sub(20)]})


def test_plan_rejects_range_overlapping_single(mig):
    """A range child that collides with a single condition's number aborts the merge."""
    conds = [_cond(1, "G1-G2 - Water"), _cond(2, "G2 - Water")]
    with pytest.raises(mig.MergeError, match="G2"):
        mig.build_merge_plan(conds, {1: [_sub(10, "G1"), _sub(11, "G2")], 2: [_sub(20)]})


@pytest.mark.parametrize("identifiers", [
    [None, "G2"],          # unlabelled
    ["G1", "H2"],          # wrong letter
    ["G1", "G9"],          # outside the range
])
def test_plan_rejects_bad_range_subs(mig, identifiers):
    """A range row's subconditions must all be labelled within the range."""
    conds = [_cond(1, "G1-G2 - Water")]
    subs = {1: [_sub(10 + i, ident) for i, ident in enumerate(identifiers)]}
    with pytest.raises(mig.MergeError):
        mig.build_merge_plan(conds, subs)


def test_plan_ignores_plain_conditions(mig):
    """Conditions without an identifier are left out of the plan."""
    conds = [_cond(1, "Compliance Verification and Reporting"), _cond(2, "O1 - Permitting")]
    plan = mig.build_merge_plan(conds, {1: [_sub(10)], 2: [_sub(20)]})
    assert list(plan) == ["O"]
    assert [c.source_condition_id for c in plan["O"].children] == [2]


def test_child_identifier_is_letter_and_number(mig):
    """Commitments keep their document identifier: A1, M15."""
    assert mig.child_identifier("A", 1) == "A1"
    assert mig.child_identifier("M", 15) == "M15"


# --- changed_children ---------------------------------------------------------

def test_changed_children_ignores_word_for_word_repeats(mig):
    """An amendment row that repeats a commitment (ids and identifiers aside) is not a change."""
    tree = {1: ("Same text ", [2]), 2: ("Nested", []), 3: ("Same text", [4]), 4: ("Nested", []),
            5: ("Old", []), 6: ("New", [])}
    current = {1: mig.ChildPlan(1, 100, 1, None), 2: mig.ChildPlan(2, 100, 5, None)}
    amended = [mig.ChildPlan(1, 200, 3, None), mig.ChildPlan(2, 200, 6, None), mig.ChildPlan(3, 200, None, [])]
    assert [c.number for c in mig.changed_children(amended, current, tree)] == [2, 3]


def test_changed_children_compares_wrapped_children(mig):
    """A wrapped commitment changes when any of its paragraphs changes."""
    tree = {1: ("a", []), 2: ("b", []), 3: ("a", []), 4: ("b2", [])}
    current = {1: mig.ChildPlan(1, 100, None, [1, 2])}
    assert mig.changed_children([mig.ChildPlan(1, 200, None, [1, 2])], current, tree) == []
    assert len(mig.changed_children([mig.ChildPlan(1, 200, None, [3, 4])], current, tree)) == 1


# --- apply_merge (against the test database) ---------------------------------

DOC = "doc-merge-test"
AMD2 = "amd2-merge-test"
AMD5 = "amd5-merge-test"


def _insert(conn, table, **cols):
    """Insert one row into condition.<table> and return its id."""
    cols.setdefault("created_date", text("now()"))
    names, values, params = [], [], {}
    for key, value in cols.items():
        names.append(key)
        if hasattr(value, "text"):  # a SQL expression such as now()
            values.append(value.text)
        else:
            values.append(f":{key}")
            params[key] = value
    sql = f"INSERT INTO condition.{table} ({', '.join(names)}) VALUES ({', '.join(values)}) RETURNING id"
    return conn.execute(text(sql), params).scalar()


def _condition(conn, name, number, **cols):
    cols = {"project_id": "proj-merge-test", "document_id": DOC, "is_active": True,
            "condition_type": "ADD", "is_approved": True, "is_topic_tags_approved": True,
            "is_condition_attributes_approved": True, **cols}
    return _insert(conn, "conditions", condition_name=name, condition_number=number, **cols)


def _subcondition(conn, condition_id, text_, identifier=None, parent=None, sort_order=1):
    return _insert(conn, "subconditions", condition_id=condition_id, subcondition_text=text_,
                   subcondition_identifier=identifier, parent_subcondition_id=parent,
                   sort_order=sort_order, is_active=True)


def _plan(conn, condition_id, name):
    plan_id = _insert(conn, "management_plans", condition_id=condition_id, name=name, is_approved=True)
    _insert(conn, "condition_attributes", condition_id=condition_id, attribute_key_id=12,
            attribute_value=name, management_plan_id=plan_id)
    return plan_id


@pytest.fixture
def seeded(session):
    """A small copy of the Red Chris shapes, with two amendments entered out of id order.

    Base: O1 (amended), O2 (two paragraphs, one nested), G1-G2 range (amended twice, has a plan),
    C1 (repeated word for word by Amendment #5, has a plan), D1 (condition-level attributes),
    D2 (plan and report), and a plain numbered condition.
    Amendment #2 replaces G2. Amendment #5 rescinds O1, replaces G1 and repeats C1.
    """
    conn = session.connection()
    _insert(conn, "projects", project_id="proj-merge-test", project_name="Merge Test", is_active=True)
    doc_pk = _insert(conn, "documents", document_id=DOC, project_id="proj-merge-test", is_active=True,
                     document_type_id=get_seeded_document_type("Certificate").id,
                     document_category_id=get_seeded_document_category("Certificate and Amendments").id)
    # #5 is inserted first: the replay must follow date_issued, not ids.
    _insert(conn, "amendments", document_id=doc_pk, amended_document_id=AMD5, amendment_name="Amendment #5",
            date_issued=date(2023, 11, 7))
    _insert(conn, "amendments", document_id=doc_pk, amended_document_id=AMD2, amendment_name="Amendment #2",
            date_issued=date(2016, 8, 19))
    ids = {}

    ids["O1"] = _condition(conn, "O1 - Permitting", "161", is_active=False)
    _subcondition(conn, ids["O1"], "Original O1")
    ids["O2"] = _condition(conn, "O2 - Permitting", "162", topic_tags=["Social", "Environment"],
                           subtopic_tags=["Housing"], updated_by="alice")
    first = _subcondition(conn, ids["O2"], "First", sort_order=1)
    _subcondition(conn, ids["O2"], "Nested", parent=first, sort_order=1)
    _subcondition(conn, ids["O2"], "Second", sort_order=2)

    ids["G1-G2"] = _condition(conn, "G1-G2 - Water Quality", "105", is_active=False)
    _subcondition(conn, ids["G1-G2"], "Station", identifier="G1", sort_order=1)
    _subcondition(conn, ids["G1-G2"], "Snow", identifier="G2", sort_order=2)
    _plan(conn, ids["G1-G2"], "Water Plan")

    ids["C1"] = _condition(conn, "C1 - Wildlife & Terrestrial Resources", "28", is_active=False)
    _subcondition(conn, ids["C1"], "Wildlife plan")
    _plan(conn, ids["C1"], "Wildlife Management Plan")

    ids["D1"] = _condition(conn, "D1 - Fisheries", "65", requires_management_plan=True,
                           topic_tags=["Environment"])
    _subcondition(conn, ids["D1"], "Fish map text")
    _insert(conn, "condition_attributes", condition_id=ids["D1"], attribute_key_id=12, attribute_value="Fish Map")
    _insert(conn, "condition_attributes", condition_id=ids["D1"], attribute_key_id=2, attribute_value="true")
    ids["D2"] = _condition(conn, "D2 - Fisheries", "66")
    _subcondition(conn, ids["D2"], "Pond text")
    plan_id = _plan(conn, ids["D2"], "Pond Plan")
    report_id = _insert(conn, "reports", condition_id=ids["D2"], report_type="annual", name="Annual Report")
    _insert(conn, "report_submissions", report_id=report_id, phase="Operations", frequency="Annual",
            report_title="Pond Report", is_approved=True, linked_management_plan_id=plan_id)

    ids["plain"] = _condition(conn, "Compliance Verification and Reporting", "1")
    _subcondition(conn, ids["plain"], "Report yearly")

    ids["G1-G2@2"] = _condition(conn, "G1-G2 - Water Quality", "105", is_active=False,
                                amended_document_id=AMD2, condition_type="AMEND")
    _subcondition(conn, ids["G1-G2@2"], "Station", identifier="G1", sort_order=1)
    _subcondition(conn, ids["G1-G2@2"], "Snow v2", identifier="G2", sort_order=2)

    ids["O1@5"] = _condition(conn, "O1 - Permitting", "161", amended_document_id=AMD5, condition_type="AMEND")
    _subcondition(conn, ids["O1@5"], "Rescinded from Amendment #5.")
    ids["G1@5"] = _condition(conn, "G1 - Water Quality", "105", amended_document_id=AMD5, condition_type="AMEND")
    _subcondition(conn, ids["G1@5"], "Station v5")
    ids["C1@5"] = _condition(conn, "C1 - Wildlife & Terrestrial Resources", "28", amended_document_id=AMD5,
                             condition_type="AMEND")
    _subcondition(conn, ids["C1@5"], "Wildlife plan ")
    _plan(conn, ids["C1@5"], "Wildlife Management Plan")
    ids["amendment_plain"] = _condition(conn, "Consultation", "7", amended_document_id=AMD5)
    _subcondition(conn, ids["amendment_plain"], "Consult")
    return conn, ids


def _rows(conn, sql, **params):
    return [dict(row._mapping) for row in conn.execute(text(sql), params)]


def _versions(conn, letter):
    """Every version the migration made of a group, oldest first."""
    return _rows(conn, "SELECT * FROM condition.conditions WHERE document_id = :doc AND condition_number = :n "
                       "AND created_by = 'migration:b8d4f6a3c0e2' ORDER BY id", doc=DOC, n=letter)


def _version(conn, letter, amended_document_id=None):
    (row,) = [v for v in _versions(conn, letter) if v["amended_document_id"] == amended_document_id]
    return row


def _children(conn, condition_id, parent=None):
    """Subconditions under a condition (top level) or under a subcondition."""
    where = "parent_subcondition_id IS NULL" if parent is None else "parent_subcondition_id = :parent"
    return _rows(conn, f"SELECT id, subcondition_identifier, subcondition_text FROM condition.subconditions "
                       f"WHERE condition_id = :cid AND {where} ORDER BY sort_order, id", cid=condition_id,
                 parent=parent)


def _texts(conn, condition_id):
    return [(r["subcondition_identifier"], r["subcondition_text"]) for r in _children(conn, condition_id)]


def test_base_groups_hold_the_original_commitments(mig, seeded):
    """Each letter gets a base-document group with the original text, identifiers A1, A2 ..."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)
    for letter in ["C", "D", "G", "O"]:
        group = _version(conn, letter)
        assert group["condition_name"] == mig.GROUP_NAMES[letter]
        assert group["condition_type"] == "ADD"
        assert group["condition_text"] is None
    assert _texts(conn, _version(conn, "O")["id"]) == [("O1", "Original O1"), ("O2", "")]
    assert _texts(conn, _version(conn, "G")["id"]) == [("G1", "Station"), ("G2", "Snow")]
    assert _version(conn, "G")["condition_name"] == "Water Quantity"


def test_bullet_dashes_are_blanked_other_labels_kept(mig, seeded):
    """A "-" bullet marker is dropped from copied items; real labels such as "a)" stay."""
    conn, ids = seeded
    first, second = _children(conn, ids["O2"])
    (nested,) = _children(conn, ids["O2"], parent=first["id"])
    conn.execute(text("UPDATE condition.subconditions SET subcondition_identifier = '-' WHERE id = :id"),
                 {"id": nested["id"]})
    conn.execute(text("UPDATE condition.subconditions SET subcondition_identifier = 'a)' WHERE id = :id"),
                 {"id": second["id"]})
    mig.apply_merge(conn, DOC)
    (o2,) = [c for c in _children(conn, _version(conn, "O")["id"]) if c["subcondition_identifier"] == "O2"]
    wrapped_first, wrapped_second = _children(conn, _version(conn, "O")["id"], parent=o2["id"])
    (wrapped_nested,) = _children(conn, _version(conn, "O")["id"], parent=wrapped_first["id"])
    assert (wrapped_nested["subcondition_identifier"], wrapped_nested["subcondition_text"]) == ("", "Nested")
    assert wrapped_second["subcondition_identifier"] == "a)"


def test_amendments_copy_the_whole_group_in_date_order(mig, seeded):
    """#2 then #5: each copies the group as it stands and swaps in only what it changed."""
    conn, _ = seeded
    result = mig.apply_merge(conn, DOC)
    base, amd2, amd5 = _versions(conn, "G")
    assert [v["amended_document_id"] for v in (base, amd2, amd5)] == [None, AMD2, AMD5]
    assert _texts(conn, amd2["id"]) == [("G1", "Station"), ("G2", "Snow v2")]
    assert _texts(conn, amd5["id"]) == [("G1", "Station v5"), ("G2", "Snow v2")]
    assert [v["is_active"] for v in (base, amd2, amd5)] == [False, False, True]
    assert amd5["condition_type"] == "AMEND"
    assert result["G"] == amd5["id"]


def test_rescinded_group_stays_listed(mig, seeded):
    """O's #5 version is the live one: O1 shows the rescinded note, O2 is carried over with its tree."""
    conn, _ = seeded
    result = mig.apply_merge(conn, DOC)
    amd5 = _version(conn, "O", AMD5)
    assert result["O"] == amd5["id"] and amd5["is_active"] is True
    o1, o2 = _children(conn, amd5["id"])
    assert (o1["subcondition_identifier"], o1["subcondition_text"]) == ("O1", "Rescinded from Amendment #5.")
    under = _children(conn, amd5["id"], parent=o2["id"])
    assert [row["subcondition_text"] for row in under] == ["First", "Second"]
    assert [row["subcondition_text"] for row in _children(conn, amd5["id"], parent=under[0]["id"])] == ["Nested"]


def test_word_for_word_repeat_is_not_an_amendment(mig, seeded):
    """C1 in #5 repeats the original: C keeps only its base version, which stays live."""
    conn, ids = seeded
    result = mig.apply_merge(conn, DOC)
    (base,) = _versions(conn, "C")
    assert base["amended_document_id"] is None and base["is_active"] is True
    assert result["C"] == base["id"]
    assert not _rows(conn, "SELECT id FROM condition.conditions WHERE id = :id", id=ids["C1@5"])


def test_groups_and_copied_items_need_confirming(mig, seeded):
    """Every group version and every copied plan or submission starts unconfirmed."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)
    made = _rows(conn, "SELECT is_approved, is_topic_tags_approved, is_condition_attributes_approved "
                       "FROM condition.conditions WHERE created_by = 'migration:b8d4f6a3c0e2'")
    assert made and all(not any(row.values()) for row in made)
    plans = _rows(conn, "SELECT is_approved FROM condition.management_plans WHERE created_by = :m", m=mig.MARKER)
    submissions = _rows(conn, "SELECT is_approved FROM condition.report_submissions WHERE created_by = :m",
                        m=mig.MARKER)
    assert plans and not any(p["is_approved"] for p in plans)
    assert submissions and not any(s["is_approved"] for s in submissions)


def test_plans_and_attributes_copied(mig, seeded):
    """D gets D2's plan (with attributes) and report; D1's condition-level attributes are not carried."""
    conn, _ = seeded
    group_id = mig.apply_merge(conn, DOC)["D"]
    plans = _rows(conn, "SELECT id, name FROM condition.management_plans WHERE condition_id = :cid ORDER BY name",
                  cid=group_id)
    assert [p["name"] for p in plans] == ["Pond Plan"]
    attrs = {
        p["name"]: sorted((a["attribute_key_id"], a["attribute_value"]) for a in _rows(
            conn, "SELECT attribute_key_id, attribute_value FROM condition.condition_attributes "
                  "WHERE condition_id = :cid AND management_plan_id = :pid", cid=group_id, pid=p["id"]))
        for p in plans
    }
    assert attrs == {"Pond Plan": [(12, "Pond Plan")]}
    loose = _rows(conn, "SELECT count(*) AS n FROM condition.condition_attributes "
                        "WHERE condition_id = :cid AND management_plan_id IS NULL", cid=group_id)
    assert loose == [{"n": 0}]
    reports = _rows(conn, "SELECT report_type, name FROM condition.reports WHERE condition_id = :cid", cid=group_id)
    assert reports == [{"report_type": "annual", "name": "Annual Report"}]


def test_plans_on_amended_groups_start_on_the_original(mig, seeded):
    """G1-G2's plan is on the base G and carried, once, through each amendment's copy."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)
    for version in _versions(conn, "G"):
        names = [p["name"] for p in _rows(conn, "SELECT name FROM condition.management_plans "
                                                "WHERE condition_id = :cid", cid=version["id"])]
        assert names == ["Water Plan"]
    (c_base,) = _versions(conn, "C")
    assert [p["name"] for p in _rows(conn, "SELECT name FROM condition.management_plans WHERE condition_id = :cid",
                                     cid=c_base["id"])] == ["Wildlife Management Plan"]


def test_plans_on_changed_amendment_rows_are_copied(mig, seeded):
    """A plan entered on an amendment's changed commitment moves to that amendment's group version."""
    conn, ids = seeded
    _plan(conn, ids["G1@5"], "Station Plan")
    mig.apply_merge(conn, DOC)
    plans = _rows(conn, "SELECT name FROM condition.management_plans WHERE condition_id = :id ORDER BY name",
                  id=_version(conn, "G", AMD5)["id"])
    assert [p["name"] for p in plans] == ["Station Plan", "Water Plan"]


def _names(conn, table, condition_id):
    return sorted(r["name"] for r in _rows(conn, f"SELECT name FROM condition.{table} WHERE condition_id = :id",
                                           id=condition_id))


def test_amend_copies_of_carried_records_are_not_doubled(mig, seeded):
    """The app's amend flow copies the live row's plans, IEM terms and reports onto the amendment row; carry them once.

    #2 copies the base G1-G2's plan, IEM terms and report and adds its own Snow Report; #5's G1 row copies
    all of #2's, Snow Report included.
    """
    conn, ids = seeded
    _insert(conn, "reports", condition_id=ids["G1-G2"], report_type="annual", name="Water Report")
    _insert(conn, "iem_terms", condition_id=ids["G1-G2"], name="Water IEM", is_approved=True)
    for row in ["G1-G2@2", "G1@5"]:
        copied_plan = _plan(conn, ids[row], "Water Plan")
        _insert(conn, "reports", condition_id=ids[row], report_type="annual", name="Water Report")
        _insert(conn, "iem_terms", condition_id=ids[row], name="Water IEM", is_approved=True)
        snow = _insert(conn, "reports", condition_id=ids[row], report_type="annual", name="Snow Report")
        _insert(conn, "report_submissions", report_id=snow, phase="Operations", frequency="Annual",
                report_title="Snow", linked_management_plan_id=copied_plan)
    mig.apply_merge(conn, DOC)
    for version in _versions(conn, "G"):
        assert _names(conn, "management_plans", version["id"]) == ["Water Plan"]
        assert _names(conn, "iem_terms", version["id"]) == ["Water IEM"]
        expected = ["Water Report"] if version["amended_document_id"] is None else ["Snow Report", "Water Report"]
        assert _names(conn, "reports", version["id"]) == expected
    for amendment in [AMD2, AMD5]:
        version = _version(conn, "G", amendment)
        (link,) = _rows(conn, "SELECT s.linked_management_plan_id AS plan FROM condition.report_submissions s "
                              "JOIN condition.reports r ON r.id = s.report_id WHERE r.condition_id = :id",
                        id=version["id"])
        (plan,) = _rows(conn, "SELECT id FROM condition.management_plans WHERE condition_id = :id", id=version["id"])
        assert link["plan"] == plan["id"]


def test_amendment_edits_to_copied_records_win(mig, seeded):
    """What staff changed on the amendment's copy of a plan or report is what the amended group version has."""
    conn, ids = seeded
    base_report = _insert(conn, "reports", condition_id=ids["G1-G2"], report_type="annual", name="Water Report")
    _insert(conn, "report_submissions", report_id=base_report, phase="Operations", frequency="Annual",
            report_title="Water")
    plan = _plan(conn, ids["G1-G2@2"], "Water Plan")
    conn.execute(text("UPDATE condition.condition_attributes SET attribute_value = 'Water Plan v2' "
                      "WHERE management_plan_id = :id"), {"id": plan})
    report = _insert(conn, "reports", condition_id=ids["G1-G2@2"], report_type="annual", name="Water Report")
    _insert(conn, "report_submissions", report_id=report, phase="Operations", frequency="Quarterly",
            report_title="Water")
    mig.apply_merge(conn, DOC)

    def values(version):
        attrs = _rows(conn, "SELECT a.attribute_value AS v FROM condition.condition_attributes a "
                            "JOIN condition.management_plans p ON p.id = a.management_plan_id "
                            "WHERE p.condition_id = :id", id=version["id"])
        subs = _rows(conn, "SELECT s.frequency AS f FROM condition.report_submissions s "
                           "JOIN condition.reports r ON r.id = s.report_id WHERE r.condition_id = :id",
                     id=version["id"])
        return [a["v"] for a in attrs], [s["f"] for s in subs]

    assert values(_version(conn, "G")) == (["Water Plan"], ["Annual"])
    assert values(_version(conn, "G", AMD2)) == (["Water Plan v2"], ["Quarterly"])
    assert values(_version(conn, "G", AMD5)) == (["Water Plan v2"], ["Quarterly"])


def test_same_named_plans_of_other_commitments_stay_separate(mig, seeded):
    """C1 and C2 each have a Wildlife Management Plan; amending C2 replaces only C2's."""
    conn, ids = seeded
    (c1_plan,) = _rows(conn, "SELECT id FROM condition.management_plans WHERE condition_id = :id", id=ids["C1"])
    _insert(conn, "condition_attributes", condition_id=ids["C1"], attribute_key_id=7, attribute_value="c1",
            management_plan_id=c1_plan["id"])
    ids["C2"] = _condition(conn, "C2 - Wildlife & Terrestrial Resources", "29")
    _subcondition(conn, ids["C2"], "Second wildlife plan")
    _plan(conn, ids["C2"], "Wildlife Management Plan")
    ids["C2@5"] = _condition(conn, "C2 - Wildlife & Terrestrial Resources", "29", amended_document_id=AMD5,
                             condition_type="AMEND")
    _subcondition(conn, ids["C2@5"], "Second wildlife plan v5")
    c2_copy = _plan(conn, ids["C2@5"], "Wildlife Management Plan")
    _insert(conn, "condition_attributes", condition_id=ids["C2@5"], attribute_key_id=7, attribute_value="v5",
            management_plan_id=c2_copy)
    mig.apply_merge(conn, DOC)
    version = _version(conn, "C", AMD5)
    assert _names(conn, "management_plans", version["id"]) == ["Wildlife Management Plan"] * 2
    tags = _rows(conn, "SELECT a.attribute_value AS v FROM condition.management_plans p "
                       "JOIN condition.condition_attributes a ON a.management_plan_id = p.id "
                       "WHERE p.condition_id = :id AND a.attribute_key_id = 7 ORDER BY a.attribute_value",
                 id=version["id"])
    assert [t["v"] for t in tags] == ["c1", "v5"]


def test_carried_reports_link_to_the_amended_plan(mig, seeded):
    """A report the amendment did not copy keeps its link, now to the amendment's version of the plan."""
    conn, ids = seeded
    (base_plan,) = _rows(conn, "SELECT id FROM condition.management_plans WHERE condition_id = :id", id=ids["G1-G2"])
    report = _insert(conn, "reports", condition_id=ids["G1-G2"], report_type="annual", name="Water Report")
    _insert(conn, "report_submissions", report_id=report, phase="Operations", frequency="Annual",
            report_title="Water", linked_management_plan_id=base_plan["id"])
    _plan(conn, ids["G1-G2@2"], "Water Plan")
    mig.apply_merge(conn, DOC)
    for amendment in [None, AMD2, AMD5]:
        version = _version(conn, "G", amendment)
        (link,) = _rows(conn, "SELECT s.linked_management_plan_id AS plan FROM condition.report_submissions s "
                              "JOIN condition.reports r ON r.id = s.report_id WHERE r.condition_id = :id",
                        id=version["id"])
        (plan,) = _rows(conn, "SELECT id FROM condition.management_plans WHERE condition_id = :id", id=version["id"])
        assert link["plan"] == plan["id"]


def test_each_copy_replaces_one_carried_record(mig, seeded):
    """Two unnamed reports of the same type on a row, both copied by the amendment: both are replaced."""
    conn, ids = seeded
    for row, frequency in [("G1-G2", "Annual"), ("G1-G2@2", "Quarterly")]:
        for _ in range(2):
            report = _insert(conn, "reports", condition_id=ids[row], report_type="annual")
            _insert(conn, "report_submissions", report_id=report, phase="Operations", frequency=frequency,
                    report_title="Water")
    mig.apply_merge(conn, DOC)
    subs = _rows(conn, "SELECT s.frequency AS f FROM condition.report_submissions s JOIN condition.reports r "
                       "ON r.id = s.report_id WHERE r.condition_id = :id", id=_version(conn, "G", AMD2)["id"])
    assert [s["f"] for s in subs] == ["Quarterly", "Quarterly"]


def test_amended_versions_dated_from_their_changes(mig, seeded):
    """A group version starts when its amendment's changes do; the version before it ends then."""
    conn, _ = seeded
    conn.execute(text("UPDATE condition.conditions SET effective_from = CASE amended_document_id "
                      "WHEN :amd2 THEN timestamp '2016-08-19' WHEN :amd5 THEN timestamp '2023-11-07' "
                      "ELSE timestamp '2012-01-01' END WHERE document_id = :doc"),
                 {"amd2": AMD2, "amd5": AMD5, "doc": DOC})
    mig.apply_merge(conn, DOC)
    dates = [(str(v["effective_from"])[:10], str(v["effective_to"])[:10] if v["effective_to"] else None)
             for v in _versions(conn, "G")]
    assert dates == [("2012-01-01", "2016-08-19"), ("2016-08-19", "2023-11-07"), ("2023-11-07", None)]


def test_amended_version_keeps_flags_of_carried_plans(mig, seeded):
    """A plan carried over from the previous version keeps its requires_management_plan flag."""
    conn, ids = seeded
    conn.execute(text("UPDATE condition.conditions SET requires_management_plan = true WHERE id = :id"),
                 {"id": ids["G1-G2"]})
    mig.apply_merge(conn, DOC)
    assert [v["requires_management_plan"] for v in _versions(conn, "G")] == [True, True, True]


def test_amended_version_without_dates_does_not_close_at_its_start(mig, seeded):
    """Undated amendment rows leave the new version undated; the previous one ends at the migration."""
    conn, _ = seeded
    conn.execute(text("UPDATE condition.conditions SET effective_from = CASE WHEN amended_document_id IS NULL "
                      "THEN timestamp '2012-01-01' END WHERE document_id = :doc"), {"doc": DOC})
    mig.apply_merge(conn, DOC)
    base, amd2, amd5 = _versions(conn, "G")
    assert str(base["effective_from"])[:10] == "2012-01-01"
    assert base["effective_to"] > base["effective_from"]
    assert amd2["effective_from"] is None and amd5["effective_from"] is None


def test_report_submissions_copied_with_plan_link(mig, seeded):
    """A copied report keeps its submissions, linked to the group's copy of the plan."""
    conn, _ = seeded
    group_id = mig.apply_merge(conn, DOC)["D"]
    (submission,) = _rows(
        conn,
        "SELECT rs.phase, rs.frequency, rs.report_title, mp.condition_id AS plan_condition, "
        "mp.name AS plan_name FROM condition.report_submissions rs "
        "JOIN condition.reports r ON r.id = rs.report_id "
        "LEFT JOIN condition.management_plans mp ON mp.id = rs.linked_management_plan_id "
        "WHERE r.condition_id = :cid", cid=group_id)
    assert submission == {"phase": "Operations", "frequency": "Annual", "report_title": "Pond Report",
                          "plan_condition": group_id, "plan_name": "Pond Plan"}


def test_tags_and_flags_merged(mig, seeded):
    """Tags are the ordered union of the group's commitments; requirement flags OR together."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)
    o_group = _version(conn, "O")
    assert o_group["topic_tags"] == ["Social", "Environment"]
    assert o_group["subtopic_tags"] == ["Housing"]
    assert _version(conn, "D")["requires_management_plan"] is True


def test_old_rows_archived_and_deleted(mig, seeded):
    """Every old lettered row, in the document and its amendments, moves to the archive with what hangs off it."""
    conn, ids = seeded
    mig.apply_merge(conn, DOC)
    old = [ids[k] for k in ["O1", "O2", "G1-G2", "C1", "D1", "D2", "G1-G2@2", "O1@5", "G1@5", "C1@5"]]
    assert not _rows(conn, "SELECT id FROM condition.conditions WHERE id IN :ids", ids=tuple(old))
    assert not _rows(conn, "SELECT id FROM condition.subconditions WHERE condition_id IN :ids", ids=tuple(old))
    archived = _rows(conn, f"SELECT table_name, row FROM {mig.ARCHIVE_TABLE}")
    assert sorted(r["row"]["id"] for r in archived if r["table_name"] == "conditions") == sorted(old)
    (o2,) = [r["row"] for r in archived if r["table_name"] == "conditions" and r["row"]["id"] == ids["O2"]]
    assert o2["updated_by"] == "alice" and o2["topic_tags"] == ["Social", "Environment"]
    assert len([r for r in archived if r["table_name"] == "subconditions"
                and r["row"]["condition_id"] == ids["O2"]]) == 3
    assert {r["table_name"] for r in archived} == {"conditions", "subconditions", "management_plans",
                                                   "condition_attributes", "reports", "report_submissions"}


def test_aborts_when_another_row_uses_an_old_plan(mig, seeded):
    """Deleting would cascade into rows outside the old conditions, so the merge refuses and adds nothing."""
    conn, ids = seeded
    (plan,) = _rows(conn, "SELECT id FROM condition.management_plans WHERE condition_id = :id", id=ids["D2"])
    _insert(conn, "condition_attributes", condition_id=ids["plain"], attribute_key_id=12,
            attribute_value="Pond Plan", management_plan_id=plan["id"])
    with pytest.raises(mig.MergeError, match="use their plans"):
        mig.apply_merge(conn, DOC)
    assert not _versions(conn, "D")


def test_aborts_when_another_rows_report_links_an_old_plan(mig, seeded):
    """A report outside the old conditions linked to one of their plans would lose the link, so the merge refuses."""
    conn, ids = seeded
    (plan,) = _rows(conn, "SELECT id FROM condition.management_plans WHERE condition_id = :id", id=ids["D2"])
    report = _insert(conn, "reports", condition_id=ids["plain"], report_type="annual", name="Plain Report")
    _insert(conn, "report_submissions", report_id=report, phase="Operations", frequency="Annual",
            report_title="Plain", linked_management_plan_id=plan["id"])
    with pytest.raises(mig.MergeError, match="use their plans"):
        mig.apply_merge(conn, DOC)
    assert not _versions(conn, "D")


def test_plain_conditions_untouched(mig, seeded):
    """Conditions with whole numbers stay as they were, in the document and in amendments."""
    conn, ids = seeded
    mig.apply_merge(conn, DOC)
    for key in ["plain", "amendment_plain"]:
        (row,) = _rows(conn, "SELECT is_active, updated_by FROM condition.conditions WHERE id = :id", id=ids[key])
        assert row == {"is_active": True, "updated_by": None}


def test_noop_for_missing_document(mig, seeded):
    """A database without the document is left alone."""
    conn, _ = seeded
    assert mig.apply_merge(conn, "no-such-document") == {}


def test_condition_in_unknown_amendment_aborts(mig, seeded):
    """A lettered row in an amendment the document does not list is not merged silently."""
    conn, ids = seeded
    other_pk = _insert(conn, "documents", document_id="doc-other-test", project_id="proj-merge-test",
                       is_active=True, document_type_id=get_seeded_document_type("Certificate").id,
                       document_category_id=get_seeded_document_category("Certificate and Amendments").id)
    _insert(conn, "amendments", document_id=other_pk, amended_document_id="elsewhere", amendment_name="Other")
    conn.execute(text("UPDATE condition.conditions SET amended_document_id = 'elsewhere' WHERE id = :id"),
                 {"id": ids["G1@5"]})
    with pytest.raises(mig.MergeError, match="elsewhere"):
        mig.apply_merge(conn, DOC)


# --- old rows no longer seen by the app ----------------------------------------

def test_document_and_amendment_pages_list_groups(mig, seeded):
    """The document page lists the base groups; each amendment page the groups it amended."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)

    def numbers(document_id):
        page = ConditionService.get_all_conditions("proj-merge-test", document_id)
        return sorted(c["condition_number"] for c in page["conditions"])

    assert numbers(DOC) == ["1", "C", "D", "G", "O"]
    assert numbers(AMD2) == ["G"]
    assert numbers(AMD5) == ["7", "G", "O"]


def test_consolidated_view_shows_live_groups(mig, seeded):
    """Staff see each group once, at its latest version; the public view waits until a group is confirmed."""
    conn, _ = seeded
    result = mig.apply_merge(conn, DOC)
    public = ConditionService.get_consolidated_conditions(
        "proj-merge-test", all_conditions=True, user_is_internal=False)
    assert sorted(c["condition_number"] for c in public["conditions"]) == ["1", "7"]
    consolidated = ConditionService.get_consolidated_conditions(
        "proj-merge-test", all_conditions=True, user_is_internal=True)
    by_number = {}
    for condition in consolidated["conditions"]:
        by_number.setdefault(condition["condition_number"], []).append(condition)
    for letter in ["C", "D", "G", "O"]:
        assert len(by_number[letter]) == 1
    assert not {"161", "162", "105", "28", "65", "66"} & set(by_number)
    assert result["G"] == _version(conn, "G", AMD5)["id"]


def test_old_number_is_free_again(mig, seeded):
    """A number that only an old row used is free again in the base document."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)
    probe = ConditionService._check_duplicate_condition_number  # pylint: disable=protected-access
    probe(type("C", (), {"document_id": DOC, "amended_document_id": None})(), -1, "162")
    with pytest.raises(Exception, match="already exists"):
        probe(type("C", (), {"document_id": DOC, "amended_document_id": None})(), -1, "O")


def test_old_number_does_not_conflict_in_project(mig, seeded):
    """The project-wide number check no longer sees the old rows."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)
    probe = ConditionService._check_condition_conflict_in_project  # pylint: disable=protected-access
    new = type("C", (), {"project_id": "proj-merge-test", "amended_document_id": None})()
    probe(new, "162")
    with pytest.raises(Exception, match="already exists"):
        probe(new, "O")


def test_amending_a_reused_number_switches_off_the_live_row(mig, seeded, session):
    """Amending a number an old row used switches off the live condition that now has it."""
    conn, ids = seeded
    mig.apply_merge(conn, DOC)
    live = _condition(conn, "Re-entered condition", "162")
    probe = ConditionService._deactivate_existing_condition  # pylint: disable=protected-access
    probe(type("C", (), {"document_id": DOC})(), "162")
    session.flush()
    assert _rows(conn, "SELECT is_active FROM condition.conditions WHERE id = :id", id=live)[0]["is_active"] is False


def test_document_page_ignores_old_amendment_rows(mig, seeded):
    """A base condition sharing a number with old lettered amendment rows is not shown as amended."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)
    _condition(conn, "Unamended condition", "105")
    page = ConditionService.get_all_conditions("proj-merge-test", DOC)
    (row,) = [c for c in page["conditions"] if c["condition_number"] == "105"]
    assert row["amendment_names"] is None


def test_status_rollups_ignore_old_rows(mig, seeded):
    """Old rows that were never confirmed do not hold back the document or project badge."""
    conn, ids = seeded
    conn.execute(text("UPDATE condition.conditions SET is_approved = false WHERE id IN :ids"),
                 {"ids": (ids["O2"], ids["C1@5"])})
    mig.apply_merge(conn, DOC)
    conn.execute(text("UPDATE condition.conditions SET is_approved = true, is_topic_tags_approved = true, "
                      "is_condition_attributes_approved = true "
                      "WHERE document_id = :doc"), {"doc": DOC})
    category_id = get_seeded_document_category("Certificate and Amendments").id
    statuses = {d["document_id"]: d["status"] for d in
                DocumentService.get_all_documents_by_category("proj-merge-test", category_id)["documents"]}
    assert statuses[DOC] == 1
    assert statuses[AMD5] == 1
    assert ProjectService.check_project_conditions("proj-merge-test", category_id) == 1


def test_data_entry_rollups_ignore_old_rows(mig, seeded):
    """An old row with an unfilled plan does not mark the badges "Data Entry Required"."""
    conn, ids = seeded
    conn.execute(text("UPDATE condition.conditions SET requires_management_plan = true WHERE id = :id"),
                 {"id": ids["C1@5"]})
    _insert(conn, "management_plans", condition_id=ids["C1@5"], name="Empty Plan", is_approved=False)
    mig.apply_merge(conn, DOC)
    conn.execute(text("UPDATE condition.conditions SET is_approved = true, is_topic_tags_approved = true, "
                      "is_condition_attributes_approved = true "
                      "WHERE document_id = :doc"), {"doc": DOC})
    category_id = get_seeded_document_category("Certificate and Amendments").id
    statuses = {d["document_id"]: d["status"] for d in
                DocumentService.get_all_documents_by_category("proj-merge-test", category_id)["documents"]}
    assert statuses[AMD5] == 1
    assert ProjectService.check_project_conditions("proj-merge-test", category_id) == 1


def test_approved_projects_ignore_old_rows(mig, seeded):
    """Old approved rows do not list the project as approved once they are archived."""
    conn, ids = seeded
    mig.apply_merge(conn, DOC)
    conn.execute(text("UPDATE condition.conditions SET is_approved = false WHERE id IN :ids"),
                 {"ids": (ids["plain"], ids["amendment_plain"])})
    listed = {p.project_id for p in ProjectService.get_projects_with_approved_conditions()}
    assert "proj-merge-test" not in listed


# --- idempotence and downgrade -------------------------------------------------

def _snapshot(conn, mig):
    """Every row, column for column, of every table the merge archives or copies into."""
    return {
        table: [r["row"] for r in _rows(conn, f"SELECT to_jsonb(t)::text AS row FROM condition.{table} t ORDER BY id")]
        for table in mig.ARCHIVED_TABLES
    }


def test_upgrade_twice_is_noop(mig, seeded):
    """A second run finds its own groups and changes nothing."""
    conn, _ = seeded
    mig.apply_merge(conn, DOC)
    before = _snapshot(conn, mig)
    assert mig.apply_merge(conn, DOC) == {}
    assert _snapshot(conn, mig) == before


def test_downgrade_restores_state(mig, seeded):
    """Revert removes everything the merge created and puts every archived row back exactly, ids included."""
    conn, _ = seeded
    before = _snapshot(conn, mig)
    mig.apply_merge(conn, DOC)
    mig.revert_merge(conn, DOC)
    assert _snapshot(conn, mig) == before
    assert _rows(conn, "SELECT to_regclass(:t) AS t", t=mig.ARCHIVE_TABLE) == [{"t": None}]


def test_revert_without_merge_is_noop(mig, seeded):
    """Downgrading a database the merge never touched changes nothing."""
    conn, _ = seeded
    before = _snapshot(conn, mig)
    mig.revert_merge(conn, DOC)
    assert _snapshot(conn, mig) == before


def test_downgrade_survives_edits_to_groups(mig, seeded):
    """Groups confirmed and given a new plan after the merge are still removed, and the old rows come back."""
    conn, _ = seeded
    before = _snapshot(conn, mig)
    mig.apply_merge(conn, DOC)
    group = _version(conn, "D")["id"]
    conn.execute(text("UPDATE condition.conditions SET updated_by = 'bob', is_approved = true WHERE id = :id"),
                 {"id": group})
    _plan(conn, group, "Plan added by staff")
    mig.revert_merge(conn, DOC)
    assert _snapshot(conn, mig) == before

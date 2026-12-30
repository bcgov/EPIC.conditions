"""Tests for the consolidated conditions PDF template.

The template is rendered by the external DocGen service (Jinja2). These tests
render the source copy locally so nesting regressions are caught before the
template is re-registered in DocGen.
"""

import os
import re

from jinja2 import Environment, FileSystemLoader, select_autoescape

import condition_api
from condition_api.services.docgen_service import TEMPLATE_KEY


TEMPLATE_DIR = os.path.join(os.path.dirname(condition_api.__file__), "templates")
# The deploy_templates workflow registers each file under its upper-cased name, so the
# file must be named after the key the API renders.
TEMPLATE_NAME = f"{TEMPLATE_KEY.lower()}.html"


def _render(conditions, amendment_list=""):
    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(["html"]),
    )
    return env.get_template(TEMPLATE_NAME).render(
        project_name="Test Project",
        generated_on="Tuesday, December 15, 2026",
        total_conditions=len(conditions),
        amendment_list=amendment_list,
        all_approved=True,
        logo_url="",
        conditions=conditions,
    )


def _sub(identifier, text, sort_order, children=None):
    return {
        "subcondition_identifier": identifier,
        "subcondition_text": text,
        "sort_order": sort_order,
        "subconditions": children or [],
    }


def _condition(subconditions):
    return {
        "condition_number": 1,
        "condition_name": "Nested Condition",
        "condition_text": None,
        "amendment_names": None,
        "year_issued": 2024,
        "source_document": "Certificate",
        "subconditions": subconditions,
    }


def test_renders_subconditions_at_every_nesting_level():
    """Requirements nested deeper than two levels all appear in the output."""
    tree = [
        _sub("1.1", "LEVEL-ONE", 1, [
            _sub("a)", "LEVEL-TWO", 1, [
                _sub("i.", "LEVEL-THREE", 1, [
                    _sub("A.", "LEVEL-FOUR", 1, [
                        _sub("I.", "LEVEL-FIVE", 1),
                    ]),
                ]),
            ]),
        ]),
    ]

    html = _render([_condition(tree)])

    for text in ("LEVEL-ONE", "LEVEL-TWO", "LEVEL-THREE", "LEVEL-FOUR", "LEVEL-FIVE"):
        assert text in html, f"{text} missing from rendered PDF HTML"
    for identifier in ("i.", "A.", "I."):
        assert f">{identifier}<" in html


def test_renders_subconditions_in_sort_order_depth_first():
    """Each level is sorted by sort_order and children follow their parent."""
    tree = [
        _sub("1.2", "SECOND-TOP", 2),
        _sub("1.1", "FIRST-TOP", 1, [
            _sub("b)", "FIRST-TOP-B", 2),
            _sub("a)", "FIRST-TOP-A", 1, [
                _sub("ii.", "FIRST-TOP-A-II", 2),
                _sub("i.", "FIRST-TOP-A-I", 1),
            ]),
        ]),
    ]

    html = _render([_condition(tree)])

    expected = [
        "FIRST-TOP",
        "FIRST-TOP-A",
        "FIRST-TOP-A-I",
        "FIRST-TOP-A-II",
        "FIRST-TOP-B",
        "SECOND-TOP",
    ]
    found = re.findall(r"\b(?:FIRST|SECOND)-TOP(?:-[AB])?(?:-II?)?\b", html)
    assert found == expected


def test_nested_levels_are_indented_inside_their_parent():
    """Deeper levels sit inside a nested container so they render indented."""
    tree = [
        _sub("1.1", "LEVEL-ONE", 1, [
            _sub("a)", "LEVEL-TWO", 1, [
                _sub("i.", "LEVEL-THREE", 1),
            ]),
        ]),
    ]

    html = _render([_condition(tree)])

    # One nested container per parent that has children (level 1 and level 2).
    assert html.count('class="nested-subconditions"') == 2


def _text(html):
    """Return the visible text with tags removed and whitespace collapsed."""
    return " ".join(re.sub(r"<[^>]+>", " ", html).replace("&nbsp;", " ").split())


def test_corrected_condition_shows_the_order_after_the_label():
    """A changed condition names its amendment or Correction Order; its source is unchanged."""
    condition = {**_condition([]), "amendment_names": "Correction Order 1"}

    text = _text(_render([condition]))

    assert "Amended/Corrected Version: Correction Order 1" in text
    assert "Source Document: Certificate" in text


def test_new_condition_from_an_order_has_no_changed_label():
    """A condition the order added shows the order as its source and nothing as changed."""
    condition = {**_condition([]), "source_document": "Correction Order 1"}

    text = _text(_render([condition]))

    assert "Source Document: Correction Order 1" in text
    assert "Corrected Version" not in text


def test_lists_amendments_and_orders_under_one_label():
    """The list at the top covers both, and is left out when the project has neither."""
    text = _text(_render([], amendment_list="Amendment 1, Correction Order 1"))

    assert "Included Amendments/Orders: Amendment 1, Correction Order 1" in text
    assert "Included Amendments" not in _text(_render([]))

"""Tests for the downgrade guards of the Correction Order migration."""
import importlib.util
import uuid
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from condition_api.models.condition import Condition
from tests.utilities.factory_utils import (
    factory_correction_order_model, factory_project_model, get_seeded_document_type)

MIGRATION_FILE = (
    Path(__file__).resolve().parents[3] / "migrations" / "versions" / "c4d8e2f6a1b3_add_correction_orders.py"
)


@pytest.fixture
def mig(session, monkeypatch):
    """The migration module, bound to the test's transaction, with every schema change mocked."""
    spec = importlib.util.spec_from_file_location("add_correction_orders", MIGRATION_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    op = MagicMock()
    op.get_bind.return_value = session.connection()
    monkeypatch.setattr(module, "op", op)
    return module


def _assert_schema_untouched(op):
    assert [call[0] for call in op.method_calls] == ["get_bind"]


def test_downgrade_refused_while_orders_exist(session, mig):  # pylint: disable=unused-argument
    """A Correction Order document blocks the downgrade."""
    factory_correction_order_model(factory_project_model(project_id=str(uuid.uuid4())).project_id)

    with pytest.raises(RuntimeError, match="1 Correction Order document"):
        mig.downgrade()

    _assert_schema_untouched(mig.op)


def test_downgrade_refused_while_conditions_are_linked(session, mig):
    """A condition linked to an order blocks the downgrade."""
    project = factory_project_model(project_id=str(uuid.uuid4()))
    order = factory_correction_order_model(project.project_id)
    session.add(Condition(
        project_id=project.project_id, document_id=order.document_id, correction_order_id=order.document_id))
    order.document_type_id = get_seeded_document_type("Other Order").id
    session.commit()

    with pytest.raises(RuntimeError, match="1 condition"):
        mig.downgrade()

    _assert_schema_untouched(mig.op)


def test_downgrade_runs_without_orders_or_links(mig):
    """With neither, the columns are dropped."""
    mig.downgrade()

    dropped = {call.args[1] for call in mig.op.drop_column.call_args_list}
    assert dropped == {"correction_order_id", "source_condition_id"}

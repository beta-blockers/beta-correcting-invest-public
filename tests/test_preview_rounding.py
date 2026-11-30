from datetime import timedelta
from pathlib import Path

import pytest

from conftest import AT
from public_pilot.common import digest, iso
from public_pilot.planning import Limits, build_plan
from public_pilot.state import Store
from support import call, read, write


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize(("positions", "cash"), [({}, "1000"), ({"DEMOA": "1"}, "900")])
def test_preview_refuses_a_fully_rounded_portfolio(tmp_path, capsys, positions, cash):
    state = tmp_path / "state"
    args = ["--state", state, "--trust", EXAMPLES / "trust.json"]
    code, _ = call(capsys, args + ["install", EXAMPLES / "demo.snapshot.json"])
    assert code == 0
    account = read(EXAMPLES / "account.json")
    account.update(positions=positions, cash=cash)
    preview = args + ["preview", "synthetic-example", "--offline", write(tmp_path / "account.json", account)]
    code, refusal = call(capsys, preview + ["--allocation", "100"])
    assert code == 2 and refusal["status"] == "refused"
    assert "positive target weights (2) round to zero whole shares" in refusal["reason"]
    assert "USD 100" in refusal["reason"] and "--allocation" in refusal["reason"]
    store = Store(state)
    try:
        assert store.db.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0
    finally:
        store.close()

    code, partial = call(capsys, preview + ["--allocation", "200"])
    assert code == 0 and partial["orders_submitted"] == 0
    assert partial["plan"]["desired_positions"] == {"DEMOA": 0, "DEMOB": 1}


def test_cash_only_and_already_balanced_targets_are_valid_no_ops(payload, snapshot):
    snapshot["positions"] = {"DEMOA": "3", "DEMOB": "3"}
    assert build_plan(payload, snapshot, Limits(), AT)["orders"] == []
    snapshot["positions"] = {}
    payload["targets"] = {"DEMOA": "0", "DEMOB": "0"}
    assert build_plan(payload, snapshot, Limits(), AT)["orders"] == []


def test_intentional_exit_can_reduce_holdings_to_zero(payload, snapshot):
    snapshot["positions"] = {"DEMOA": "1"}
    sell_only = {"package_sha256": digest(payload), "symbols": ["DEMOA"], "sides": {"DEMOA": "sell"},
                 "valid_until": iso(AT + timedelta(seconds=60)), "decision_sha256": "a" * 64}
    plan = build_plan(payload, snapshot, Limits(allocation_usd="100"), AT, activation=sell_only)
    assert plan["desired_positions"] == {"DEMOA": 0, "DEMOB": 0}
    assert [(o["symbol"], o["side"], o["qty"]) for o in plan["orders"]] == [("DEMOA", "sell", "1")]

    payload["targets"] = {"DEMOA": "0", "DEMOB": "0"}
    plan = build_plan(payload, snapshot, Limits(), AT)
    assert [(o["symbol"], o["side"], o["qty"]) for o in plan["orders"]] == [("DEMOA", "sell", "1")]

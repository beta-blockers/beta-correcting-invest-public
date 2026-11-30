"""Keep the dated public source indexes consistent with the editions they describe."""
from collections import Counter
from datetime import date
from pathlib import Path
import re

import pytest

from public_pilot.common import digest, read_json


ROOT = Path(__file__).resolve().parents[1]
CHIPS = "us" + "chips"
EU = "eu-clean-air"


def source_index(product):
    return read_json(ROOT / "docs" / f"{product.upper()}-SOURCES-20261130.json")


@pytest.mark.parametrize("product", [CHIPS, EU])
def test_unsigned_index_identifies_its_signed_edition(product):
    index = source_index(product)
    edition = ROOT / "history" / product / "2026-Q4"
    payload = read_json(edition / "edition.snapshot.json")["payload"]
    assert index["signed"] is False
    assert index["package_id"] == payload["package_id"]
    assert index["edition_id"] == payload["edition_id"]
    assert index["snapshot_payload_sha256"] == digest(payload)
    assert index["information_cutoff"] == payload["information_cutoff"]
    assert ROOT / index["report"] == edition / "REPORT.md"


def test_policy_and_scorecard_sources_respect_their_own_cutoffs():
    index = source_index(CHIPS)
    sources = index["sources"]
    snapshot = (ROOT / index["report"]).with_name("edition.snapshot.json")
    universe = read_json(snapshot)["payload"]["universe"]
    policy_symbols = {s["symbol"] for s in sources if s["use"] == "policy_assessment"}
    assert policy_symbols == set(universe)
    assert len({s["reference"] for s in sources}) == len(sources)
    cutoffs = {"policy_assessment": date.fromisoformat(index["analyst_cutoff"]),
               "scorecard_input": date.fromisoformat(index["information_cutoff"][:10])}
    for source in sources:
        assert source["symbol"] in universe
        assert date.fromisoformat(source["published_on"]) <= cutoffs[source["use"]]
        assert source["url"].startswith("https://") and source["locator"] and source["claim"]
        assert source["provenance"] in index["provenance_terms"]


def test_eu_index_preserves_the_signed_publication_and_capture_records():
    index = source_index(EU)
    report = (ROOT / index["report"]).read_text()
    rows = re.findall(r"^\| \[(\d+)\. (.*?)\]\(<(.*?)>\) \| (.*?) \| (.*?) \|$", report, re.MULTILINE)
    assert len(rows) == 161
    sources = index["sources"]
    for source, (number, title, url, published, captured) in zip(sources, rows, strict=True):
        assert (source["number"], source["title"], source["url"]) == (int(number), title, url)
        assert source["captured_at"] == captured
        expected = None if published == "Unverified; observation only" else published
        assert source["retained_published_at"] == expected

    observations = [s for s in sources if s["retained_published_at"] is None]
    supported = [s["corroboration"] for s in observations if s["corroboration"] is not None]
    coverage = index["coverage"]
    assert coverage["inventory_entries"] == len(sources)
    assert coverage["dated_in_signed_payload"] == len(sources) - len(observations)
    assert coverage["observation_only_in_signed_report"] == len(observations)
    assert coverage["observation_only_without_new_corroboration"] == len(observations) - len(supported)
    assert coverage["observation_only_with_new_corroboration"] == Counter(s["kind"] for s in supported)
    for record in supported:
        assert record["evidence"] and record["basis"]

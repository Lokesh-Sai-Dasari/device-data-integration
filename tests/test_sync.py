import httpx
import pytest

from sync import loader, mapping, target

RULES = mapping.load_rules()


def record(**changes):
    base = {"identifiers": [{"id": "08809315678438", "type": "Primary", "issuing_agency": "GS1"},
                            {"id": "18809315678435", "type": "Package", "issuing_agency": "GS1"}],
            "brand_name": " Calf   Sleeve ", "version_or_model_number": "M1", "company_name": "Maker", "is_rx": "true",
            "is_single_use": "false", "commercial_distribution_status": "In Commercial Distribution",
            "public_version_number": "4"}
    return {**base, **changes}


def products(count):
    return [{**mapping.apply(record(), RULES), "device_id": f"DEVICE{i:04d}"} for i in range(count)]


def test_mapping_picks_the_device_not_the_box_and_cleans_values():
    got = mapping.apply(record(), RULES)
    assert got["device_id"] == "08809315678438" and got["name"] == "Calf Sleeve"
    assert (got["prescription"], got["single_use"], got["active"], got["source_version"]) == (True, False, True, 4)
    assert got["description"] is None


@pytest.mark.parametrize("changes, words", [
    ({"brand_name": "  "}, "name is missing"),
    ({"is_rx": "maybe"}, "prescription is missing"),
    ({"identifiers": []}, "expected one primary"),
    ({"identifiers": [{"id": "08809315678439", "type": "Primary", "issuing_agency": "GS1"}]}, "not a valid GS1"),
    ({"public_version_number": "x"}, "source_version"),
])
def test_bad_records_are_refused_with_a_reason(changes, words):
    with pytest.raises(mapping.MappingError, match=words):
        mapping.apply(record(**changes), RULES)


def run(faults, rows, **options):
    app = target.create_app(faults, seed=3)
    with target.Running(app) as url:
        report = loader.load(url, rows, base_wait=0.001, **options)
        return report, httpx.get(url + "/products/ids").json()


def test_lost_replies_make_duplicates_without_a_key_and_none_with_one():
    rows = products(60)
    _, plain = run({"lost_reply": 0.4}, rows, use_key=False, attempts=20)
    _, keyed = run({"lost_reply": 0.4}, rows, use_key=True, attempts=20)
    assert len(plain) > 60 and len(set(plain)) == 60
    assert sorted(keyed) == sorted(p["device_id"] for p in rows)


def test_a_record_the_target_refuses_is_tried_once_and_reported():
    bad = {**products(1)[0], "model": "x" * 101}
    report, held = run({}, [bad])
    assert report.requests == 1 and held == [] and report.failed[0]["error"].startswith("422")


def test_giving_up_is_reported_not_hidden():
    report, _ = run({"error": 1.0}, products(3), attempts=2)
    assert report.sent == 0 and len(report.failed) == 3 and report.requests == 6


def test_only_changed_records_are_sent_again():
    rows, state = products(5), {}
    with target.Running(target.create_app()) as url:
        assert loader.load(url, rows, already=state).sent == 5
        assert loader.load(url, rows, already=state).sent == 0
        rows[2] = {**rows[2], "name": "New name"}
        assert loader.load(url, rows, already=state).sent == 1
        assert len(httpx.get(url + "/products/ids").json()) == 5


def test_failed_records_are_not_marked_as_done():
    state = {}
    with target.Running(target.create_app({"error": 1.0})) as url:
        loader.load(url, products(2), already=state, attempts=1)
    assert state == {}

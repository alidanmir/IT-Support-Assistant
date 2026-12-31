import json

from scripts.calibrate_routing import calibrate, _load


def test_calibration_prefers_recall_then_f1_and_limits_web_calls():
    rows = [
        {"id": "web", "expected_web": True, "relevance": 0.55, "completeness": 0.9, "freshness": 0.9},
        {"id": "local", "expected_web": False, "relevance": 0.9, "completeness": 0.9, "freshness": 0.9},
    ]
    result = calibrate(rows, minimum_recall=0.9)
    assert result["observation_count"] == 2
    assert result["selected"]["recall"] == 1.0
    assert result["selected"]["web_rate"] <= 0.5


def test_load_rejects_missing_or_out_of_range_observations(tmp_path):
    path = tmp_path / "observations.jsonl"
    path.write_text(json.dumps({"id": "bad", "expected_web": True, "relevance": 1.2}) + "\n")
    try:
        _load(path)
    except ValueError as error:
        assert "missing" in str(error)
    else:
        raise AssertionError("invalid observations should be rejected")

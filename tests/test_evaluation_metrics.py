import pytest

from src.evaluation_metrics import binary_confusion, binary_routing_metrics


def test_binary_routing_metrics_reports_all_counts_and_denominators():
    metrics = binary_routing_metrics(
        [True, True, False, False, False],
        [True, False, True, False, False],
    )
    assert metrics["confusion"] == {
        "true_positive": 1, "false_positive": 1, "true_negative": 2, "false_negative": 1,
    }
    assert metrics["required_positive_denominator"] == 2
    assert metrics["unnecessary_negative_denominator"] == 3
    assert metrics["accuracy"] == pytest.approx(0.6)
    assert metrics["required_recall"] == pytest.approx(0.5)
    assert metrics["unnecessary_rate"] == pytest.approx(1 / 3)


def test_binary_metrics_reject_mismatched_lengths():
    with pytest.raises(ValueError):
        binary_confusion([True], [True, False])

"""Small, explicit metrics used by classification/routing evaluations."""
from __future__ import annotations


def binary_confusion(expected: list[bool], predicted: list[bool]) -> dict[str, int]:
    if len(expected) != len(predicted):
        raise ValueError("expected and predicted lengths must match")
    return {
        "true_positive": sum(actual and guess for actual, guess in zip(expected, predicted)),
        "false_positive": sum(not actual and guess for actual, guess in zip(expected, predicted)),
        "true_negative": sum(not actual and not guess for actual, guess in zip(expected, predicted)),
        "false_negative": sum(actual and not guess for actual, guess in zip(expected, predicted)),
    }


def binary_routing_metrics(expected: list[bool], predicted: list[bool]) -> dict:
    confusion = binary_confusion(expected, predicted)
    total = len(expected)
    positives = confusion["true_positive"] + confusion["false_negative"]
    negatives = confusion["true_negative"] + confusion["false_positive"]
    return {
        "confusion": confusion,
        "total_denominator": total,
        "accuracy": (confusion["true_positive"] + confusion["true_negative"]) / max(1, total),
        "required_recall": confusion["true_positive"] / max(1, positives),
        "required_positive_denominator": positives,
        "unnecessary_rate": confusion["false_positive"] / max(1, negatives),
        "unnecessary_negative_denominator": negatives,
    }

"""`builtin.similarity` with ROUGE-L (design D8, spec "Similaridade textual")."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from magistrate.metrics.builtin.rouge import rouge_l, tokens
from magistrate.metrics.resolve import MetricConfigError
from tests.metrics.helpers import one, sample, score, scored


def test_equal_texts_but_for_case_and_punctuation() -> None:
    metric = one({"kind": "builtin.similarity", "value": "reembolso aprovado"})

    assert score(metric, sample("Reembolso aprovado!")) == 1


def test_partial_overlap() -> None:
    assert rouge_l("o pedido foi cancelado hoje", "o pedido foi entregue") == pytest.approx(2 / 3)


def test_hand_computed_value() -> None:
    # LCS("a b c d e", "a c e f") = "a c e": P = 3/5, R = 3/4, F1 = 2/3.
    assert rouge_l("a b c d e", "a c e f") == pytest.approx(2 / 3)
    # Short candidate against a long reference: LCS 2, P = 1, R = 2/6, F1 = 1/2.
    assert rouge_l("x y", "x a b y c d") == pytest.approx(0.5)


@pytest.mark.parametrize(
    ("candidate", "reference", "expected"),
    [("", "", 1.0), ("!!!", "...", 1.0), ("", "a", 0.0), ("a", "", 0.0), ("a b", "c d", 0.0)],
)
def test_edge_cases(candidate: str, reference: str, expected: float) -> None:
    assert rouge_l(candidate, reference) == expected


def test_tokens_are_normalized() -> None:
    fullwidth = "".join(chr(ord(char) + 0xFEE0) for char in "Reembolso")

    assert tokens(f"{fullwidth}, APROVADO!") == ["reembolso", "aprovado"]


def test_reference_from_expected_and_missing_reference() -> None:
    metric = one({"kind": "builtin.similarity", "expected_path": "answer"})

    assert score(metric, sample("sim", expected={"answer": "sim"})) == 1
    assert score(metric, sample("sim", expected={"other": "sim"})) is None
    assert score(metric, sample({"text": "sim"}, expected={"answer": "sim"})) == 0


def test_non_textual_reference() -> None:
    result = scored(one({"kind": "builtin.similarity"}), sample("x", expected=[1]))

    assert result.score_errors["m"].startswith("TypeError:")
    with pytest.raises(MetricConfigError, match="must be a string"):
        one({"kind": "builtin.similarity", "value": 3})


def test_unknown_method() -> None:
    with pytest.raises(MetricConfigError) as excinfo:
        one({"kind": "builtin.similarity", "method": "embeddings"})

    assert excinfo.value.issues[0].field == "metrics[0].method"


texts = st.text(alphabet=st.sampled_from("ab cd,ÉéX1"), max_size=30)


@given(texts, texts)
def test_score_is_between_zero_and_one(candidate: str, reference: str) -> None:
    assert 0 <= rouge_l(candidate, reference) <= 1


@given(texts)
def test_score_is_one_for_equal_texts(text: str) -> None:
    assert rouge_l(text, text) == pytest.approx(1.0)


@given(texts, texts)
def test_score_is_symmetric(candidate: str, reference: str) -> None:
    assert rouge_l(candidate, reference) == pytest.approx(rouge_l(reference, candidate))

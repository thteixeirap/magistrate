from fizzbuzz import fizzbuzz


def test_three() -> None:
    assert fizzbuzz(3)[-1] == "Fizz"

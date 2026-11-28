from fizzbuzz import fizzbuzz


def test_fizzbuzz() -> None:
    assert [fizzbuzz(i) for i in (1, 3, 5, 15)] == ["1", "Fizz", "Buzz", "FizzBuzz"]

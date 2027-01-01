from cart import total

def test_total():
    assert total([10, 20, 30]) == 60

def test_discount():
    assert total([100], discount=10) == 90

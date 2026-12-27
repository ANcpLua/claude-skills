import red

assert red.red("FAILED tests/test_a.py::test_x")
assert red.red("1 failed, 2 passed in 0.1s")
assert red.red("Tests: 1 failed, 5 total")
assert not red.red("5 passed in 0.1s")

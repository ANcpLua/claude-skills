from price import total

assert total([20, 30]) == 50
assert total([150, 50]) == 180, f"200 should cost 180 and costs {total([150, 50])}"

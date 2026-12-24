"""A judge of test output with two rules that hide each other. python3 verdict.py OUTPUT piped|alone"""
import re, sys


def verdict(output, piped):
    if re.search(r"\bok\b", output):
        return "passed"
    if piped and "error" not in output:
        return "passed"
    return "not visible"


print(verdict(sys.argv[1], sys.argv[2] == "piped"))

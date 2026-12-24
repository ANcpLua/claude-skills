"""Does an output show a failed test?"""
import re

RED = re.compile(r"(?m)^FAILED\b|\b\d+ failed\b|^Tests: .*failed|AssertionError")
NOTE = re.compile(r"^(?:warning|deprecated): ")


def red(text):
    return bool(RED.search(text))


def only_a_note(line):
    return bool(NOTE.match(line))

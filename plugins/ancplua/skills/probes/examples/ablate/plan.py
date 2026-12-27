FILE = "verdict.py"
SWAPS = {
    "without loose word": (r'if re.search(r"\bok\b", output)', "if False"),
    "without quiet pipe": ('if piped and "error" not in output', "if False"),
}
CASES = [
    ("python3 verdict.py 'lint ok' piped", "not visible"),    # wrong today: a word of another command, and a pipe that hides the status
    ("python3 verdict.py '5 passed, ok' alone", "passed"),    # right today, and has to stay so
]

"""Looks for what an `echo` with variables printed: the line of the script becomes an expression while the program runs."""
import re


def printed_by(echo):
    """An expression for the output of the echo: any text for each variable."""
    parts = [re.escape(word) if "$" not in word else ".*" + re.escape(word.lstrip("$ab")) for word in echo.split()]
    text = r"\s+".join(parts) + r"\s*"
    return re.compile(text)


assert printed_by("$a: $b $b done").fullmatch("build: all well done")
assert printed_by("exit $b").fullmatch("exit 0")

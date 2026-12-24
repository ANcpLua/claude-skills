"""Stands in for a model, so that the example costs nothing: it finds in the text what the question asks for, and says unknown otherwise."""
import json, re, sys

order = sys.stdin.read()
if order.startswith("Grade"):
    answers = [{"ABC"[k]: "right" if "stale" in a else "wrong" for k, a in enumerate(re.findall(r"(?m)^   [A-C]: (.*)", part))} for part in re.split(r"\n\n(?=\d+\. )", order)[1:]]
else:
    text = (re.findall(r"(?s)<text>(.*)</text>", order) or [""])[0]
    port, cache = re.search(r"\d{4}", text), re.search(r"a second cache.*", text)
    answers = [port.group() if port else "unknown", cache.group() if cache else "unknown", "yes" if "program" in text or not text else "unknown"]
print(json.dumps({"answers": answers}))

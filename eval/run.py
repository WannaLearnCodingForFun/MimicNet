"""Scores the pattern rules on a small labelled set. It was written by the same author as the rules, so treat the score as a
regression check. Replace it with messages labelled by someone else before quoting a figure to the judges."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from mimicnet.extraction import extract  # noqa: E402

tp = fp = fn = 0
for line in (ROOT / "eval" / "extraction.jsonl").read_text().splitlines():
    r = json.loads(line)
    got, want = {(i["type"], i["normalized"]) for i in extract(r["text"])}, {tuple(w) for w in r["want"]}
    tp, fp, fn = tp + len(got & want), fp + len(got - want), fn + len(want - got)
    if got != want:
        print("MISS", r["text"], "\n     missing:", want - got or "-", " extra:", got - want or "-")
p, q = tp / (tp + fp), tp / (tp + fn)
print(f"\nPattern rules only, no model: precision {p:.2f}, recall {q:.2f}, F1 {2 * p * q / (p + q):.2f} on {tp + fn} labelled items")

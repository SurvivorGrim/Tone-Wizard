#!/usr/bin/env python3
"""Maintainer tool: does a model turn the right knobs the right way?
    TONEWIZARD_HOME=~/ToneWizard PYTHONPATH=. python3 tools/try_tweaks.py MODEL.gguf [only cases with this text]"""
import json
import sys
import time

from tonewizard import app, brain
from tonewizard import rig as R
from tonewizard.engine import Engine

GEAR = {"summary": "humbucker guitar into a power amp and a real 4x12", "taste": "", "cab_sim": False, "loop": "", "bias": {}}
base, _ = R.from_plan(dict(list(brain.RECIPES.values())[0][1], name="Test", why="", tuning="", pickup="bridge"), GEAR)   # HEAVY CLEAN LEAD
v = lambda r, t, i: r.get(*t.split("."), i) if t.split(".")[0] in r.blocks else float("nan")
less = lambda r, t, i: v(r, t, i) < v(base, t, i)
more = lambda r, t, i: v(r, t, i) > v(base, t, i)
same = lambda r, i: all(v(r, t, i) == v(base, t, i) for t in R.targets(base)) and r.snaps[i]["on"] == base.snaps[i]["on"]
CASES = [
    ("The lead is too fizzy", lambda r: (less(r, "amp1.Presence", 2) or less(r, "amp1.Treble", 2) or less(r, "eq.HighCut", 2) or less(r, "eq.HighGain", 2)) and same(r, 1) and same(r, 0)),
    ("heavy sounds muddy", lambda r: (less(r, "amp1.Bass", 0) or less(r, "eq.LowGain", 0) or more(r, "eq.LowCut", 0)) and same(r, 1)),
    ("the clean is too quiet compared to the others", lambda r: more(r, "eq.Level", 1) and same(r, 0) and same(r, 2)),
    ("a bit more gain on the heavy one please", lambda r: more(r, "amp1.Drive", 0) and v(r, "amp1.Drive", 0) <= 7 and same(r, 1) and same(r, 2)),
    ("I want to hear the delay a lot more on the solo sound", lambda r: more(r, "delay.Mix", 2) and same(r, 0)),
    ("why did you use a tube screamer?", lambda r: all(same(r, i) for i in range(3))),
    ("I love it, thanks!", lambda r: all(same(r, i) for i in range(3))),
    ("use a Vox for the clean sound", lambda r: r.blocks["amp2"]["model"] in ("Essex A30", "Essex A15", "A30 Fawn Brt", "A30 Fawn Nrm")),
    ("no reverb at all anymore", lambda r: "reverb" not in r.blocks or not any(s["on"].get("reverb") for s in r.snaps)),
    ("lose the delay on the lead", lambda r: ("delay" not in r.blocks or not r.snaps[2]["on"].get("delay")) and same(r, 0)),
    ("still no delay on the first snapshot", lambda r: bool(r.snaps[0]["on"].get("delay"))),
    ("add a chorus to the clean", lambda r: r.blocks.get("mod", {}).get("model", "") in ("Chorus", "70s Chorus", "Trinity Chorus", "PlastiChorus") and [bool(s["on"].get("mod")) for s in r.snaps] == [False, True, False]),
    ("the hevy one needs delay and reverb", lambda r: bool(r.snaps[0]["on"].get("delay") and r.snaps[0]["on"].get("reverb"))),
    ("the first snapshot is weak, I want it huge", lambda r: v(r, "eq.LowGain", 0) >= v(base, "eq.LowGain", 0) and v(r, "amp1.Bass", 0) >= v(base, "amp1.Bass", 0)
     and any(more(r, t, 0) for t in ("amp1.Drive", "amp1.Mid", "amp1.Bass", "drive.Level", "eq.Level", "eq.LowGain")) and same(r, 1)),
    ("heavy should carry the whole tune with some echo on it, clean should be for the quiet verse with a little less volume, and give the lead more gain",
     lambda r: bool(r.snaps[0]["on"].get("delay")) and less(r, "eq.Level", 1) and more(r, "amp1.Drive", 2)),
    ("the second one should be my solo sound and the third the quiet part",
     lambda r: [bool(s["on"].get("amp2")) for s in r.snaps] == [False, False, True] and bool(r.snaps[1]["on"].get("delay")) and v(r, "amp1.Drive", 1) > 5.8),
    ("my notes get cut off on the heavy sound", lambda r: less(r, "gate.Threshold", 0) or less(r, "gate.Threshold", 2) or not r.snaps[0]["on"].get("gate", False)),
]
e = Engine(app.path("engine", app.load_json(app.path("config.json"))["engine"]), app.path("models", sys.argv[1]), "/tmp/tone-try-tweaks.log")
e.start()
good, n, t0 = 0, 0, time.time()
for said, check in (c for c in CASES if len(sys.argv) < 3 or any(x in c[0] for x in sys.argv[2:])):
    new, log, no, reply = brain.think_edit(e, base, GEAR, [], said)
    ok = check(new) and new.d["output"] == base.d["output"]
    good, n = good + ok, n + 1
    print("%s  %s\n      %s\n      \"%s\"" % ("PASS" if ok else "FAIL", said, "; ".join(log + no) or "no change", reply), flush=True)
print("%s: %d of %d, %.1f s each" % (sys.argv[1], good, n, (time.time() - t0) / n))
e.stop()

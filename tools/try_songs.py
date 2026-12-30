#!/usr/bin/env python3
"""Maintainer tool: run the whole song pipeline without the chat, to compare models.
    TONEWIZARD_HOME=~/ToneWizard PYTHONPATH=. python3 tools/try_songs.py MODEL.gguf "Song|Artist" ... """
import sys
import time

from tonewizard import app, hlx
from tonewizard.engine import Engine

GEAR = {"name": "neutral", "guitar": "neutral humbucker guitar", "pickups": "Humbuckers, passive", "cab_sim": True, "loop": "", "taste": "", "bias": {}}
e = Engine(app.path("engine", app.load_json(app.path("config.json"))["engine"]), app.path("models", sys.argv[1]), "/tmp/tone-try-%s.log" % sys.argv[1][:12])
e.start()
for x in sys.argv[2:]:
    song, artist = x.split("|")
    t = time.time()
    r = app.make_preset(e, GEAR, song, artist, "", True)
    app.show(r["rig"])
    app.ui.wizard(r["plan"]["why"])
    print("pickup", r["plan"]["pickup"], "| tuning", r["plan"]["tuning"], "|", r["fitted"], "| %.0f s, %.0f tokens/s" % (time.time() - t, e.speed))
    hlx.build(r["rig"])
e.stop()

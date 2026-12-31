"""Tone Wizard: the conversation, from "what guitar do you play" to "a bit less fizz on the lead"."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import webbrowser

from . import brain, existing, hlx, hw, pedal, research, settings, ui, updates
from . import rig as R
from .engine import Engine, EngineError

HOME = os.environ.get("TONEWIZARD_HOME") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "VERSION")
HELP = """Just talk: "the lead is too fizzy", "more delay on the intro", "swap the clean amp for a Vox", "why that amp?"
Or type one of these words:
  done    the tone is good, back to the main menu
  show    all knobs, per snapshot            undo   take back the last change
  send    put it on the pedal                file   where the preset file is
  new     another song                       open   another preset: yours, on the pedal, or a file
  gear    switch or add a gear profile       name   rename the preset, like: name My Song
  menu    back to the main menu              quit   leave (everything is saved)"""


def path(*p):
    return os.path.join(HOME, *p)


def load_json(f, default=None):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return default


def save_json(f, d):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + ".tmp", "w", encoding="utf-8") as h:
        json.dump(d, h, indent=1, ensure_ascii=False)
    os.replace(f + ".tmp", f)


def filename(s):
    return re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s)).strip(" .")[:70] or "untitled"


# ---------------------------------------------------------------- gear profiles
FEEDS = ["A real guitar cab, through a power amp or my amp's effects return",
         "Headphones, studio monitors, an audio interface, FRFR speaker or PA",
         "The guitar input on the front of a normal amp, through its own preamp"]
PICKUPS = ["Humbuckers, passive", "Humbuckers, active (EMG, Fluence ...)", "Single coils", "P-90s", "Not sure, look it up"]


def new_gear(engine, online):
    ui.wizard("Tell me about your rig. I look up how it colours your sound and correct every preset for it. You do this once per rig.")
    g = {"guitar": ui.ask("Which guitar? (make and model)")}
    while not g["guitar"]:
        g["guitar"] = ui.ask("I need a guitar to work with. Which one?")
    ui.say("What pickups does it have?")
    g["pickups"] = PICKUPS[ui.choose("Pickups", PICKUPS, 5)]
    model = ui.ask("Do you know the pickup model? (Enter to skip)")
    g["pickups"] += ", " + model if model else ""
    ui.say("What does the HX Stomp plug into?")
    f = ui.choose("The pedal feeds", FEEDS)
    g["feeds"], g["cab_sim"] = FEEDS[f], f == 1
    if f == 1:
        g["amp"] = ui.ask("Which headphones, monitors or speaker? (Enter to skip)") or "not given"
        g["cab"] = "simulated in the pedal"
    else:
        g["amp"] = ui.ask("Which amp or power amp?") or "not given"
        g["cab"] = ui.ask("Which cab, and which speakers if you know them?") or "not given"
    if brain.fix_feed(g, FEEDS):
        f = 0
        ui.info("That is a power amp, so I treat it as option 1: it only makes the pedal louder. Good, that is the best way.")
    if f == 2:
        ui.warn("Amp models sound best into an amp's effects return (or a power amp). Into the front input you hear two preamps "
                "stacked; keep your amp's own channel clean and flat.")
    g["outboard"] = ui.ask("Any compressor, preamp or other gear you use with it? (Enter for none)") or "none"
    g["loop"] = ""
    if g["outboard"] != "none" and ui.yes("Is any of that plugged into the pedal's own SEND / RETURN (its effects loop)?", False):
        g["loop"] = ui.ask("Which one, and how is it set?", g["outboard"])
        ui.info("Then presets start with an FX Loop block, so it can be switched per snapshot.")
    g["taste"] = ui.ask("Anything you always like? For example: a bit more gain, delays you can hear, dark cleans (Enter to skip)")
    notes, urls = "", []
    if online:
        q = ["%s guitar pickups tone review bright dark output" % g["guitar"]]
        if model:
            q.append("%s pickup tone character output" % model)
        if not g["cab_sim"] and g["cab"] != "not given":
            q.append("%s speaker cabinet tone frequency response" % g["cab"])
        if g["amp"] != "not given":
            q.append("%s %s tone character review" % (g["amp"], "frequency response" if g["cab_sim"] else "guitar"))
        if g["outboard"] != "none":
            q.append("%s guitar review character" % g["outboard"])
        with ui.Spinner("looking up your gear") as sp:
            notes, urls = research.gather(q, re.findall(r"\w+", g["guitar"] + " " + model), pages=5,
                                          on_status=lambda s: setattr(sp, "detail", s))
        if not notes:
            ui.warn("The web did not answer, so I go by what I know.")
    start = brain.gear_start(g)
    a = engine.ask("listening to your rig in my mind", brain.GEAR_SYSTEM, brain.gear_prompt(g, notes, start), brain.GEAR_SCHEMA, 900, temperature=0.2)
    g["bias"] = brain.gear_result(start, a["adjust"], R.BIAS_LIMITS)
    if g["cab_sim"]:
        g["bias"]["low_cut"] = g["bias"]["high_cut"] = 0
    g["summary"] = "%s (%s) into: %s, %s, %s" % (g["guitar"], g["pickups"], g["feeds"], g["amp"], g["cab"])
    g["notes"] = {"guitar": brain.tidy(a["guitar"]), "speakers": brain.tidy(a["speakers"]), "other": brain.tidy(a["other"]),
                  "reasons": [brain.tidy(r) for r in a["reasons"] if len(r) > 25], "sources": urls[:6]}
    show_gear(g)
    g["name"] = ui.ask("Name this rig", filename(g["guitar"]))
    f = path("gear", filename(g["name"]) + ".json")
    if os.path.exists(f) and not ui.yes("A rig with that name exists. Replace it?", False):
        g["name"] += time.strftime(" %H%M")
        f = path("gear", filename(g["name"]) + ".json")
    save_json(f, g)
    ui.ok("saved as \"%s\"" % g["name"])
    return g


def show_gear(g):
    ui.head("How your rig sounds")
    for k in ("guitar", "speakers", "other"):
        if g["notes"].get(k):
            ui.say(g["notes"][k])
    units = {"low_cut": " Hz", "high_cut": " Hz", "gate": " dB"}
    fix = ["%s %+g%s" % (k.replace("_", " "), v, units.get(k, "")) for k, v in g["bias"].items() if v]
    ui.say("%sCorrection on every new preset:%s %s" % (ui.GOLD, ui.R, ", ".join(fix) or "none needed"))
    for r in brain.fair_reasons(g["notes"]["reasons"], g["bias"]):
        ui.info("- " + r)


def pick_gear(engine, online, force_menu=False):
    os.makedirs(path("gear"), exist_ok=True)
    have = [g for g in (load_json(path("gear", f)) for f in sorted(os.listdir(path("gear"))) if f.endswith(".json")) if g and "bias" in g]
    for g in have:
        brain.fix_feed(g, FEEDS)
    if not have:
        return new_gear(engine, online)
    last = load_json(path("config.json"), {}).get("gear")
    if len(have) == 1 and not force_menu:
        ui.info("Welcome back. I use your rig \"%s\"." % have[0]["name"])
        return have[0]
    names = [g["name"] for g in have]
    ui.say("Which rig are you playing today?")
    i = ui.choose("Rig", names + ["Add a new rig"], names.index(last) + 1 if last in names else 1)
    return new_gear(engine, online) if i == len(have) else have[i]


# ---------------------------------------------------------------- a preset being worked on
class Session:
    def __init__(self, folder, d):
        self.folder, self.d = folder, d
        if d.get("hlx"):                   # the whole Tone Wizard folder may have moved
            d["hlx"] = os.path.join(folder, re.split(r"[\\/]", d["hlx"])[-1])
        self.said = ""                     # a remark typed where a yes or no was expected; the chat takes it from here

    file = property(lambda s: os.path.join(s.folder, "session.json"))
    rig = property(lambda s: existing.open_rig(s.d["versions"][-1]))
    slot = property(lambda s: s.d["slot"])
    behind = property(lambda s: bool(s.d.get("sent")) and s.d["sent"] != s.d["versions"][-1])     # the pedal has an older version

    def push(self, rig):
        self.d["versions"].append(rig.d)
        self.d["count"] += 1
        return self.write()

    def undo(self):
        if len(self.d["versions"]) < 2:
            return False
        self.d["versions"].pop()
        self.d["count"] += 1
        self.write()
        return True

    def write(self):
        rig = self.rig
        if rig.foreign == "pedal":             # lives on the pedal only; there is no file to write
            self.d["hlx"] = ""
        elif rig.foreign:
            now = existing.to_hlx(existing.open_rig(self.d["first"]), rig, load_json(os.path.join(self.folder, "original.hlx")))
            self.d["hlx"] = hlx.save(rig, os.path.join(self.folder, "%s v%d.hlx" % (filename(rig.d["name"]), self.d["count"])), now)
        else:
            self.d["hlx"] = hlx.save(rig, os.path.join(self.folder, "%s v%d.hlx" % (filename(rig.d["name"]), self.d["count"])))
        save_json(self.file, self.d)
        return self.d["hlx"]


def show(rig, changed=None):
    names = [s["name"] for s in rig.snaps]
    ui.head(rig.d["name"] + ("   (%d%% DSP)" % rig.dsp_percent() if rig.dsp_percent() else ""))
    w = max(10, max(map(len, names)) + 1)
    ui.out("  %-28s%s" % ("", "".join("%s%-*s%s" % (ui.GOLD, w, n, ui.R) for n in names)))
    last = None
    for role, model, knob, vals in rig.table():
        if role != last:
            on = "".join(("%s%-*s%s" % ((ui.GREEN, w, "on", ui.R) if s["on"].get(role, True) else (ui.DIM, w, "-", ui.R))) for s in rig.snaps)
            ui.out("  %s%-28s%s%s" % (ui.CYAN, ("%s: %s" % (role, model))[:27], ui.R, on))
            last = role
        cells = [v if s["on"].get(role, True) else "" for v, s in zip(vals, rig.snaps)]
        ui.out("    %s%-26s%s%s" % (ui.DIM, knob, ui.R, "".join("%-*s" % (w, c) for c in cells)))
    o = rig.d["output"]
    ui.info("Main output: %s, %+.1f dB" % ("centre" if o["pan"] == 0.5 else "pan %d%%" % (o["pan"] * 100), o["level"]))


def import_help(s):
    if not s.d["hlx"]:
        return ui.info("This preset lives on your pedal, so there is no file. Type send to write your changes to %s." % R.slot_name(s.slot))
    where = "the slot you want" if s.slot is None else "slot " + R.slot_name(s.slot)
    ui.say("%sYour preset:%s %s" % (ui.GOLD, ui.R, s.d["hlx"]))
    ui.info("To load it: open HX Edit with the pedal connected, click %s, choose File > Import, pick this file. "
            "Turn your volume down first." % where)


def send(s, asked=False):
    """Put the current version on the pedal if we can; otherwise explain the file."""
    if s.slot is None:
        return import_help(s)
    rig, idx, where = s.rig, s.slot, R.slot_name(s.slot)
    try:
        why = pedal.connected()
        if why:
            if asked:
                ui.info("Not sending over USB: %s." % why)
            return import_help(s)
        os.makedirs(path("backups"), exist_ok=True)
        if not s.d.get("sent"):
            ui.say("Your HX Stomp is connected. %sTurn your volume down%s before I touch it." % (ui.GOLD, ui.R))
        with ui.Spinner("reading the pedal"):
            dirty, at, at_name = pedal.unsaved(path("backups"))
            now, copy = pedal.slot_content(idx, path("backups"))
        sent = s.d.get("sent")
        if dirty and at == idx and sent:
            a = ui.yes_or_text("You turned knobs on the pedal itself since I wrote %s, and those changes are not saved. Replace them with my version?" % where, False)
            if a is not True:
                s.said = a or ""
                return a is False and ui.info("Left as it is. Type send when you want my version.")
        elif dirty:
            ui.warn("The preset on the pedal now (%s %s) has edits you have not saved. Save or discard them on the pedal, then type send." % (R.slot_name(at), at_name))
            return import_help(s)
        a = ui.yes_or_text("Write \"%s\" to %s? In there now: %s%s. Or type what to change first." % (
            rig.d["name"], where, now, "" if now == "empty" or sent else " (I keep a copy)"), default=bool(sent) or now == "empty")
        if a is False:
            ui.info("Not written, so the pedal still has what it had. Type send when you want it.")
            return import_help(s)
        if a is not True:
            s.said = a
            return
        if not load_json(path("config.json"), {}).get("backed_up"):
            with ui.Spinner("first time: backing up all your presets"):
                f = pedal.backup_all(path("backups"))
            cfg = load_json(path("config.json"), {})
            save_json(path("config.json"), dict(cfg, backed_up=f))
            ui.ok("all presets backed up to %s" % f)
        with ui.Spinner("casting %s onto the pedal" % where) as sp:
            tell = lambda a, b, what: setattr(sp, "detail", "%d%% %s" % (100 * a / b, what))
            if not (sent and pedal.update(existing.open_rig(sent), rig, idx, path("backups"), tell)):
                if rig.foreign:
                    raise pedal.PedalError("the preset on the pedal is not the one I read anymore. Open it again from the pedal and repeat your change")
                pedal.send(rig, idx, path("backups"), tell)
        s.d["sent"] = rig.d
        save_json(s.file, s.d)
        ui.ok("%s is on %s, checked and saved. Main output: centre, 0 dB." % (rig.d["name"], where) if not rig.foreign and rig.d["output"] == {"pan": 0.5, "level": 0.0}
              else "%s is on %s, checked and saved." % (rig.d["name"], where))
    except pedal.PedalError as e:
        ui.err("%s. Nothing was saved to the pedal." % e)
        import_help(s)


def ask_slot(default=""):
    ui.say("Which preset slot on the pedal? Bank number and letter, like 02B (01A to 42C).")
    while True:
        i = R.slot_index(ui.ask("Slot", default))
        if i is not None:
            return i
        ui.warn("That is not a slot on the HX Stomp. Try something like 5A.")


def make_preset(engine, gear, song, artist, wishes, online):
    """Research -> facts -> plan -> rig. Returns everything the rest of the program needs."""
    notes, urls = "", []
    if online:
        with ui.Spinner("searching the old scrolls") as sp:
            notes, urls = research.gather(
                ["\"%s\" %s guitar tone amp settings" % (song, artist), "%s guitarist rig rundown amps pedals guitars" % artist,
                 "%s \"%s\" recording guitars amps studio album" % (artist, song), "%s \"%s\" guitar tuning bpm effects intro solo" % (artist, song)],
                [song, artist], pages=6, on_status=lambda t: setattr(sp, "detail", t))
        if not notes:
            ui.warn("The web did not answer. I go by memory, so treat the gear as a guess.")
    facts = brain.clean_facts(engine.ask("reading what the record used", brain.FACTS_SYSTEM, brain.facts_prompt(song, artist, notes),
                                         brain.FACTS_SCHEMA, 2000, temperature=0.2), len(urls))
    song, artist = brain.proper_names(song, artist, facts)
    ui.head("What I found")
    for g in facts["gear"]:
        src = re.sub(r"^https?://(www\.)?|/.*", "", urls[g["source"] - 1]) if g["source"] else "my own guess"
        ui.out("  %s%-11s%s %-7s %s  %s(%s; %s)%s" % ({"documented": ui.GREEN, "claimed": ui.GOLD}.get(g["certainty"], ui.DIM), g["certainty"], ui.R,
                                                g["kind"], g["name"], ui.DIM, g["used_for"], src, ui.R))
    for p in facts["parts"]:
        ui.info("%s: %s" % (p["part"], p["sound"]))
    if facts["bpm"]:
        ui.info("Tempo: %g bpm" % facts["bpm"])
    ask = brain.plan_prompt(facts, gear, wishes)
    for attempt in (1, 2):
        plan = engine.ask("mixing the potion" if attempt == 1 else "that was too much alike, stirring again", brain.plan_system(gear), ask, brain.plan_schema(gear), 2400,
                          temperature=0.3 if attempt == 1 else 0.6)
        plan.update(name=R.preset_name(song), why=brain.tidy(plan["why"]))
        if facts["pickup"] != "not sure":
            plan["pickup"] = facts["pickup"]
        rig, fitted = R.from_plan(plan, gear, facts["bpm"], brain.dotted(facts))
        rig.d["info"]["why"] = brain.true_words(plan["why"], rig)
        same = R.twins(rig)
        if not same:
            break
        ask += "\n\nYour last try made %s sound the same. Make all three clearly different, as the guide says." % " and ".join("%s and %s" % x for x in same)
    return {"rig": rig, "song": song, "artist": artist, "fitted": fitted, "plan": plan, "facts": facts, "urls": urls, "notes": notes}


def new_song(engine, gear, online):
    ui.head("New preset")
    slot = ask_slot()
    while True:
        song = ""
        while not song:
            song = ui.ask("Which song?")
        two = brain.split_song(song)
        song, artist = brain.song_names(song, ui.ask("By which artist?", two[1] if two else ""))
        wishes = ui.ask("Anything special? For example: only the solo, live version, no delay (Enter to skip)")
        is_song, about_sound = brain.check_request(engine, song, artist, wishes)
        if not is_song and not ui.yes("\"%s\" does not look like a song to me. Is it really one?" % song, False):
            continue
        if not about_sound and not ui.yes("\"%s\" does not look like a wish for a guitar tone. Use it anyway?" % wishes, False):
            wishes = ""
        break
    x = make_preset(engine, gear, song, artist, wishes, online)
    rig, plan = x["rig"], x["plan"]
    song, artist = x["song"], x["artist"]
    folder = path("presets", filename("%s %s - %s" % (R.slot_name(slot), song, artist or "unknown")))
    if os.path.exists(folder):
        folder += time.strftime(" %Y%m%d-%H%M%S")
    s = Session(folder, {"slot": slot, "song": song, "artist": artist, "gear": gear["name"], "count": 0, "versions": [], "talk": [],
                         "facts": x["facts"], "sources": x["urls"]})
    s.push(rig)
    show(rig)
    ui.wizard(rig.d["info"]["why"] or "Here it is.")
    ui.say("%sPlay it with:%s %s pickup, tuning: %s" % (ui.GOLD, ui.R, plan["pickup"], plan["tuning"] or "not sure"))
    for n in x["fitted"]:
        ui.info("- " + n)
    send(s)
    return s


def edit_existing():
    """Any preset: one made here, one on the pedal, or a file from HX Edit. None = go back."""
    ui.say("Which preset do you want to work on?")
    live = pedal.program() is not None
    kinds = ["One I made with Tone Wizard"] + (["One that is on my HX Stomp"] if live else []) + ["A preset file (.hlx) exported from HX Edit", "Go back"]
    k = ui.choose("Preset", kinds)
    if k == 0:
        return open_old()
    if k == len(kinds) - 1:
        return None
    try:
        return from_the_pedal() if live and k == 1 else from_a_file()
    except (existing.NotUsable, pedal.PedalError) as e:
        ui.err("I cannot open that preset: %s." % e)
        return None


def work_on(folder, rig, slot, **more):
    n = 2
    base = folder
    while os.path.exists(folder):
        folder, n = "%s (%d)" % (base, n), n + 1
    s = Session(folder, dict({"slot": slot, "song": rig.d["name"], "artist": "", "gear": "", "count": 0, "versions": [], "talk": [], "first": rig.d}, **more))
    show(rig)
    if rig.d["output"] != {"pan": 0.5, "level": 0.0}:
        ui.info("The main output of this preset is not at centre, 0 dB. I leave it like that; say \"main output to centre, 0 dB\" if you want it changed.")
    ui.wizard("I turn knobs, switch blocks and rename or reorder snapshots here. I cannot add or swap blocks in a preset I did not make. What should be different?")
    return s


def from_the_pedal():
    why = pedal.connected()
    if why:
        raise pedal.PedalError(why)
    idx = ask_slot()
    mine = [d for d in sessions() if (load_json(os.path.join(d, "session.json")) or {}).get("slot") == idx]
    os.makedirs(path("backups"), exist_ok=True)
    with ui.Spinner("reading %s" % R.slot_name(idx)):
        rig, _ = existing.from_pedal(idx, path("backups"))
    for d in mine:
        s = Session(d, load_json(os.path.join(d, "session.json")))
        if s.d.get("sent") and s.d["sent"]["name"] == rig.d["name"] and not s.rig.foreign:
            ui.info("I made this one, so I open it with everything I know about it.")
            show(s.rig)
            return s
    s = work_on(path("presets", filename("%s %s (edited)" % (R.slot_name(idx), rig.d["name"]))), rig, idx, sent=rig.d)
    s.push(rig)
    return s


def from_a_file():
    ui.info("In HX Edit: click the preset, choose File > Export. You can drag the file into this window.")
    f = ui.ask("Which file? (Enter to go back)").strip("'\"& ").replace("\\ ", " " if os.name != "nt" else "\\ ")
    if not f:
        return None
    rig, src = existing.from_hlx(os.path.expanduser(f))
    s = work_on(path("presets", filename(rig.d["name"] + " (edited)")), rig, None)
    save_json(os.path.join(s.folder, "original.hlx"), src)
    s.push(rig)
    return s


def sessions():
    base = path("presets")
    return [d for d in (os.path.join(base, x) for x in (sorted(os.listdir(base)) if os.path.isdir(base) else [])) if os.path.exists(os.path.join(d, "session.json"))]


def open_old():
    dirs = sorted(sessions(), key=lambda d: -os.path.getmtime(os.path.join(d, "session.json")))[:20]
    if not dirs:
        ui.info("No presets yet.")
        return None
    i = ui.choose("Open which preset?", [os.path.basename(d) for d in dirs] + ["None, go back"])
    if i == len(dirs):
        return None
    s = Session(dirs[i], load_json(os.path.join(dirs[i], "session.json")))
    show(s.rig)
    return s


def tweak(engine, s, gear, said):
    rig = s.rig
    new, log, no, reply = brain.think_edit(engine, rig, gear, s.d["talk"], said, s.d.get("sent"))
    if reply == brain.OFF_TOPIC:                        # not kept, so it cannot colour the next answers
        ui.wizard(reply)
        return
    s.d["talk"] += [["PLAYER", said], ["WIZARD", reply + (" [changed: %s]" % "; ".join(log) if log else "")]]
    s.d["talk"] = s.d["talk"][-20:]
    ui.wizard(reply)
    for n in no:
        ui.info("(%s)" % n)
    if not log:
        save_json(s.file, s.d)
        if s.behind:
            ui.warn("Your pedal still has an older version of this preset: the last changes were never written to it.")
            send(s)
        return
    for l in log:
        ui.out("   %s%s%s" % (ui.GREEN, l, ui.R))
    s.push(new)
    send(s)


def new_name(said):
    """'name My Song' or 'rename it to My Song' -> 'My Song'. None if it is about something else, like a snapshot."""
    m = re.match(r"(?:re)?name\s+(?:(?:(?:the|this)\s+preset|it|this)\s+(?:to\s+)?|to\s+)?(.+)", said.strip(), re.I)
    if not m or re.search(r"\b(to|snap\s?shots?|first|second|third)\b", m[1], re.I):
        return None
    return R.preset_name(m[1].strip(" \"'"))


PRAISE = re.compile(r"(?:(?:ok|okay|yes|yeah|yep|wow|man|oh|and|it|its|it's|that|that's|thats|this|is|sounds?|the|tone|just|so|really|very|now|all|"
                    r"perfect|perfection|great|good|awesome|amazing|excellent|killer|sick|nice|nailed|love|i|you|thanks|thank|cool|beautiful|fantastic)\b[\s,.!]*)+", re.I)
HAPPY = re.compile(r"\b(perfect|perfection|great|good|awesome|amazing|excellent|killer|sick|nice|nailed|love|beautiful|fantastic)\b", re.I)


def happy(said):
    """Nothing but praise, like "perfect!" or "that sounds great". Any other word may be a wish, and goes to the AI."""
    said = said.strip().replace("\u2019", "'")
    return bool(PRAISE.fullmatch(said) and HAPPY.search(said))


def finish(s):
    """The player likes it. True = back to the menu, False = something is still open."""
    if s.behind:
        ui.warn("Your pedal still has an older version of this preset.")
        send(s)
        if s.said:                                      # a change typed at the write question
            return False
    ui.ok("%s is saved. To work on it again: Edit a preset, in the main menu." % s.rig.d["name"])
    return True


def chat(engine, gear, online, s=None):
    """Returns "menu" or "quit"."""
    while True:
        if s is None:
            s = new_song(engine, gear, online)
            ui.wizard("Have a play, then tell me what you hear. Type done when the tone is good, or help for all the magic words.")
        said, s.said = s.said or ui.ask("You"), ""
        cmd = said.lower().strip(" /.!")
        if not cmd:
            continue
        try:
            if cmd in ("quit", "exit", "q", "bye"):
                return "quit"
            if cmd in ("menu", "back", "home"):
                return "menu"
            if cmd in ("done", "finished", "i'm done", "im done", "all done"):
                if finish(s):
                    return "menu"
                continue
            if happy(said):
                a = ui.yes_or_text("Glad you like it! Done with this one? Or type what to change next.", True)
                if a is True and finish(s):
                    return "menu"
                if a not in (True, False):
                    s.said = a
                continue
            if cmd in ("help", "?"):
                for l in HELP.splitlines():
                    ui.out("  " + l)
            elif cmd == "show":
                show(s.rig)
            elif cmd == "undo":
                if s.undo():
                    ui.ok("Took back the last change.")
                    send(s)
                else:
                    ui.info("This is the first version already.")
            elif new_name(said):
                rig = s.rig.copy()
                rig.d["name"] = new_name(said)
                s.push(rig)
                ui.ok("The preset is now called %s." % rig.d["name"])
                send(s)
            elif cmd == "send":
                send(s, asked=True)
            elif cmd == "file":
                import_help(s)
            elif cmd == "new":
                s = None
            elif cmd == "open":
                s = edit_existing() or s
            elif cmd == "gear":
                gear = pick_gear(engine, online, force_menu=True)
                save_json(path("config.json"), dict(load_json(path("config.json"), {}), gear=gear["name"]))
                show_gear(gear)
                ui.info("Used for new presets. The one that is open stays as it is.")
            else:
                tweak(engine, s, gear, said)
        except EngineError as e:
            ui.err(str(e))
            if engine.proc and engine.proc.poll() is not None:
                engine.start()


# ---------------------------------------------------------------- the main menu
def config(**new):
    cfg = load_json(path("config.json"), {})
    if new:
        cfg.update(new)
        save_json(path("config.json"), cfg)
    return cfg


def check_settings(gear, quiet=False):
    """What on the pedal itself does not suit this rig. quiet = one line at the start, only for news."""
    why = pedal.connected()
    if why and quiet:
        return []
    if why:
        ui.head("HX Stomp settings")
        ui.info("I cannot read the pedal itself (%s), so here is what suits your rig. Please compare:" % why)
        for name, want, why, where in settings.checklist(gear):
            ui.out("  %s%-22s%s %s" % (ui.GOLD, name, ui.R, want))
            ui.info("  Why: %s. Where: %s." % (why, where))
        return []
    try:
        os.makedirs(path("backups"), exist_ok=True)
        with ui.Spinner("looking at the pedal's settings"):
            found = settings.advice(settings.read(path("backups")), gear)
    except pedal.PedalError as e:
        if not quiet:
            ui.err("%s." % e)
        return []
    fine = config().get("settings_fine", [])
    news = [a for a in found if a["key"] not in fine]
    if quiet:
        return news
    ui.head("HX Stomp settings")
    if not found:
        ui.ok("Everything I can check suits your rig: input, output, loop, volume knob, snapshots, global EQ.")
        return []
    ui.info("%s for your rig (%s). These settings count for every preset. I change nothing without your yes." % (
        "One thing to look at" if len(found) == 1 else "%d things to look at" % len(found), gear.get("name", "?")))
    warned = False
    for a in found:
        ui.out()
        ui.out("  %s%s: %s%s   recommended: %s%s%s%s" % (ui.RED if a["level"] == "fix" else ui.GOLD, a["name"], a["now"], ui.R, ui.GREEN, a["to"], ui.R,
                                                      "" if a["level"] == "fix" else "   (worth a try)"))
        ui.say("Why: " + a["text"])
        if a["set"]:
            if not warned:
                ui.say("%sTurn your volume down%s before you say yes; the loudness can change." % (ui.GOLD, ui.R))
            warned = True
            if ui.yes("Change %s from %s to %s?" % (a["name"], a["now"], a["to"]), a["level"] == "fix"):
                try:
                    with ui.Spinner("changing it on the pedal"):
                        settings.change(a["set"])
                    ui.ok("%s is now %s, checked on the pedal. To change it back: %s." % (a["name"], a["to"], a["where"]))
                    fine = [k for k in fine if k != a["key"]]
                except pedal.PedalError as e:
                    ui.err("%s. Please set it on the pedal: %s." % (e, a["where"]))
                continue
            ui.info("Left on %s. I stop mentioning it at the start; you still find it here." % a["now"])
        else:
            ui.info("Where: " + a["where"])
            if not ui.yes("Is it like this on purpose?", False):
                continue
        fine = fine + [a["key"]] if a["key"] not in fine else fine
    config(settings_fine=fine)
    return []


def offer_updates(engine, back):
    """A yes or no for each new thing the check at the start found. True if the program must start again."""
    found = back.take()
    if not found:
        return False
    cfg, today = config(), time.strftime("%Y-%m-%d")
    app, m, f = found["app"], found["model"], found["fretwire"]

    def answered(what, version):
        a = config().get("updates_answered", {}).get(what) or {}
        return a.get("version") == version and a.get("until") in ("", today)

    def remember(what, version, until):            # until "" = do not ask about this version again
        config(updates_answered=dict(config().get("updates_answered", {}), **{what: {"version": version, "until": until}}))

    if updates.newer(f) and not answered("fretwire", f["version"]):      # first, because installing Tone Wizard restarts it
        ui.say("%sfretwire %s%s is out (you have %s). It is the program that writes to your pedal. It is not part of Tone Wizard, so you install it yourself: %s" % (
            ui.GOLD, f["version"], ui.R, f["have"], f["url"]))
        ui.info("Tone Wizard was tested with fretwire %s. If everything works, there is no hurry." % updates.FRETWIRE)
        go = ui.yes("Open its download page?", False)
        remember("fretwire", f["version"], today if go else "")
        if go:
            webbrowser.open(f["url"])
    if app and not answered("app", app["version"]):
        ui.say("%sTone Wizard %s%s is out (you have %s)." % (ui.GOLD, app["version"], ui.R, open(VERSION_FILE).read().strip()))
        for l in app["notes"].splitlines()[:12]:
            ui.info(l)
        if ui.yes("Install it now? Your rigs and presets stay."):
            engine.stop()
            if updates.install_app(HOME, app["version"]):
                return True
        else:
            remember("app", app["version"], today)
            ui.info("I will ask again tomorrow.")
    if m and m["file"] == cfg.get("model") and not answered("model", m["sha"]):
        ui.say("The makers of your AI model %s published a newer file (%.1f GB). It should be the same or a little better; Tone Wizard was tested with the one you have." % (
            m["name"], m["bytes"] / 1e9))
        if ui.yes("Download it?", False):
            engine.stop()
            if updates.install_model(HOME, m):
                config(model_sha=m["sha"])
                ui.ok("Your AI model is up to date.")
        else:
            remember("model", m["sha"], "")
    return False


def menu(engine, gear, online, back, notices):
    """One round of the main menu. Returns the gear, or None to quit, or "restart"."""
    setup = os.path.join(updates.APP, "installer", "setup.py")
    if offer_updates(engine, back):
        return "restart"
    ui.head("What do you want to do?")
    if notices:
        ui.warn("%d setting%s on your pedal may not suit your rig. See the settings check." % (len(notices), "" if len(notices) == 1 else "s"))
    items = [("new", "Make a new preset from a song"), ("edit", "Edit a preset I already have"), ("settings", "Check my HX Stomp's settings"),
             ("gear", "My rig: %s (switch or add)" % gear["name"])] + (
                 [("model", "Change the AI model")] if os.path.exists(setup) else []) + [("quit", "Quit")]
    pick = items[ui.choose("Choose", [t for _, t in items])][0]
    if pick == "quit":
        return None
    if pick in ("new", "edit"):
        s = None
        if pick == "edit":
            s = edit_existing()
            if not s:
                return gear
        engine.start()
        if chat(engine, gear, online, s) == "quit":
            return None
        return load_gear(config().get("gear")) or gear          # it may have been switched while talking
    if pick == "settings":
        check_settings(gear)
        notices.clear()
    elif pick == "gear":
        gear = pick_gear(engine, online, force_menu=True)
        config(gear=gear["name"])
        show_gear(gear)
    elif pick == "model":
        engine.stop()
        if subprocess.call([sys.executable, "-I", "-B", "-X", "utf8", setup, "--models-only", "--dir", HOME]) == 0:
            engine.use(path("models", os.path.basename(config()["model"])))
    return gear


def looked_up_before():
    """A saved rig with web sources: the player said yes to web searches in an earlier install."""
    d = path("gear")
    rigs = [load_json(os.path.join(d, f)) for f in (os.listdir(d) if os.path.isdir(d) else []) if f.endswith(".json")]
    return any(isinstance(g, dict) and (g.get("notes") or {}).get("sources") for g in rigs)


def load_gear(name):
    g = load_json(path("gear", filename(name or "") + ".json"))
    if g and "bias" in g:
        brain.fix_feed(g, FEEDS)
        return g
    return None


def main():
    ap = argparse.ArgumentParser(prog="tonewizard", description="Local AI that builds HX Stomp presets from a song name.")
    ap.add_argument("--offline", action="store_true", help="never use the internet")
    ap.add_argument("--model", help="use another model file from the models folder")
    a = ap.parse_args()
    version = open(VERSION_FILE).read().strip()
    ui.banner(version)
    cfg = config()
    model = a.model or cfg.get("model")
    if not model:
        ui.err("No AI model is set up yet. Run the installer first.")
        return 1
    engine = Engine(path("engine", cfg.get("engine") or hw.scan()["engine"]), path("models", os.path.basename(model)), path("engine.log"))
    restart = False
    try:
        if "web" not in cfg and looked_up_before():
            cfg = config(web=True)
        if "web" not in cfg and not a.offline:
            ui.say("To find out what gear a record used, I can search the web. Only song, artist and gear names are sent (to DuckDuckGo and the pages it finds). "
                   "The AI itself always runs on this computer.")
            cfg = config(web=ui.yes("Allow web searches?"))
        online = cfg.get("web", False) and not a.offline
        back = updates.Background(cfg, version, cfg.get("check_updates", True) and not a.offline)
        gear = load_gear(cfg.get("gear")) or pick_gear(engine, online)
        config(gear=gear["name"])
        notices = check_settings(gear, quiet=True)
        back.wait(6)                               # still busy after that: it asks the next time the menu comes up
        while gear and gear != "restart":
            try:
                gear = menu(engine, gear, online, back, notices)
            except EngineError as e:
                ui.err(str(e))
        restart = gear == "restart"
    except KeyboardInterrupt:
        ui.out()
    except EngineError as e:
        ui.err(str(e))
        return 1
    finally:
        engine.stop()
    if restart:
        ui.say("Starting the new version...")
        return subprocess.call([sys.executable, "-B", "-X", "utf8", "-m", "tonewizard"] + sys.argv[1:])
    ui.wizard("May your mids never be scooped. Farewell!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

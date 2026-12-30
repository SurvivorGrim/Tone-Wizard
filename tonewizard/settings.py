"""Look at the HX Stomp's own global settings and say which ones do not suit the player's rig.
Writes one only through change(), after the player said yes to exactly that one.

The numbers are the ones the fretwire project identified on a real HX Stomp; the advice follows the HX Stomp manual.
"""
import os
import re

from . import brain, pedal

IO = "press both PAGE buttons, then Global Settings > Ins/Outs, page %d, knob %d"
PREF = "press both PAGE buttons, then Global Settings > Preferences, page %d, knob %d"
EQ = "press both PAGE buttons, then Global EQ (knob 3); press the upper knob to switch it off"
INPUT, SEND_L, OUTPUT, EDITS, TRIM, RETURN, VOLUME, PHONES, EQ_ON = 31, 2, 94, 73, 153, 154, 156, 158, 203
SEND_R = 3
GEQ = {192: "low", 195: "mid", 198: "high"}


def parse(text):
    """'31<tab>true' lines -> {31: True}"""
    out = {}
    for n, v in re.findall(r"^(\d+)\s+(\S+)$", text, re.M):
        try:
            out[int(n)] = {"true": True, "false": False}[v] if v in ("true", "false") else None if v == "nil" else float(v)
        except ValueError:
            pass
    return out


def read(folder):
    """All settings of the connected pedal"""
    f = os.path.join(folder, "settings.txt")
    pedal._run("settings-dump", f, timeout=60)
    with open(f, encoding="utf-8") as h:
        v = parse(h.read())
    if INPUT not in v:
        raise pedal.PedalError("the pedal did not tell its settings")
    return v


def change(new):
    """{setting number: value} -> written to the pedal, each one read back"""
    for i, want in new.items():
        pedal._run("setting-set", i, "%g" % want)
        m = re.search(r"^%d = (\S+)" % i, pedal._run("setting-get", i), re.M)
        now = parse("%d %s" % (i, m[1])).get(i) if m else None
        if now is None or abs(float(now) - float(want)) > 0.05:
            raise pedal.PedalError("the pedal did not take the change")


def pickup_kind(g):
    p = g.get("pickups", "").lower()
    return "passive" if "passive" in p or re.search(r"single coil|p-?90", p) else "active" if "active" in p else "unknown"


def advice(v, g):
    """[{"key", "level": "fix" / "look", "name", "now", "to", "set", "text", "where"}], the important ones first.
    "to" is the recommended choice as the pedal calls it, "set" the same as {setting number: value}, "text" says why."""
    out, feed, pickups = [], brain.feed_kind(g), pickup_kind(g)

    def add(i, level, name, now, to, value, text, where):
        out.append({"key": "%d=%s" % (i, v.get(i)), "level": level, "name": name, "now": now, "to": to, "set": {i: value}, "text": text, "where": where})
    if v.get(INPUT) is True:
        if pickups == "passive":
            add(INPUT, "fix", "Input Level", "Line", "Inst", 0, "A guitar with passive pickups needs \"Inst\". On \"Line\" the pedal hears a weak guitar, so amps sound thin and have less gain.", IO % (1, 1))
        else:
            add(INPUT, "look", "Input Level", "Line", "Inst", 0, "\"Line\" is only meant for very loud active pickups. It turns the guitar down before the amp models, so everything has less gain. "
                "If presets sound weak, try \"Inst\": all your presets then get more gain. Keep what sounds better.", IO % (1, 1))
    if v.get(OUTPUT) is True and feed == 2:
        add(OUTPUT, "fix", "Output Level", "Line", "Inst", 0, "You play into the front of an amp. That wants \"Inst\"; \"Line\" can overload it.", IO % (1, 2))
    if v.get(OUTPUT) is False and feed == 1 and not re.search(r"headphone", g.get("amp", ""), re.I):
        add(OUTPUT, "look", "Output Level", "Inst", "Line", 1, "For an audio interface, mixer or studio monitors use \"Line\", for less noise. Turn the volume down first, it gets louder. "
            "On the USB or headphone output it makes no difference.", IO % (1, 2))
    if v.get(RETURN) == 1:
        loop = bool(g.get("loop"))
        add(RETURN, "fix" if loop else "look", "Return Type", "Aux In", "Return", 0, ("Your gear in SEND / RETURN cannot work like this: " if loop else "") +
            "the return jacks are set to play music along, not to be an effects loop. Choose \"Return\" for a loop.", IO % (2, 2))
    if g.get("loop") and SEND_L in v and v[SEND_L] is not None:
        now = "Line" if v[SEND_L] else "Inst"
        pedalish = re.search(r"\bpedal\b|stomp ?box", g.get("outboard", "") + g["loop"], re.I)
        rackish = re.search(r"\brack|studio|\b19\"", g.get("outboard", "") + g["loop"], re.I)
        if v[SEND_L] and pedalish or not v[SEND_L] and rackish:
            add(SEND_L, "look", "Send/Return", now, "Inst" if v[SEND_L] else "Line", int(not v[SEND_L]), "In the loop, \"Inst\" is right for stomp boxes and \"Line\" for studio or rack gear. "
                "The wrong one makes the loop too loud and harsh, or too quiet and noisy.", IO % (1, 3))
            if v.get(SEND_R) == v[SEND_L]:
                out[-1]["set"][SEND_R] = int(not v[SEND_L])           # left and right belong together
    if v.get(VOLUME) == 1:
        add(VOLUME, "fix" if feed != 1 else "look", "Volume Controls", "Phones", "Main+HP", 2, "The big VOLUME knob only changes the headphones; the main output is always at full level. Choose \"Main+HP\" to control both.", IO % (3, 2))
    if v.get(PHONES) == 2:
        add(PHONES, "look", "Phones Monitor", "Send", "Main L/R", 1, "The headphones play the SEND, not your main sound. Normally this is \"Main L/R\".", IO % (3, 1))
    if v.get(EDITS) == 1:
        add(EDITS, "fix", "Snapsht Edits", "Discard", "Recall", 0, "Changes you make in a snapshot are lost as soon as you switch to another one. Tone Wizard needs \"Recall\" to write presets over USB.", PREF % (1, 2))
    if v.get(TRIM):
        add(TRIM, "look", "USB In 1/2 Trim", "%+.1f dB" % v[TRIM], "0 dB", 0, "This changes the loudness of sound coming from your computer. Normal is 0 dB.", IO % (2, 3))
    bent = ["%s %+.1f dB" % (n, v[i]) for i, n in GEQ.items() if v.get(i)]
    bent += ["low cut %.0f Hz" % v[199]] if (v.get(199) or 0) > 20 else []
    bent += ["high cut %.0f Hz" % v[200]] if 0 < (v.get(200) or 0) < 20000 else []
    if bent and v.get(EQ_ON) not in (False, 0):
        on = bool(v.get(EQ_ON))
        out.append({"key": "eq=" + ",".join(bent), "level": "look", "name": "Global EQ", "now": ("on, " if on else "") + ", ".join(bent), "to": "off",
                    "set": {EQ_ON: 0} if on else {}, "where": EQ, "text": "It colours every preset, also the ones made here, so nothing sounds the way it was built. "
                    + ("Switched off, its own settings stay for later." if on else "I cannot see whether it is on.")})
    return sorted(out, key=lambda a: a["level"] != "fix")


def checklist(g):
    """What to look for by hand, when the pedal cannot be read: [(setting, value, why, where)]"""
    feed, pickups = brain.feed_kind(g), pickup_kind(g)
    rows = [("Input Level", "Inst" + (" (or Line, if your active pickups sound too hot)" if pickups != "passive" else ""),
             "on Line the pedal hears a weaker guitar, so amps have less gain", IO % (1, 1)),
            ("Output Level", {0: "Inst into an amp's effects return; Line if the power amp or return is made for line level", 1: "Line for an interface, mixer or monitors",
                              2: "Inst"}[feed], "too low is noisy, too high overloads what comes after the pedal", IO % (1, 2)),
            ("Volume Controls", "Main+HP", "on Phones the big knob leaves the main output at full level", IO % (3, 2)),
            ("Phones Monitor", "Main L/R", "otherwise the headphones do not play your main sound", IO % (3, 1)),
            ("Snapsht Edits", "Recall", "on Discard, changes in a snapshot are lost when you switch", PREF % (1, 2)),
            ("Global EQ", "off, unless you set it on purpose", "it colours every preset", EQ)]
    if g.get("loop"):
        rows[2:2] = [("Send/Return L and R", "Inst for stomp boxes, Line for studio or rack gear", "the wrong one makes the loop too loud or too quiet", IO % (1, 3)),
                     ("Return Type", "Return", "on Aux In your loop does not work", IO % (2, 2))]
    return rows

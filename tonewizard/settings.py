"""Look at the HX Stomp's own global settings and say which ones do not suit the player's rig. Only reads, never writes.

The numbers are the ones the fretwire project identified on a real HX Stomp; the advice follows the HX Stomp manual.
"""
import os
import re

from . import brain, pedal

IO = "press both PAGE buttons, then Global Settings > Ins/Outs, page %d, knob %d"
PREF = "press both PAGE buttons, then Global Settings > Preferences, page %d, knob %d"
EQ = "press both PAGE buttons, then Global EQ (knob 3); press the upper knob to switch it off"
INPUT, SEND_L, OUTPUT, EDITS, TRIM, RETURN, VOLUME, PHONES = 31, 2, 94, 73, 153, 154, 156, 158
GEQ = {192: "low", 195: "mid", 198: "high"}
WANTED = [INPUT, SEND_L, OUTPUT, EDITS, TRIM, RETURN, VOLUME, PHONES, 199, 200] + list(GEQ)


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


def pickup_kind(g):
    p = g.get("pickups", "").lower()
    return "passive" if "passive" in p or re.search(r"single coil|p-?90", p) else "active" if "active" in p else "unknown"


def advice(v, g):
    """[{"key", "level": "fix" / "look", "name", "now", "text", "where"}], the important ones first"""
    out, feed, pickups = [], brain.feed_kind(g), pickup_kind(g)

    def add(i, level, name, now, text, where):
        out.append({"key": "%d=%s" % (i, v.get(i)), "level": level, "name": name, "now": now, "text": text, "where": where})
    if v.get(INPUT) is True:
        if pickups == "passive":
            add(INPUT, "fix", "Input Level", "Line", "A guitar with passive pickups needs \"Inst\". On \"Line\" the pedal hears a weak guitar, so amps sound thin and have less gain.", IO % (1, 1))
        else:
            add(INPUT, "look", "Input Level", "Line", "\"Line\" is only meant for very loud active pickups. It turns the guitar down before the amp models, so everything has less gain. "
                "If presets sound weak, try \"Inst\": all your presets then get more gain. Keep what sounds better.", IO % (1, 1))
    if v.get(OUTPUT) is True and feed == 2:
        add(OUTPUT, "fix", "Output Level", "Line", "You play into the front of an amp. That wants \"Inst\"; \"Line\" can overload it.", IO % (1, 2))
    if v.get(OUTPUT) is False and feed == 1 and not re.search(r"headphone", g.get("amp", ""), re.I):
        add(OUTPUT, "look", "Output Level", "Inst", "For an audio interface, mixer or studio monitors use \"Line\", for less noise. Turn the volume down first, it gets louder. "
            "On the USB or headphone output it makes no difference.", IO % (1, 2))
    if v.get(RETURN) == 1:
        loop = bool(g.get("loop"))
        add(RETURN, "fix" if loop else "look", "Return Type", "Aux In", ("Your gear in SEND / RETURN cannot work like this: " if loop else "") +
            "the return jacks are set to play music along, not to be an effects loop. Choose \"Return\" for a loop.", IO % (2, 2))
    if g.get("loop") and SEND_L in v and v[SEND_L] is not None:
        now = "Line" if v[SEND_L] else "Inst"
        pedalish = re.search(r"\bpedal\b|stomp ?box", g.get("outboard", "") + g["loop"], re.I)
        rackish = re.search(r"\brack|studio|\b19\"", g.get("outboard", "") + g["loop"], re.I)
        if v[SEND_L] and pedalish or not v[SEND_L] and rackish:
            add(SEND_L, "look", "Send/Return", now, "In the loop, use \"Inst\" for stomp boxes and \"Line\" for studio or rack gear. Send/Return R is one page further.", IO % (1, 3))
    if v.get(VOLUME) == 1:
        add(VOLUME, "fix" if feed != 1 else "look", "Volume Controls", "Phones", "The big VOLUME knob only changes the headphones; the main output is always at full level. Choose \"Main+HP\" to control both.", IO % (3, 2))
    if v.get(PHONES) == 2:
        add(PHONES, "look", "Phones Monitor", "Send", "The headphones play the SEND, not your main sound. Normally this is \"Main L/R\".", IO % (3, 1))
    if v.get(EDITS) == 1:
        add(EDITS, "fix", "Snapsht Edits", "Discard", "Changes you make in a snapshot are lost as soon as you switch to another one. Tone Wizard needs \"Recall\" to write presets over USB.", PREF % (1, 2))
    if v.get(TRIM):
        add(TRIM, "look", "USB In 1/2 Trim", "%+.1f dB" % v[TRIM], "This changes the loudness of sound coming from your computer. Normal is 0 dB.", IO % (2, 3))
    bent = ["%s %+.1f dB" % (n, v[i]) for i, n in GEQ.items() if v.get(i)]
    bent += ["low cut %.0f Hz" % v[199]] if (v.get(199) or 0) > 20 else []
    bent += ["high cut %.0f Hz" % v[200]] if 0 < (v.get(200) or 0) < 20000 else []
    if bent:
        out.append({"key": "eq=" + ",".join(bent), "level": "look", "name": "Global EQ", "now": ", ".join(bent),
                    "text": "If the Global EQ is on, it colours every preset, also the ones made here. I cannot see whether it is on.", "where": EQ})
    return sorted(out, key=lambda a: a["level"] != "fix")


def checklist(g):
    """What to look for by hand, when the pedal cannot be read: [(setting, value, where)]"""
    feed, pickups = brain.feed_kind(g), pickup_kind(g)
    rows = [("Input Level", "Inst" + (" (or Line, if your active pickups sound too hot)" if pickups != "passive" else ""), IO % (1, 1)),
            ("Output Level", {0: "Inst into an amp's effects return; Line if the power amp or return is made for line level", 1: "Line for an interface, mixer or monitors",
                              2: "Inst"}[feed], IO % (1, 2)),
            ("Volume Controls", "Main+HP", IO % (3, 2)), ("Phones Monitor", "Main L/R", IO % (3, 1)), ("Snapsht Edits", "Recall", PREF % (1, 2)),
            ("Global EQ", "off, unless you set it on purpose", EQ)]
    if g.get("loop"):
        rows[2:2] = [("Send/Return L and R", "Inst for stomp boxes, Line for studio or rack gear", IO % (1, 3)), ("Return Type", "Return", IO % (2, 2))]
    return rows

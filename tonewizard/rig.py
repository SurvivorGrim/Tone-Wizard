"""The tone itself: blocks, knobs and three snapshots, in the units a player uses.

The AI only proposes values. Everything here is plain arithmetic: it checks names and ranges, applies the
gear profile, and keeps the preset inside what an HX Stomp can run (8 blocks, one DSP, two amps).
"""
import copy
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CAT = json.load(open(os.path.join(HERE, "data", "catalog.json"), encoding="utf-8"))
ROLES = ["loop", "gate", "comp", "drive", "amp1", "amp2", "cab", "eq", "mod", "delay", "reverb"]   # signal order
GROUP = {r: r for r in ROLES}
GROUP.update(amp1="amp", amp2="amp")
MODEL = {g: {m["name"]: m for m in ms} for g, ms in CAT.items()}
ALWAYS_ON = {"eq", "cab"}
HIDE = {"SyncSelect1", "TempoSync1", "Headroom", "Hum", "Ripple", "Scale", "Spread"}      # knobs nobody asks for
MAX_BLOCKS, MAX_DSP = 8, 74.8          # the pedal refuses a preset at about 75
SLOTS = 126                            # 01A .. 42C

ALIAS = {   # what the AI calls a knob -> the first group of real knobs the model has
    "amp": {"drive": [["Drive", "Gain", "PreGain", "LeadGain", "LeadDrive", "BrtDrive", "NrmDrive", "Ch1Drive", "Ch2Drive",
                       "Drive 1", "Drive 2", "DriveNorm", "DriveBright", "Drive2"]],
            "bass": [["Bass", "Low"]], "mid": [["Mid"]], "treble": [["Treble", "High"], ["Tone"]], "presence": [["Presence"]]},
    "drive": {"gain": [["Gain", "Drive", "Fuzz", "Sustain", "Gain 1"]],
              "tone": [["Tone", "Tone 1"], ["Treble"], ["Filter"], ["HiCut"], ["Spectrum"], ["Attack"]],
              "level": [["Level", "Level 1"], ["Volume"], ["Boost"]]},
    "delay": {"ms": [["Time"]], "feedback": [["Feedback"]], "mix": [["Mix"]]},
    "reverb": {"decay": [["Decay"]], "mix": [["Mix"]]},
    "mod": {"rate": [["Rate"], ["Speed"], ["VibratoRate"]],
            "depth": [["Depth"], ["Intensity"], ["Width"], ["Range"], ["ChorusIntensity"], ["Color"]], "mix": [["Mix"]]},
    "eq": {"low": [["LowGain"]], "mid": [["MidGain"]], "high": [["HighGain"]], "level": [["Level"]],
           "low_hz": [["LowFreq"]], "mid_hz": [["MidFreq"]], "high_hz": [["HighFreq"]],
           "low_cut": [["LowCut"]], "high_cut": [["HighCut"]]},
}
# knobs that work backwards: turning them up makes the sound darker
INVERTED = {("Teemah!", "Treble"), ("Vermin Dist", "Filter"), ("Ratatouille Dist", "Filter"), ("Alpaca Rouge", "HiCut")}


# amps that really are clean with the drive low. On every other model low drive is only less distortion.
CLEANABLE = {m["name"] for m in CAT["amp"] if re.search(
    r"^(US (Deluxe|Double|Super|Princess)|Jazz Rivet|Essex A|A30 Fawn|Matchstick|Tweed Blues|WhoWatt|Line 6 Clarity|Cali Texas Ch 1$|Cali IV Rhythm 1$)|Clean$", m["name"])}
CLEAN_AMP = "US Double Nrm"            # the most headroom for the least DSP


# ---------------------------------------------------------------- units
def to_device(p, v):
    if p["unit"] == "bool":
        return bool(v)
    v = float(v)
    v = {"0-10": v / 10, "%": v / 100, "ms": v / 1000}.get(p["unit"], v)
    v = max(p["min"], min(p["max"], v))
    return int(round(v)) if p["unit"] == "int" else round(v, 5)


def to_human(p, v):
    if p["unit"] in ("bool", "int"):
        return v
    v = {"0-10": v * 10, "%": v * 100, "ms": v * 1000}.get(p["unit"], v)
    return round(v, 1 if abs(v) < 100 else 0)


def limits(p):
    return to_human(p, p["min"]), to_human(p, p["max"])


def fmt(p, v):
    if p["unit"] == "bool":
        return "on" if v else "off"
    s = ("%+g" if p["unit"] == "dB" else "%g") % round(v, 2)
    return s + {"%": "%", "ms": " ms", "dB": " dB", "Hz": " Hz"}.get(p["unit"], "")


# ---------------------------------------------------------------- slots
def slot_index(text):
    """'2B', '02b' -> 4. None if it isn't a slot on the pedal."""
    t = text.strip().upper().replace(" ", "")
    if len(t) < 2 or not t[:-1].isdigit() or t[-1] not in "ABC":
        return None
    i = (int(t[:-1]) - 1) * 3 + "ABC".index(t[-1])
    return i if 0 <= i < SLOTS else None


def slot_name(i):
    return "%02d%s" % (i // 3 + 1, "ABC"[i % 3])


# ---------------------------------------------------------------- a rig
class Rig:
    """blocks: {role: {"model": name, "set": {knob: value}}}   (base values, player units)
    snaps:  [{"name", "on": {role: bool}, "set": {role: {knob: value}}}]   (only what differs from the base)"""

    def __init__(self, d=None):
        self.d = d or {"name": "New Tone", "blocks": {}, "snaps": [], "output": {"pan": 0.5, "level": 0.0},
                       "input_gate": None, "info": {}}

    def copy(self):
        return type(self)(copy.deepcopy(self.d))

    blocks = property(lambda s: s.d["blocks"])
    snaps = property(lambda s: s.d["snaps"])

    def roles(self):
        return [r for r in ROLES if r in self.blocks]

    foreign = ""                           # see existing.py

    def slots(self):
        """{role: number of the block on the pedal}"""
        return {r: n for n, r in enumerate(self.roles(), 1)}

    def model(self, role):
        return MODEL[GROUP[role]][self.blocks[role]["model"]]

    def get(self, role, knob, snap=None):
        if snap is not None and knob in self.snaps[snap]["set"].get(role, {}):
            return self.snaps[snap]["set"][role][knob]
        b = self.blocks[role]
        p = self.model(role)["params"][knob]
        return b["set"].get(knob, to_human(p, p["def"]))

    def put(self, role, knob, value, snaps=None):
        """Set a knob for some snapshots (None = all). Returns the value after limits."""
        p = self.model(role)["params"][knob]
        v = to_human(p, to_device(p, value))
        every = range(len(self.snaps))
        want = {i: (v if snaps is None or i in snaps else self.get(role, knob, i)) for i in every}
        if len({json.dumps(x) for x in want.values()}) <= 1:
            self.blocks[role]["set"][knob] = v
            for s in self.snaps:
                s["set"].get(role, {}).pop(knob, None)
        else:
            self.blocks[role]["set"][knob] = want[0]
            for i in every:
                self.snaps[i]["set"].setdefault(role, {})[knob] = want[i]
        return v

    def alias(self, role, name):
        have = self.model(role)["params"]
        for group in ALIAS[GROUP[role]].get(name, []):
            hit = [k for k in group if k in have]
            if hit:
                return hit
        return []

    def put_alias(self, role, name, value, snaps=None):
        for k in self.alias(role, name):
            p, v = self.model(role)["params"][k], float(value)
            if (self.blocks[role]["model"], k) in INVERTED:
                v = 10 - v
            if GROUP[role] in ("mod", "drive") and p["unit"] not in ("0-10", "%", "ms"):   # 0-10 idea on a knob with other units
                lo, hi = p["min"], p["max"]
                if p["unit"] in ("int", "bool"):
                    continue
                v = lo * (hi / lo) ** (v / 10) if lo > 0 else lo + (hi - lo) * v / 10
            elif GROUP[role] == "mod" and p["unit"] == "%" and name != "mix":
                v *= 10
            self.put(role, k, v, snaps)

    def add(self, role, model, on=True):
        """Put a model in a role. Knobs with the same name carry over when swapping."""
        old = self.blocks.get(role)
        new = MODEL[GROUP[role]][model]
        keep = {k: v for k, v in (old or {"set": {}})["set"].items() if k in new["params"] and GROUP[role] != "amp"}
        if old and GROUP[role] == "amp":      # tone stack carries over, output knobs start at the new amp's own values
            for a in ALIAS["amp"]:
                src = self.alias(role, a)
                if src:
                    vals = [self.get(role, src[0], i) for i in range(len(self.snaps))]
                    keep[a] = vals
        self.blocks[role] = {"model": model, "set": {} if GROUP[role] == "amp" else keep}
        for s in self.snaps:
            prev = s["set"].pop(role, {})
            if GROUP[role] != "amp":
                kept = {k: v for k, v in prev.items() if k in new["params"]}
                if kept:
                    s["set"][role] = kept
            s["on"].setdefault(role, on)
        if GROUP[role] == "amp":
            for a, vals in keep.items():
                for i, v in enumerate(vals):
                    self.put_alias(role, a, v, [i])

    def remove(self, role):
        self.blocks.pop(role, None)
        for s in self.snaps:
            s["on"].pop(role, None)
            s["set"].pop(role, None)

    def switch(self, role, snap, on):
        s = self.snaps[snap]["on"]
        if role in ("amp1", "amp2"):          # exactly one amp sounds at a time
            other = "amp2" if role == "amp1" else "amp1"
            if other not in self.blocks:
                s[role] = True
                return
            s[role], s[other] = on, not on
        else:
            s[role] = True if role in ALWAYS_ON else on

    def drive(self, snap):
        """How far the amp that sounds in this snapshot is turned up, 0-10."""
        role = self.live_amp(snap)
        return max(self.get(role, k, snap) for k in self.alias(role, "drive"))

    def live_amp(self, snap):
        return "amp2" if "amp2" in self.blocks and self.snaps[snap]["on"].get("amp2") else "amp1"

    def room_for_amp(self, only):
        """The amp slot that can be used for these snapshots alone, or None. Another sound may have to move to
        the amp that stays, but never a heavy sound to a clean amp or the other way round."""
        others = [i for i in range(len(self.snaps)) if i not in only]
        for free, stays in (("amp2", "amp1"), ("amp1", "amp2")):
            if not others:
                return "amp1"
            if stays in self.blocks and all(
                    self.live_amp(i) == stays or (self.drive(i) < 4.5) == (self.blocks[stays]["model"] in CLEANABLE) for i in others) \
                    and any(self.live_amp(i) == stays for i in others):
                if free not in self.blocks or all(self.live_amp(i) == stays for i in others):
                    return free
        for free, stays in (("amp2", "amp1"), ("amp1", "amp2")):       # both are taken: somebody has to move
            if stays in self.blocks and self.live_amp(others[0]) == stays and all(
                    self.live_amp(i) == stays or (self.drive(i) < 4.5) == (self.blocks[stays]["model"] in CLEANABLE) for i in others):
                return free
        return None

    def own_amp(self, only, model):
        """Give these snapshots an amp of their own. Every sound keeps its tone knobs. Returns the slot, or None if there is no room."""
        free = self.room_for_amp(only)
        if not free:
            return None
        stays = "amp1" if free == "amp2" else "amp2"
        every = range(len(self.snaps))
        tone = {i: {a: self.get(self.live_amp(i), self.alias(self.live_amp(i), a)[0], i) for a in ALIAS["amp"] if self.alias(self.live_amp(i), a)} for i in every}
        moved = [i for i in every if i not in only and self.live_amp(i) != stays]
        self.blocks.pop(free, None)
        for s in self.snaps:
            s["set"].pop(free, None)
        self.add(free, model, on=False)
        for i in every:
            self.switch(free, i, i in only)
        for i in list(only) + moved:
            for a, v in tone[i].items():
                self.put_alias(free if i in only else stays, a, v, [i])
        return free

    def make_clean(self, only):
        """Turn these snapshots into truly clean sounds. True if that worked."""
        if any(self.blocks[self.live_amp(i)]["model"] not in CLEANABLE for i in only) and not self.own_amp(only, CLEAN_AMP):
            return False
        for i in only:
            self.put_alias(self.live_amp(i), "drive", max(2, min(3.2, self.drive(i))), [i])
            for r in ("drive", "gate"):
                if r in self.blocks:
                    self.switch(r, i, False)
        return True

    def wake(self):
        """Drive, Master and Ch Vol are volume knobs too: at zero the amp is silent. Returns what had to be turned up."""
        log = []
        for i, s in enumerate(self.snaps):
            role = self.live_amp(i)
            gains = self.alias(role, "drive")
            low = 2 if self.blocks[role]["model"] in CLEANABLE else 1
            for knobs in (gains, ["Master"], ["ChVol"]):
                have = [k for k in knobs if k in self.model(role)["params"]]
                if have and max(self.get(role, k, i) for k in have) < low:
                    self.put(role, have[0], low, [i])
                    log.append("%s: %s %s kept at %g, lower is close to silent" % (s["name"], role, have[0], low))
        return log

    def load(self):
        return round(sum(self.model(r)["load"] for r in self.blocks), 2)

    def dsp_percent(self):
        return round(self.load() / 75 * 100)

    # ------------------------------------------------------------ keep it inside the pedal's limits
    def fit(self, keep=()):
        """Make it fit, with the least audible step first. keep = roles the player just asked for: those go last."""
        notes = []
        for r in list(self.roles()):
            if r != "loop" and not any(s["on"].get(r) for s in self.snaps):       # the player's own gear stays reachable
                self.remove(r)
        if "amp1" not in self.blocks and "amp2" in self.blocks:
            self.blocks["amp1"] = self.blocks.pop("amp2")
            for s in self.snaps:
                s["on"]["amp1"] = s["on"].pop("amp2", True)
                if "amp2" in s["set"]:
                    s["set"]["amp1"] = s["set"].pop("amp2")
        over = lambda: len(self.blocks) > MAX_BLOCKS or self.load() > MAX_DSP

        def gate_to_input():
            self.d["input_gate"] = self.get("gate", "Threshold")
            self.remove("gate")
            notes.append("used the pedal's built-in input gate to make room (it is on in every snapshot)")
        if len(self.blocks) > MAX_BLOCKS and "gate" in self.blocks:
            gate_to_input()
        for r in ("amp1", "amp2"):             # the same amp, one input or channel instead of the heavier variant
            twin = lighter(self.blocks[r]["model"]) if r in self.blocks and self.load() > MAX_DSP else None
            if twin:
                notes.append("%s became %s (same amp) to fit the pedal's DSP" % (self.blocks[r]["model"], twin))
                self.add(r, twin)
        if self.load() > MAX_DSP:
            for r, cheap in (("comp", "Deluxe Comp"), ("reverb", "Plate"), ("delay", "Simple Delay")):
                if r in self.blocks and over() and self.model(r)["load"] > MODEL[r][cheap]["load"]:
                    notes.append("%s became %s to fit the pedal's DSP" % (self.blocks[r]["model"], cheap))
                    self.add(r, cheap)
        if self.load() > MAX_DSP and "gate" in self.blocks and self.load() - self.model("gate")["load"] <= MAX_DSP:
            gate_to_input()

        def drop(roles):
            for r in roles:
                if over() and r in self.blocks:
                    notes.append("left out the %s (%s): the pedal has no room for it" % (r, self.blocks[r]["model"]))
                    self.remove(r)
        spare = ("comp", "reverb", "mod", "delay", "drive")
        drop([r for r in spare if r not in keep])
        if self.load() > MAX_DSP and "amp2" in self.blocks:
            room = MAX_DSP - self.load() + self.model("amp2")["load"]
            cheap = max((m for m in CAT["amp"] if m["load"] <= room), key=lambda m: m["load"], default=None)
            if cheap:
                notes.append("%s became %s to fit the pedal's DSP" % (self.blocks["amp2"]["model"], cheap["name"]))
                self.add("amp2", cheap["name"])
        drop(spare)
        if over():
            raise ValueError("this does not fit on the pedal (%d%% DSP)" % self.dsp_percent())
        return notes

    # ------------------------------------------------------------ for people and for the AI
    def table(self, changed=()):
        """[(role, model, knob, unit-formatted value per snapshot)] for knobs worth showing."""
        rows = []
        for r in self.roles():
            m = self.model(r)
            for k in m["order"]:
                p = m["params"].get(k)
                touched = k in self.blocks[r]["set"] or any(k in s["set"].get(r, {}) for s in self.snaps)
                if p and (touched or (r, k) in changed):
                    rows.append((r, m["name"], k, [fmt(p, self.get(r, k, i)) for i in range(len(self.snaps))]))
        return rows


def lighter(name):
    """'Brit Plexi Jump' -> 'Brit Plexi Brt': the same real amp through one input, for less DSP. None if there is no such model."""
    me = MODEL["amp"][name]
    base, _, channel = me["real"].partition(" (")
    want = {"jumped": r"bright|brite|channel 1", "vibrato": r"normal"}.get(channel.rstrip(")").split(" ")[0])
    return next((m["name"] for m in CAT["amp"] if want and m["real"].startswith(base + " (") and re.match(want, m["real"].partition(" (")[2])
                 and m["load"] < me["load"]), None)


def changes(old, new):
    """What differs between two versions, in short lines."""
    out = []
    for r in new.roles() if new.foreign else ROLES:
        a, b = (x.blocks.get(r, {}).get("model") for x in (old, new))
        if a != b:
            out.append("%s: %s -> %s" % (r, a or "nothing", b or "nothing"))
        elif a:
            for i, s in enumerate(new.snaps):
                if bool(s["on"].get(r)) != bool(old.snaps[i]["on"].get(r)):
                    out.append("%s: %s %s" % (s["name"], r, "on" if s["on"].get(r) else "off"))
                out += ["%s: %s %s %s -> %s" % (s["name"], r, k, fmt(p, old.get(r, k, i)), fmt(p, new.get(r, k, i)))
                        for k, p in new.model(r)["params"].items() if old.get(r, k, i) != new.get(r, k, i)]
    return out


# ---------------------------------------------------------------- AI plan -> rig
def clamp(v, lo, hi, default=0.0):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def preset_name(song):
    """At most 16 characters, whole words, small words dropped first."""
    s = short(re.sub(r"\(.*?\)|\[.*?\]", "", song), 60) or short(song, 60)
    if len(s) <= 16:
        return s
    words = [w for w in s.split() if w.lower() not in ("the", "a", "an", "of", "in", "on", "and", "for", "to", "with", "your", "have", "is", "at", "no", "my")] or s.split()
    out = words[0][:16]
    for w in words[1:]:
        if len(out) + 1 + len(w) > 16:
            break
        out += " " + w
    return out


NOTE = {"quarter": 1, "dotted eighth": 0.75, "eighth": 0.5}


def twins(rig):
    """Pairs of snapshots a player could not tell apart."""
    def heard(i):
        return {(r, k): rig.get(r, k, i) for r in rig.roles() if rig.snaps[i]["on"].get(r) for k in rig.model(r)["params"]}
    out = []
    for a, b in ((0, 1), (0, 2), (1, 2)):
        x, y = heard(a), heard(b)
        if x.keys() == y.keys():
            far = sum(abs(float(x[k]) - float(y[k])) / max(0.001, limits(rig.model(k[0])["params"][k[1]])[1] - limits(rig.model(k[0])["params"][k[1]])[0]) for k in x)
            if far < 0.12:
                out.append((rig.snaps[a]["name"], rig.snaps[b]["name"]))
    return out


def ten(v, default=5.0):
    """A 0-10 knob; small models sometimes answer in percent."""
    v = clamp(v, 0, 100, default)
    return v / 10 if v > 10 else v


def short(name, n):
    return " ".join("".join(c for c in str(name) if 32 <= ord(c) < 127).split())[:n].strip()


BIAS_LIMITS = {"drive": (-1.5, 1.5), "bass": (-1.5, 1.5), "mid": (-1.5, 1.5), "treble": (-1.5, 1.5), "presence": (-1.5, 1.5),
               "low_cut": (-40, 60), "high_cut": (-3000, 3000), "gate": (-10, 10)}


def from_plan(plan, gear, bpm=0, dotted=False):
    """Build the first version of a preset: the AI's plan, corrected for this player's gear."""
    r = Rig()
    r.d["name"] = short(plan["name"], 16) or "New Tone"
    bias = {k: clamp(gear.get("bias", {}).get(k, 0), *BIAS_LIMITS[k]) for k in BIAS_LIMITS}
    for i, s in enumerate(plan["snapshots"][:3]):
        r.snaps.append({"name": short(s["name"], 10).upper() or "SNAP %d" % (i + 1), "on": {}, "set": {}})
    use2 = plan["amp2"] in MODEL["amp"] and any(s["amp"] == 2 for s in plan["snapshots"][:3])
    r.add("amp1", plan["amp1"])
    if use2:
        r.add("amp2", plan["amp2"])
    loop = bool(gear.get("loop"))
    if loop:
        r.add("loop", "FX Loop 1")
    r.add("gate", "Noise Gate")
    r.put("gate", "Threshold", clamp(plan.get("gate_db"), -65, -30, -45) + bias["gate"])
    r.put("gate", "Decay", 250)
    r.add("eq", "Parametric")
    for role in ("comp", "drive", "mod", "delay", "reverb"):
        name = plan.get(role, {}).get("model")
        if name in MODEL[role]:
            r.add(role, name)
    if gear.get("cab_sim"):
        amp_cab = {c["id"]: c["name"] for c in CAT["cab"]}.get(r.model("amp1").get("cab"))
        r.add("cab", plan["cab"] if plan.get("cab") in MODEL["cab"] else amp_cab or "4x12 Greenback 25")
        r.put("cab", "LowCut", 85)
        r.put("cab", "HighCut", 8500)
    eq = plan["eq"]
    for a, lo, hi, d in (("low_hz", 120, 400, 250), ("mid_hz", 500, 2500, 1500), ("high_hz", 2500, 6000, 3200)):
        r.put_alias("eq", a, clamp(eq[a], lo, hi, d))
    r.put_alias("eq", "low_cut", clamp(eq["low_cut"], 20, 200, 80) + bias["low_cut"])
    r.put_alias("eq", "high_cut", clamp(eq["high_cut"], 3500, 16000, 9000) + bias["high_cut"])
    if "drive" in r.blocks:
        for a in ("gain", "tone", "level"):
            r.put_alias("drive", a, ten(plan["drive"][a]))
    if "mod" in r.blocks:
        for a in ("rate", "depth"):
            r.put_alias("mod", a, ten(plan["mod"][a], 3))
        r.put_alias("mod", "mix", clamp(plan["mod"]["mix"], 0, 100, 40))
    if "reverb" in r.blocks:
        r.put_alias("reverb", "decay", ten(plan["reverb"]["decay"], 4))
    for i, s in enumerate(plan["snapshots"][:3]):
        amp = "amp2" if use2 and s["amp"] == 2 else "amp1"
        clean = ten(s["knobs"]["drive"]) < 4.5                      # gear differences matter less on a clean sound
        for a in ("drive", "bass", "mid", "treble", "presence"):
            b = bias[a] * (0.6 if a == "drive" and clean else 1)
            v = ten(s["knobs"][a])
            if a == "bass" and ten(s["knobs"]["drive"]) >= 5:
                v = min(v, 5.0)                                # more bass than this turns gain into mud
            r.put_alias(amp, a, clamp(v + b, 0, 10), [i])
        for a in ("low", "mid", "high"):
            top = 0 if a == "low" and not clean else 5
            r.put_alias("eq", a, clamp(s["eq"][a], -5 if a != "mid" or clean else -3, top), [i])
        r.put_alias("eq", "level", clamp(s["eq"]["level"], -4, 3), [i])
        if "delay" in r.blocks:
            ms = clamp(s["delay_ms"], 30, 1200, 380)
            note = "dotted eighth" if dotted and s.get("delay_note") == "free" else s.get("delay_note")
            if bpm and note in NOTE:
                ms = 60000 / bpm * NOTE[note]
            r.put_alias("delay", "ms", ms, [i])
            r.put_alias("delay", "feedback", clamp(s["delay_feedback"], 0, 70, 25), [i])
            r.put_alias("delay", "mix", clamp(s["delay_mix"], 0, 55, 18), [i])
        if "reverb" in r.blocks:
            r.put_alias("reverb", "mix", clamp(s["reverb_mix"], 0, 60, 15), [i])
        r.switch(amp, i, True)
        for role in ("comp", "gate", "drive", "mod", "delay", "reverb"):
            if role in r.blocks:
                r.switch(role, i, bool(s[role]))
        if loop:
            r.switch("loop", i, bool(s.get("loop", True)))
    if loop and not any(s["on"].get("loop") for s in r.snaps):       # never leave the player's own gear out: at least the cleanest sound gets it
        r.switch("loop", min(range(len(r.snaps)), key=lambda i: ten(plan["snapshots"][i]["knobs"]["drive"])), True)
    # a knob of an amp / effect that is silent in a snapshot needs no value of its own there
    for role in list(r.roles()):
        live = [i for i in range(3) if r.snaps[i]["on"].get(role)]
        if live:
            for k in {k for s in r.snaps for k in s["set"].get(role, {})}:
                vals = {json.dumps(r.get(role, k, i)) for i in live}
                if len(vals) == 1:
                    r.put(role, k, r.get(role, k, live[0]))
                else:
                    for i in set(range(3)) - set(live):
                        r.put(role, k, r.get(role, k, live[0]), [i])
    swapped = ""
    clean = [i for i, s in enumerate(plan["snapshots"][:3]) if ten(s["knobs"]["drive"]) < 4.5 and not s["drive"] and not s["gate"] or "CLEAN" in r.snaps[i]["name"]]
    if any(r.blocks[r.live_amp(i)]["model"] not in CLEANABLE for i in clean):       # a clean sound on a high-gain amp never gets clean
        if r.make_clean(clean):
            swapped = "%s got a real clean amp (%s), because the amp I first picked stays distorted even when turned down; the other sounds use %s" % (
                " and ".join(r.snaps[i]["name"] for i in clean), r.blocks[r.live_amp(clean[0])]["model"],
                " and ".join(sorted({r.blocks[r.live_amp(i)]["model"] for i in range(3) if i not in clean})) or "it too")
    r.wake()
    notes = ([swapped] if swapped else []) + r.fit()
    r.d["info"] = {k: plan.get(k, "") for k in ("tuning", "pickup", "why")}
    return r, notes


# ---------------------------------------------------------------- tweaks
def targets(rig):
    """Every knob the AI may turn on this preset, e.g. 'amp1.Drive'."""
    return ["%s.%s" % (r, k) for r in rig.roles() for k in rig.model(r)["order"] if k in rig.model(r)["params"] and k not in HIDE and k not in rig.blocks[r].get("lock", ())] + (
        ["input_gate.Threshold"] if rig.d.get("input_gate") is not None else [])


def apply_edit(rig, edit, output_allowed=False):
    """Apply the AI's edit to a copy. Returns (new rig, [human-readable changes], [refusals])."""
    new, log, no = rig.copy(), [], []
    now, order = [s["name"] for s in new.snaps], edit.get("order")
    if order and order != now and sorted(order) == sorted(now) and len(set(now)) == len(now):
        new.d["snaps"] = [new.snaps[now.index(n)] for n in order]
        log.append("snapshots are now in this order: %s" % ", ".join(order))
    names = [s["name"] for s in new.snaps]

    def which(lst):
        up = [str(x).upper() for x in (lst or ["ALL"])]
        return None if "ALL" in up else [i for i, n in enumerate(names) if n.upper() in up]

    fresh = set()                                      # amps that were just put in
    if edit.get("own_amp"):                            # both amps are in use, and one sound wants another
        only, model = edit["own_amp"]
        was = [new.blocks[new.live_amp(i)]["model"] for i in range(3)]
        fresh.add(new.own_amp(only, model))
        for i in range(3):
            now_on = new.blocks[new.live_amp(i)]["model"]
            if now_on != was[i]:
                log.append("%s: amp %s -> %s" % (names[i], was[i], now_on))
    for sw in edit.get("models", []):
        role, _, model = sw.partition(" = ")
        if model == "none":
            if role in new.blocks and role not in ("amp1", "eq"):
                log.append("%s removed (%s)" % (role, new.blocks[role]["model"]))
                if role == "amp2":
                    for i in range(3):
                        new.switch("amp1", i, True)
                new.remove(role)
        elif model in MODEL[GROUP[role]]:
            was = new.blocks.get(role, {}).get("model", "nothing")
            if was != model:
                if GROUP[role] == "amp":
                    fresh.add(role)
                fresh_amp = role == "amp2" and role not in new.blocks
                new.add(role, model, on=role != "amp2")
                for a in ALIAS["amp"] if fresh_amp else ():       # start from the first amp's settings
                    src = new.alias("amp1", a)
                    for i in range(3) if src else ():
                        new.put_alias("amp2", a, new.get("amp1", src[0], i), [i])
                if was == "nothing" and role in ("delay", "reverb"):
                    new.put_alias(role, "mix", 20)     # clearly there, but not a wash
                log.append("%s: %s -> %s" % (role, was, model))
        else:
            no.append("%s is not a %s model" % (model, GROUP[role]))
    for t in edit.get("switches", []):
        if t["block"] not in new.blocks:
            continue
        picked = which([t["snapshot"]])
        for i in range(3) if picked is None else picked:
            before = new.snaps[i]["on"].get(t["block"])
            new.switch(t["block"], i, bool(t["on"]))
            if before != new.snaps[i]["on"][t["block"]]:
                log.append("%s: %s %s" % (names[i], t["block"], "on" if new.snaps[i]["on"][t["block"]] else "off"))
    for c in edit.get("knobs", []):                    # 0.45 on a percent knob means 45%
        role, _, knob = c["knob"].partition(".")
        p = new.model(role)["params"].get(knob) if role in new.blocks else None
        if p and p["unit"] == "%" and limits(p)[1] >= 50 and 0 < clamp(c["value"], -1e6, 1e6) <= 1:
            c["value"] = float(c["value"]) * 100
    told = {(t["block"], i) for t in edit.get("switches", []) for i in (range(3) if which([t["snapshot"]]) is None else which([t["snapshot"]]))}
    for c in edit.get("knobs", []):                    # turning up an effect that is off in the one snapshot they mean: they want to hear it
        role, _, knob = c["knob"].partition(".")
        for i in which(c.get("snapshots")) or []:
            if role.rstrip("23456789") in ("delay", "reverb", "mod") and role in new.blocks and knob == "Mix" and not new.snaps[i]["on"].get(role) and (role, i) not in told \
                    and clamp(c["value"], 0, 100) >= new.get(role, knob, i) and clamp(c["value"], 0, 100) > 0:
                new.switch(role, i, True)
                log.append("%s: %s on" % (names[i], role))
    for c in edit.get("knobs", []):
        role, _, knob = c["knob"].partition(".")
        if role == "input_gate" and new.d.get("input_gate") is not None:       # one setting for the whole preset
            was, new.d["input_gate"] = new.d["input_gate"], round(clamp(c["value"], -80, -30, new.d["input_gate"]), 1)
            if was != new.d["input_gate"]:
                log.append("all: input gate Threshold %+g dB -> %+g dB" % (was, new.d["input_gate"]))
            continue
        if role not in new.blocks or knob not in new.model(role)["params"] or knob in new.blocks[role].get("lock", ()):
            no.append("%s is not on this preset" % c["knob"])
            continue
        if role in fresh and knob not in {k for a in ALIAS["amp"] for k in new.alias(role, a)}:
            continue                                   # volume knobs of the amp that is gone: they do not fit the new one
        w = which(c.get("snapshots"))
        if w == []:
            no.append("no snapshot called %s" % c.get("snapshots"))
            continue
        p, idx = new.model(role)["params"][knob], range(3) if w is None else w
        before = [new.get(role, knob, i) for i in idx]
        v = new.put(role, knob, c["value"], w)
        if any(b != v for b in before):
            b = before[0] if len(set(map(str, before))) == 1 else None
            log.append("%s: %s %s %s -> %s" % ("all" if w is None else "+".join(names[i] for i in w), role, knob,
                                               fmt(p, b) if b is not None else "mixed", fmt(p, v)))
    for n in edit.get("names", []):
        for i, s in enumerate(new.snaps):
            if s["name"].upper() == str(n["old"]).upper() != short(n["new"], 10).upper() != "":
                s["name"] = short(n["new"], 10).upper()
                log.append("%s is now called %s" % (names[i], s["name"]))
    out = edit.get("output")
    if out:
        want = {"pan": clamp(out.get("pan"), 0, 100, 50) / 100, "level": clamp(out.get("level_db"), -60, 6, 0)}
        if want != new.d["output"]:
            if output_allowed:
                new.d["output"] = want
                log.append("output: pan %d%%, level %+.1f dB" % (want["pan"] * 100, want["level"]))
            else:
                no.append("the main output stays at centre, 0 dB unless you ask for it by name")
    asked = {r for r in new.blocks if r not in rig.blocks or any(
        s["on"].get(r) and not o["on"].get(r) for s, o in zip(new.snaps, [rig.snaps[now.index(n)] for n in names]))}
    if not new.foreign:
        log += new.wake()
    log += new.fit(asked)
    return new, log, no

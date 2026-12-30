"""Edit a preset that somebody else made: read it, turn its knobs, leave everything else exactly as it was.

Nothing is rebuilt. From the pedal, only the changed knobs are sent back; in a .hlx file, only the changed values are
rewritten. Blocks, routing, foot switches and models we do not know stay untouched.
"""
import copy
import json
import os
import re

from . import pedal
from . import rig as R

with open(os.path.join(R.HERE, "data", "models.json"), encoding="utf-8") as _f:
    ALL = json.load(_f)
HX_STOMP = 2162694


class NotUsable(Exception):
    pass


def spec(model_id):
    """The same shape as a catalog entry, for any model. Unknown models have no knobs, so nothing can touch them."""
    m = ALL.get(model_id)
    if not m:
        return {"id": model_id, "name": re.sub(r"^(HD2|VIC|L6)_", "", model_id), "real": "", "group": "other", "order": [], "params": {}}
    return {"id": model_id, "name": m[0], "real": m[1], "group": m[2], "order": m[3],
            "params": {k: {"name": p[0], "unit": p[1], "min": p[2], "max": p[3], "def": p[2]} for k, p in m[4].items()}}


class Existing(R.Rig):
    """Behaves like a Rig, but its blocks are whatever the preset has. blocks: {role: {"model": id, "slot": n or key, "set": {...}, "lock": [...]}}"""

    foreign = property(lambda s: s.d["foreign"])           # "pedal" or "hlx"

    def roles(self):
        return list(self.blocks)

    def model(self, role):
        b = self.blocks[role]
        return dict(spec(b["model"]), **({"order": b["order"]} if "order" in b else {}))

    def slots(self):
        return {r: b["slot"] for r, b in self.blocks.items()}

    def add(self, role, model, on=True):
        raise ValueError("blocks cannot be added to this preset")

    def switch(self, role, snap, on):
        if not self.blocks[role].get("always"):
            self.snaps[snap]["on"][role] = on

    def fit(self, keep=()):
        return []

    def dsp_percent(self):
        return self.d["info"].get("dsp", 0)

    def table(self, changed=()):
        return [r for r in super().table(changed) if r[2] not in R.HIDE]


def _roles(models):
    """['HD2_AmpX', 'HD2_AmpY', 'HD2_ReverbZ'] -> ['amp', 'amp2', 'reverb']"""
    out = []
    for m in models:
        g = spec(m)["group"]
        n = sum(re.fullmatch(re.escape(g) + r"\d*", x) is not None for x in out)
        out.append(g if not n else "%s%d" % (g, n + 1))
    return out


def exact(p, v):
    """Player units without rounding, so that a knob nobody touches keeps its value to the last digit."""
    return v if p["unit"] in ("bool", "int") else round(v * {"0-10": 10, "%": 100, "ms": 1000}.get(p["unit"], 1), 6)


def _fill(d, role, values):
    """values: {knob: [device value per snapshot]}"""
    m = spec(d["blocks"][role]["model"])
    for k, vs in values.items():
        if k not in m["params"]:
            continue
        p = m["params"][k]
        human = [exact(p, v) for v in vs]
        if any(abs(float(R.to_device(p, h)) - float(v)) > 1e-3 * max(1.0, abs(p["max"] - p["min"])) for h, v in zip(human, vs)):
            d["blocks"][role].setdefault("lock", []).append(k)      # outside the range we know: hands off
            continue
        d["blocks"][role]["set"][k] = human[0]
        if any(h != human[0] for h in human):
            for s, h in zip(d["snaps"], human):
                s["set"].setdefault(role, {})[k] = h


def from_pedal(index, folder):
    """Read a stored preset without loading it. (Existing, path of the untouched copy)"""
    what, f = pedal.slot_content(index, folder)
    text = pedal._run("show-preset", f)
    blocks, scenes = pedal.parse(text), pedal.stored(f)
    if not blocks:
        raise NotUsable("that slot is empty")
    rows = [(int(n), name, dict((int(s), v == "+") for s, v in re.findall(r"(\d+)([+-])", st)), "live scene" in rest)
            for n, name, st, rest in re.findall(r"^  \[(\d)\] (.*?)\s+((?:\d+[+-] *)+)(.*)$", text, re.M)]
    if len(rows) != 3:
        raise NotUsable("its snapshots could not be read")
    active = next((r[0] for r in rows if r[3]), 0)       # the index stored next to it is not reliable
    dsp = re.search(r"DSP ([\d.]+)% used", text)
    slots = sorted(blocks)
    roles = _roles([blocks[s]["symbol"] for s in slots])
    locked = {(int(a), int(b)) for c, a, b in re.findall(r"^\s+(\S+) -> slot (\d+) param (\d+)", text, re.M) if c != "Snapshots"}
    gate, out = pedal.ends(f)
    name = re.match(r'"(.*)", \d+ blocks$', what)
    d = {"foreign": "pedal", "name": name[1] if name else "Preset", "blocks": {}, "input_gate": None,
         "output": {"pan": round(out[0], 3), "level": round(out[1], 1)}, "info": {"dsp": round(float(dsp[1])) if dsp else 0, "active": active},
         "snaps": [{"name": n or "SNAPSHOT %d" % (i + 1), "on": {}, "set": {}} for i, n, _, _ in rows]}
    for s, role in zip(slots, roles):
        b = blocks[s]
        m = {"order": [b["names"].get(p, "?") for p in range(max(b["names"], default=-1) + 1)]}       # the order this very preset uses
        d["blocks"][role] = {"model": b["symbol"], "slot": s, "set": {}, "order": m["order"], "lock": [m["order"][p] for x, p in locked if x == s and p < len(m["order"])]}
        for i, row in enumerate(rows):
            d["snaps"][i]["on"][role] = row[2].get(s, True)
        num = lambda v: v if isinstance(v, bool) else float(v)
        vals = {}
        for p, v in b["values"].items():
            try:
                if p < len(m["order"]):
                    vals[m["order"][p]] = [num(scenes.get(i, {}).get((s, p), v)) for i in range(3)]
            except (TypeError, ValueError):
                continue                       # a value without a number behind it: not ours to touch
        _fill(d, role, vals)
    return Existing(d), f


def from_hlx(path):
    """A preset exported from HX Edit. (Existing, the file's content)"""
    try:
        with open(path, encoding="utf-8-sig") as h:
            src = json.load(h)
        tone, dsp = src["data"]["tone"], src["data"]["tone"]["dsp0"]
    except (OSError, ValueError, KeyError, TypeError):
        raise NotUsable("that is not a preset file from HX Edit (.hlx)")
    if src["data"].get("device") != HX_STOMP:
        raise NotUsable("that preset is for another Line 6 device, not the regular HX Stomp")
    keys = sorted((k for k in dsp if re.fullmatch(r"(block|cab)\d+", k) and "@model" in dsp[k]),
                  key=lambda k: (k[:3] == "cab", dsp[k].get("@path", 0), dsp[k].get("@position", 0)))
    snaps = [tone.get("snapshot%d" % i) or {} for i in range(3)]
    if not keys or not all(snaps):
        raise NotUsable("it has no blocks or no snapshots")
    out = dsp.get("outputA", {})
    d = {"foreign": "hlx", "name": src["data"].get("meta", {}).get("name") or "Preset", "blocks": {}, "input_gate": None,
         "output": {"pan": round(float(out.get("pan", 0.5)), 3), "level": round(float(out.get("gain", 0)), 1)},
         "info": {"dsp": 0, "active": tone.get("global", {}).get("@current_snapshot", 0)},
         "snaps": [{"name": s.get("@name") or "SNAPSHOT %d" % (i + 1), "on": {}, "set": {}} for i, s in enumerate(snaps)]}
    ctl = tone.get("controller", {}).get("dsp0", {})
    for k, role in zip(keys, _roles([dsp[k]["@model"] for k in keys])):
        b = dsp[k]
        d["blocks"][role] = {"model": b["@model"], "slot": k, "set": {}, "lock": [p for p, c in ctl.get(k, {}).items() if c.get("@controller") != 9]}
        has = [k in s.get("blocks", {}).get("dsp0", {}) for s in snaps]
        if not all(has):
            d["blocks"][role]["always"] = True        # a cab that belongs to an amp follows the amp
        for i, s in enumerate(snaps):
            d["snaps"][i]["on"][role] = bool(s["blocks"]["dsp0"][k]) if all(has) else True
        _fill(d, role, {p: [s.get("controllers", {}).get("dsp0", {}).get(k, {}).get(p, {}).get("@value", v) for s in snaps]
                        for p, v in b.items() if p[0] != "@" and isinstance(v, (int, float))})
    return Existing(d), src


def to_hlx(first, now, src):
    """The original file with only the differences between two versions written into it."""
    src = copy.deepcopy(src)
    tone = src["data"]["tone"]
    dsp, snaps = tone["dsp0"], [tone["snapshot%d" % i] for i in range(3)]
    active = min(2, max(0, first.d["info"].get("active", 0)))
    src["data"].setdefault("meta", {})["name"] = now.d["name"]
    for role, key in now.slots().items():
        m = now.model(role)
        for i, s in enumerate(snaps):
            if key in s.get("blocks", {}).get("dsp0", {}) and first.snaps[i]["on"][role] != now.snaps[i]["on"][role]:
                s["blocks"]["dsp0"][key] = bool(now.snaps[i]["on"][role])
                if i == active:
                    dsp[key]["@enabled"] = bool(now.snaps[i]["on"][role])
        for k, p in m["params"].items():
            if k not in now.blocks[role]["set"] or all(first.get(role, k, i) == now.get(role, k, i) for i in range(3)):
                continue
            vals = [R.to_device(p, now.get(role, k, i)) for i in range(3)]
            dsp[key][k] = vals[active]
            ctl = tone.setdefault("controller", {}).setdefault("dsp0", {}).get(key, {})
            if k in ctl or len(set(vals)) > 1:
                tone["controller"]["dsp0"].setdefault(key, {}).setdefault(k, {"@controller": 9, "@min": p["min"], "@max": p["max"]})
                for s, v in zip(snaps, vals):
                    s.setdefault("controllers", {}).setdefault("dsp0", {}).setdefault(key, {}).setdefault(k, {"@fs_enabled": False})["@value"] = v
    for i, s in enumerate(snaps):
        if first.snaps[i]["name"] != now.snaps[i]["name"]:
            s.update({"@name": now.snaps[i]["name"], "@custom_name": True})
    if first.d["output"] != now.d["output"]:
        dsp["outputA"].update(pan=now.d["output"]["pan"], gain=now.d["output"]["level"])
    return src


def open_rig(d):
    return Existing(d) if d.get("foreign") else R.Rig(d)

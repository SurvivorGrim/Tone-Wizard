"""Send a preset straight to a connected HX Stomp (Linux, through the free 'fretwire' program).

Same routine as doing it by hand with care: refuse if the pedal has unsaved edits, keep a copy of what is in the
slot, build with the output muted, read every snapshot back, and only save when everything matches.
"""
import os
import re
import shutil
import struct
import subprocess
import time

from . import rig as R

MUTE = -60
OUT_NODE = 9                           # the pedal's Main L/R output: parameter 0 = pan, 1 = level


class PedalError(Exception):
    pass


def program():
    return shutil.which("fretwire") if os.name != "nt" else None


def _run(*args, timeout=25, check=True):
    args = [str(a) for a in args]
    try:
        r = subprocess.run([program()] + args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise PedalError("the pedal did not answer (%s)" % args[0])
    if check and r.returncode:
        raise PedalError("fretwire %s: %s" % (args[0], (r.stderr or r.stdout).strip().splitlines()[-1:] or "failed"))
    return r.stdout + r.stderr


def connected():
    """None if ready, otherwise the reason in plain words."""
    if not program():
        return "fretwire is not installed"
    if "no HX device" in _run("detect", check=False):
        return "no HX Stomp found on USB"
    data = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "fretwire", "data", "Helix.sym")
    if not os.path.exists(data):
        return "fretwire needs Line 6's data once: run  fretwire import-data --help"
    return None


def parse(text):
    """fretwire's preset printout -> {slot: {"symbol", "on", "values": [..]}}"""
    out, cur = {}, None
    for line in text.splitlines():
        m = re.match(r"\s+slot (\d+)\s.*?\[((?:HD2|VIC|L6)\w+)\](.*)", line)
        if m:
            cur = out[int(m[1])] = {"symbol": m[2], "on": "[bypassed]" not in m[3], "values": {}, "names": {}}
            continue
        m = re.match(r"\s+\[ *(\d+)\] (.*?) += (.*)", line)
        if m and cur is not None:
            raw = re.search(r"\[(-?[\d.eE+-]+)\]\s*(?:<-.*)?$", m[3].strip())
            v = m[3].strip().split()[0] if not raw else raw[1]
            cur["names"][int(m[1])] = re.sub(r"^.*\((\w+)\)$", r"\1", m[2].strip())        # "Ch Vol (ChVol)" -> "ChVol"
            cur["values"][int(m[1])] = {"true": True, "false": False}.get(v, v)
        elif line.strip():
            cur = None                         # a cab inside an amp block, a split, the snapshot list: not this block's knobs
    return out


def _now():
    o = _run("pull")
    m = re.search(r'index: (\d+), name: "(.*?)"', o)
    if not m:
        raise PedalError("could not read the current preset")
    return int(m[1]), m[2], o


def unsaved(folder):
    """True if the preset on the pedal has edits that were never saved. Only standing on another snapshot is no edit.
    It sees the snapshot that is active now; edits in the other snapshots stay invisible until the player goes there."""
    i, name, live = _now()
    f = os.path.join(folder, "current.bin")
    _run("read-slot", 0, i, "--out", f)
    m = re.search(r"snapshot: Some\((\d+)\)", live)
    return not matches(live, _run("show-preset", f), f, int(m[1]) if m else None), i, name


def matches(live, saved, file, snap):
    """Is the live printout the same as the saved preset would be on this snapshot (None: on any of them)?"""
    a, b, scenes = parse(live), parse(saved), stored(file)
    states = {int(n): {int(s): v == "+" for s, v in re.findall(r"(\d+)([+-])", l)}
              for n, l in re.findall(r"^\s+\[(\d)\] .*?((?:\s\d+[+-])+)(?:\s+<-.*)?\s*$", saved, re.M)}

    def close(x, y):
        try:
            return abs(float(x) - float(y)) <= 0.002 * max(1.0, abs(float(y)))
        except (TypeError, ValueError):
            return x == y

    def same(n):
        for s, x in a.items():
            want = {**b[s]["values"], **{p: v for (slot, p), v in scenes.get(n, {}).items() if slot == s and p in b[s]["values"]}}
            if x["symbol"] != b[s]["symbol"] or x["values"].keys() != want.keys() or not all(close(v, want[p]) for p, v in x["values"].items()):
                return False
            if x["on"] != states.get(n, {}).get(s, x["on"]):
                return False
        return True
    return a.keys() == b.keys() and any(same(n) for n in ([snap] if snap is not None else [0, 1, 2]))


def slot_content(index, folder):
    """(description of what is in the slot now, path of a raw copy)"""
    f = os.path.join(folder, "slot-%s-%s.bin" % (R.slot_name(index), time.strftime("%Y%m%d-%H%M%S")))
    _run("read-slot", 0, index, "--out", f)
    m = re.search(r"^\s*\[ *%d\]\s+(?:\d+[A-C]\s+)?(\S.*)$" % index, _run("presets", 0), re.M)
    name = m[1].strip() if m else ""
    blocks = parse(_run("show-preset", f))
    return ("%s%d blocks" % ('"%s", ' % name if name else "", len(blocks))) if blocks else "empty", f


def backup_all(folder):
    """One restorable copy of all presets (fretwire restore <file> <slot>)."""
    f = os.path.join(folder, "all-presets-%s.json" % time.strftime("%Y%m%d-%H%M%S"))
    _run("export-setlist", f, timeout=300)
    if not os.path.exists(f) or os.path.getsize(f) < 1000:
        raise PedalError("the backup file was not written")
    return f


def _unpack(b, i=0):
    """Just enough MessagePack to read the pedal's raw preset."""
    c = b[i]
    i += 1
    if c < 0x80:
        return c, i
    if c >= 0xe0:
        return c - 256, i
    if c in (0xc0, 0xc2, 0xc3):
        return {0xc0: None, 0xc2: False, 0xc3: True}[c], i
    f = {0xca: ">f", 0xcb: ">d", 0xcc: ">B", 0xcd: ">H", 0xce: ">I", 0xcf: ">Q", 0xd0: ">b", 0xd1: ">h", 0xd2: ">i", 0xd3: ">q"}.get(c)
    if f:
        n = struct.calcsize(f)
        return struct.unpack(f, b[i:i + n])[0], i + n
    for kinds, small, mask in ((("str", 0xd9, 0xda, 0xdb), 0xa0, 31), (("str", 0xc4, 0xc5, 0xc6), -1, 0), (("list", None, 0xdc, 0xdd), 0x90, 15),
                               (("map", None, 0xde, 0xdf), 0x80, 15)):
        if small >= 0 and small <= c <= small + mask:
            n = c & mask
        elif c in kinds[1:]:
            w = 2 ** (kinds.index(c) - 1)
            n = int.from_bytes(b[i:i + w], "big")
            i += w
        else:
            continue
        if kinds[0] == "str":
            return b[i:i + n], i + n
        out = [] if kinds[0] == "list" else {}
        for _ in range(n):
            k, i = _unpack(b, i)
            if kinds[0] == "list":
                out.append(k)
            else:
                out[k], i = _unpack(b, i)
        return out, i
    raise ValueError("unknown byte %#x" % c)


def _raw(file):
    with open(file, "rb") as h:
        b = h.read()
    for off in range(len(b)):
        if b[off] >> 4 != 8:
            continue
        try:
            d, _ = _unpack(b, off)
            if len(d[0][22]) == 20:
                return d
        except (ValueError, IndexError, KeyError, TypeError, struct.error):
            continue
    raise PedalError("could not read the preset data")


def ends(file):
    """(input [gate on, threshold, decay], output [pan, level]) of a raw preset file"""
    nodes = _raw(file)[0][22]
    return nodes[0][20][7][4], nodes[OUT_NODE][20][7][4]


def stored(file):
    """{snapshot: {(block, parameter): value}} for everything the snapshots of a raw preset file control"""
    try:
        d = _raw(file)
        lane = {x[0]: (x[1][5], x[1][6][29]) for x in (d[4][9] or []) if not x[1][6].get(28)}       # 28 = a knob of the cab inside an amp block
        return {n: {lane[l]: v for _, l, v in s[2] if l in lane} for n, s in enumerate(d[10][10])}
    except (KeyError, IndexError, TypeError, ValueError):
        return {}                          # laid out differently: only the plain values can be compared


def finish(rig, index, folder, old=None):
    """Set the input gate and the main output, prove both, save."""
    if rig.foreign:                            # somebody else's preset: its input and output stay as they are, unless the player changed the output
        out = rig.d["output"]
        if out != old.d["output"]:
            for n, k in enumerate(("pan", "level")):
                _run("set", "--", OUT_NODE, n, "%.6g" % out[k])
            f = os.path.join(folder, "check.bin")
            _run("dump-raw", f)
            o = ends(f)[1]
            if abs(o[0] - out["pan"]) > 0.005 or abs(o[1] - out["level"]) > 0.06:
                raise PedalError("the main output reads pan %s, level %s dB" % tuple(o[:2]))
        _run("snapshot", rig.d["info"].get("active", 0))
        return _run("save", index, rig.d["name"])
    gate, out = rig.d.get("input_gate"), rig.d["output"]
    if gate is not None:
        _run("set", "--", 0, 1, "%.6g" % gate)
    _run("set", "--", 0, 0, 0 if gate is None else 1)
    _run("set", "--", OUT_NODE, 0, "%.6g" % out["pan"])
    _run("set", "--", OUT_NODE, 1, "%.6g" % out["level"])
    f = os.path.join(folder, "check.bin")
    _run("dump-raw", f)
    i, o = ends(f)
    if abs(o[0] - out["pan"]) > 0.005 or abs(o[1] - out["level"]) > 0.05:
        raise PedalError("the main output reads pan %s, level %s dB" % tuple(o[:2]))
    if bool(i[0]) != (gate is not None) or (gate is not None and abs(i[1] - gate) > 0.05):
        raise PedalError("the input gate did not take its setting")
    _run("save", index, rig.d["name"])


def commands(rig):
    """The exact list of edits that builds this rig in an empty preset, output muted until the end."""
    roles = rig.roles()
    slot = rig.slots()
    num = lambda v: ("1" if v else "0") if isinstance(v, bool) else "%.6g" % v
    dev = lambda r, k, i: R.to_device(rig.model(r)["params"][k], rig.get(r, k, i))
    c = [("set", "--", OUT_NODE, 1, MUTE)]
    for r in roles:
        m = rig.model(r)
        c.append(("add-block", slot[r], m["index"]))
        for k in m["order"]:
            if k in m["params"] and dev(r, k, 0) != R.to_device(m["params"][k], R.to_human(m["params"][k], m["params"][k]["def"])):
                c.append(("set", "--", slot[r], m["order"].index(k), num(dev(r, k, 0))))
    varying = [(r, k) for r in roles for k in rig.model(r)["order"] if any(k in s["set"].get(r, {}) for s in rig.snaps)]
    for r, k in varying:
        c.append(("assign-param", slot[r], rig.model(r)["order"].index(k), 9))
    for i, s in enumerate(rig.snaps):
        c.append(("rename-snapshot", i, s["name"]))
    for i in (2, 1, 0):
        c.append(("snapshot", i))
        for r in roles:
            c.append(("bypass", slot[r], "off" if rig.snaps[i]["on"].get(r, True) else "on"))
        for r, k in varying:
            c.append(("set", "--", slot[r], rig.model(r)["order"].index(k), num(dev(r, k, i))))
    return c


def differences(rig, snap, text):
    """What the pedal holds vs what we wanted, for one snapshot."""
    got, bad = parse(text), []
    for r, n in rig.slots().items():
        m, g = rig.model(r), got.get(n)
        if not g or not g["symbol"].startswith(m["id"]):
            bad.append("block %d should be %s" % (n, m["name"]))
            continue
        if g["on"] != bool(rig.snaps[snap]["on"].get(r, True)):
            bad.append("%s should be %s in %s" % (m["name"], "off" if g["on"] else "on", rig.snaps[snap]["name"]))
        for k, p in m["params"].items():
            if k not in m["order"]:
                continue
            want, have = R.to_device(p, rig.get(r, k, snap)), g["values"].get(m["order"].index(k))
            try:
                same = abs(float(want) - float(have)) <= 0.002 * max(1.0, abs(p["max"] - p["min"]))
            except (TypeError, ValueError):
                same = False
            touched = k in rig.blocks[r]["set"] or any(k in s["set"].get(r, {}) for s in rig.snaps)
            if touched and not same:
                bad.append("%s %s is %s, wanted %s (%s)" % (m["name"], k, have, want, rig.snaps[snap]["name"]))
    if len(got) != len(rig.roles()):
        bad.append("%d blocks on the pedal, wanted %d" % (len(got), len(rig.roles())))
    return bad


def send(rig, index, folder, progress=lambda done, total, what: None):
    """Build, verify, save. Nothing is written to the slot unless every check passes."""
    cmds = commands(rig)
    total = len(cmds) + 6
    _run("goto", index)
    if _now()[0] != index:
        raise PedalError("the pedal did not switch to %s" % R.slot_name(index))
    try:
        _run("clear-preset")
        for n, c in enumerate(cmds):
            progress(n, total, c[0])
            _run(*c)
        for i in (2, 1, 0):
            progress(len(cmds) + 2 - i, total, "checking " + rig.snaps[i]["name"])
            _run("snapshot", i)
            bad = differences(rig, i, _run("pull"))
            if bad:
                raise PedalError("the pedal does not match: " + "; ".join(bad[:4]))
        progress(total - 1, total, "saving")
        finish(rig, index, folder)
        progress(total, total, "saved")
    except BaseException:
        try:
            _run("revert")             # throw the half-built preset away; the slot still holds what it had
        except PedalError:
            pass
        raise


def update(old, new, index, folder, progress=lambda done, total, what: None):
    """Send only what changed since the last send. False = not possible, build it from scratch instead."""
    if {r: old.blocks[r]["model"] for r in old.roles()} != {r: new.blocks[r]["model"] for r in new.roles()}:
        return False
    if _now()[0] != index:
        _run("goto", index)
    for i in (1, 2, 0):                      # still the preset we sent, with nothing changed by hand?
        _run("snapshot", i)
        if differences(old, i, _run("pull")):
            return False
    slot = new.slots()
    varies = lambda rig, r, k: any(k in s["set"].get(r, {}) for s in rig.snaps)
    pairs = [(r, k) for r in new.roles() for k in new.model(r)["order"] if k in new.model(r)["params"]]
    num = lambda v: ("1" if v else "0") if isinstance(v, bool) else "%.6g" % v
    cmds = [("assign-param", slot[r], new.model(r)["order"].index(k), 9) for r, k in pairs if varies(new, r, k) and not varies(old, r, k)]
    for i in (1, 2, 0):
        cmds.append(("snapshot", i))
        for r, k in pairs:
            a, b = old.get(r, k, i), new.get(r, k, i)
            if a != b or varies(new, r, k) != varies(old, r, k):
                cmds.append(("set", "--", slot[r], new.model(r)["order"].index(k), num(R.to_device(new.model(r)["params"][k], b))))
        for r in new.roles():
            if old.snaps[i]["on"].get(r, True) != new.snaps[i]["on"].get(r, True):
                cmds.append(("bypass", slot[r], "off" if new.snaps[i]["on"].get(r, True) else "on"))
        if old.snaps[i]["name"] != new.snaps[i]["name"]:
            cmds.append(("rename-snapshot", i, new.snaps[i]["name"]))
    try:
        for n, c in enumerate(cmds):
            progress(n, len(cmds) + 4, c[0])
            _run(*c)
        for i in (1, 2, 0):
            progress(len(cmds) + 1, len(cmds) + 4, "checking " + new.snaps[i]["name"])
            _run("snapshot", i)
            bad = differences(new, i, _run("pull"))
            if bad:
                raise PedalError("the pedal does not match: " + "; ".join(bad[:4]))
        finish(new, index, folder, old)
    except BaseException:
        try:
            _run("revert")
        except PedalError:
            pass
        raise
    return True

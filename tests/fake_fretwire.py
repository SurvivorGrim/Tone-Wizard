#!/usr/bin/env python3
"""A pretend HX Stomp behind the 'fretwire' command line, for tests. State lives in $FAKE_PEDAL (JSON).
FAKE_FAIL=drop-set makes it ignore one kind of edit, like a pedal that misbehaves."""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tonewizard import rig as R  # noqa: E402

BY_INDEX = {m["index"]: m for g in R.CAT.values() for m in g}
F = os.environ["FAKE_PEDAL"]
EMPTY = {"name": "New Preset", "blocks": {}, "snap": 0, "names": ["SNAPSHOT 1", "SNAPSHOT 2", "SNAPSHOT 3"], "assign": [], "vals": [{}, {}, {}],
         "on": [{}, {}, {}], "ends": {"0": [False, -48.0, 0.5], "9": [0.5, -120.0]}}
st = json.load(open(F)) if os.path.exists(F) else {"at": 0, "slots": {}, "live": EMPTY, "writes": 0, "log": []}
clone = lambda x: json.loads(json.dumps(x))
a = [x for x in sys.argv[1:] if x != "--"]
cmd, a = a[0], a[1:]
st["log"].append([cmd] + a)
st.setdefault("settings", {"2": True, "3": True, "31": True, "94": False, "73": 0, "153": 0, "154": 0, "156": 2, "158": 1, "192": 0, "199": 19.9, "200": 20100, "203": True})
live = st["live"]


def text(p, live_view=True):
    out = ["%d block(s) - serial" % len(p["blocks"])]
    n = p["snap"]
    for s in sorted(p["blocks"], key=int):
        m = BY_INDEX[p["blocks"][s]["index"]]
        out += ["", "  slot %s  %s  [%s] Mono%s  (2.0%% DSP)" % (s, m["name"], m["id"], "" if p["on"][n].get(s, True) else "  [bypassed]")]
        for i, k in enumerate(m["order"]):
            if k in m["params"]:
                v = p["vals"][n].get(s + "." + str(i), p["blocks"][s]["vals"][i])
                out.append("       [%2d] %-14s = %s" % (i, k, str(v).lower() if isinstance(v, bool) else "%.4g   [%.6g]" % (v, v)))
    return "\n".join(out + ["", "snapshots (active: %d): %s" % (n, ", ".join(p["names"]))])


def pack(x):
    if x is None or isinstance(x, bool):
        return {None: b"\xc0", False: b"\xc2", True: b"\xc3"}[x]
    if isinstance(x, int):
        return bytes([x]) if 0 <= x < 128 else b"\xd2" + struct.pack(">i", x)
    if isinstance(x, float):
        return b"\xca" + struct.pack(">f", x)
    if isinstance(x, list):
        return b"\xdc" + struct.pack(">H", len(x)) + b"".join(map(pack, x))
    return bytes([0x80 + len(x)]) + b"".join(pack(k) + pack(v) for k, v in x.items())


def packed(p):
    """The preset as the pedal stores it: blocks, input / output, and what each snapshot controls."""
    node = lambda v: {20: {7: {4: v}}}
    nodes = [node(p["ends"]["0"])] + [{}] * 8 + [node(p["ends"]["9"])] + [{}] * 10
    lanes = [[int(x) for x in k.split(".")] for k in p["assign"]]
    return pack({0: {22: nodes}, 4: [None] * 9 + [[{0: n, 1: {0: 9, 5: s, 6: {29: i}}} for n, (s, i) in enumerate(lanes)]],
                 10: {10: [{2: [[False, n, p["vals"][x].get(k)] for n, k in enumerate(p["assign"])]} for x in range(3)]}})


def scenes(p):
    return "\nsnapshots (stored-in-blob active index: Some(%d))\n" % p["snap"] + "\n".join(
        "  [%d] %-14s %s" % (n, p["names"][n], " ".join(s + ("+" if p["on"][n].get(s, True) else "-") for s in sorted(p["blocks"], key=int))) for n in range(3))


def num(v, was):
    return bool(float(v)) if isinstance(was, bool) else float(v)


if cmd == "detect":
    print("HX Stomp" if os.environ.get("FAKE_FAIL") != "unplugged" else "no HX device found")
elif cmd == "goto":
    st["at"] = int(a[0])
    st["live"] = clone(st["slots"].get(a[0], EMPTY))
elif cmd == "pull":
    print('PresetInfo { bank: 0, index: %d, name: "%s", snapshot: Some(%d) }\n%s' % (st["at"], live["name"], live["snap"], text(live)))
elif cmd == "read-slot":
    p = st["slots"].get(a[1], EMPTY)
    open(a[3], "wb").write(b"\x01\x02" + packed(p) + b"JSON" + json.dumps(p).encode())
elif cmd == "show-preset":
    p = json.loads(open(a[0], "rb").read().rpartition(b"JSON")[2])
    print(text(p) + scenes(p))
elif cmd == "presets":
    print("126 presets in bank 0:")
    for i in range(126):
        print("  [%3d] %s  %s" % (i, R.slot_name(i), st["slots"].get(str(i), EMPTY)["name"]))
elif cmd == "clear-preset":
    live.update({k: v for k, v in clone(EMPTY).items() if k not in ("ends", "name")})
elif cmd == "add-block":
    m = BY_INDEX[int(a[1])]
    live["blocks"][a[0]] = {"index": m["index"], "vals": [m["params"].get(k, {"def": 0})["def"] for k in m["order"]]}
elif cmd == "assign-param":
    live["assign"].append("%s.%s" % (a[0], a[1]))
    for n in range(3):
        live["vals"][n]["%s.%s" % (a[0], a[1])] = live["blocks"][a[0]]["vals"][int(a[1])]
elif cmd == "set":
    if a[0] in live["ends"]:
        e = live["ends"][a[0]]
        if os.environ.get("FAKE_FAIL") != "output":
            e[int(a[1])] = num(a[2], e[int(a[1])])
    elif os.environ.get("FAKE_FAIL") != "drop-set":
        k, vals = "%s.%s" % (a[0], a[1]), live["blocks"][a[0]]["vals"]
        v = num(a[2], vals[int(a[1])])
        if k in live["assign"]:
            live["vals"][live["snap"]][k] = v
        else:
            vals[int(a[1])] = v
elif cmd == "snapshot":
    live["snap"] = int(a[0])
elif cmd == "bypass":
    live["on"][live["snap"]][a[0]] = a[1] == "off"
elif cmd == "rename-snapshot":
    live["names"][int(a[0])] = a[1]
elif cmd == "revert":
    st["live"] = clone(st["slots"].get(str(st["at"]), EMPTY))
elif cmd == "dump-raw":
    open(a[0], "wb").write(b"\x01\x02" + packed(live))
elif cmd == "save":
    live["name"] = a[1]
    st["slots"][a[0]] = clone(live)
    st["writes"] += 1
elif cmd == "settings-dump":
    open(a[0], "w").write("".join("%s\t%s\n" % (k, json.dumps(v)) for k, v in st["settings"].items()) + "# 11 answered\n")
elif cmd == "setting-get":
    print("%s = %s  [type]  (a name)" % (a[0], json.dumps(st["settings"][a[0]])))
elif cmd == "setting-set":
    if os.environ.get("FAKE_FAIL") != "drop-setting":
        st["settings"][a[0]] = num(a[1], st["settings"][a[0]])
elif cmd == "export-setlist":
    open(a[0], "w").write(json.dumps(st["slots"]) + " " * 1000)
else:
    sys.exit("unknown command " + cmd)
json.dump(st, open(F, "w"))

"""Write a rig as an HX Stomp .hlx file (HX Edit's preset format)."""
import json
import os
import time

from .rig import ROLES, to_device

DEVICE = 2162694                       # HX Stomp
VERSION = 57671680                     # preset format of firmware 3.70
TYPE = {"amp1": 1, "amp2": 1, "cab": 2, "delay": 7, "reverb": 7, "loop": 7}


def _node(kind, **kw):
    return dict({"@model": kind}, **kw)


def build(rig):
    dsp = {
        "split": _node("HD2_AppDSPFlowSplitY", BalanceA=0.5, BalanceB=0.5, bypass=False, **{"@enabled": True, "@position": 0}),
        "join": _node("HD2_AppDSPFlowJoin", Level=0, **{"A Level": 0, "B Level": 0, "A Pan": 0.5, "B Pan": 0.5,
                                                       "B Polarity": False, "@enabled": True, "@position": 0}),
        "outputA": _node("HelixStomp_AppDSPFlowOutputMain", pan=rig.d["output"]["pan"], gain=rig.d["output"]["level"], **{"@output": 1}),
        "outputB": _node("HelixStomp_AppDSPFlowOutputSend", pan=0.5, gain=0, Type=True, **{"@output": 0}),
    }
    gate = rig.d.get("input_gate")
    for n, on in (("inputA", 1), ("inputB", 0)):
        use = gate is not None and on == 1
        dsp[n] = _node("HelixStomp_AppDSPFlowInput", noiseGate=use, threshold=float(gate) if use else -48.0, decay=0.5, **{"@input": on})
    ctl, key = {}, {}
    for n, role in enumerate(rig.roles()):
        m, k = rig.model(role), "block%d" % n
        key[role] = k
        b = {"@model": m["id"], "@enabled": bool(rig.snaps[0]["on"].get(role, True)), "@no_snapshot_bypass": False,
             "@path": 0, "@position": n, "@type": TYPE.get(role, 0)}
        if role in ("amp1", "amp2"):
            b["@bypassvolume"] = 1.0
        elif role in ("delay", "reverb", "loop"):
            b["@trails"] = False
        if role not in ("amp1", "amp2", "cab", "loop"):
            b["@stereo"] = False
        for p, d in m["params"].items():
            b[p] = to_device(d, rig.get(role, p, 0))
        dsp[k] = b
        for p in sorted({x for s in rig.snaps for x in s["set"].get(role, {})}):
            d = m["params"][p]
            ctl.setdefault(k, {})[p] = {"@controller": 9, "@min": d["min"], "@max": d["max"]}
    tone = {"controller": {"dsp0": ctl}, "dsp0": dsp, "dsp1": {}, "footswitch": {"dsp0": {}}}
    for i, s in enumerate(rig.snaps):
        tone["snapshot%d" % i] = {
            "@custom_name": True, "@ledcolor": 0, "@name": s["name"], "@pedalstate": 0, "@tempo": 120.0, "@valid": True,
            "blocks": {"dsp0": {key[r]: bool(s["on"].get(r, True)) for r in rig.roles()}},
            "controllers": {"dsp0": {key[r]: {p: {"@fs_enabled": False, "@value": to_device(rig.model(r)["params"][p], v)}
                                              for p, v in s["set"][r].items()} for r in ROLES if s["set"].get(r) and r in key}}}
    tone["global"] = {"@DtSelect": 2, "@PowercabMode": 0, "@PowercabSelect": 2, "@PowercabVoicing": 0, "@current_snapshot": 0,
                      "@cursor_dsp": 0, "@cursor_group": "block0", "@cursor_path": 0, "@cursor_position": 0, "@guitarinputZ": 0,
                      "@guitarpad": 0, "@model": "@global_params", "@pedalstate": 2, "@tempo": 120.0, "@topology0": "A", "@topology1": 0}
    tone["variax"] = dict({"@variax_customtuning": False, "@variax_lockctrls": 0, "@variax_magmode": True, "@variax_model": 0,
                           "@variax_toneknob": -0.1, "@variax_volumeknob": -0.1},
                          **{"@variax_str%dtuning" % n: 0 for n in range(1, 7)})
    return {"data": {"device": DEVICE, "device_version": VERSION,
                     "meta": {"application": "HX Edit", "appversion": VERSION, "build_sha": "v3.70", "modifieddate": int(time.time()),
                              "name": rig.d["name"]}, "tone": tone},
            "meta": {"original": 0, "pbn": 0, "premium": 0}, "schema": "L6Preset", "version": 6}


def save(rig, path, content=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(content or build(rig), f, indent=1)
    os.replace(tmp, path)
    return path

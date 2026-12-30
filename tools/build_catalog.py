#!/usr/bin/env python3
"""Maintainer tool: rebuild tonewizard/data/catalog.json.

Needs a folder with the reference data of your own HX Edit install (fretwire import-data puts it in
~/.local/share/fretwire/data) and, for the real-gear names, the HX Stomp manual as text
(pdftotext -layout). Only facts are written: model ids, names, knob names, ranges, DSP cost.

    python3 tools/build_catalog.py ~/.local/share/fretwire/data manual.txt
"""
import json
import os
import re
import sys

data, manual = sys.argv[1], sys.argv[2]
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tonewizard", "data", "catalog.json")
load = lambda f: json.load(open(os.path.join(data, f), encoding="utf-8-sig"))
SYM = load("Helix.sym")
INDEX = {s["symbol"]: i for i, s in enumerate(SYM)}

# Curated on purpose: bass-only, legacy and novelty models only confuse a small AI model.
SKIP_AMP = re.compile(r"Ampeg|SVT|Dripman|Woody|Agua|Bass|Cali 400|Cougar|Del Sol|Busy One|Studio Tube", re.I)
SKIP_DRIVE = re.compile(r"^(HD2_DM4|HD2_DistMegaphone|HD2_DistBitcrusher|HD2_DistObsidian|HD2_DistZeroAmp|HD2_DistRegal|"
                        r"HD2_DistAmpeg|HD2_DistIndustrial|Line6|Killer|HD2_DistClawthorn|HD2_DistVital)")
MODS = ("Chorus70sChorus ChorusTrinityChorus Chorus FlangerHarmonicFlanger FlangerCourtesanFlange FlangerGrayFlanger "
        "PhaserScriptModPhase PhaserUbiquitousVibe PhaserDeluxePhaser PhaserPebblePhaser TremoloOpticalTrem "
        "Tremolo60sBiasTrem TremoloHarmonic TremoloTremolo ChorusPlastiChorus Rotary145Rotary").split()
DELAYS = ("SimpleDelay TransistorTape BucketBrigade ElephantMan AdriaticDelay VintageDigitalV2 DuckedDelay "
          "ModChorusEcho PingPong ReverseDelay CosmosEcho").split()
REVERBS = ["HD2_Reverb" + x for x in "Plate Room Hall Chamber Spring 63Spring Cave Tile Ducking Ganymede Plateaux Glitz".split()]
COMPS = ["HD2_Compressor" + x for x in "LAStudioComp DeluxeComp RedSqueeze KinkyComp RochesterComp".split()]
CABS = re.compile(r"Brute|SVT|Ampeg|Garden|Epicenter|Dripman|CaliPower|MatchG25")


def based_on():
    """Two-column 'Model / Subcategory / Based On' tables -> {model name: real gear}."""
    names, out = set(), {}
    for f in ("amp", "distortion", "compressor", "delay", "reverb", "modulation", "cabmicirs"):
        names |= {m["name"] for m in load(f + ".models")}
    sub = r"(?:Guitar|Mono, Stereo|Mono|Stereo|Single, Dual)"
    for line in open(manual, encoding="utf-8"):
        for n in names:
            m = re.search(r"(?:^|\s{2,})" + re.escape(n) + r"\s{2,}" + sub + r"(?!.*Legacy)\s{2,}(\S.*?)(?:\s{3,}|$)", line)
            if m and n not in out:
                out[n] = re.sub(r"\s+", " ", re.sub(r"[®™]", "", m.group(1))).strip()
    return out


REAL = based_on()
REAL.update({   # names the manual's two-column layout loses
    "German Mahadeva": "Bogner Shiva", "US Double Nrm": "Fender Twin Reverb (normal channel)",
    "US Double Vib": "Fender Twin Reverb (vibrato channel)", "Interstate Zed": "Dr Z Route 66",
    "Brit J45 Brt": "Marshall JTM-45 (bright channel)", "Brit J45 Nrm": "Marshall JTM-45 (normal channel)",
    "Brit Plexi Brt": "Marshall Super Lead 100 (bright channel)", "Brit Plexi Nrm": "Marshall Super Lead 100 (normal channel)",
    "Brit Plexi Jump": "Marshall Super Lead 100 (jumped)", "Brit P75 Brt": "Park 75 (bright channel)",
    "Brit P75 Nrm": "Park 75 (normal channel)", "Mail Order Twin": "Silvertone 1484", "Mandarin 80": "Orange OR80",
    "Mandarin Rocker": "Orange Rockerverb 100 MkIII (dirty channel)", "Jazz Rivet 120": "Roland JC-120 Jazz Chorus",
    "A30 Fawn Brt": "Vox AC-30 Fawn (bright channel)", "A30 Fawn Nrm": "Vox AC-30 Fawn (normal channel)",
    "Essex A30": "Vox AC-30 with top boost", "Essex A15": "Vox AC-15", "Divided Duo": "Divided by 13 JRT 9/15",
    "Matchstick Ch1": "Matchless DC30 (channel 1)", "Matchstick Ch2": "Matchless DC30 (channel 2)",
    "Matchstick Jump": "Matchless DC30 (jumped)", "Brit Trem Brt": "Marshall JTM-50 (bright channel)",
    "Brit Trem Nrm": "Marshall JTM-50 (normal channel)", "Brit Trem Jump": "Marshall JTM-50 (jumped)",
    "Derailed Ingrid": "Trainwreck Circuits Express", "Cali Texas Ch 1": "MESA/Boogie Lone Star (clean channel)",
    "Cali Texas Ch 2": "MESA/Boogie Lone Star (drive channel)", "GrammaticoLG Jump": "Grammatico LaGrange (jumped)",
    "Grammatico GSG": "Grammatico GSG100", "Moo)))n Nrm": "Sunn Model T (normal channel)",
    "Moo)))n Brt": "Sunn Model T (brite channel)", "Moo)))n Jump": "Sunn Model T (jumped channels)",
    "PV VitriolCrunch": "Peavey Invective (crunch channel)", "Brit 2203": "Marshall JCM-800, 100W, 2203",
    "Line 6 2204 Mod": "Line 6 original: hot-rodded JCM-800, tight high gain", "Line 6 Fatality": "Line 6 original: very high gain",
    "Line 6 Badonk": "Line 6 original: huge modern high gain", "Line 6 Doom": "Line 6 original: dark, doomy high gain",
    "Line 6 Epic": "Line 6 original: singing high-gain lead", "Line 6 Elektrik": "Line 6 original: bright mid gain",
    "Line 6 Litigator": "Line 6 original: boutique Dumble-style overdrive",
    "Arbitrator Fuzz": "Arbiter Fuzz Face", "Triangle Fuzz": "Electro-Harmonix Big Muff Pi (triangle)",
    "Bighorn Fuzz": "Electro-Harmonix Big Muff Pi (ram's head)", "Dark Dove Fuzz": "Electro-Harmonix Russian Big Muff Pi",
    "Vermin Dist": "Pro Co RAT", "Ratatouille Dist": "Pro Co RAT (LM308)", "Tycoctavia Fuzz": "Tycobrahe Octavia",
    "KWB": "Benadrian Kowloon Walled Bunny", "Wringer Fuzz": "Garbage's modded Boss FZ-2",
    "Thrifter Fuzz": "Line 6 original fuzz", "Deez One Mod": "Boss DS-1 (Keeley mod)", "Deez One Vintage": "Boss DS-1",
    "Dyhana Drive": "Lovepedal/Hermida Zendrive", "Alpaca Rouge": "Way Huge Red Llama",
    "Xenomorph Fuzz": "Subdecay Harmonic Antagonizer", "Swedish Chainsaw": "Boss HM-2", "Pocket Fuzz": "Jordan Boss Tone",
    "Ballistic Fuzz": "Euthymia ICBM Fuzz", "Horizon Drive": "Horizon Devices Precision Drive",
    "Scream 808": "Ibanez TS808 Tube Screamer", "Legendary Drive": "Carvin VLD1 Legacy Drive (high gain channel)",
    "Noise Gate": "", "Simple Delay": "clean digital delay", "Mod/Chorus Echo": "digital delay with chorus",
    "Tremolo": "clean tremolo", "4x12 Greenback 25": '4x12" Marshall G12M-25', "2x12 Mandarin 30": '2x12" Orange'})
UNKNOWN_OK = {"gate", "eq", "loop", "reverb"}


def unit(p):
    lo, hi, d = p["min"], p["max"], p.get("displayType", "")
    if p["valueType"] == 2:
        return "bool"
    if p["valueType"] == 0:
        return "int"
    if d.startswith(("time_ms", "comp_attack", "comp_release", "comp_decay", "comp_hold")):
        return "ms"
    if (lo, hi) == (0.0, 1.0):
        return "%" if d == "percent" else "0-10"
    if d in ("volume", "gain") or (hi <= 36 and lo <= -12):
        return "dB"
    if hi >= 495:
        return "Hz"
    return "raw"


def entry(m):
    sid = m["symbolicID"]
    var = next((sid + v for v in ("Mono", "Stereo", "") if sid + v in INDEX), None)
    if not var:
        print("no device index:", sid)
        return None
    order = SYM[INDEX[var]]["parameters"]
    params = {}
    for p in m["params"]:
        if p["symbolicID"][0] != "@":
            params[p["symbolicID"]] = {"name": p["name"], "unit": unit(p), "min": p["min"], "max": p["max"], "def": p["default"]}
    missing = [o for o in order if o not in params and o[0] != "@" and o != "IrData"]
    if missing:
        print("device knobs without a definition:", sid, missing)
    e = {"id": sid, "name": m["name"], "real": REAL.get(m["name"], ""), "index": INDEX[var], "order": order,
         "load": m.get("load_stereo") if var.endswith("Stereo") else m.get("load"), "params": params}
    if m.get("ircablink"):
        e["cab"] = m["ircablink"]
    return e


def group(f, keep):
    return [e for e in (entry(m) for m in load(f + ".models") if keep(m)) if e]


cat = {
    "amp": group("amp", lambda m: not SKIP_AMP.search(m["name"])),
    "drive": group("distortion", lambda m: m["symbolicID"].startswith("HD2_Dist") and not SKIP_DRIVE.search(m["symbolicID"])),
    "comp": group("compressor", lambda m: m["symbolicID"] in COMPS),
    "gate": group("gate", lambda m: m["symbolicID"] == "HD2_GateNoiseGate"),
    "eq": group("eq", lambda m: m["symbolicID"] == "HD2_EQParametric"),
    "mod": group("modulation", lambda m: m["symbolicID"][4:] in MODS),
    "delay": group("delay", lambda m: m["symbolicID"][9:] in DELAYS and m["symbolicID"].startswith("HD2_Delay")),
    "reverb": group("reverb", lambda m: m["symbolicID"] in REVERBS),
    "cab": group("cabmicirs", lambda m: not CABS.search(m["symbolicID"])),
    "loop": group("sendreturn", lambda m: m["symbolicID"] == "HD2_FXLoopMono1"),
}
json.dump(cat, open(OUT, "w", encoding="utf-8"), indent=0, separators=(",", ":"))
for k, v in cat.items():
    print("%-7s %3d models, %d without a real-gear name: %s" % (k, len(v), sum(not e["real"] for e in v), [e["name"] for e in v if not e["real"]][:12]))
    names = [e["name"] for e in v]
    assert len(names) == len(set(names)), (k, [n for n in names if names.count(n) > 1])
print(os.path.getsize(OUT), "bytes")

# Every model the pedal knows, for editing presets that already exist: [name, real gear, group, knob order, {knob: [name, unit, min, max]}]
FILES = {"amp": "amp", "preamp": "amp", "distortion": "drive", "compressor": "comp", "gate": "gate", "eq": "eq", "modulation": "mod", "delay": "delay",
         "reverb": "reverb", "cab": "cab", "cabmicirs": "cab", "cabmicirswithpan": "cab", "filter": "filter", "pitch-synth": "pitch", "volumepan": "volume",
         "wah": "wah", "sendreturn": "loop"}
every = {}
for f, g in FILES.items():
    for m in load(f + ".models"):
        sid = m["symbolicID"]
        var = next((sid + v for v in ("Mono", "Stereo", "") if sid + v in INDEX), None)
        if var and sid not in every:
            every[sid] = [m["name"], REAL.get(m["name"], ""), g, SYM[INDEX[var]]["parameters"],
                          {p["symbolicID"]: [p["name"], unit(p), p["min"], p["max"]] for p in m["params"] if p["symbolicID"][0] != "@"}]
OUT2 = OUT.replace("catalog", "models")
json.dump(every, open(OUT2, "w", encoding="utf-8"), separators=(",", ":"), ensure_ascii=False)
print(len(every), "models in all,", os.path.getsize(OUT2), "bytes")

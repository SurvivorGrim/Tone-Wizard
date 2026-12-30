"""Tone Wizard installer core. Started by install.sh (Linux) or install.bat (Windows) with a portable Python.

    setup.py                                        shows a menu
    setup.py [--dir FOLDER] [--model large|medium|small|tiny] [--yes]
    setup.py --app-only | --models-only | --uninstall  --dir FOLDER

Safe to run again: it updates the program, resumes downloads and never touches gear/, presets/ or backups/.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from tonewizard import hw, ui  # noqa: E402

IS_WIN = os.name == "nt"
KEEP = ("gear", "presets", "backups")  # the player's own things
DONE = 3                               # exit code for "nothing went wrong, but do not offer to start Tone Wizard"
UA = {"User-Agent": "ToneWizard-installer"}
LLAMA_TAG = "b12651"                   # llama.cpp release; checksums from its GitHub release page
LLAMA = {
    "win-cuda": [("llama-b12651-bin-win-cuda-12.4-x64.zip", "1a6c090f76fab41260b5b7597c6fb1add1fad2efaac692ae2673a22366220a29", 358031654),
                 ("cudart-llama-bin-win-cuda-12.4-x64.zip", "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6", 391443627)],
    "win-vulkan": [("llama-b12651-bin-win-vulkan-x64.zip", "e58fa9a137d8046c69334005ad6fb3e904ddc7e56f2a61ad1b844335826ef3f4", 38939211)],
    "win-cpu": [("llama-b12651-bin-win-cpu-x64.zip", "b2d794fa7587aba29f654d717ff9b73e31caeabf50a7766692903008bbe0855d", 25096571)],
    "linux-cuda": [("llama-b12651-bin-ubuntu-cuda-12.8-x64.tar.gz", "cb099350c6a025e67eefaa13f2b67b2dcce53e38a0da22476e070d166ef367ea", 220195495),
                   ("cudart-llama-b12651-bin-ubuntu-cuda-12.8-x64.tar.gz", "485df8f0b0ab30c15807d25fd23a821aeaef62a3947722c683429491a5e0d027", 594371475)],
    "linux-vulkan": [("llama-b12651-bin-ubuntu-vulkan-x64.tar.gz", "0bbcf2093f15c64c8a9bf54b809c9b2c812b982992dc2fbc9b36720c1d32cf13", 36976824)],
    "linux-cpu": [("llama-b12651-bin-ubuntu-x64.tar.gz", "17b242259181d5b1b1f7719aba27929700a8b0dab39bfaef1b971a992b397b38", 23297838)],
}
FALLBACK = {"linux-cuda": "linux-vulkan", "linux-vulkan": "linux-cpu", "win-cuda": "win-vulkan", "win-vulkan": "win-cpu"}

# Memory speed in GB/s, for the speed estimate. First match wins.
GPU_SPEED = [(r"5090", 1790), (r"4090|3090|7900 XTX", 960), (r"3080 Ti", 912), (r"5080|7900", 900), (r"5070 Ti", 896), (r"3080", 760),
             (r"4080|4070 Ti SUPER", 700), (r"5070|9070", 650), (r"7800|6800|6900|6950", 550), (r"4070|2080", 500), (r"3070|2070|5060|3060 Ti", 440),
             (r"3060|1080|7700|6700|2060", 350), (r"4060|7600|6600|1660|1070", 260), (r"A770|A750|B580", 450), (r"3050|1650|1060|1050", 150)]
RAM_SPEED = 40


def human(n):
    return "%.1f GB" % (n / 1e9) if n >= 1e9 else "%.0f MB" % (n / 1e6)


# ---------------------------------------------------------------- which model
def read_models():
    rows = []
    for l in open(os.path.join(REPO, "models.conf"), encoding="utf-8"):
        f = l.rstrip("\n").split("|")
        if len(f) == 9 and l[0] != "#":
            rows.append({"key": f[0], "name": f[1], "file": f[2], "bytes": int(f[3]), "sha": f[4], "moe": f[5] == "moe", "share": float(f[6]),
                         "repo": f[7], "desc": f[8]})
    return rows


def assess(m, h):
    """Does it fit, and roughly how many words a second?"""
    size = m["bytes"] / 2**30
    need = size + (1.8 if size > 4 else 1.2)            # + working memory
    gpu, ram = (h["gpu_usable"] if h["gpus"] else 0.0), h["ram_usable"]
    m["fits"] = need <= gpu + ram and (gpu >= need or size <= ram + max(0, gpu - 1.8))
    on_gpu = max(0.0, min(1.0, (gpu - 1.8) / size)) if gpu else 0.0
    vram_speed = next((s for rx, s in GPU_SPEED if re.search(rx, h["gpu_name"], re.I)), 250)
    read = size * m["share"]
    sec = read * on_gpu / (vram_speed * 0.75) + read * (1 - on_gpu) / (RAM_SPEED * 0.6) + 0.002
    if m["moe"] and on_gpu < 0.1:
        sec += 0.05                                     # without a graphics card the processor is the limit, not the memory
    m["speed"], m["on_gpu"] = 1 / sec, on_gpu
    # one song: about 10,000 tokens to read and 2,200 to write
    reading = 10000 / (2500 if on_gpu > 0.95 else 1000 if on_gpu > 0.3 else 60 if not m["moe"] and size > 4 else 110)
    m["song"] = reading + 2200 * sec
    return m


def recommend(rows):
    ok = [m for m in rows if m["fits"]]
    quick = [m for m in ok if m["song"] <= 150]
    return quick[0] if quick else min(ok, key=lambda m: m["song"]) if ok else rows[-1]     # best one that is quick enough, otherwise the quickest


def about(seconds):
    return "%d sec" % (round(seconds / 10) * 10 or 10) if seconds < 100 else "%d min" % round(seconds / 60)


# ---------------------------------------------------------------- downloads
def download(url, dest, sha, size):
    """Resumes, retries, checks. True when the file is in place and correct."""
    name = os.path.basename(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest) and os.path.getsize(dest) == size:
        ui.info("%s is already here, checking it" % name)
        if checksum(dest) == sha:
            ui.ok(name)
            return True
        ui.warn("it is damaged, downloading it again")
        os.remove(dest)
    part = dest + ".part"
    for attempt in range(6):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if have > size:
            os.remove(part)
            have = 0
        free = shutil.disk_usage(os.path.dirname(dest)).free
        if free < size - have + 2**28:
            ui.err("not enough disk space: %s needed, %s free" % (human(size - have), human(free)))
            return False
        try:
            if have < size:
                req = urllib.request.Request(url, headers=dict(UA, **({"Range": "bytes=%d-" % have} if have else {})))
                with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab" if have and r.status == 206 else "wb") as f:
                    if r.status != 206:
                        have = 0
                    t, last, start = time.time(), 0, have
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        f.write(b)
                        have += len(b)
                        if time.time() - last > (0.3 if ui.TTY else 15):
                            last = time.time()
                            sp = (have - start) / max(0.1, last - t)
                            ui.out(("\r\033[2K" if ui.TTY else "") + "  %s %3d%%  %s of %s  %s/s  %s left" % (
                                ui.bar(have / size), 100 * have / size, human(have), human(size), human(sp), about((size - have) / max(1, sp))),
                                end="" if ui.TTY else "\n")
                if ui.TTY:
                    ui.out("\r\033[2K", end="")
            if os.path.getsize(part) < size:
                raise OSError("the connection closed early")
            if checksum(part) != sha:
                os.remove(part)
                raise OSError("the file arrived damaged")
            os.replace(part, dest)
            ui.ok("%s  (%s, checksum correct)" % (name, human(size)))
            return True
        except urllib.error.HTTPError as e:
            ui.err("%s: the server says %s %s" % (name, e.code, e.reason))
            if e.code in (401, 403, 404):
                return False
        except OSError as e:
            ui.out()
            ui.warn("%s: %s. Trying again." % (name, e))
        time.sleep(3 + 5 * attempt)
    ui.err("Could not download %s. Run the installer again later; it continues where it stopped." % name)
    return False


def checksum(f):
    h = hashlib.sha256()
    with ui.Spinner("checking %s" % os.path.basename(f).replace(".part", "")), open(f, "rb") as fh:
        for b in iter(lambda: fh.read(8 << 20), b""):
            h.update(b)
    return h.hexdigest()


def unpack(archive, dest):
    os.makedirs(dest, exist_ok=True)
    if archive.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)                          # zipfile strips unsafe paths itself
    else:
        with tarfile.open(archive) as t:
            t.extractall(dest, filter="data")


# ---------------------------------------------------------------- steps
def install_engine(home, kind):
    dst = os.path.join(home, "engine", kind)
    exe = "llama-server.exe" if IS_WIN else "llama-server"
    mark = os.path.join(dst, "VERSION")
    if os.path.exists(os.path.join(dst, exe)) and os.path.exists(mark) and open(mark).read() == LLAMA_TAG:
        ui.ok("AI engine already installed")
        return test_engine(dst, exe)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        for name, sha, size in LLAMA[kind]:
            f = os.path.join(tmp, name)
            if not download("https://github.com/ggml-org/llama.cpp/releases/download/%s/%s" % (LLAMA_TAG, name), f, sha, size):
                return False
            unpack(f, os.path.join(tmp, "x"))
        shutil.rmtree(dst, ignore_errors=True)
        os.makedirs(dst)
        for dp, _, files in os.walk(os.path.join(tmp, "x")):      # everything the server needs sits in one folder
            for x in files:
                shutil.move(os.path.join(dp, x), os.path.join(dst, x))
    if not IS_WIN:
        os.chmod(os.path.join(dst, exe), 0o755)
    with open(mark, "w") as f:
        f.write(LLAMA_TAG)
    return test_engine(dst, exe)


def test_engine(dst, exe):
    env = dict(os.environ)
    if not IS_WIN:
        env["LD_LIBRARY_PATH"] = dst
    try:
        r = subprocess.run([os.path.join(dst, exe), "--version"], capture_output=True, text=True, env=env, timeout=60, cwd=dst)
    except (OSError, subprocess.TimeoutExpired) as e:
        ui.warn("the engine does not start: %s" % e)
        return False
    if r.returncode:
        ui.warn("the engine does not start: %s" % (r.stderr or r.stdout).strip()[-200:])
        return False
    ui.ok("the engine starts")
    return True


def _write(path, newline, text):
    """Only when it is different: Windows reads a running .bat file line by line."""
    data = text.replace("\n", newline).encode("utf-8")
    try:
        with open(path, "rb") as f:
            if f.read() == data:
                return
    except OSError:
        pass
    with open(path, "wb") as f:
        f.write(data)


def install_program(home):
    app = os.path.join(home, "app")
    new = app + ".new"
    shutil.rmtree(new, ignore_errors=True)
    shutil.copytree(os.path.join(REPO, "tonewizard"), os.path.join(new, "tonewizard"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(os.path.join(REPO, "installer"), os.path.join(new, "installer"), ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("VERSION", "README.md", "CHANGELOG.md", "LICENSE", "models.conf"):
        if os.path.exists(os.path.join(REPO, f)):
            shutil.copy(os.path.join(REPO, f), new)
    shutil.rmtree(app, ignore_errors=True)
    os.replace(new, app)
    for d in ("gear", "presets", "backups"):
        os.makedirs(os.path.join(home, d), exist_ok=True)
    # its own Python, so nothing has to be installed on the system
    base = os.path.abspath(sys.base_prefix)
    run = os.path.join(home, "runtime")
    if base != os.path.abspath(run) and os.path.exists(os.path.join(os.path.dirname(base), "PORTABLE")):
        shutil.rmtree(run, ignore_errors=True)
        shutil.copytree(base, run, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", "test", "tkinter", "idlelib", "ensurepip", "include", "share"))
    own = os.path.join(run, "python.exe") if IS_WIN else os.path.join(run, "bin", "python3")
    py = own if os.path.exists(own) else sys.executable
    if IS_WIN:
        start = os.path.join(home, "Tone Wizard.bat")
        inside = own == py
        _write(start, "\r\n", ("@echo off\nchcp 65001 >nul\ntitle Tone Wizard\nset PYTHONPATH=%%~dp0app\nset TONEWIZARD_HOME=%%~dp0.\n"
                    "\"%s\" -B -X utf8 -m tonewizard %%*\nif errorlevel 1 pause\n" % ("%~dp0runtime\\python.exe" if inside else py)))
    else:
        start = os.path.join(home, "tone-wizard")
        with open(start, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nhome=\"$(cd \"$(dirname \"$(readlink -f \"$0\")\")\" && pwd)\"\n"
                    "TONEWIZARD_HOME=\"$home\" PYTHONPATH=\"$home/app\" exec %s -B -m tonewizard \"$@\"\n" % (
                        '"$home/runtime/bin/python3"' if own == py else "'" + py + "'"))
        os.chmod(start, 0o755)
    return start


def shortcuts(home, start):
    try:
        if IS_WIN:
            q = lambda s: "'" + s.replace("'", "''") + "'"
            ps = ("$w = New-Object -ComObject WScript.Shell; foreach ($d in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) "
                  "{ $s = $w.CreateShortcut((Join-Path $d 'Tone Wizard.lnk')); $s.TargetPath = %s; $s.WorkingDirectory = %s; $s.Save() }" % (q(start), q(home)))
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, timeout=60)
            ui.ok("shortcuts on the desktop and in the Start menu")
        else:
            d = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "applications")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "tone-wizard.desktop"), "w", encoding="utf-8") as f:
                f.write("[Desktop Entry]\nType=Application\nName=Tone Wizard\nComment=HX Stomp presets from a song name\n"
                        "Exec=\"%s\"\nTerminal=true\nIcon=audio-x-generic\nCategories=AudioVideo;Audio;Music;\n" % start)
            b = os.path.expanduser("~/.local/bin")
            os.makedirs(b, exist_ok=True)
            link = os.path.join(b, "tone-wizard")
            if os.path.islink(link) or not os.path.exists(link):
                if os.path.islink(link):
                    os.remove(link)
                os.symlink(start, link)
            ui.ok("added to your app menu; in a terminal: tone-wizard" + ("" if b in os.environ.get("PATH", "").split(":") else " (after you log in again)"))
    except (OSError, subprocess.SubprocessError) as e:
        ui.warn("no shortcut made (%s). Start it with: %s" % (e, start))


def cache_dir():
    return os.path.join(os.environ["LOCALAPPDATA"], "ToneWizard-installer") if IS_WIN else \
        os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "tone-wizard")


def is_home(d):
    return bool(d) and os.path.isfile(os.path.join(d, "app", "tonewizard", "app.py"))


def places():
    """Where Tone Wizard is or was: the last install first, then the usual folder"""
    try:
        with open(os.path.join(cache_dir(), "last-install"), encoding="utf-8") as f:
            last = f.read().strip()
    except OSError:
        last = ""
    return [d for d in (last, os.path.join(os.path.expanduser("~"), "ToneWizard")) if d]


def installed():
    """The folder of an existing Tone Wizard, or None"""
    return next((d for d in places() if is_home(d)), None)


def kept(home):
    """(rigs, presets) saved in this folder"""
    def names(d):
        return os.listdir(os.path.join(home, d)) if os.path.isdir(os.path.join(home, d)) else []
    return sum(f.endswith(".json") for f in names("gear")), sum(os.path.isfile(os.path.join(home, "presets", p, "session.json")) for p in names("presets"))


def kept_text(home):
    return " and ".join("%d %s%s" % (n, what, "" if n == 1 else "s") for n, what in zip(kept(home), ("rig", "preset")) if n)


def bring_along(old, home):
    """Copies rigs, presets, pedal backups and answers from an earlier install. Never replaces anything, and the old folder stays."""
    for d in KEEP:
        src, dst = os.path.join(old, d), os.path.join(home, d)
        for x in os.listdir(src) if os.path.isdir(src) else []:
            a, b = os.path.join(src, x), os.path.join(dst, x)
            if not os.path.lexists(b):
                os.makedirs(dst, exist_ok=True)
                shutil.copytree(a, b) if os.path.isdir(a) else shutil.copy2(a, b)
    write_config(home, **dict(answers(old), **read_config(home)))


def version_of(home):
    try:
        with open(os.path.join(home, "app", "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "?"


def read_config(home):
    try:
        with open(os.path.join(home, "config.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def answers(home):
    """What the player chose, without what belongs to the installed files"""
    return {k: v for k, v in read_config(home).items() if k not in ("model", "model_sha", "engine", "updates")}


def write_config(home, **new):
    cfg = dict(read_config(home), **new)
    tmp = os.path.join(home, "config.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1)
    os.replace(tmp, os.path.join(home, "config.json"))


def update_program(home):
    """New program files, and a new AI engine if this version comes with one. Rigs, presets and models stay."""
    kind = read_config(home).get("engine") or hw.scan()["engine"]
    while not install_engine(home, kind):
        if kind not in FALLBACK:
            return 1
        kind = FALLBACK[kind]
    write_config(home, engine=kind)
    shortcuts(home, install_program(home))
    ui.ok("Tone Wizard %s is installed. Your rigs and presets are untouched." % version_of(home))
    return 0


def change_model(home):
    """Pick (and download) another model, then offer to delete the ones not in use."""
    with ui.Spinner("looking at your hardware"):
        h = hw.scan()
    pick = pick_model(h, home=home)
    if not pick or not get_model(home, pick):
        return 1
    write_config(home, model=pick["file"], model_sha=pick["sha"], updates={})
    ui.ok("Tone Wizard now uses %s." % pick["name"])
    folder = os.path.join(home, "models")
    known = {m["file"] for m in read_models()}
    for f in sorted(os.listdir(folder)):
        if f in known and f != pick["file"] and ui.yes("Delete the model %s, which is not used now? (frees %s)" % (f, human(os.path.getsize(os.path.join(folder, f)))), False):
            os.remove(os.path.join(folder, f))
            ui.ok("deleted")
    return 0


def pick_model(h, key=None, quick=False, home=None):
    """Show what fits this computer and let the player choose. key = chosen already, quick = take the recommended one."""
    rows = [assess(m, h) for m in read_models()]
    best = recommend(rows)
    ui.out("     %-26s%-10s%-13s%-12s" % ("", "download", "speed", "one song"))
    for i, m in enumerate(rows, 1):
        tag = "  <- recommended" if m is best else ""
        line = "%s%d%s  %-26s%-10s" % (ui.GOLD, i, ui.R, m["name"], human(m["bytes"]))
        line += "%-13s%-12s" % ("~%d words/s" % (m["speed"] * 0.75), "~" + about(m["song"])) if m["fits"] else "%-25s" % "needs more memory"
        ui.out("  " + line + ui.GREEN + tag + ui.R)
        ui.info("   " + m["desc"] + ("  (already downloaded)" if home and os.path.exists(os.path.join(home, "models", m["file"])) else ""))
    ui.info("Speeds are estimates from your hardware.")
    pick = next((m for m in rows if m["key"] == key), None)
    if key and not pick:
        ui.err("unknown model %s (use %s)" % (key, ", ".join(m["key"] for m in rows)))
        return None
    while not pick:
        pick = best if quick else rows[int(ans) - 1] if (ans := ui.ask("Which one?", str(rows.index(best) + 1))).isdigit() and 1 <= int(ans) <= len(rows) else None
        if pick and not pick["fits"] and not quick and not ui.yes("That one probably does not fit in your memory. Take it anyway?", False):
            pick = None
    if quick:
        ui.ok(pick["name"])
    return pick


def get_model(home, m):
    return download("https://huggingface.co/%s/resolve/main/%s" % (m["repo"], m["file"]), os.path.join(home, "models", m["file"]), m["sha"], m["bytes"])


def uninstall(home):
    """Removes only what the installer made."""
    if not is_home(home):
        ui.err("There is no Tone Wizard in %s." % home)
        return 1
    ui.say("This removes Tone Wizard %s, its AI engine and its AI models from %s." % (version_of(home), home))
    if not ui.yes("Remove it?", False):
        return DONE
    keep = ui.yes("Keep your rigs, presets and pedal backups?")
    mine = answers(home)
    for d in ["app", "engine", "models", "runtime"] + ([] if keep else list(KEEP)):
        shutil.rmtree(os.path.join(home, d), ignore_errors=True)
    files = [os.path.join(home, f) for f in ("config.json", "engine.log", "Tone Wizard.bat", "tone-wizard")]
    if IS_WIN:
        subprocess.run(["powershell", "-NoProfile", "-Command", "foreach ($d in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) "
                        "{ Remove-Item (Join-Path $d 'Tone Wizard.lnk') -ErrorAction SilentlyContinue }"], timeout=60)
    else:
        files.append(os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "applications", "tone-wizard.desktop"))
        link = os.path.expanduser("~/.local/bin/tone-wizard")
        if os.path.islink(link) and os.path.realpath(link) == os.path.realpath(os.path.join(home, "tone-wizard")):
            files.append(link)
    for f in files:
        if os.path.lexists(f):
            os.remove(f)
    if keep and mine:
        write_config(home, **mine)                      # so a new install does not ask everything again
    if os.path.isdir(home) and not os.listdir(home):
        os.rmdir(home)
    ui.ok("Tone Wizard is removed." + (" Your rigs, presets and backups are still in %s." % home if os.path.isdir(home) else ""))
    return DONE


def menu(a):
    """What to do, when started without options. Sets the options, or returns an exit code."""
    home = installed()
    new = open(os.path.join(REPO, "VERSION")).read().strip()
    if home:
        ui.say("Tone Wizard %s is installed in %s." % (version_of(home), home))
        items = ["Update it to %s" % new if version_of(home) != new else "Repair it (put the program files back)", "Change the AI model", "Install into another folder",
                 "Remove Tone Wizard", "Quit"]
        k = ui.choose("What do you want to do?", items)
        if k == 2:
            return None
        return (update_program, change_model, None, uninstall, lambda _: DONE)[k](home)
    old = next((d for d in places() if any(kept(d))), None)
    if old:
        ui.say("Welcome back. Your %s from last time are in %s, and I will use them again." % (kept_text(old), old))
    k = ui.choose("What do you want to do?", ["Install Tone Wizard with the recommended settings", "Install, and let me choose the AI model and the folder", "Quit"])
    if k == 0:
        a.quick = True
    return DONE if k == 2 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir")
    ap.add_argument("--model")
    ap.add_argument("--yes", action="store_true", help="take the recommended answers")
    ap.add_argument("--no-start", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--app-only", action="store_true", help="only update the program in --dir")
    ap.add_argument("--models-only", action="store_true", help="only pick another AI model for --dir")
    ap.add_argument("--uninstall", action="store_true")
    a = ap.parse_args()
    a.quick = a.yes
    if a.app_only or a.models_only or a.uninstall:
        home = os.path.abspath(os.path.expanduser(a.dir or installed() or ""))
        if not is_home(home):
            ui.err("There is no Tone Wizard in that folder.")
            return 1
        return (update_program if a.app_only else change_model if a.models_only else uninstall)(home)
    ui.banner(open(os.path.join(REPO, "VERSION")).read().strip())

    if not (a.yes or a.dir or a.model):
        done = menu(a)
        if done is not None:
            return done

    ui.head("1/4  Your computer")
    with ui.Spinner("looking at your hardware"):
        h = hw.scan()
    ui.say("Processor  %s" % h["cpu"])
    ui.say("Memory     %.0f GB" % h["ram"])
    ui.say("Graphics   %s%s" % (h["gpu_name"], "  %.0f GB, %.1f GB free" % (h["vram_total"], h["vram_free"]) if h["gpus"] else ""))

    ui.head("2/4  Pick the AI model")
    pick = pick_model(h, a.model, a.quick)
    if not pick:
        return 1
    ui.head("3/4  Where to put it")
    old = next((d for d in places() if any(kept(d))), None)                       # rigs and presets of an earlier install
    default = old if old and not is_home(old) else os.path.join(os.path.expanduser("~"), "ToneWizard")
    kind = h["engine"]
    while True:
        home = a.dir or (default if a.quick else ui.ask("Folder", default))
        home = os.path.expanduser(home.strip("'\""))
        if not a.dir and not os.path.isabs(home):          # "2" is a slip, not a folder
            ui.warn("Please type a whole path, like %s, or just press Enter for that one." % default)
            continue
        home = os.path.abspath(home)
        inside = os.path.normcase(home + os.sep).startswith(os.path.normcase(os.path.abspath(REPO) + os.sep))
        inside_it = set(os.listdir(home)) if os.path.isdir(home) else set()       # rigs and presets kept from before are welcome
        used = inside_it - {*KEEP, "config.json"} and not inside_it & {"app", "models", "engine"}
        try:
            if inside:
                raise OSError("that is the installer's own folder; pick another one")
            if used:
                raise OSError("that folder already has other things in it; pick an empty or new one")
            os.makedirs(home, exist_ok=True)
            have = sum(os.path.getsize(os.path.join(home, "models", pick["file"] + x)) for x in ("", ".part") if os.path.exists(os.path.join(home, "models", pick["file"] + x)))
            need = pick["bytes"] - have + 2.5 * sum(s for _, _, s in LLAMA[kind]) + 3e8
            free = shutil.disk_usage(home).free
            if free < need:
                raise OSError("needs %s, only %s free there" % (human(need), human(free)))
            break
        except OSError as e:
            ui.err(str(e))
            if a.dir or a.yes:
                return 1
            a.quick = False
    ui.ok("%s  (%s free)" % (home, human(free)))

    ui.head("4/4  Installing")
    while not install_engine(home, kind):
        if kind not in FALLBACK:
            ui.err("The AI engine could not be installed. Run the installer again, or ask for help with the messages above.")
            return 1
        kind = FALLBACK[kind]
        ui.info("trying the %s engine instead" % kind)
    if not get_model(home, pick):
        return 1
    start = install_program(home)
    if old and os.path.realpath(old) != os.path.realpath(home) and (a.quick or ui.yes("Bring your %s along from %s?" % (kept_text(old), old))):
        bring_along(old, home)
        ui.ok("your rigs, presets and answers are here too; the old folder is unchanged")
    write_config(home, model=pick["file"], model_sha=pick["sha"], engine=kind)
    shortcuts(home, start)
    if not IS_WIN and not shutil.which("fretwire"):
        ui.info("Optional: with the free program fretwire (github.com/john-baxter-dev/fretwire) Tone Wizard can write presets to the pedal over USB. "
                "Without it you load the preset files with HX Edit.")
    cache = cache_dir()
    os.makedirs(cache, exist_ok=True)
    with open(os.path.join(cache, "last-install"), "w", encoding="utf-8") as f:
        f.write(home)
    ui.wizard("The tower is built. Start me with: %s" % start)
    if not a.no_start and not a.yes and ui.yes("Start Tone Wizard now?"):
        if IS_WIN:
            return subprocess.call(["cmd", "/c", start])
        os.execv(start, [start])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        ui.out()
        ui.warn("Stopped. Run the installer again to continue where you left off.")
        sys.exit(1)

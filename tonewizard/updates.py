"""Look for a newer Tone Wizard on GitHub and a newer file of the installed AI model on Hugging Face.
fretwire, if it is there, looks for its own new version; the player installs that one.

Once a day, in the background, and silent when there is no internet. Nothing is installed without a yes.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from . import pedal, ui

REPO = "SurvivorGrim/Tone-Wizard"
BRANCH = "main"                        # pushing a higher VERSION to this branch is a new version
APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "ToneWizard-updater"}
FRETWIRE = "0.6.3"                     # the version Tone Wizard is tested with


def _get(url, timeout=8):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def _repo_file(path):
    d = json.loads(_get("https://api.github.com/repos/%s/contents/%s?ref=%s" % (REPO, path, BRANCH)))
    return base64.b64decode(d.get("content") or "").decode("utf-8", "replace")


def number(v):
    m = re.fullmatch(r"\s*v?(\d+)\.(\d+)\.(\d+)\s*", v or "")
    return tuple(map(int, m.groups())) if m else None


def notes(changelog, version):
    """The part of CHANGELOG.md about one version"""
    m = re.search(r"^## v?%s\b[^\n]*\n(.*?)(?=^## |\Z)" % re.escape(version), changelog, re.M | re.S)
    return m[1].strip() if m else ""


def models_conf(folder=APP):
    rows = []
    try:
        with open(os.path.join(folder, "models.conf"), encoding="utf-8") as f:
            for l in f:
                p = l.rstrip("\n").split("|")
                if len(p) == 9 and l[0] != "#":
                    rows.append({"name": p[1], "file": p[2], "bytes": int(p[3]), "sha": p[4], "repo": p[7]})
    except OSError:
        pass
    return rows


def fretwire():
    """{"version": newest, "have": installed, "url": page}. None if it is not installed or does not say."""
    if not pedal.program():
        return None
    try:
        said = pedal._run("check-update", timeout=15, check=False)
    except (OSError, pedal.PedalError):
        return None
    m = re.search(r"^fretwire (\S+) is (?:available|the latest release) \(this is ([\d.]+)[^)]*\)(?:: (https://\S+))?", said, re.M)
    return {"version": m[1], "have": m[2], "url": m[3] or "https://github.com/john-baxter-dev/fretwire/releases"} if m and number(m[1]) and number(m[2]) else None


def newer(f):
    return bool(f) and number(f["version"]) > number(f["have"])


def check(version, model, model_sha=""):
    """{"app": None or {...}, "model": None or {...}, "fretwire": None or {...}, "error": text}"""
    out = {"app": None, "model": None, "fretwire": fretwire(), "error": ""}
    try:
        new = _repo_file("VERSION").strip()
        if number(new) and number(new) > (number(version) or (0, 0, 0)):
            out["app"] = {"version": new, "notes": ""}
            try:
                out["app"]["notes"] = notes(_repo_file("CHANGELOG.md"), new)
            except (OSError, ValueError):
                pass
    except (OSError, ValueError) as e:
        out["error"] = "GitHub: %s" % e
    row = next((m for m in models_conf() if m["file"] == model), None)
    if row:
        try:
            tree = json.loads(_get("https://huggingface.co/api/models/%s/tree/main" % row["repo"]))
            lfs = next((x["lfs"] for x in tree if x.get("path") == model and x.get("lfs")), None)
            if lfs and lfs["oid"] != (model_sha or row["sha"]):
                out["model"] = dict(row, sha=lfs["oid"], bytes=int(lfs["size"]))
        except (OSError, ValueError, KeyError) as e:
            out["error"] += (" " if out["error"] else "") + "Hugging Face: %s" % e
    return out


class Background:
    """Checks once a day without making anybody wait."""

    def __init__(self, cfg, version, save):
        self.found, day = cfg.get("updates") or {}, time.strftime("%Y-%m-%d")
        if (self.found.get("app") or {}).get("version") and number(self.found["app"]["version"]) <= (number(version) or (0, 0, 0)):
            self.found["app"] = None                    # installed since
        if self.found.get("day") == day:
            return

        def run():
            r = check(version, cfg.get("model"), cfg.get("model_sha", ""))
            if not r["error"]:
                self.found = dict(r, day=day)
                save(self.found)
        threading.Thread(target=run, daemon=True).start()

    def line(self):
        a, m, f = self.found.get("app"), self.found.get("model"), self.found.get("fretwire")
        return " and ".join(x for x in ("Tone Wizard %s" % a["version"] if a else "", "a newer AI model file" if m else "",
                                       "fretwire %s" % f["version"] if newer(f) else "") if x)


def install_app(home, version):
    """Download the new version, look it over, and let its own installer replace the program files."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            with ui.Spinner("downloading Tone Wizard %s" % version):
                data = _get("https://github.com/%s/archive/refs/heads/%s.zip" % (REPO, BRANCH), 60)
            z = os.path.join(tmp, "new.zip")
            with open(z, "wb") as f:
                f.write(data)
            with zipfile.ZipFile(z) as a:
                a.extractall(os.path.join(tmp, "src"))
            top = os.path.join(tmp, "src", os.listdir(os.path.join(tmp, "src"))[0])
            looks_whole(top, version)
        except (OSError, ValueError, IndexError, SyntaxError, zipfile.BadZipFile) as e:
            ui.err("The update did not arrive in one piece (%s). Nothing was changed." % e)
            return False
        return subprocess.call([sys.executable, "-I", "-B", "-X", "utf8", os.path.join(top, "installer", "setup.py"), "--app-only", "--dir", home]) == 0


def looks_whole(top, version):
    with open(os.path.join(top, "VERSION"), encoding="utf-8") as f:
        if number(f.read()) != number(version):
            raise ValueError("it is not version %s" % version)
    for need in ("installer/setup.py", "tonewizard/app.py", "tonewizard/data/catalog.json", "tonewizard/data/models.json", "models.conf"):
        if not os.path.isfile(os.path.join(top, *need.split("/"))):
            raise ValueError("%s is missing" % need)
    for folder in ("tonewizard", "installer"):
        for n in os.listdir(os.path.join(top, folder)):
            if n.endswith(".py"):
                with open(os.path.join(top, folder, n), encoding="utf-8") as f:
                    compile(f.read(), n, "exec")


def install_model(home, m):
    """The new file is complete and checked before the old one goes."""
    setup = _setup()
    new = os.path.join(home, "models", "new", m["file"])
    if not setup.download("https://huggingface.co/%s/resolve/main/%s" % (m["repo"], m["file"]), new, m["sha"], m["bytes"]):
        return False
    os.replace(new, os.path.join(home, "models", m["file"]))
    shutil.rmtree(os.path.dirname(new), ignore_errors=True)
    return True


def _setup():
    import importlib.util
    s = importlib.util.spec_from_file_location("tw_setup", os.path.join(APP, "installer", "setup.py"))
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod

"""Runs the local AI (llama.cpp's llama-server) and talks to it. Nothing leaves the computer."""
import atexit
import json
import os
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request

from . import ui

IS_WIN = os.name == "nt"


class EngineError(Exception):
    pass


def _detached():
    """Keep Ctrl+C from killing the engine; on Linux it still ends together with Tone Wizard."""
    if IS_WIN:
        return {"creationflags": 0x08000000 | 0x00000200}

    def die_with_parent():
        try:
            import ctypes
            ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, 15)
        except Exception:
            pass
    return {"start_new_session": True, "preexec_fn": die_with_parent}


class Engine:
    def __init__(self, folder, model, log, ctx=20480):
        self.dir, self.model, self.log_path, self.ctx = folder, model, log, ctx
        self.exe = os.path.join(folder, "llama-server" + (".exe" if IS_WIN else ""))
        self.key, self.proc, self.speed = secrets.token_urlsafe(18), None, 0.0

    def use(self, model):
        self.stop()
        self.model = model

    def start(self):
        if self.proc and self.proc.poll() is None:
            return
        for f, what in ((self.exe, "the AI engine"), (self.model, "the AI model")):
            if not os.path.exists(f):
                raise EngineError("%s is missing (%s). Run the installer again." % (what, f))
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.url = "http://127.0.0.1:%d" % s.getsockname()[1]
        s.close()
        args = [self.exe, "-m", self.model, "-c", str(self.ctx), "--host", "127.0.0.1", "--port", self.url.rsplit(":", 1)[1],
                "--api-key", self.key, "--no-webui", "-fa", "auto", "-np", "1", "--cache-ram", "0", "--jinja",
                "--reasoning-format", "deepseek"]
        env = dict(os.environ)
        if not IS_WIN:
            env["LD_LIBRARY_PATH"] = self.dir + os.pathsep + env.get("LD_LIBRARY_PATH", "")
        self.log = open(self.log_path, "w", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(args, stdout=self.log, stderr=subprocess.STDOUT, cwd=self.dir, env=env, **_detached())
        atexit.register(self.stop)
        with ui.Spinner("waking the wizard (loading %s)" % os.path.basename(self.model)):
            while True:
                if self.proc.poll() is not None:
                    tail = open(self.log_path, encoding="utf-8", errors="replace").read().splitlines()[-6:]
                    raise EngineError("the AI engine stopped while loading:\n" + "\n".join(tail))
                try:
                    with urllib.request.urlopen(self.url + "/health", timeout=2) as r:
                        if r.status == 200:
                            return
                except (OSError, urllib.error.URLError):
                    pass
                time.sleep(0.25)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def ask(self, label, system, user, schema, max_tokens=2500, think=False, temperature=0.3):
        """One question, answered as JSON that matches the schema (the engine enforces it while writing)."""
        self.start()
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "stream": True, "temperature": temperature, "top_p": 0.9, "top_k": 20, "max_tokens": max_tokens + (3000 if think else 0),
                "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": think},
                "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}}
        for attempt in (1, 2):
            text, n, t0, why = "", 0, None, None
            req = urllib.request.Request(self.url + "/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            try:
                with ui.Spinner(label) as sp, urllib.request.urlopen(req, timeout=900) as r:
                    for line in r:
                        if not line.startswith(b"data: ") or line.startswith(b"data: [DONE]"):
                            continue
                        ch = (json.loads(line[6:]).get("choices") or [{}])[0]
                        why = ch.get("finish_reason") or why
                        d = ch.get("delta", {})
                        if d.get("content") or d.get("reasoning_content"):
                            t0 = t0 or time.time()
                            n += 1
                            text += d.get("content") or ""
                            sp.detail = "%d words of magic" % n
                if t0 and n > 20:
                    self.speed = n / max(0.01, time.time() - t0)
                return json.loads(text)
            except urllib.error.HTTPError as e:
                raise EngineError("the AI refused the request: %s" % e.read().decode("utf-8", "replace")[:300])
            except json.JSONDecodeError:
                if attempt == 2:
                    raise EngineError("the AI's answer was cut off (%s); try again" % (why or "no reason given"))
                body["temperature"] = 0.6
            except OSError as e:
                raise EngineError("lost contact with the AI engine: %s" % e)

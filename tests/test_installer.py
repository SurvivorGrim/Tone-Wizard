"""The installer's menu, update and removal, in a throw-away home folder; nothing is downloaded."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "installer"))
import setup  # noqa: E402


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.home = os.path.join(self.d, "Tone Wizard here")
        self.small = [dict(m, bytes=4) for m in setup.read_models()]
        env = {"HOME": self.d, "USERPROFILE": self.d, "XDG_CACHE_HOME": os.path.join(self.d, "c"), "XDG_DATA_HOME": os.path.join(self.d, "s"), "LOCALAPPDATA": os.path.join(self.d, "l")}

        def fake_model(home, m):
            os.makedirs(os.path.join(home, "models"), exist_ok=True)
            with open(os.path.join(home, "models", m["file"]), "w") as f:
                f.write("tiny")
            return True
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(setup, "install_engine", lambda *a: True), mock.patch.object(setup, "get_model", fake_model),
                  mock.patch.object(setup, "read_models", lambda: [dict(m) for m in self.small]), mock.patch.object(setup, "LLAMA", {k: [] for k in setup.LLAMA})):
            p.start()
            self.addCleanup(p.stop)
        if os.name == "nt":
            p = mock.patch.object(setup, "shortcuts", lambda *a: None)
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        shutil.rmtree(self.d)

    def run_setup(self, *args, answers=()):
        with mock.patch.object(sys, "argv", ["setup.py", "--no-start"] + list(args)), mock.patch("builtins.input", side_effect=list(answers)):
            return setup.main()

    def config(self):
        with open(os.path.join(self.home, "config.json")) as f:
            return json.load(f)

    def test_whole_life(self):
        self.assertEqual(self.run_setup(answers=["3"]), setup.DONE)                        # quit
        self.assertEqual(self.run_setup(answers=["2", "4", "2", self.home]), 0)            # let me choose; "2" is no folder
        self.assertEqual(setup.installed(), self.home)
        self.assertIn("4B", self.config()["model"])
        for f in ("app/VERSION", "app/models.conf", "app/installer/setup.py", "app/tonewizard/data/models.json"):
            self.assertTrue(os.path.exists(os.path.join(self.home, f)), f)
        rig = os.path.join(self.home, "gear", "x.json")
        open(rig, "w").close()
        old = self.config()["model"]
        with open(os.path.join(self.home, "app", "VERSION"), "w") as f:
            f.write("0.0.1")
        self.assertEqual(self.run_setup(answers=["1"]), 0)                                 # update
        self.assertNotEqual(setup.version_of(self.home), "0.0.1")
        self.assertEqual(self.run_setup(answers=["2", "3", "y"]), 0)                       # another model, delete the old one
        self.assertIn("9B", self.config()["model"])
        self.assertFalse(os.path.exists(os.path.join(self.home, "models", old)))
        self.assertEqual(self.run_setup(answers=["4", "n"]), setup.DONE)                   # changed my mind
        self.assertTrue(setup.installed())
        self.assertEqual(self.run_setup(answers=["4", "y", "y"]), setup.DONE)              # remove, keep my things
        self.assertEqual(sorted(os.listdir(self.home)), ["backups", "gear", "presets"])
        self.assertTrue(os.path.exists(rig))
        self.assertIsNone(setup.installed())
        self.assertEqual(self.run_setup(answers=["2", "4", self.home]), 0)                 # and back again, into the same folder
        self.assertTrue(os.path.exists(rig))

    def leftovers(self, folder):
        """What an earlier install leaves behind when it is removed and the player keeps everything"""
        for f, t in (("gear/My Rig.json", "{}"), ("presets/01A Song/session.json", "{}"), ("config.json", '{"web": true, "gear": "My Rig"}')):
            os.makedirs(os.path.dirname(os.path.join(folder, f)), exist_ok=True)
            with open(os.path.join(folder, f), "w") as h:
                h.write(t)

    def test_answers_survive_a_removal(self):
        self.assertEqual(self.run_setup(answers=["2", "4", self.home]), 0)
        self.leftovers(self.home)
        setup.write_config(self.home, model="x.gguf", engine="linux-cpu")
        self.assertEqual(self.run_setup(answers=["4", "y", "y"]), setup.DONE)
        self.assertEqual(self.config(), {"web": True, "gear": "My Rig"})
        self.assertEqual(self.run_setup(answers=["1"]), 0)                                 # recommended: straight back into that folder
        self.assertEqual(setup.installed(), self.home)
        self.assertEqual((self.config()["web"], self.config()["gear"]), (True, "My Rig"))

    def test_rigs_come_along_to_another_folder(self):
        old = os.path.join(self.d, "ToneWizard")
        self.leftovers(old)
        os.makedirs(os.path.join(self.home, "gear"))
        with open(os.path.join(self.home, "gear", "Other.json"), "w") as f:
            f.write("{}")
        self.assertEqual(self.run_setup(answers=["2", "4", self.home, "y"]), 0)
        self.assertEqual(sorted(os.listdir(os.path.join(self.home, "gear"))), ["My Rig.json", "Other.json"])
        self.assertTrue(os.path.isfile(os.path.join(self.home, "presets", "01A Song", "session.json")))
        self.assertEqual(self.config()["gear"], "My Rig")
        self.assertIn("4B", self.config()["model"])
        self.assertTrue(os.path.isfile(os.path.join(old, "gear", "My Rig.json")))

    def test_update_from_the_app(self):
        self.assertEqual(self.run_setup("--yes", "--dir", self.home, "--model", "tiny"), 0)
        self.assertEqual(self.run_setup("--app-only", "--dir", self.home), 0)
        self.assertEqual(self.run_setup("--app-only", "--dir", self.d), 1)

    def test_other_folders_are_never_removed(self):
        with open(os.path.join(self.d, "mine.txt"), "w") as f:
            f.write("x")
        self.assertEqual(self.run_setup("--uninstall", "--dir", self.d), 1)
        self.assertTrue(os.path.exists(os.path.join(self.d, "mine.txt")))


if __name__ == "__main__":
    unittest.main()

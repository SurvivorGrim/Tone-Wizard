"""python3 -m unittest discover tests      (no pedal, no AI and no internet needed)"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from tonewizard import app, brain, existing, hlx, pedal, settings, ui, updates  # noqa: E402
from tonewizard import rig as R  # noqa: E402

LOOP = {"loop": "compressor", "cab_sim": False, "bias": {"drive": -0.4, "bass": -0.5}}
PHONES = {"cab_sim": True, "loop": "", "bias": {}}


def plan(n=0, **kw):
    p = list(brain.RECIPES.values())[n][1]
    return dict(json.loads(json.dumps(p)), name="Test Song", why="", tuning="", pickup="bridge", **kw)


class RigTests(unittest.TestCase):
    def test_slots(self):
        self.assertEqual([R.slot_index(x) for x in ("01A", "2b", " 42 C", "43A", "2D", "", "B", "0A")], [0, 4, 125, None, None, None, None, None])
        self.assertTrue(all(R.slot_index(R.slot_name(i)) == i for i in range(126)))

    def test_every_recipe_fits_with_every_rig(self):
        for n in range(len(brain.RECIPES)):
            for g in ({}, LOOP, PHONES, {"cab_sim": True, "loop": "x"}):
                r, _ = R.from_plan(plan(n), g)
                self.assertLessEqual(len(r.blocks), 8)
                self.assertLessEqual(r.load(), R.MAX_DSP)
                self.assertEqual(r.d["output"], {"pan": 0.5, "level": 0.0})
                self.assertEqual("cab" in r.blocks, bool(g.get("cab_sim")))
                self.assertEqual("loop" in r.blocks, bool(g.get("loop")))
                self.assertEqual(R.twins(r), [])
                for s in r.snaps:
                    self.assertEqual(sum(bool(s["on"].get(a)) for a in ("amp1", "amp2")), 1)

    def test_gear_correction_is_applied(self):
        a, b = R.from_plan(plan(), {})[0], R.from_plan(plan(), LOOP)[0]
        self.assertAlmostEqual(b.get("amp1", "Drive", 0) - a.get("amp1", "Drive", 0), -0.4, 3)
        self.assertAlmostEqual(b.get("amp1", "Bass", 0) - a.get("amp1", "Bass", 0), -0.5, 3)

    def test_the_loop_is_never_lost(self):
        p = plan()
        for s in p["snapshots"]:
            s["loop"] = False
        r, _ = R.from_plan(p, LOOP)
        self.assertEqual([bool(s["on"]["loop"]) for s in r.snaps], [False, True, False])      # the clean one
        r.remove("loop")
        new, _, _ = R.apply_edit(r, brain.limit({"models": ["loop = FX Loop 1"], "switches": [], "knobs": [], "names": []}, "put my compressor loop on the clean", r))
        self.assertEqual([bool(s["on"]["loop"]) for s in new.snaps], [False, True, False])

    def shared(self):
        """Clean and heavy on one high-gain amp, the lead on another."""
        r, _ = R.from_plan(plan(1), {})
        r.own_amp([2], "Cali IV Rhythm 2")
        r.blocks["amp1"], r.blocks["amp2"] = {"model": "Cali Rectifire", "set": {}}, {"model": "Cali IV Rhythm 2", "set": {}}
        for i, (name, d) in enumerate((("CLEAN", 3.2), ("RHYTHM", 5), ("LEAD", 6))):
            r.snaps[i]["name"] = name
            for a in ("amp1", "amp2"):
                r.snaps[i]["set"].pop(a, None)
            r.switch("amp2" if i == 2 else "amp1", i, True)
        for i, d in enumerate((3.2, 5, 6)):
            r.put(r.live_amp(i), "Drive", d, [i])
        return r

    def amps(self, r):
        return [r.blocks[r.live_amp(i)]["model"] for i in range(3)]

    def test_a_new_clean_sound_never_sits_on_a_high_gain_amp(self):
        for second in ("none", "Cali IV Rhythm 2"):
            p = plan(1)
            p.update(amp1="Cali Rectifire", amp2=second)
            p["snapshots"][0].update(name="CLEAN", amp=1)
            p["snapshots"][2]["amp"] = 1 if second == "none" else 2
            r, _ = R.from_plan(p, {})
            self.assertEqual(self.amps(r)[0], R.CLEAN_AMP)
            self.assertFalse({R.CLEAN_AMP} & set(self.amps(r)[1:]))
            self.assertLessEqual(r.load(), R.MAX_DSP)

    def test_clean_gets_its_own_amp_and_heavy_stays_heavy(self):
        r = self.shared()
        self.assertTrue(r.make_clean([0]))
        self.assertEqual(self.amps(r), [R.CLEAN_AMP, "Cali Rectifire", "Cali Rectifire"])
        self.assertEqual([r.drive(i) for i in range(3)], [3.2, 5, 6])

    def test_an_amp_swap_for_one_sound_leaves_the_others_alone(self):
        r = self.shared()
        said = "the first snapshot is still distorted, swap the amp. it needs to be clean"
        e = {"models": ["amp1 = US Deluxe Vib"], "switches": [], "names": [], "knobs": [
            {"knob": "amp1.Drive", "snapshots": ["CLEAN"], "value": 0}, {"knob": "amp1.Master", "snapshots": ["CLEAN"], "value": 3.3}]}
        new, _, _ = R.apply_edit(r, brain.limit(e, said, r))
        self.assertEqual(self.amps(new), ["US Deluxe Vib", "Cali Rectifire", "Cali Rectifire"])
        self.assertEqual((new.drive(0), new.drive(1), new.get(new.live_amp(0), "Master", 0)), (2, 5, 10))

    def test_no_snapshot_is_ever_silent(self):
        r = self.shared()
        for k in ("Drive", "Master", "ChVol"):
            new, log, _ = R.apply_edit(r, {"knobs": [{"knob": "amp1." + k, "snapshots": ["CLEAN"], "value": 0}]})
            self.assertGreaterEqual(new.get("amp1", k, 0), 1)
            self.assertIn("silent", " ".join(log))

    def test_what_counts_as_not_clean(self):
        r = self.shared()
        for t, want in (("the clean snapshot isnt clean", [0]), ("the first snapshot. clean. it's stil distored. it needs to be clean and soft", [0]),
                        ("the clean is still distorted", [0]), ("rhythm is too distorted", []), ("the clean isn't loud enough", []),
                        ("make the clean a bit louder", []), ("more gain on the lead", [])):
            self.assertEqual(brain.wants_clean(t, r), want, t)

    def test_no_talk_of_a_swap_that_did_not_happen(self):
        r = self.shared()
        new = r.copy()
        self.assertEqual(brain.honest("I swapped the amps for a clean one. The bass is lower.", r, new), "Here is what I changed. The bass is lower.")
        new.make_clean([0])
        self.assertEqual(brain.honest("I swapped the amp.", r, new), "I swapped the amp.")

    def test_nonsense_values_are_contained(self):
        p = plan()
        p["snapshots"][0]["knobs"].update(drive=55, bass=-3)
        p["snapshots"][0]["delay_ms"] = 99999
        p["eq"]["high_hz"] = 15000
        r, _ = R.from_plan(p, {})
        self.assertEqual(r.get("amp1", "Drive", 0), 5.5)
        self.assertEqual(r.get("amp1", "Bass", 0), 0)
        self.assertLessEqual(r.get("eq", "HighFreq", 0), 6000)

    def test_tempo_delay(self):
        p = plan()
        p["snapshots"][2]["delay_note"] = "dotted eighth"
        r, _ = R.from_plan(p, {}, bpm=126)
        self.assertAlmostEqual(r.get("delay", "Time", 2), 357, delta=1)

    def test_preset_names(self):
        for s in ("Where the Streets Have No Name", "(I Can't Get No) Satisfaction", "My Hero", "Ænima", "Supercalifragilisticexpialidocious"):
            self.assertTrue(0 < len(R.preset_name(s)) <= 16, s)


class EditTests(unittest.TestCase):
    def setUp(self):
        self.r, _ = R.from_plan(plan(), {})

    def edit(self, allowed=False, **kw):
        return R.apply_edit(self.r, kw, allowed)

    def test_one_snapshot_only(self):
        before = [self.r.get("amp1", "Presence", i) for i in range(3)]
        new, log, _ = self.edit(knobs=[{"knob": "amp1.Presence", "snapshots": ["LEAD"], "value": 3}])
        self.assertEqual([new.get("amp1", "Presence", i) for i in range(3)], before[:2] + [3])
        self.assertEqual(self.r.get("amp1", "Presence", 2), before[2])     # the old version is untouched
        self.assertEqual(len(log), 1)

    def test_renaming_to_the_same_name_is_nothing(self):
        self.assertEqual(self.edit(names=[{"old": "LEAD", "new": "lead"}])[1], [])

    def test_output_only_when_asked(self):
        o = {"pan": 0, "level_db": 6}
        self.assertEqual(self.edit(output=o)[0].d["output"], {"pan": 0.5, "level": 0.0})
        self.assertEqual(self.edit(True, output=o)[0].d["output"], {"pan": 0.0, "level": 6.0})
        self.assertTrue(brain.wants_output("set the main output to -3"))
        self.assertFalse(brain.wants_output("make the lead louder"))

    def test_amp_swap_keeps_the_tone_stack(self):
        new, _, _ = self.edit(models=["amp1 = PV Panama"])
        for i in (0, 2):
            self.assertEqual(new.get("amp1", "Drive", i), self.r.get("amp1", "Drive", i))

    def test_add_remove_and_limits(self):
        new, _, _ = self.edit(models=["mod = Chorus", "delay = Cosmos Echo"])
        self.assertLessEqual(new.load(), R.MAX_DSP)
        self.assertLessEqual(len(new.blocks), 8)
        new, _, _ = self.edit(models=["amp2 = none"])
        self.assertTrue(all(s["on"]["amp1"] for s in new.snaps))
        new, _, _ = self.edit(knobs=[{"knob": "amp1.Drive", "snapshots": ["ALL"], "value": 400}])
        self.assertEqual(new.get("amp1", "Drive"), 10)

    def test_scope(self):
        n = ["HEAVY", "CLEAN", "LEAD"]
        for said, want in (("the lead is fizzy", {2}), ("more delay on the solo", {2}), ("make the second one louder", {1}), ("everything is dull", None),
                           ("a bit less bass", None), ("clean as loud as heavy", {0, 1}), ("snapshot 3 is thin", {2}),
                           ("the hevy sound is dull", None), ("too much on the claen one", None), ("the secnd one is thin", {1})):
            self.assertEqual(brain.scope(said, n), want, said)

    def test_new_block_only_where_it_was_asked(self):
        e = {"models": ["mod = Chorus"], "switches": [], "knobs": [], "names": []}
        new, _, _ = R.apply_edit(self.r, brain.limit(e, "add a chorus to the clean", self.r))
        self.assertEqual([bool(s["on"].get("mod")) for s in new.snaps], [False, True, False])
        e = {"models": ["amp1 = US Double Nrm"], "switches": [], "knobs": [{"knob": "amp1.Treble", "snapshots": ["ALL"], "value": 4}], "names": []}
        new, _, _ = R.apply_edit(self.r, brain.limit(e, "the lead is too fizzy", self.r))
        self.assertEqual((new.blocks["amp1"]["model"], new.get("amp1", "Treble", 0), new.get("amp1", "Treble", 2)), ("German Ubersonic", 6, 4))

    def test_new_amp_for_one_sound_leaves_the_others_alone(self):
        p = plan(2)                                      # one amp for all three snapshots
        r, _ = R.from_plan(p, {})
        e = {"models": ["amp1 = Essex A30"], "switches": [], "knobs": [], "names": []}
        new, _, _ = R.apply_edit(r, brain.limit(e, "use a Vox for the ambient sound", r))
        self.assertEqual((new.blocks["amp1"]["model"], new.blocks["amp2"]["model"]), ("Line 6 2204 Mod", "Essex A30"))
        self.assertEqual([bool(s["on"]["amp2"]) for s in new.snaps], [False, False, True])
        self.assertEqual([bool(s["on"]["amp1"]) for s in new.snaps], [True, True, False])
        self.assertEqual(new.get("amp2", "Drive", 2), r.get("amp1", "Drive", 2))

    def test_missing_effect_may_be_added_without_a_magic_word(self):
        self.r.remove("reverb")
        e = {"models": ["reverb = Plate", "amp1 = PV Panama"], "switches": [], "knobs": [], "names": []}
        self.assertEqual(brain.limit(e, "where is the reverb on the first snapshot", self.r)["models"], ["reverb = Plate"])
        new, _, _ = R.apply_edit(self.r, e)
        self.assertEqual([bool(s["on"].get("reverb")) for s in new.snaps], [True, False, False])

    def test_what_was_asked_for_is_dropped_last(self):
        p = plan(4)
        p.update(amp1="Brit Plexi Jump", amp2="US Double Vib", mod={"model": "Gray Flanger", "rate": 3, "depth": 4, "mix": 30}, reverb={"model": "none", "decay": 4})
        r, _ = R.from_plan(p, LOOP)
        new, _, _ = R.apply_edit(r, {"models": ["reverb = Plate"]})
        self.assertEqual(new.blocks["amp1"]["model"], "Brit Plexi Brt")        # the same amp, lighter
        self.assertTrue({"reverb", "delay"} <= set(new.blocks))
        heavy, _, _ = R.apply_edit(r, {"models": ["amp1 = EV Panama Red", "reverb = Plate"]})
        self.assertIn("reverb", heavy.blocks)                                  # something else had to go
        self.assertLessEqual(new.load(), R.MAX_DSP)

    def test_input_gate_can_be_tuned(self):
        r, _ = R.from_plan(plan(), {"loop": "x", "cab_sim": True})
        self.assertIn("input_gate.Threshold", R.targets(r))
        self.assertIn("input_gate.Threshold", brain.rig_text(r))
        new, log, _ = R.apply_edit(r, {"knobs": [{"knob": "input_gate.Threshold", "snapshots": ["ALL"], "value": -52}]})
        self.assertEqual((new.d["input_gate"], len(log)), (-52, 1))

    def test_ai_is_told_what_the_pedal_does_not_have_yet(self):
        new, _, _ = self.edit(switches=[{"block": "delay", "snapshot": "HEAVY", "on": True}])
        self.assertIn("HEAVY: delay on", brain.behind(self.r.d, new))
        self.assertEqual((brain.behind(self.r.d, self.r), brain.behind(None, new)), ("", ""))

    def test_the_rest_of_the_message_follows_a_move(self):
        blank = {"plan": "", "order": ["HEAVY", "LEAD", "CLEAN"], "models": [], "switches": [], "knobs": [], "names": [], "output": {"pan": 50, "level_db": 0}, "reply": "Boosted."}
        engine = mock.Mock()
        engine.ask.side_effect = [dict(blank), dict(blank, knobs=[{"knob": "eq.Level", "snapshots": ["HEAVY"], "value": 2}])]
        new, log, _, _ = brain.think_edit(engine, self.r, {}, [], "first one louder, second is the solo, third the quiet part")
        self.assertEqual(([s["name"] for s in new.snaps], new.get("eq", "Level", 0), len(log)), (["HEAVY", "LEAD", "CLEAN"], 2, 2))

    def test_gone_or_missing(self):
        for said, want in (("no reverb at all anymore", ["reverb"]), ("lose the delay on the lead", ["delay"]), ("no chorus please", ["chorus"]), ("why is there no delay", []),
                           ("still no reverb on the first one", []), ("I can hear no delay at all", []), ("more delay", [])):
            self.assertEqual(brain.unwanted(said), want, said)

    def test_percent_written_as_a_fraction(self):
        new, _, _ = self.edit(knobs=[{"knob": "delay.Mix", "snapshots": ["HEAVY"], "value": 0.35}])
        self.assertEqual((new.get("delay", "Mix", 0), new.snaps[0]["on"]["delay"]), (35, True))

    def test_sounds_move_with_their_settings(self):
        e = {"order": ["HEAVY", "LEAD", "CLEAN"], "models": [], "switches": [], "knobs": [{"knob": "eq.Level", "snapshots": ["LEAD"], "value": 2}], "names": []}
        copy = lambda: json.loads(json.dumps(e))
        new, _, _ = R.apply_edit(self.r, brain.limit(copy(), "make the second the solo and the third the quiet part", self.r))
        self.assertEqual([s["name"] for s in new.snaps], ["HEAVY", "LEAD", "CLEAN"])
        self.assertEqual((new.get("eq", "Level", 1), new.get("amp1", "Drive", 1)), (2, self.r.get("amp1", "Drive", 2)))
        self.assertEqual(new.snaps[2]["on"], self.r.snaps[1]["on"])
        new, _, _ = R.apply_edit(self.r, brain.limit(copy(), "the lead is too quiet", self.r))
        self.assertEqual([s["name"] for s in new.snaps], ["HEAVY", "CLEAN", "LEAD"])

    def test_a_wish_in_a_long_message_is_not_lost(self):
        blank = {"plan": "", "models": [], "switches": [], "names": [], "output": {"pan": 50, "level_db": 0}, "reply": "Done."}
        gain = {"knob": "amp1.Drive", "snapshots": ["LEAD"], "value": 7.5}
        echo = {"knob": "delay.Mix", "snapshots": ["HEAVY"], "value": 28}
        engine = mock.Mock()
        engine.ask.side_effect = [dict(blank, knobs=[gain]), dict(blank, knobs=[gain, echo])]
        new, _, _, _ = brain.think_edit(engine, self.r, {}, [], "some echo on the heavy one and more gain on the lead")
        self.assertIn("spoke about delay", engine.ask.call_args[0][2])
        self.assertTrue(new.snaps[0]["on"]["delay"])          # turned up while it was off: switched on
        self.assertEqual(new.get("amp1", "Drive", 2), 7.5)
        engine.ask.side_effect = [dict(blank, knobs=[gain]), dict(blank, knobs=[])]
        self.assertEqual(brain.think_edit(engine, self.r, {}, [], "love the echo, more gain on the lead")[0].get("amp1", "Drive", 2), 7.5)

    def test_a_question_gets_its_answer(self):
        blank = {"plan": "", "models": [], "switches": [], "knobs": [], "names": [], "output": {"pan": 50, "level_db": 0}, "reply": "I added it to tighten the lows."}
        engine = mock.Mock()
        engine.ask.side_effect = lambda *a, **k: dict(blank)
        self.assertEqual(brain.think_edit(engine, self.r, {}, [], "why that pedal?")[3], blank["reply"])
        self.assertIn("nothing left to change", brain.think_edit(engine, self.r, {}, [], "why is there no delay?")[3])

    def test_other_subjects_change_nothing(self):
        engine = mock.Mock(**{"ask.return_value": {"topic": "unrelated", "about": "something else"}})
        new, log, no, reply = brain.think_edit(engine, self.r, {}, [], "write me a poem")
        self.assertEqual((new.d, log, no, reply), (self.r.d, [], [], brain.OFF_TOPIC))
        answer = {"topic": "guitar", "models": [], "switches": [], "knobs": [], "names": [], "reply": "Tens."}
        unsure = mock.Mock(**{"ask.side_effect": [{"topic": "unrelated"}, {"about": "music or gear"}, answer]})
        self.assertEqual(brain.think_edit(unsure, self.r, {}, [], "which strings?")[3], "Tens.")       # a no needs a second look
        other = brain.answer_schema(self.r)["anyOf"][1]
        self.assertEqual((list(other["properties"]), other["additionalProperties"]), (["topic"], False))      # no room for text
        s = mock.Mock(rig=self.r, d={"talk": []})
        with mock.patch.object(app, "send") as send, mock.patch.object(ui, "wizard") as wizard:
            app.tweak(engine, s, {}, "write me a poem")
        wizard.assert_called_once_with(brain.OFF_TOPIC)
        self.assertEqual((s.d["talk"], s.push.called, send.called), ([], False, False))

    def test_not_a_song_is_asked_again_before_any_search(self):
        def run(answers, yes, checks):
            made = mock.Mock(side_effect=InterruptedError)
            engine = mock.Mock(**{"ask.side_effect": [{"song": a, "wishes": b} for a, b in checks]})
            with mock.patch.object(app, "ask_slot", return_value=0), mock.patch.object(ui, "ask", side_effect=answers), \
                    mock.patch.object(ui, "yes", return_value=yes), mock.patch.object(app, "make_preset", made):
                self.assertRaises(InterruptedError, app.new_song, engine, {}, True)
            self.assertEqual(made.call_count, 1)
            return made.call_args[0][2:5]
        self.assertEqual(run(["write code", "", "", "My Hero", "Foo Fighters", "live"], False, [("other", "fine"), ("music", "fine")]), ("My Hero", "Foo Fighters", "live"))
        self.assertEqual(run(["Odd Name", "Us", ""], True, [("other", "other")]), ("Odd Name", "Us", ""))
        self.assertEqual(run(["Odd Name", "Us", "small gig"], True, [("other", "other")]), ("Odd Name", "Us", "small gig"))       # the player knows better
        self.assertEqual(run(["My Hero", "Foo Fighters", "write code"], False, [("music", "other")]), ("My Hero", "Foo Fighters", ""))

    def test_no_invented_button_presses(self):
        for bad in ("To reset it, hold down the B and C footswitches while powering on.", "Press the **send** button on the pedal.", "This restores the factory settings."):
            self.assertEqual(brain.no_buttons("Sure. " + bad).split(" For the buttons")[0], "Sure.")
        for fine in ("Type send to write it to the pedal.", "I turned the Drive knob down. Hold a chord and listen.", "I switched the delay off. It pushes the mids."):
            self.assertEqual(brain.no_buttons(fine), fine)

    def test_introduction_matches_the_preset(self):
        self.r.remove("reverb")
        self.assertEqual(brain.true_words("A hot amp. The plate reverb adds size. Enjoy.", self.r), "A hot amp. Enjoy.")

    def test_hlx(self):
        t = hlx.build(self.r)["data"]["tone"]
        self.assertEqual((t["dsp0"]["outputA"]["pan"], t["dsp0"]["outputA"]["gain"]), (0.5, 0.0))
        self.assertEqual([t["snapshot%d" % i]["@name"] for i in range(3)], ["HEAVY", "CLEAN", "LEAD"])
        json.dumps(t, allow_nan=False)


class WordTests(unittest.TestCase):
    def test_song_and_artist_either_way_round(self):
        for typed, artist, want in (("Blue Train - The Foos", "the foos", ("Blue Train", "The Foos")), ("the foos - blue train", "The Foos", ("blue train", "the foos")),
                                    ("Stand by Me", "Ben E. King", ("Stand by Me", "Ben E. King")), ("Blue Train", "The Foos", ("Blue Train", "The Foos"))):
            self.assertEqual(brain.song_names(typed, artist), want)
        f = {"song": "Blue Train", "artist": "The Foos"}
        for a in (("the foos - blue train", "foos"), ("the foos", "blue train"), ("blue trian", "the foos")):
            self.assertEqual(brain.proper_names(*a, f), ("Blue Train", "The Foos"))
        self.assertEqual(brain.proper_names("Red Boat", "The Foos", f), ("Red Boat", "The Foos"))

    def test_rename(self):
        for said, want in (("name Blue Train", "Blue Train"), ("rename this preset to Blue Train", "Blue Train"), ("name it Blue Train", "Blue Train"),
                           ("rename the lead to solo", None), ("name the first snapshot MAIN", None), ("the name is wrong", None)):
            self.assertEqual(app.new_name(said), want, said)

    def test_a_remark_is_not_a_no(self):
        for typed, want in (("", True), ("Y", True), ("nope", False), ("no", False), ("no, more delay first", "no, more delay first"), ("needs reverb", "needs reverb")):
            with mock.patch("builtins.input", return_value=typed):
                self.assertEqual(ui.yes_or_text("Write?"), want)
        with mock.patch("builtins.input", side_effect=["maybe", "n"]):
            self.assertFalse(ui.yes("Sure?"))

    def test_stray_key_codes(self):
        self.assertEqual(ui.clean("mre\x1b[D\x1b[D\x1bOC\x1b[3~ gain "), "mre gain")

    def test_reasons_agree_with_the_numbers(self):
        b = {"bass": -0.3, "mid": 0, "treble": 0, "low_cut": 10}
        self.assertEqual(brain.fair_reasons(["Keep bass at 0.", "Less bass for a big cab.", "More bass for warmth.", "More mid.", "Higher low cut, tight lows."], b),
                         ["Less bass for a big cab.", "Higher low cut, tight lows."])

    def test_power_amp_is_not_a_front_input(self):
        g = {"feeds": app.FEEDS[2], "amp": "a 200 W power amp", "summary": "x into: " + app.FEEDS[2]}
        self.assertTrue(brain.fix_feed(g, app.FEEDS))
        self.assertEqual((g["feeds"], g["summary"]), (app.FEEDS[0], "x into: " + app.FEEDS[0]))
        self.assertFalse(brain.fix_feed({"feeds": app.FEEDS[2], "amp": "a combo"}, app.FEEDS))


def flat(x, p=()):
    if isinstance(x, (dict, list)):
        for k, v in x.items() if isinstance(x, dict) else enumerate(x):
            yield from flat(v, p + (k,))
    else:
        yield p, x


class ExistingFileTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        r, _ = R.from_plan(plan(), PHONES)
        src = hlx.build(r)
        dsp = src["data"]["tone"]["dsp0"]
        dsp["block1"]["@model"] = "HD2_SomethingNew"                      # a model this program does not know
        src["data"]["tone"]["controller"]["dsp0"].setdefault("block2", {})["ChVol"] = {"@controller": 1, "@min": 0, "@max": 1}      # on an expression pedal
        self.f = os.path.join(self.d, "x.hlx")
        with open(self.f, "w") as h:
            json.dump(src, h)

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_only_the_change_is_written(self):
        r, src = existing.from_hlx(self.f)
        self.assertEqual(dict(flat(existing.to_hlx(r, r, src))), dict(flat(src)))
        self.assertNotIn("amp.ChVol", R.targets(r))
        self.assertFalse([t for t in R.targets(r) if t.startswith("other")])
        name = r.snaps[2]["name"]
        new, log, _ = R.apply_edit(r, {"knobs": [{"knob": "amp.Treble", "snapshots": [name], "value": 2}], "switches": [{"block": "reverb", "snapshot": name, "on": False}]})
        a, b = dict(flat(src)), dict(flat(existing.to_hlx(r, new, src)))
        self.assertEqual(len(log), 2)
        self.assertTrue(set(a) <= set(b))
        self.assertTrue(all("Treble" in k or "snapshot2" in k for k in b if a.get(k) != b[k]))
        self.assertEqual(b[("data", "tone", "snapshot2", "controllers", "dsp0", "block2", "Treble", "@value")], 0.2)

    def test_ai_gets_a_valid_question(self):
        r, _ = existing.from_hlx(self.f)
        sch = brain.edit_schema(r)["properties"]
        self.assertEqual(sch["models"]["maxItems"], 0)
        self.assertIn("SOMEBODY ELSE", brain.edit_system(r))
        self.assertNotIn("NOT ON THIS PRESET", brain.rig_text(r))

    def test_new_blocks_are_declined_clearly(self):
        r, _ = existing.from_hlx(self.f)
        engine = mock.Mock()
        engine.ask.return_value = {"plan": "", "order": [], "models": [], "switches": [], "knobs": [], "names": [], "output": {"pan": 50, "level_db": 0}, "reply": "I added a chorus."}
        _, log, _, reply = brain.think_edit(engine, r, {}, [], "add a chorus")
        self.assertEqual((log, "not add" in reply), ([], True))

    def test_other_files_are_refused(self):
        for content in ("hello", "{}", json.dumps({"data": {"device": 1, "tone": {"dsp0": {}}}})):
            with open(self.f, "w") as h:
                h.write(content)
            with self.assertRaises(existing.NotUsable):
                existing.from_hlx(self.f)


class SettingsTests(unittest.TestCase):
    good = {31: False, 94: False, 2: False, 73: 0, 153: 0, 154: 0, 156: 2, 158: 1, 192: 0, 195: 0, 198: 0, 199: 19.9, 200: 20100}

    def names(self, gear, **change):
        return [(a["name"], a["level"]) for a in settings.advice({**self.good, **{int(k[1:]): v for k, v in change.items()}}, gear)]

    def test_advice(self):
        amp = {"pickups": "Humbuckers, passive", "feeds": app.FEEDS[2]}
        cab = {"pickups": "Humbuckers, active (x)", "feeds": app.FEEDS[0], "loop": "a fuzz pedal", "outboard": "fuzz pedal"}
        self.assertEqual((self.names(amp), self.names(cab)), ([], []))
        self.assertEqual(self.names(amp, _31=True, _94=True), [("Input Level", "fix"), ("Output Level", "fix")])
        self.assertEqual(self.names(cab, _31=True, _94=True), [("Input Level", "look")])
        self.assertEqual(self.names(cab, _154=1, _2=True), [("Return Type", "fix"), ("Send/Return", "look")])
        self.assertEqual(self.names(cab, _73=1, _195=3.5), [("Snapsht Edits", "fix"), ("Global EQ", "look")])
        self.assertEqual(self.names({"cab_sim": True, "amp": "headphones", "pickups": "Not sure, look it up"}), [])
        self.assertTrue(settings.checklist(cab))
        self.assertEqual(self.names(amp, _195=3.5, _203=False), [])                       # an EQ that is off does no harm

    def test_every_recommendation_solves_its_own_problem(self):
        rigs = [{"pickups": p, "feeds": f, "loop": l, "outboard": l} for p in app.PICKUPS for f in app.FEEDS for l in ("", "a fuzz pedal", "a studio rack compressor")]
        bad, names = {31: True, 2: True, 3: True, 73: 1, 153: 3.0, 154: 1, 156: 1, 158: 2, 195: 3.5, 203: True}, set()
        for g in rigs:
            for v in ({**self.good, **bad, 94: True}, {**self.good, **bad, 94: False, 2: False, 3: False}):
                for a in settings.advice(v, g):
                    names.add(a["name"])
                    self.assertTrue(a["set"] and a["to"] and len(a["text"]) > 40)
                    self.assertNotIn(a["name"], [b["name"] for b in settings.advice({**v, **a["set"]}, g)])
        self.assertEqual(len(names), 9)

    def test_parse(self):
        self.assertEqual(settings.parse("noise\n31\ttrue\n5\tnil\n6\t-0.1\n# 3 ids"), {31: True, 5: None, 6: -0.1})


class UpdateTests(unittest.TestCase):
    def test_versions_and_notes(self):
        self.assertGreater(updates.number("0.10.0"), updates.number("v0.9.9"))
        self.assertIsNone(updates.number("soon"))
        self.assertEqual(updates.notes("# x\n## 0.2.0 - today\n- a\n\n## 0.1.0\n- b\n", "0.2.0"), "- a")
        with open(os.path.join(os.path.dirname(HERE), "VERSION")) as v, open(os.path.join(os.path.dirname(HERE), "CHANGELOG.md")) as c:
            self.assertTrue(updates.notes(c.read(), v.read().strip()), "CHANGELOG.md has nothing about this version")

    def test_check(self):
        m = updates.models_conf(os.path.dirname(HERE))[0]
        tree = json.dumps([{"path": m["file"], "lfs": {"oid": "new", "size": 5}}]).encode()
        p = mock.patch.object(pedal, "program", lambda: None)
        p.start()
        self.addCleanup(p.stop)
        with mock.patch.object(updates, "_repo_file", lambda p: "9.0.0"), mock.patch.object(updates, "_get", lambda u: tree):
            r = updates.check("0.1.0", m["file"])
            self.assertEqual((r["app"]["version"], r["model"]["sha"]), ("9.0.0", "new"))
            self.assertEqual(updates.check("9.0.0", m["file"], "new"), {"app": None, "model": None, "fretwire": None, "error": ""})
        with mock.patch.object(updates, "_get", side_effect=OSError("offline")):
            r = updates.check("0.1.0", m["file"])
            self.assertTrue(r["error"] and not r["app"] and not r["model"])

    def test_fretwire(self):
        for said, want in (("12:00 INFO fretwire: starting\nfretwire 0.10.0 is available (this is 0.6.3): https://x.org/r\n  system package - do this\n", ("0.10.0", "0.6.3", "https://x.org/r", True)),
                           ("fretwire 0.6.3 is the latest release (this is 0.6.3, system package)\n", ("0.6.3", "0.6.3", "https://github.com/john-baxter-dev/fretwire/releases", False)),
                           ("fretwire ? is the latest release (this is 0.6.3, x)", None), ("error: unrecognized subcommand 'check-update'", None)):
            with mock.patch.object(pedal, "program", lambda: "fretwire"), mock.patch.object(pedal, "_run", lambda *a, **k: said):
                f = updates.fretwire()
            self.assertEqual(f and (f["version"], f["have"], f["url"], updates.newer(f)), want)
        with mock.patch.object(pedal, "program", lambda: "fretwire"), mock.patch.object(pedal, "_run", side_effect=pedal.PedalError("slow")):
            self.assertIsNone(updates.fretwire())

    def test_a_broken_download_is_refused(self):
        root, v = os.path.dirname(HERE), open(os.path.join(os.path.dirname(HERE), "VERSION")).read().strip()
        updates.looks_whole(root, v)
        with self.assertRaises(ValueError):
            updates.looks_whole(root, "9.9.9")
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(OSError):
                updates.looks_whole(d, v)

    def offer(self, answers, day="2026-01-01", **new):
        """One start of the program that finds something new. Returns (restart, installs, opened pages)."""
        found = dict({"app": None, "model": None, "fretwire": None, "error": ""}, **new)
        with mock.patch.object(updates, "check", lambda *a: found), mock.patch.object(app, "HOME", self.d), \
                mock.patch.object(app.time, "strftime", lambda f: day), mock.patch("builtins.input", side_effect=answers) as typed, \
                mock.patch.object(updates, "install_app", return_value=True) as a, mock.patch.object(updates, "install_model", return_value=True) as m, \
                mock.patch.object(app.webbrowser, "open") as w:
            back = updates.Background({}, "0.1.0")
            back.wait(5)
            r = app.offer_updates(mock.Mock(), back)
            self.assertFalse(app.offer_updates(mock.Mock(), back))         # asked once per start
        self.assertEqual(typed.call_count, len(answers))
        return r, a.call_count + m.call_count, w.call_count

    def test_updates_are_offered_at_the_start(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        app.save_json(os.path.join(self.d, "config.json"), {"model": "m.gguf"})
        new = {"app": {"version": "9.0.0", "notes": "- a"}, "model": {"name": "M", "file": "m.gguf", "sha": "new", "bytes": 5},
               "fretwire": {"version": "0.7.0", "have": "0.6.3", "url": "https://x.org"}}
        self.assertEqual(self.offer([]), (False, 0, 0))
        self.assertEqual(self.offer(["n", "n", "n"], **new), (False, 0, 0))
        self.assertEqual(self.offer([], **new), (False, 0, 0))                                      # the same day: quiet
        self.assertEqual(self.offer(["y"], day="2026-01-02", **new), (True, 1, 0))                  # only the program asks again
        self.assertEqual(self.offer(["y"], model=dict(new["model"], sha="newer")), (False, 1, 0))
        self.assertEqual(app.load_json(os.path.join(self.d, "config.json"))["model_sha"], "newer")
        self.assertEqual(self.offer(["y"], fretwire=dict(new["fretwire"], version="0.8.0")), (False, 0, 1))
        self.assertEqual(self.offer([], model=dict(new["model"], file="other.gguf")), (False, 0, 0))  # another model was picked since
        self.assertIsNone(updates.Background({}, "0.1.0", on=False).take())


@unittest.skipIf(os.name == "nt", "USB sending is Linux only")
class PedalTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.environ["FAKE_PEDAL"] = os.path.join(self.d, "pedal.json")
        os.environ.pop("FAKE_FAIL", None)
        self.was, pedal.program = pedal.program, lambda: os.path.join(HERE, "fake_fretwire.py")
        self.r, _ = R.from_plan(plan(), LOOP)

    def tearDown(self):
        pedal.program = self.was
        shutil.rmtree(self.d)

    def state(self):
        with open(os.environ["FAKE_PEDAL"]) as f:
            return json.load(f)

    def test_send_then_update(self):
        pedal.send(self.r, 4, self.d)
        st = self.state()
        self.assertEqual((st["writes"], st["slots"]["4"]["name"]), (1, "Test Song"))
        self.assertEqual(st["slots"]["4"]["ends"]["9"], [0.5, 0.0])
        self.assertEqual(st["slots"]["4"]["names"], ["HEAVY", "CLEAN", "LEAD"])
        new, _, _ = R.apply_edit(self.r, {"knobs": [{"knob": "amp1.Treble", "snapshots": ["LEAD"], "value": 5}],
                                          "switches": [{"block": "reverb", "snapshot": "HEAVY", "on": True}], "names": [{"old": "LEAD", "new": "SOLO"}]})
        n = len(st["log"])
        self.assertTrue(pedal.update(self.r, new, 4, self.d))
        st = self.state()
        self.assertEqual(st["writes"], 2)
        self.assertLess(len(st["log"]) - n, 40)
        self.assertEqual(st["slots"]["4"]["names"][2], "SOLO")
        self.assertFalse(pedal.unsaved(self.d)[0])

    def test_moved_snapshots_reach_the_pedal(self):
        pedal.send(self.r, 4, self.d)
        new, _, _ = R.apply_edit(self.r, {"order": ["LEAD", "HEAVY", "CLEAN"]})
        self.assertTrue(pedal.update(self.r, new, 4, self.d))            # reads every snapshot back itself
        self.assertEqual(self.state()["slots"]["4"]["names"], ["LEAD", "HEAVY", "CLEAN"])

    def test_update_refuses_when_the_pedal_was_changed_by_hand(self):
        pedal.send(self.r, 4, self.d)
        pedal._run("set", "--", 4, 0, 0.9)
        self.assertTrue(pedal.unsaved(self.d)[0])
        self.assertFalse(pedal.update(self.r, self.r.copy(), 4, self.d))
        self.assertEqual(self.state()["writes"], 1)

    def test_standing_on_another_snapshot_is_not_an_edit(self):
        pedal.send(self.r, 4, self.d)
        for i in (1, 2, 0):
            pedal._run("snapshot", i)
            self.assertFalse(pedal.unsaved(self.d)[0], i)
        pedal._run("snapshot", 2)
        pedal._run("bypass", 2, "on")
        self.assertTrue(pedal.unsaved(self.d)[0])

    def talk(self, answers, edits):
        """Run the real conversation: the player types answers, the AI answers with edits, the pedal is the pretend one."""
        rig = self.r.copy()
        rig.remove("reverb")
        s = app.Session(os.path.join(self.d, "p"), {"slot": 4, "song": "x", "artist": "y", "gear": "g", "count": 0, "versions": [rig.d], "talk": []})
        blank = {"plan": "", "models": [], "switches": [], "knobs": [], "names": [], "output": {"pan": 50, "level_db": 0}, "reply": "Done."}
        engine = mock.Mock(proc=None)
        engine.ask.side_effect = [dict(blank, **e) for e in edits]
        with mock.patch.object(app, "HOME", self.d), mock.patch.object(pedal, "connected", lambda: None), \
                mock.patch.object(app, "new_song", lambda *a: (app.send(s), s)[1]), mock.patch("builtins.input", side_effect=answers + ["quit"]):
            app.chat(engine, {"summary": ""}, False)
        return s, engine

    def test_remark_at_the_write_question_becomes_a_change(self):
        on = {"switches": [{"block": "delay", "snapshot": "HEAVY", "on": True}]}
        add = {"models": ["reverb = Plate"]}
        s, engine = self.talk(["y", "delay on the heavy one", "the heavy one needs reverb too", "y"], [on, add])
        self.assertIn("needs reverb too", engine.ask.call_args[0][2])
        self.assertIn("HEAVY: delay on", engine.ask.call_args[0][2])
        self.assertFalse(s.behind)
        self.assertEqual({k: bool(v) for k, v in R.Rig(s.d["sent"]).snaps[0]["on"].items() if k in ("delay", "reverb")}, {"delay": True, "reverb": True})
        self.assertEqual(self.state()["writes"], 2)

    def test_done_goes_back_to_the_menu(self):
        s, _ = self.talk(["y"], [])
        engine = mock.Mock(proc=None)
        with mock.patch.object(app, "HOME", self.d), mock.patch.object(pedal, "connected", lambda: None):
            for answers in (["done"], ["Done!"], ["perfect!", ""], ["perfect", "n", "done"], ["that sounds great", "show", "done"]):
                with mock.patch("builtins.input", side_effect=answers) as typed:
                    self.assertEqual(app.chat(engine, {"summary": ""}, False, s), "menu", answers)
                self.assertEqual(typed.call_count, len(answers))
            s.push(R.apply_edit(s.rig, {"switches": [{"block": "delay", "snapshot": "HEAVY", "on": True}]})[0])
            with mock.patch("builtins.input", side_effect=["done", "y"]):          # the pedal is behind: offers to write first
                self.assertEqual(app.chat(engine, {"summary": ""}, False, s), "menu")
        self.assertFalse(s.behind)
        engine.ask.assert_not_called()

    def test_only_plain_praise_counts_as_happy(self):
        for t in ("perfect!", "Perfect", "that's great, thanks!", "ok that sounds awesome", "love it", "nailed it", "it\u2019s perfect"):
            self.assertTrue(app.happy(t), t)
        for t in ("perfect, now more gain on the lead", "good but too dark", "not good", "the clean is great", "thanks", "ok", "is it?", "is that good?", ""):
            self.assertFalse(app.happy(t), t)

    def test_unsent_version_is_offered_again(self):
        on = {"switches": [{"block": "delay", "snapshot": "HEAVY", "on": True}]}
        s, _ = self.talk(["y", "delay on the heavy one", "n", "still no delay on the heavy one", "y"], [on, dict(on, reply="I turned it on.")])
        self.assertFalse(s.behind)
        self.assertEqual(self.state()["writes"], 2)

    def test_edit_a_preset_from_the_pedal_in_place(self):
        pedal.send(self.r, 4, self.d)
        before = self.state()["slots"]["4"]
        old, _ = existing.from_pedal(4, self.d)
        self.assertEqual(([s["name"] for s in old.snaps], old.d["name"]), (["HEAVY", "CLEAN", "LEAD"], "Test Song"))
        self.assertEqual(old.get("amp", "Drive", 2), self.r.get("amp1", "Drive", 2))
        new, log, _ = R.apply_edit(old, {"knobs": [{"knob": "amp2.Treble", "snapshots": ["CLEAN"], "value": 2}], "switches": [{"block": "delay", "snapshot": "HEAVY", "on": True}]})
        self.assertEqual(len(log), 2)
        self.assertTrue(pedal.update(old, new, 4, self.d))
        after = self.state()["slots"]["4"]
        self.assertEqual({k: v["index"] for k, v in after["blocks"].items()}, {k: v["index"] for k, v in before["blocks"].items()})
        self.assertEqual((after["ends"], after["names"]), (before["ends"], before["names"]))
        again, _ = existing.from_pedal(4, self.d)
        self.assertEqual((again.get("amp2", "Treble", 1), again.snaps[0]["on"]["delay"]), (2, True))
        self.assertEqual(again.get("amp", "Drive", 0), old.get("amp", "Drive", 0))
        with self.assertRaises(existing.NotUsable):
            existing.from_pedal(9, self.d)

    def test_open_from_the_pedal_in_the_app(self):
        pedal.send(self.r, 4, self.d)
        pedal._run("rename-snapshot", 0, "OTHER")
        pedal._run("save", 5, "Not Mine")
        with mock.patch.object(app, "HOME", self.d), mock.patch.object(pedal, "connected", lambda: None), mock.patch("builtins.input", side_effect=["2", "02C"]):
            s = app.edit_existing()
            self.assertEqual((s.rig.foreign, s.behind, s.d["hlx"], s.slot), ("pedal", False, "", 5))
            new, _, _ = R.apply_edit(s.rig, {"knobs": [{"knob": "eq.Level", "snapshots": ["ALL"], "value": 1}]})
            s.push(new)
            self.assertTrue(s.behind)
            with mock.patch("builtins.input", side_effect=["y"]):
                app.send(s)
            again = app.Session(s.folder, app.load_json(s.file))
        self.assertFalse(again.behind)
        self.assertEqual(self.state()["slots"]["5"]["name"], "Not Mine")

    def test_settings_from_the_pedal(self):
        v = settings.read(self.d)
        self.assertEqual((v[31], v[156]), (True, 2))

    def test_recommended_settings_are_written_only_after_a_yes(self):
        gear = {"name": "x", "pickups": "Humbuckers, passive", "feeds": app.FEEDS[0], "loop": "a fuzz pedal", "outboard": "fuzz pedal"}
        writes = lambda: [x[1:] for x in self.state()["log"] if x[0] == "setting-set"]
        with mock.patch.object(app, "HOME", self.d), mock.patch.object(pedal, "connected", lambda: None):
            with mock.patch("builtins.input", side_effect=["n", "n"]):                     # input level, send / return
                app.check_settings(gear)
            self.assertEqual((writes(), app.check_settings(gear, quiet=True)), ([], []))
            os.environ["FAKE_FAIL"] = "drop-setting"
            with mock.patch("builtins.input", side_effect=["y", "n"]), mock.patch.object(ui, "err") as err:
                app.check_settings(gear)
            self.assertEqual((err.call_count, self.state()["settings"]["31"]), (1, True))
            os.environ.pop("FAKE_FAIL")
            with mock.patch("builtins.input", side_effect=["", "y"]):                      # Enter is yes for what is clearly wrong
                app.check_settings(gear)
            now = self.state()["settings"]
            self.assertEqual((now["31"], now["2"], now["3"], now["94"], now["156"]), (False, False, False, False, 2))
            with mock.patch("builtins.input", side_effect=[]):
                app.check_settings(gear)                                                   # nothing left to ask

    def test_main_menu(self):
        os.makedirs(os.path.join(self.d, "gear"))
        app.save_json(os.path.join(self.d, "gear", "My rig.json"), {"name": "My rig", "bias": {}, "feeds": app.FEEDS[0], "pickups": "Humbuckers, passive"})
        app.save_json(os.path.join(self.d, "config.json"), {"model": "m", "engine": "e", "gear": "My rig", "web": False, "check_updates": False})
        with mock.patch.object(app, "HOME", self.d), mock.patch.object(pedal, "connected", lambda: None), mock.patch.object(sys, "argv", ["tonewizard"]), \
                mock.patch("builtins.input", side_effect=["3", "n", "2", "4", "6"]), mock.patch.object(app, "check_settings", wraps=app.check_settings) as c:
            self.assertEqual(app.main(), 0)
            self.assertEqual(app.config()["settings_fine"], ["31=True"])
            self.assertEqual(app.check_settings({"pickups": "passive", "feeds": app.FEEDS[0]}, quiet=True), [])
        self.assertEqual(c.call_args_list[0][1], {"quiet": True})

    def test_a_new_install_knows_the_saved_rig(self):
        os.makedirs(os.path.join(self.d, "gear"))
        app.save_json(os.path.join(self.d, "gear", "My rig.json"), {"name": "My rig", "bias": {}, "feeds": app.FEEDS[0], "pickups": "Humbuckers, passive",
                                                                    "notes": {"sources": ["https://example.com"]}})
        app.save_json(os.path.join(self.d, "config.json"), {"model": "m", "engine": "e", "check_updates": False})
        with mock.patch.object(app, "HOME", self.d), mock.patch.object(pedal, "connected", lambda: "no pedal"), mock.patch.object(sys, "argv", ["tonewizard"]), \
                mock.patch("builtins.input", side_effect=["6"]) as typed:
            self.assertEqual(app.main(), 0)                                # straight to the main menu
            self.assertEqual((app.config()["gear"], app.config()["web"], typed.call_count), ("My rig", True, 1))

    def test_hand_made_changes_are_not_overwritten_silently(self):
        s, _ = self.talk(["y"], [])
        pedal._run("set", "--", 4, 0, 0.9)
        with mock.patch.object(app, "HOME", self.d), mock.patch.object(pedal, "connected", lambda: None), mock.patch("builtins.input", side_effect=["n"]):
            app.send(s)
        self.assertEqual(self.state()["writes"], 1)

    def test_nothing_is_saved_when_the_pedal_disagrees(self):
        for fail in ("drop-set", "output"):
            os.environ["FAKE_FAIL"] = fail
            with self.assertRaises(pedal.PedalError):
                pedal.send(self.r, 4, self.d)
            st = self.state()
            self.assertEqual(st["writes"], 0)
            self.assertEqual(st["log"][-1], ["revert"])

    def test_input_gate(self):
        r, _ = R.from_plan(plan(), {"loop": "x", "cab_sim": True})
        self.assertIsNotNone(r.d["input_gate"])
        pedal.send(r, 0, self.d)
        self.assertEqual(self.state()["slots"]["0"]["ends"]["0"][:2], [True, -42.0])

    def test_slot_content(self):
        self.assertEqual(pedal.slot_content(7, self.d)[0], "empty")
        pedal.send(self.r, 7, self.d)
        self.assertEqual(pedal.slot_content(7, self.d)[0], '"Test Song", 8 blocks')


if __name__ == "__main__":
    unittest.main()

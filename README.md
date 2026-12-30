# Tone Wizard

Name a song. Get an HX Stomp preset with three snapshots, made for *your* guitar and *your* speakers. Then talk to it: "the lead is too fizzy", "more delay on the intro", "try a Vox for the clean".

The AI runs on your own computer. No account, no subscription, no cloud.

```
                    /\
                   /  \            *        .
                  / *  \      .         *
                 /   *  \          ___
                /  *     \       .'   '.    *
            ___/__________\___   | (o)  |
           '-----.______.-----'  |  |   |
```

## What it does

1. **Learns your rig once.** Guitar, pickups, amp, cab or headphones, compressor and other gear. It looks up how each one colours the sound and corrects every preset for it. Save as many rigs as you like.
2. **Asks for the slot and the song**, then searches the web for what the record used. It tells you what is documented, what a website claims, and what is its own guess.
3. **Builds the preset**: up to two amps, drive, EQ, delay, reverb and so on, with three snapshots for the sounds the song needs. It always fits the pedal's DSP. The main output is always centre, 0 dB, unless you ask for something else.
4. **Tweaks it with you** in plain language. Every version is kept, and `undo` takes back the last change. You can type a remark at any question, even at "Write it to the pedal?". `name My Song` renames the preset.

5. **Edits presets you already have**: ones it made, any preset on your pedal (Linux with fretwire), or a `.hlx` file exported from HX Edit. It turns knobs, switches blocks, and renames or reorders snapshots. Only what you change is written; it does not add or swap blocks in presets it did not make.
6. **Checks your HX Stomp's settings** against your rig, for example an input level that does not suit your pickups, and tells you where to find each one. Without a USB connection it shows a checklist instead.

## Install

You need a 64-bit PC with 8 GB of memory or more. A graphics card makes it much faster but is not required.

**Windows 10 / 11:** download this project (Code > Download ZIP), unzip it, double-click `install.bat`.

**Linux:** download and unzip it (or `git clone`), then run `bash install.sh`.

The installer looks at your hardware, recommends an AI model, shows the download size and expected speed of each, and lets you choose. It asks where to put everything; the default is a `ToneWizard` folder in your home folder. Downloads are checked and continue where they stopped. Run it again for a menu: update, change the AI model, or remove Tone Wizard.

| Model | Download | Good for |
|---|---|---|
| Qwen3.6 35B-A3B | 22.4 GB | best results; graphics card plus 32 GB of memory in total |
| Qwen3.6 35B-A3B, compact | 13.2 GB | 8 GB graphics card and 16 GB of memory |
| Qwen3.5 9B | 6.0 GB | 8 to 12 GB graphics card |
| Qwen3.5 4B | 2.9 GB | laptops |

Once a day it looks for a new version and a newer AI model file. It never installs anything without asking; choose **Updates** in the menu to do it.

## Getting the preset onto the pedal

- **Windows, or Linux without fretwire:** Tone Wizard saves a `.hlx` file and tells you where. Open HX Edit, click the slot, choose File > Import and pick the file.
- **Linux with [fretwire](https://github.com/john-baxter-dev/fretwire):** it can write to the pedal over USB. It asks first, backs up all your presets the first time, keeps a copy of what was in the slot, reads everything back, and saves only if it all matches.

Turn your volume down before you load a new preset.

## Good to know

- It is made for the regular **HX Stomp** on firmware 3.7 or newer. Other Helix devices are not supported yet.
- It gets you close, not perfect. Your ears and the chat do the rest. Research can be wrong, and small models know less than large ones.
- Real guitar cab: it leaves out cab simulation. Headphones, monitors or FRFR: it adds a matching cab.
- **Privacy:** if you allow web searches, only song, artist and gear names go to DuckDuckGo and the pages it finds. The update check only downloads a version number from GitHub and a file list from Hugging Face. Start it with `--offline` to use no internet at all, or set `"check_updates": false` in `config.json`.

## For tinkerers

`python3 -m unittest discover tests` (or `bash tests/run.sh`, all at once) runs the tests without a pedal, AI or internet. `tools/try_songs.py` and `tools/try_tweaks.py` compare AI models. `tools/build_catalog.py` rebuilds the model list from your own HX Edit install.

Tone Wizard is not connected to Line 6 or Yamaha Guitar Group. HX Stomp, Helix and all amp and pedal names are trademarks of their owners and only describe the sounds. The AI engine is [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT); the models are Qwen (Apache 2.0).

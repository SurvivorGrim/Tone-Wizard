# Tone Wizard

**Name a song. Get an HX Stomp preset with three snapshots, made for *your* guitar and *your* speakers.**
Then just talk to it: "the lead is too fizzy", "more delay on the intro", "try a Vox for the clean".

The AI runs on your own computer. No account, no subscription, no cloud.

![Tone Wizard's main menu](docs/menu.png)

**Jump to:** [Install on Windows](#install-on-windows) · [Install on Linux](#install-on-linux) · [Your first preset](#your-first-preset) · [Put it on the pedal](#put-it-on-the-pedal) · [Everything else it can do](#everything-else-it-can-do) · [Problems](#problems)

## What you need

- A regular **HX Stomp** with firmware 3.7 or newer. Other Helix devices are not supported yet.
- A 64-bit PC with Windows 10 / 11 or Linux and at least 8 GB of memory. A graphics card makes it much faster but is not required.
- 5 to 25 GB of free disk space, depending on the AI model you pick.
- On Windows: Line 6's free **HX Edit**, to load the presets.

> This is an early version. It works on Linux; Windows has had little testing so far. Make a backup in HX Edit first (File > Create Backup).

## Install on Windows

1. At the top of this page click the green **Code** button, then **Download ZIP**.
2. Right-click the downloaded file, choose **Extract All**, and open the new folder.
3. Double-click **install.bat**. If Windows shows a blue "protected your PC" window, click **More info**, then **Run anyway**.
4. Choose **1**. The installer looks at your computer, picks the AI model that fits, and downloads everything.

Afterwards you start it with the **Tone Wizard** shortcut on your desktop.

## Install on Linux

```
git clone https://github.com/SurvivorGrim/Tone-Wizard.git
cd Tone-Wizard
./install.sh
```

Choose **1**. Afterwards, start it from your app menu or type `tone-wizard`. Do not use `sudo`.

## Picking an AI model

Choose **2** in the installer if you want to pick the model yourself. It shows how big each one is and how fast it should be on your computer:

![The installer shows size and speed of each AI model](docs/install.png)

You can change it later in the main menu. If a download stops, run the installer again; it continues where it was.

## Your first preset

### 1. Tell it about your rig (once)

Answer a few questions about your guitar, your pickups and what the pedal is plugged into. It looks up how your gear sounds and corrects every preset for it. You can save several rigs.

![Setting up a rig](docs/rig.png)

### 2. Name a song

Choose **1** in the menu. Type the preset slot (like `05A`), the song and the artist. It searches for the gear used on the record and tells you how sure it is about each piece:

![Naming a song and what it found](docs/song.png)

### 3. Get your preset

Three snapshots, with every knob. At the bottom you see where the file is.

![A finished preset](docs/preset.png)

### 4. Play it, then talk to it

Say what you hear in your own words. Every version is kept, and `undo` takes back the last change.

![Changing the preset by talking](docs/tweak.png)

## Put it on the pedal

**Turn your volume down before you load a new preset.**

**With HX Edit (Windows):**
1. Connect the pedal with USB and open HX Edit.
2. Click the slot you want.
3. Choose **File > Import** and pick the `.hlx` file that Tone Wizard named.

**Straight over USB (Linux):** install the free program [fretwire](https://github.com/john-baxter-dev/fretwire). Tone Wizard then writes to the pedal itself. It asks first, backs up all your presets the first time, and saves only if everything reads back correctly.

## Everything else it can do

**Edit a preset you already have** (menu 2). One it made, a `.hlx` file you exported from HX Edit, or, on Linux with fretwire, any preset on your pedal. It turns knobs, switches blocks, and renames or reorders snapshots. Only what you change is written. It does not add or swap blocks in presets it did not make.

**Check your HX Stomp's settings** (menu 3). Wrong input or output levels make every preset sound bad. It explains what does not suit your rig and why. On Linux with fretwire it offers to change each setting for you, one by one, and only after your yes. Otherwise it shows where to find it on the pedal:

![Settings that suit your rig](docs/settings.png)

**Updates.** At every start it looks for a new Tone Wizard, a newer file of your AI model, and a new fretwire if you use it. If there is something new, it asks you yes or no. It never installs anything without your yes; fretwire you install yourself, and it offers to open the download page.

**Words to type while you work on a preset**

| Word | What it does |
|---|---|
| `done` | the tone is good, back to the main menu |
| `show` | all knobs, per snapshot |
| `undo` | take back the last change |
| `send` | put it on the pedal |
| `file` | where the preset file is |
| `name My Song` | rename the preset |
| `new` / `open` | another song / another preset |
| `menu` / `quit` | main menu / leave; everything is saved |

## Problems

- **It sounds thin or weak.** Run the settings check (menu 3). For most guitars, Input Level must be "Inst".
- **It does not sound like the record.** Tell it what is off. It gets you close, not perfect, and what it finds on the web can be wrong.
- **An effect is missing.** The pedal has limited room. Ask for it ("add a reverb") and it makes space.
- **It is slow.** Pick a smaller AI model (menu 5).
- **Something broke.** Run the installer again and choose Repair.
- **Remove it.** Run the installer again and choose Remove. It asks whether to keep your rigs and presets.

## Privacy

Your rig, your presets and what you type stay on your computer. If you allow web searches, only song, artist and gear names go to DuckDuckGo and the pages it finds. The update check only downloads a version number from GitHub and a file list from Hugging Face; fretwire asks GitHub for its own version number. Start it with `--offline` to use no internet at all, or set `"check_updates": false` in `config.json`.

## For tinkerers

`bash tests/run.sh` runs the tests without a pedal, AI or internet. `tools/try_songs.py`, `tools/try_tweaks.py` and `tools/try_offtopic.py` compare AI models. `tools/build_catalog.py` rebuilds the model lists from your own HX Edit install.

Tone Wizard is not connected to Line 6 or Yamaha Guitar Group. HX Stomp, Helix and all amp and pedal names are trademarks of their owners and only describe the sounds. The AI engine is [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT); the models are Qwen (Apache 2.0).

Tone Wizard is free to use, change and share under the [MIT license](LICENSE).

# Changelog

## 0.2.9
- Clean sounds are really clean. A high-gain amp stays distorted even with its drive turned down, so a clean snapshot now always gets an amp that can be clean, in new presets and when you say "the clean isn't clean".
- No more silent snapshots: Drive, Master and Ch Vol can no longer be turned down to zero, because on the pedal that means no sound.
- Swapping the amp of one snapshot no longer swaps it under another snapshot when there is a way around it.
- It no longer says that it swapped an amp or added an effect when it did not.

## 0.2.8
- Type `done` when the tone is good to go back to the main menu. If you only say something like "perfect!", it asks whether you are done.

## 0.2.7
- No more Updates menu. At every start it looks for a new Tone Wizard, AI model file and fretwire by itself, and asks yes or no for each new one.
- If you say no to a new Tone Wizard, it asks again the next day. If you say no to an AI model file or fretwire, it stays quiet until there is a newer one.

## 0.2.6
- Tone Wizard stays on the subject: guitar tones, gear and the HX Stomp. Anything else gets a short no and changes nothing.
- If what you typed does not look like a song, it asks before it searches the web. You can always say that it is one.
- It no longer describes button presses on the pedal, because the AI can get those wrong. It points to the manual.

## 0.2.5
- The update check also tells you when there is a new version of fretwire, the program that writes to the pedal.

## 0.2.4
- The settings check offers to change each setting to what suits your rig, and explains why. It changes only what you say yes to, and reads it back from the pedal.
- It sees whether the Global EQ is on.

## 0.2.3
- Up and Down move between the lines of what you are typing. With nothing typed yet they bring back earlier answers. Pasted text with line breaks stays one answer.
- Installing again uses the rigs, presets and answers you already have, also from another folder, and does not ask the first-time questions again.

## 0.2.2
- The installer asks again when the folder is not a whole path.

## 0.2.1
- Installing again into a folder with kept rigs and presets works.
- README with a step-by-step guide and pictures.

## 0.2.0
- Main menu: new preset, edit a preset, check the pedal's settings, rigs, updates, AI model.
- Edit presets you already have: made here, on the pedal (Linux with fretwire) or a .hlx file from HX Edit. Only what you change is written; everything else in the preset stays as it was.
- Check my HX Stomp's settings: points out input, output, loop, volume and Global EQ settings that do not suit your rig, and where to find them.
- Looks for a new version and a newer AI model file once a day. Nothing is installed without a yes.
- The installer has a menu: install, update, change the AI model, remove.

## 0.1.1
- Arrow keys, Home and End work while typing.
- You can answer "Write it to the pedal?" with a change. Tone Wizard says so when the pedal has an older version.
- Standing on another snapshot no longer counts as unsaved edits.
- Lighter versions of the same amp are used before effects are left out. Long requests for several snapshots work; sounds can change places.
- `name` renames a preset. "Artist - Song" works as well as "Song - Artist".

## 0.1.0
- First version.

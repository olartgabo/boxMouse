# boxMouse

Turn an Xbox 360 controller into a Windows mouse, a Claude Code control pad, and
a tiling-window-manager remote.

No pip install. No drivers. The whole thing is Python standard library talking to
`XInput1_4.dll` and `user32.SendInput` through `ctypes`.

```console
$ python -m boxmouse
14:22:07 INFO    boxMouse 0.1.0 starting (XInput1_4, 250 Hz)
14:22:07 INFO    controller connected on slot 0 battery full (alkaline)
14:22:07 INFO    right stick drift corrected: centre (-0.112, +0.083)
14:22:07 INFO    Guide toggles on/off. Hold Back+Start to quit.
```

## Why

A wireless controller is a genuinely good couch input device that everyone
already owns, and it is wasted on games alone. boxMouse makes it drive the
desktop, then adds two layers for the things you actually do all day: talking to
Claude Code, and moving windows around.

## What it does

| Layer | Held | Purpose |
| --- | --- | --- |
| `base` | — | Cursor, scroll, clicks, arrows |
| `claude` | `LB` | Enter, interrupt, mode cycling, scrollback |
| `snippets` | `LB`+`RB` | One button types and submits a whole prompt |
| `komorebi` | `RB` | Focus windows, cycle workspaces and monitors |
| `komorebi_move` | `RB`+`LB` | Move windows instead of focusing them |

Which combined layer you get depends on **press order**, not on which button:
`LB` then `RB` opens snippets; `RB` then `LB` opens window-move.

## Install

Requires Windows and Python 3.11+ (for stdlib `tomllib`). Nothing else.

```console
git clone https://github.com/olartgabo/boxMouse
cd boxMouse
python -m boxmouse
```

Optionally `pip install -e .` to get a `boxmouse` command on PATH.

For the window-manager layer you also need
[komorebi](https://github.com/LGUG2Z/komorebi) on PATH. Without it that layer
simply does nothing and everything else works.

## Bindings

Run `python -m boxmouse --bindings` to print whatever is currently active.

### Base

| Input | Action |
| --- | --- |
| Left stick | Move cursor |
| Right stick | Scroll (vertical and horizontal) |
| `A` / `RT` | Left click — hold to drag |
| `X` | Right click |
| `Y` | Middle click |
| `B` | Escape |
| `LT` | **Precision** — hold to slow the cursor right down |
| `LS` / `RS` | Browser back / forward |
| D-pad | Arrow keys |
| `Start` / `Back` | Enter / Backspace |
| `Guide` | Toggle boxMouse on and off |
| `Back`+`Start` (hold 1s) | Quit |

### Claude layer — hold `LB`

| Input | Action |
| --- | --- |
| `A` | Enter — submit |
| `B` | Escape — interrupt |
| `X` | Shift+Tab — cycle permission mode |
| `Y` | Ctrl+C |
| D-pad ↑/↓ | Previous / next in history |
| D-pad ←/→ | Home / End |
| `LT` / `RT` | Page Up / Page Down through scrollback |
| `Start` | Type `/` to open the slash-command menu |
| `LS` | Type `continue` and submit |

### Snippet pad — hold `LB`+`RB`

Each button types a full prompt and presses Enter: continue, run the tests,
explain what you just did, commit and push, `/clear`, `/compact`, undo that,
keep going. All of them are plain strings in `[snippets]` — rewrite them to suit
how you actually talk to Claude.

### komorebi layer — hold `RB`

D-pad focuses left/down/up/right, triggers cycle workspaces, `Start`/`Back`
cycle monitors, and the face buttons cover float, close, monocle and promote.
Add `LB` and the D-pad moves the focused window instead.

## Making it feel right

Three things separate a usable gamepad cursor from an unusable one, and all
three are in [`boxmouse/curve.py`](boxmouse/curve.py):

**Auto-calibrated centre.** Worn sticks do not rest at zero. The controller this
was built against rests at `(-0.112, +0.083)` on the right stick — an eighth of
full deflection. boxMouse samples the first 60 frames, and if the stick is
genuinely at rest it stores that offset as the true centre. If you happen to be
holding the stick at startup the samples are rejected rather than baked in, and
it falls back to the plain deadzone. Press `Guide` twice, or bind
`boxmouse.recalibrate`, to redo it.

**Radial deadzone.** Per-axis deadzones carve a square out of a circular range,
so diagonals engage before cardinals and the cursor snaps to the axes. boxMouse
thresholds on total magnitude instead.

**Exponential response.** A linear stick is either too slow to cross a 4K
desktop or too twitchy to hit a close button. Magnitude is raised to
`cursor.exponent` (default 2.4), keeping precision near the centre and speed at
the rim. Hold `LT` for the precision speed when you need single pixels.

Movement also carries its fractional remainder between frames, so a gentle tilt
at 250 Hz actually moves instead of being truncated to zero every frame.

## Configuration

Copy [`config.example.toml`](config.example.toml) to `config.toml` (or
`%APPDATA%\boxmouse\config.toml`) and edit. Sections merge with the defaults, so
you only write what you are changing:

```toml
[cursor]
speed = 2200.0
exponent = 3.0

[layers.base]
y = "snippet:commit"   # rebind one button
b = ""                 # remove one
```

Bad bindings fail at startup with a specific message rather than silently doing
nothing when you press the button.

## Safety

- **Keystrokes are gated on focus.** The Claude and snippet layers refuse to
  type unless a known terminal is focused, so a stray Enter or Ctrl+C cannot
  land in another app. Configure the list in `[claude]`, or pass `--no-guard`.
- **komorebi commands are allowlisted.** Bindings come from a config file, so
  only known `komorebic` subcommands are dispatched.
- **Held buttons are always released** on disable, disconnect and exit — a mouse
  button can never be left stuck down.
- **Disabled means disabled.** While toggled off the only input that responds is
  `Guide`.

## Troubleshooting

**Controller not detected.** Wireless 360 pads sleep after inactivity and the
receiver keeps reporting itself as present. Press `Guide` to wake it, then check
with:

```console
python -m boxmouse --probe
```

That streams live stick, trigger and button values — also the fastest way to
find the right deadzone for a worn stick.

**Cursor drifts on its own.** Calibration was skipped because the stick was not
at rest. Let go and restart, or raise `cursor.deadzone`.

**Keystrokes do nothing.** The focus guard is working as intended. Check what is
actually focused, add it to `terminal_processes`, or run with `--no-guard`.

**Nothing works in an elevated window.** Windows blocks synthetic input from a
lower-privilege process. Run boxMouse as administrator too.

## Development

```console
python -m pytest tests -q
```

The stick maths, config merging and layer state machine are covered by unit
tests that need no controller attached.

## License

MIT — see [LICENSE](LICENSE).

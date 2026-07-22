"""Configuration loading and defaults.

Every binding is data, not code. A layer maps an input name to an action string
of the form ``namespace:argument``; see :mod:`boxmouse.actions` for the verbs.
Defaults live here so boxMouse runs with no config file present, and
``config.example.toml`` documents the same values for users who want to edit.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .curve import StickShape

APP_NAME = "boxmouse"


def config_search_path() -> list[Path]:
    """Locations checked for ``config.toml``, in priority order."""
    paths: list[Path] = []
    env = os.environ.get("BOXMOUSE_CONFIG")
    if env:
        paths.append(Path(env))
    paths.append(Path.cwd() / "config.toml")
    appdata = os.environ.get("APPDATA")
    if appdata:
        paths.append(Path(appdata) / APP_NAME / "config.toml")
    paths.append(Path.home() / f".{APP_NAME}" / "config.toml")
    return paths


# ---------------------------------------------------------------------------
# Default bindings
# ---------------------------------------------------------------------------

DEFAULT_LAYERS: dict[str, dict[str, str]] = {
    # Always-active base. Holding LB or RB pushes a layer on top of it.
    "base": {
        "lb": "layer:claude",
        "rb": "layer:komorebi",
        "a": "mouse.button:left",
        "x": "mouse.button:right",
        "y": "mouse.button:middle",
        "b": "key:escape",
        "rt": "mouse.button:left",
        "lt": "cursor.precision",
        "left_thumb": "mouse.button:x1",
        "right_thumb": "mouse.button:x2",
        "dpad_up": "key:up",
        "dpad_down": "key:down",
        "dpad_left": "key:left",
        "dpad_right": "key:right",
        "start": "key:enter",
        "back": "key:backspace",
        "guide": "boxmouse.toggle",
    },
    # Hold LB. Aimed at driving Claude Code in a terminal.
    "claude": {
        "rb": "layer:snippets",
        "a": "key:enter",
        "b": "key:escape",
        "x": "key:shift+tab",
        "y": "key:ctrl+c",
        "dpad_up": "key:up",
        "dpad_down": "key:down",
        "dpad_left": "key:home",
        "dpad_right": "key:end",
        "lt": "key:pageup",
        "rt": "key:pagedown",
        "start": "text:/",
        "back": "key:ctrl+l",
        "left_thumb": "snippet:continue",
        "right_thumb": "key:ctrl+r",
    },
    # Hold LB + RB. Each button types a whole prompt and submits it.
    "snippets": {
        "a": "snippet:continue",
        "b": "snippet:test",
        "x": "snippet:explain",
        "y": "snippet:commit",
        "dpad_up": "snippet:clear",
        "dpad_down": "snippet:compact",
        "dpad_left": "snippet:undo",
        "dpad_right": "snippet:proceed",
    },
    # Hold RB. Drives the komorebi tiling window manager.
    "komorebi": {
        "lb": "layer:komorebi_move",
        "dpad_left": "komorebi:focus left",
        "dpad_down": "komorebi:focus down",
        "dpad_up": "komorebi:focus up",
        "dpad_right": "komorebi:focus right",
        "a": "komorebi:toggle-float",
        "b": "komorebi:close",
        "x": "komorebi:toggle-monocle",
        "y": "komorebi:promote",
        "lt": "komorebi:cycle-workspace previous",
        "rt": "komorebi:cycle-workspace next",
        "start": "komorebi:cycle-monitor next",
        "back": "komorebi:cycle-monitor previous",
        "left_thumb": "komorebi:retile",
        "right_thumb": "komorebi:toggle-pause",
    },
    # Hold RB + LB. Same D-pad, but moves the window instead of the focus.
    "komorebi_move": {
        "dpad_left": "komorebi:move left",
        "dpad_down": "komorebi:move down",
        "dpad_up": "komorebi:move up",
        "dpad_right": "komorebi:move right",
        "start": "komorebi:cycle-move-to-monitor next",
        "back": "komorebi:cycle-move-to-monitor previous",
        "a": "komorebi:toggle-workspace-layer",
        "x": "komorebi:flip-layout horizontal",
        "y": "komorebi:flip-layout vertical",
    },
}

DEFAULT_SNIPPETS: dict[str, str] = {
    "continue": "continue\n",
    "test": "run the tests and fix anything that fails\n",
    "explain": "explain what you just did and why\n",
    "commit": "commit and push these changes\n",
    "clear": "/clear\n",
    "compact": "/compact\n",
    "undo": "undo that last change\n",
    "proceed": "looks good, keep going\n",
}

#: Actions that fire continuously while held rather than once on press.
HOLD_ACTIONS = ("mouse.button", "cursor.precision", "layer")


@dataclass(slots=True)
class CursorConfig:
    deadzone: float = 0.20
    saturation: float = 0.95
    exponent: float = 2.4
    #: Pixels per second at full deflection.
    speed: float = 1600.0
    #: Pixels per second at full deflection while the precision modifier is held.
    precision_speed: float = 320.0

    def shape(self) -> StickShape:
        return StickShape(self.deadzone, self.saturation, self.exponent)


@dataclass(slots=True)
class ScrollConfig:
    deadzone: float = 0.28
    saturation: float = 0.95
    exponent: float = 2.0
    #: Wheel clicks per second at full deflection.
    speed: float = 16.0
    invert: bool = False
    horizontal: bool = True

    def shape(self) -> StickShape:
        return StickShape(self.deadzone, self.saturation, self.exponent)


@dataclass(slots=True)
class ClaudeConfig:
    #: Refuse to send keystrokes unless a known terminal has focus. Prevents an
    #: accidental Enter or Ctrl+C landing in whatever app happens to be active.
    require_terminal_focus: bool = True
    terminal_processes: list[str] = field(
        default_factory=lambda: [
            "WindowsTerminal.exe",
            "OpenConsole.exe",
            "pwsh.exe",
            "powershell.exe",
            "cmd.exe",
            "alacritty.exe",
            "wezterm-gui.exe",
            "Code.exe",
            "Hyper.exe",
        ]
    )


@dataclass(slots=True)
class KomorebiConfig:
    enabled: bool = True
    #: Resolved on PATH if left as a bare name.
    executable: str = "komorebic.exe"


@dataclass(slots=True)
class GeneralConfig:
    #: Controller slot 0-3, or ``None`` to use whichever is connected.
    slot: int | None = None
    poll_hz: int = 250
    start_enabled: bool = True
    rumble: bool = True
    #: Hold Back+Start this long to exit.
    quit_hold_seconds: float = 1.0
    #: Analog trigger travel that counts as a press.
    trigger_threshold: float = 0.5
    #: Key/action auto-repeat timing for D-pad style bindings.
    repeat_delay: float = 0.45
    repeat_interval: float = 0.06


@dataclass(slots=True)
class Config:
    general: GeneralConfig = field(default_factory=GeneralConfig)
    cursor: CursorConfig = field(default_factory=CursorConfig)
    scroll: ScrollConfig = field(default_factory=ScrollConfig)
    claude: ClaudeConfig = field(default_factory=ClaudeConfig)
    komorebi: KomorebiConfig = field(default_factory=KomorebiConfig)
    layers: dict[str, dict[str, str]] = field(
        default_factory=lambda: {k: dict(v) for k, v in DEFAULT_LAYERS.items()}
    )
    snippets: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SNIPPETS))
    source: Path | None = None


def _apply(target: Any, table: dict[str, Any], name: str) -> None:
    """Copy known keys from a TOML table onto a dataclass instance."""
    valid = {f for f in target.__dataclass_fields__}
    for key, value in table.items():
        if key not in valid:
            raise ValueError(f"unknown option [{name}] {key!r}")
        setattr(target, key, value)


def load(path: Path | None = None) -> Config:
    """Load configuration, falling back to defaults when no file is found."""
    cfg = Config()

    candidates = [path] if path is not None else config_search_path()
    found: Path | None = None
    for candidate in candidates:
        if candidate and candidate.is_file():
            found = candidate
            break

    if found is None:
        return cfg

    with found.open("rb") as fh:
        data = tomllib.load(fh)

    cfg.source = found
    for section, target in (
        ("general", cfg.general),
        ("cursor", cfg.cursor),
        ("scroll", cfg.scroll),
        ("claude", cfg.claude),
        ("komorebi", cfg.komorebi),
    ):
        if section in data:
            _apply(target, data[section], section)

    # Layers merge per-layer so a user overriding one button keeps the rest of
    # the defaults. Setting a binding to "" removes it.
    for layer_name, bindings in data.get("layers", {}).items():
        merged = cfg.layers.setdefault(layer_name, {})
        for input_name, action in bindings.items():
            if action == "":
                merged.pop(input_name, None)
            else:
                merged[input_name] = action

    cfg.snippets.update(data.get("snippets", {}))

    validate(cfg)
    return cfg


def validate(cfg: Config) -> None:
    """Fail fast on bad bindings rather than at the moment a button is pressed."""
    from .xinput import ALL_INPUT_NAMES

    # Constructing the shapes runs their range checks.
    cfg.cursor.shape()
    cfg.scroll.shape()

    if cfg.general.poll_hz < 20 or cfg.general.poll_hz > 1000:
        raise ValueError(f"poll_hz must be 20-1000, got {cfg.general.poll_hz}")
    if cfg.general.slot is not None and not 0 <= cfg.general.slot <= 3:
        raise ValueError(f"slot must be 0-3 or omitted, got {cfg.general.slot}")

    for layer_name, bindings in cfg.layers.items():
        for input_name, action in bindings.items():
            if input_name not in ALL_INPUT_NAMES:
                raise ValueError(
                    f"[layers.{layer_name}] unknown input {input_name!r}"
                )
            verb, _, arg = action.partition(":")
            if verb == "layer" and arg not in cfg.layers:
                raise ValueError(
                    f"[layers.{layer_name}] {input_name} targets missing layer {arg!r}"
                )
            if verb == "snippet" and arg not in cfg.snippets:
                raise ValueError(
                    f"[layers.{layer_name}] {input_name} uses unknown snippet {arg!r}"
                )

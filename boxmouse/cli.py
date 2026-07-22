"""Command line entry point."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from . import __version__, sendinput, xinput
from .config import Config, load
from .engine import Engine


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="boxmouse",
        description="Drive Windows with an Xbox 360 controller: mouse, "
        "Claude Code and komorebi.",
    )
    p.add_argument("-c", "--config", type=Path, help="path to config.toml")
    p.add_argument(
        "--slot", type=int, choices=range(4), help="force a controller slot (0-3)"
    )
    p.add_argument(
        "--no-guard",
        action="store_true",
        help="send keystrokes even when a terminal is not focused",
    )
    p.add_argument(
        "--no-komorebi", action="store_true", help="disable the komorebi layer"
    )
    p.add_argument(
        "--probe",
        action="store_true",
        help="print live controller state and exit on Ctrl+C",
    )
    p.add_argument(
        "--bindings", action="store_true", help="print the active bindings and exit"
    )
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    p.add_argument("-V", "--version", action="version", version=f"boxmouse {__version__}")
    return p


def _probe() -> int:
    """Stream raw controller values; useful for tuning deadzones."""
    reader = xinput.ControllerReader()
    print(f"XInput library: {xinput.LIBRARY_NAME}  guide button: {xinput.HAS_GUIDE_BUTTON}")
    print("Press Ctrl+C to stop.\n")
    try:
        while True:
            pad = reader.poll()
            if pad is None:
                print("\rno controller connected", end="", flush=True)
                time.sleep(0.5)
                continue
            names = [n for n, b in xinput.BUTTON_NAMES.items() if pad.buttons & b]
            print(
                f"\rslot {pad.slot}  L({pad.lx:+.3f},{pad.ly:+.3f})  "
                f"R({pad.rx:+.3f},{pad.ry:+.3f})  "
                f"LT {pad.left_trigger:.2f} RT {pad.right_trigger:.2f}  "
                f"{','.join(names) or '-':<40}",
                end="",
                flush=True,
            )
            time.sleep(0.05)
    except KeyboardInterrupt:
        print()
        return 0


def _print_bindings(cfg: Config) -> int:
    order = ["base", "claude", "snippets", "komorebi", "komorebi_move"]
    seen = set(order)
    order += [name for name in cfg.layers if name not in seen]

    for layer in order:
        bindings = cfg.layers.get(layer)
        if not bindings:
            continue
        print(f"\n[{layer}]")
        for input_name, action in sorted(bindings.items()):
            verb, _, arg = action.partition(":")
            if verb == "snippet":
                body = cfg.snippets.get(arg, "").strip()
                detail = f"type {body!r}"
            else:
                detail = action
            print(f"  {input_name:<14} {detail}")

    if cfg.source:
        print(f"\nloaded from {cfg.source}")
    else:
        print("\nusing built-in defaults (no config.toml found)")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )

    if sys.platform != "win32":
        print("boxMouse requires Windows (XInput + SendInput).", file=sys.stderr)
        return 2

    if args.probe:
        return _probe()

    try:
        cfg = load(args.config)
    except (ValueError, OSError) as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    if args.slot is not None:
        cfg.general.slot = args.slot
    if args.no_guard:
        cfg.claude.require_terminal_focus = False
    if args.no_komorebi:
        cfg.komorebi.enabled = False

    if args.bindings:
        return _print_bindings(cfg)

    sendinput.set_dpi_aware()
    engine = Engine(cfg)

    log = logging.getLogger("boxmouse")
    log.info(
        "boxMouse %s starting (%s, %d Hz)",
        __version__,
        xinput.LIBRARY_NAME,
        cfg.general.poll_hz,
    )
    if cfg.source:
        log.info("config: %s", cfg.source)
    if cfg.komorebi.enabled and not engine.komorebi.available:
        log.warning("komorebic not found on PATH; the komorebi layer will no-op")
    if not xinput.HAS_GUIDE_BUTTON:
        log.warning("Guide button unavailable on this XInput build")
    log.info("Guide toggles on/off. Hold Back+Start to quit.")

    try:
        engine.run()
    except KeyboardInterrupt:
        log.info("interrupted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

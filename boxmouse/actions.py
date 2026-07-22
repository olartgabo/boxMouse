"""Action parsing and dispatch.

A binding is a string ``verb:argument``. Verbs split into three behaviours:

* **hold** -- pressed and released alongside the physical button
  (``mouse.button``, ``cursor.precision``, ``layer``)
* **repeat** -- fires on press, then auto-repeats while held (``key``,
  ``komorebi``)
* **oneshot** -- fires exactly once per press (``text``, ``snippet``, and the
  ``boxmouse.*`` control verbs)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from . import sendinput
from .komorebi import Komorebi

log = logging.getLogger(__name__)

HOLD_VERBS = frozenset({"mouse.button", "cursor.precision", "layer"})
REPEAT_VERBS = frozenset({"key", "komorebi"})
CONTROL_VERBS = frozenset({"boxmouse.toggle", "boxmouse.quit", "boxmouse.recalibrate"})


@dataclass(frozen=True, slots=True)
class Action:
    verb: str
    arg: str

    @property
    def is_hold(self) -> bool:
        return self.verb in HOLD_VERBS

    @property
    def repeats(self) -> bool:
        return self.verb in REPEAT_VERBS

    def __str__(self) -> str:
        return f"{self.verb}:{self.arg}" if self.arg else self.verb


def parse(action: str) -> Action:
    verb, _, arg = action.partition(":")
    return Action(verb.strip(), arg.strip())


class Dispatcher:
    """Executes the side-effecting verbs.

    Layer and precision handling stay in the engine because they mutate its
    state rather than producing output.
    """

    def __init__(
        self,
        snippets: dict[str, str],
        komorebi: Komorebi,
        *,
        terminal_guard: bool = True,
        terminal_processes: list[str] | None = None,
    ) -> None:
        self.snippets = snippets
        self.komorebi = komorebi
        self.terminal_guard = terminal_guard
        self.terminal_processes = terminal_processes or []
        self._held_buttons: set[str] = set()

    # -- guards ------------------------------------------------------------

    def _may_type(self) -> bool:
        """Whether text/keystroke output is currently safe to emit."""
        if not self.terminal_guard:
            return True
        from .focus import is_terminal_focused

        if is_terminal_focused(self.terminal_processes):
            return True
        log.debug("suppressed keystroke: foreground window is not a terminal")
        return False

    # -- press/release -----------------------------------------------------

    def press(self, action: Action) -> None:
        try:
            self._press(action)
        except Exception:
            log.exception("action %s failed", action)

    def _press(self, action: Action) -> None:
        match action.verb:
            case "mouse.button":
                sendinput.mouse_down(action.arg)
                self._held_buttons.add(action.arg)
            case "key":
                if self._may_type():
                    sendinput.tap(action.arg)
            case "text":
                if self._may_type():
                    sendinput.type_text(_unescape(action.arg))
            case "snippet":
                body = self.snippets.get(action.arg)
                if body is None:
                    log.warning("unknown snippet %r", action.arg)
                elif self._may_type():
                    sendinput.type_text(body)
            case "komorebi":
                self.komorebi.run(action.arg)
            case _:
                # Hold and control verbs are handled by the engine.
                pass

    def release(self, action: Action) -> None:
        try:
            if action.verb == "mouse.button":
                sendinput.mouse_up(action.arg)
                self._held_buttons.discard(action.arg)
        except Exception:
            log.exception("releasing %s failed", action)

    def repeat(self, action: Action) -> None:
        """Auto-repeat tick for a held binding."""
        if action.repeats:
            self.press(action)

    def release_all(self) -> None:
        """Drop any physically-held mouse buttons.

        Called when boxMouse is disabled, loses the controller, or exits, so a
        held button can never be left stuck down.
        """
        for button in list(self._held_buttons):
            try:
                sendinput.mouse_up(button)
            except Exception:
                log.exception("failed releasing mouse button %s", button)
        self._held_buttons.clear()


_ESCAPES = {"\\n": "\n", "\\t": "\t", "\\r": "\r", "\\\\": "\\"}


def _unescape(text: str) -> str:
    """Interpret ``\\n``/``\\t`` in inline ``text:`` bindings.

    TOML basic strings already handle these, but bindings are often written as
    literal strings and users expect ``text:hello\\n`` to submit.
    """
    out = text
    for src, dst in _ESCAPES.items():
        out = out.replace(src, dst)
    return out

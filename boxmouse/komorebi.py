"""Bridge to the komorebi tiling window manager via its ``komorebic`` CLI.

Commands are fired and forgotten. Each one costs a process spawn, which is fine
at the rate a human presses buttons but would be wasteful in a hot loop, so the
dispatcher is edge-triggered rather than per-frame.
"""

from __future__ import annotations

import logging
import shutil
import subprocess

log = logging.getLogger(__name__)

#: Suppress the console window that would otherwise flash on every press.
CREATE_NO_WINDOW = 0x08000000

#: Subcommands the komorebi layer is allowed to invoke. Bindings come from a
#: config file, so this keeps a typo (or a hostile config) from turning into
#: arbitrary command execution.
ALLOWED_COMMANDS = frozenset(
    {
        "focus", "move", "stack", "unstack", "cycle-stack",
        "cycle-focus", "cycle-monitor", "cycle-workspace", "cycle-move-to-monitor",
        "cycle-move-to-workspace", "focus-workspace", "move-to-workspace",
        "focus-monitor", "move-to-monitor",
        "promote", "promote-focus", "close", "minimize",
        "toggle-float", "toggle-monocle", "toggle-maximize", "toggle-pause",
        "toggle-workspace-layer", "toggle-tiling",
        "flip-layout", "change-layout", "retile", "reload-configuration",
        "resize-axis", "stack-all", "unstack-all",
    }
)


class Komorebi:
    """Thin dispatcher around ``komorebic``."""

    def __init__(self, executable: str = "komorebic.exe", enabled: bool = True) -> None:
        self.enabled = enabled
        self.executable = shutil.which(executable) or executable
        self.available = enabled and shutil.which(executable) is not None

    def run(self, command: str) -> bool:
        """Run ``komorebic <command>``. Returns whether it was dispatched.

        ``command`` is a whitespace-separated subcommand and arguments, e.g.
        ``"focus left"``.
        """
        if not self.enabled:
            return False

        parts = command.split()
        if not parts:
            return False

        if parts[0] not in ALLOWED_COMMANDS:
            log.warning("refusing unknown komorebic command: %s", parts[0])
            return False

        if not self.available:
            log.warning("komorebic not found on PATH; skipping %r", command)
            return False

        try:
            subprocess.Popen(
                [self.executable, *parts],
                creationflags=CREATE_NO_WINDOW,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            return True
        except OSError as exc:
            log.warning("komorebic %s failed: %s", command, exc)
            return False

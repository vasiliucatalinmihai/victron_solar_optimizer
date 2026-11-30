"""A command for the charger: set current, switch on/off, plug & charge on/off."""

from __future__ import annotations

from dataclasses import dataclass

from .command_kind import CommandKind


@dataclass(frozen=True, slots=True)
class ChargerCommand:
    """A command for the charger: set current (int A), switch (bool) or autostart (bool)."""

    kind: CommandKind
    value: float | bool | None

    @classmethod
    def set_current(cls, amps: int) -> ChargerCommand:
        return cls(CommandKind.SET_CURRENT, int(amps))

    @classmethod
    def switch(cls, on: bool) -> ChargerCommand:
        return cls(CommandKind.SWITCH, bool(on))

    @classmethod
    def autostart(cls, on: bool) -> ChargerCommand:
        return cls(CommandKind.AUTOSTART, bool(on))

    def describe(self) -> str:
        """Short text for logs and the would_write attribute, e.g. 'set_current=16'."""
        value = self.value if not isinstance(self.value, bool) else ("on" if self.value else "off")
        return f"{self.kind.value}={value}"

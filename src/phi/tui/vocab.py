"""Single-point TUI vocabularies (slash commands, hotkeys, modals) and shared constant tree."""

from dataclasses import dataclass
from enum import StrEnum


class SlashCommand(StrEnum):
    """Canonical `/` slash commands shared across router, banner, action bar, and TUI app."""

    HELP = "/help"
    KEYS = "/keys"
    SELECT = "/select"
    NAV = "/nav"
    MODEL = "/model"
    EFFORT = "/effort"
    TURNS = "/turns"
    TIMEOUT = "/timeout"
    DELEGATE = "/delegate"
    SWARM = "/swarm"
    DELEGATIONS = "/delegations"
    TRACE = "/trace"
    ZOOM = "/zoom"
    SESSION = "/session"
    TITLE = "/title"
    TAIL = "/tail"
    STATS = "/stats"
    AUTH = "/auth"
    COMPACT = "/compact"
    CLEAR = "/clear"
    EXIT = "/exit"


class Hotkey(StrEnum):
    """Canonical interactive TUI hotkey labels shared by banner, help, watcher, and activity."""

    HISTORY = "↑/↓"
    COMPLETE = "Tab"
    FILES = "@"
    ZOOM = "Ctrl+O"
    INSPECT = "Ctrl+T"
    STEER = "Ctrl+S"
    PAUSE = "Esc/Ctrl+P"
    CANCEL_CHILDREN = "Ctrl+X"
    STOP = "Ctrl+C"
    STOP_OR_KILL = "Ctrl+C/\\"
    KILL = "Ctrl+\\"
    RESUME_PAUSED = "r/Esc"
    STEER_PAUSED = "s/Ctrl+S"
    INSPECT_PAUSED = "d/Ctrl+T"


class ModalKind(StrEnum):
    """Live TUI modal states temporarily suspending streaming trace output."""

    NONE = ""
    STEER = "steer"
    INSPECT = "inspect"


@dataclass(frozen=True, slots=True)
class TuiConst:
    """Shared TUI defaults, curated command groups, and canonical hotkey hint tables."""

    default_max_turns: int = 120
    default_timeout_seconds: float = 300.0
    banner_commands: tuple[SlashCommand, ...] = (
        SlashCommand.SELECT,
        SlashCommand.NAV,
        SlashCommand.SESSION,
        SlashCommand.TRACE,
        SlashCommand.ZOOM,
        SlashCommand.DELEGATIONS,
        SlashCommand.HELP,
    )
    idle_action_commands: tuple[SlashCommand, ...] = (
        SlashCommand.SELECT,
        SlashCommand.MODEL,
        SlashCommand.NAV,
        SlashCommand.DELEGATIONS,
        SlashCommand.TRACE,
        SlashCommand.SESSION,
        SlashCommand.HELP,
    )
    banner_nav_keys: tuple[tuple[Hotkey, str], ...] = (
        (Hotkey.HISTORY, "hist"),
        (Hotkey.COMPLETE, "complete"),
        (Hotkey.FILES, "files"),
        (Hotkey.ZOOM, "zoom"),
        (Hotkey.INSPECT, "inspect"),
    )
    banner_live_keys: tuple[tuple[Hotkey, str], ...] = (
        (Hotkey.STEER, "steer"),
        (Hotkey.PAUSE, "pause"),
        (Hotkey.CANCEL_CHILDREN, "kids"),
        (Hotkey.STOP_OR_KILL, "stop"),
    )
    paused_keys: tuple[tuple[Hotkey, str], ...] = (
        (Hotkey.RESUME_PAUSED, "resume"),
        (Hotkey.STEER_PAUSED, "steer"),
        (Hotkey.INSPECT_PAUSED, "inspect"),
        (Hotkey.CANCEL_CHILDREN, "kids"),
        (Hotkey.STOP, "stop"),
        (Hotkey.KILL, "kill"),
    )

    def idle_action_hint(self) -> str:
        """Render the idle flight-panel action row from shared command and hotkey declarations."""
        cmds = " ".join(self.idle_action_commands)
        return f"cmds: {cmds} │ {Hotkey.HISTORY} history · {Hotkey.COMPLETE} · {Hotkey.FILES}"

    def paused_controls(self) -> str:
        """Render the canonical paused-state hotkey summary shared by watcher and panel."""
        return " · ".join(f"{key} {desc}" for key, desc in self.paused_keys)

    def running_action_hint(self, zoom: str) -> str:
        """Render the live running-state hotkey summary for the pinned flight panel."""
        return (
            f"keys: {Hotkey.STEER} steer · {Hotkey.INSPECT} inspect · {Hotkey.PAUSE} pause · "
            f"{Hotkey.ZOOM} zoom ({zoom}) · {Hotkey.CANCEL_CHILDREN} kids · {Hotkey.STOP} stop"
        )


TUI_CONST = TuiConst()

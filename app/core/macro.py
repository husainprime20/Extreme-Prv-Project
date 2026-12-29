"""Macro recording/playback for the keymapping engine (BlueStacks-style).

A macro is a timestamped list of input events fed *into* the engine
(same on_key/on_mouse_button/on_mouse_move surface), so playback
reuses the exact joystick/aim/button pipeline - no second input path.
Recordings are plain JSON: portable, inspectable, editable.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class MacroEvent:
    t_ms: int = 0
    kind: str = "key"          # key | mouse_button | mouse_move | wheel
    name: str = ""             # key/button normalized name
    pressed: bool = False
    dx: float = 0.0
    dy: float = 0.0
    direction: int = 0         # wheel: +1 up / -1 down


@dataclass
class Macro:
    name: str = "macro"
    events: list[MacroEvent] = field(default_factory=list)

    @property
    def duration_ms(self) -> int:
        return self.events[-1].t_ms if self.events else 0

    def to_dict(self) -> dict:
        return {"name": self.name, "version": 1,
                "events": [asdict(e) for e in self.events]}

    @classmethod
    def from_dict(cls, data: dict) -> "Macro":
        events = []
        for raw in (data or {}).get("events") or []:
            known = {f for f in MacroEvent.__dataclass_fields__}  # type: ignore[attr-defined]
            events.append(MacroEvent(**{k: v for k, v in raw.items() if k in known}))
        return cls(name=str((data or {}).get("name") or "macro"), events=events)

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> "Macro":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


class MacroRecorder:
    """Attach to an engine (engine.observer) and capture what the player does.

    Mouse-move deltas are coalesced per event callback (Raw Input may
    call very frequently); the renderer-facing engine still receives
    every event live - recording is purely observational.
    """

    def __init__(self, clock=None):
        self._clock = clock or (lambda: time.monotonic())
        self._start: float | None = None
        self.events: list[MacroEvent] = []

    def start(self) -> None:
        self.events = []
        self._start = self._clock()

    def stop(self, name: str = "macro") -> Macro:
        macro = Macro(name=name, events=list(self.events))
        self._start = None
        return macro

    @property
    def recording(self) -> bool:
        return self._start is not None

    def _stamp(self) -> int:
        if self._start is None:
            return 0
        return max(0, int((self._clock() - self._start) * 1000))

    # observer interface (called by KeymapEngine) ---------------------------
    def on_key(self, name: str, pressed: bool) -> None:
        if self.recording:
            self.events.append(MacroEvent(t_ms=self._stamp(), kind="key",
                                          name=name, pressed=pressed))

    def on_mouse_button(self, name: str, pressed: bool) -> None:
        if self.recording:
            self.events.append(MacroEvent(t_ms=self._stamp(), kind="mouse_button",
                                          name=name, pressed=pressed))

    def on_mouse_move(self, dx: float, dy: float) -> None:
        if self.recording:
            self.events.append(MacroEvent(t_ms=self._stamp(), kind="mouse_move",
                                          dx=float(dx), dy=float(dy)))

    def on_wheel(self, direction: int) -> None:
        if self.recording:
            self.events.append(MacroEvent(t_ms=self._stamp(), kind="wheel",
                                          direction=int(direction)))


def play_macro(macro: Macro, engine, *, sleep=None, cancelled=None) -> int:
    """Play a macro into an engine (blocking; use from a worker thread).

    Returns the number of events dispatched.
    """
    sleep = sleep or time.sleep
    last_t = 0
    dispatched = 0
    for event in macro.events:
        if cancelled is not None and cancelled():
            break
        wait_ms = event.t_ms - last_t
        last_t = event.t_ms
        if wait_ms > 0:
            sleep(wait_ms / 1000.0)
        if event.kind == "key":
            engine.on_key(event.name, event.pressed)
        elif event.kind == "mouse_button":
            engine.on_mouse_button(event.name, event.pressed)
        elif event.kind == "mouse_move":
            engine.on_mouse_move(event.dx, event.dy)
        elif event.kind == "wheel":
            engine.on_wheel(event.direction)
        dispatched += 1
    return dispatched

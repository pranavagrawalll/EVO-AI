"""Detect physical mouse/keyboard activity and cancel EVO's active session.

macOS only. Uses a listen-only Quartz event tap, so user input is never blocked.
Requires Accessibility and Input Monitoring permission for the app running EVO.
"""

from __future__ import annotations

import threading
import time
from typing import Optional

try:
    import Quartz
except ImportError:
    Quartz = None


class UserTakeoverMonitor:
    """Monitor physical mouse/keyboard events and signal cancellation on deliberate input."""

    MOUSE_MOVE_THRESHOLD_PX = 24
    MOUSE_ACCUM_WINDOW_SEC = 0.40
    STARTUP_GRACE_SEC = 0.50

    def __init__(self, automation_is_active=None):
        self.automation_is_active = (
            automation_is_active or (lambda: False)
        )

        self._cancel_event: Optional[threading.Event] = None
        self._thread = None
        self._run_loop = None
        self._tap = None
        self._source = None
        self._ready = threading.Event()
        self._move_accum = 0
        self._last_move_at = 0.0
        self._started_at = 0.0

        self.error = None
        self.last_trigger = None

    def _event_callback(
        self,
        proxy,
        event_type,
        event,
        refcon,
    ):
        if (
            self._cancel_event is None
            or self._cancel_event.is_set()
        ):
            return event

        # Ignore EVO's own automated mouse/keyboard input.
        if self.automation_is_active():
            return event

        now = time.monotonic()

        # Ignore lingering motion/scroll inertia right at session startup.
        if now - self._started_at < self.STARTUP_GRACE_SEC and event_type in (
            Quartz.kCGEventMouseMoved if Quartz else -1,
            Quartz.kCGEventScrollWheel if Quartz else -1,
        ):
            return event

        # Ignore macOS inertial trackpad scroll momentum events.
        if Quartz is not None and event_type == Quartz.kCGEventScrollWheel:
            momentum = Quartz.CGEventGetIntegerValueField(
                event, Quartz.kCGScrollWheelEventMomentumPhase
            )
            if momentum != 0:
                return event

        # Debounce micro trackpad/mouse jitter; deliberate movement triggers takeover.
        if Quartz is not None and event_type == Quartz.kCGEventMouseMoved:
            dx = abs(int(Quartz.CGEventGetIntegerValueField(event, Quartz.kCGMouseEventDeltaX)))
            dy = abs(int(Quartz.CGEventGetIntegerValueField(event, Quartz.kCGMouseEventDeltaY)))
            step = dx + dy
            if step == 0:
                return event

            if now - self._last_move_at > self.MOUSE_ACCUM_WINDOW_SEC:
                self._move_accum = 0
            self._last_move_at = now
            self._move_accum += step

            if self._move_accum < self.MOUSE_MOVE_THRESHOLD_PX:
                return event

            self.last_trigger = f"mouse_move ({self._move_accum}px)"
            self._cancel_event.set()
            return event

        self.last_trigger = f"event_{event_type}"
        self._cancel_event.set()
        return event

    def _run_event_loop(self):
        if Quartz is None:
            self.error = (
                "Quartz is unavailable. Install "
                "pyobjc-framework-Quartz."
            )
            self._ready.set()
            return

        watched_events = (
            Quartz.kCGEventMouseMoved,
            Quartz.kCGEventLeftMouseDown,
            Quartz.kCGEventRightMouseDown,
            Quartz.kCGEventOtherMouseDown,
            Quartz.kCGEventLeftMouseDragged,
            Quartz.kCGEventRightMouseDragged,
            Quartz.kCGEventOtherMouseDragged,
            Quartz.kCGEventScrollWheel,
            Quartz.kCGEventKeyDown,
        )

        event_mask = 0
        for event in watched_events:
            event_mask |= (1 << event)

        try:
            self._tap = Quartz.CGEventTapCreate(
                Quartz.kCGSessionEventTap,
                Quartz.kCGHeadInsertEventTap,
                Quartz.kCGEventTapOptionListenOnly,
                event_mask,
                self._event_callback,
                None,
            )

            if self._tap is None:
                self.error = (
                    "macOS denied the event monitor. Enable the app "
                    "running EVO under System Settings > Privacy & "
                    "Security > Accessibility and Input Monitoring."
                )
                self._ready.set()
                return

            self._source = Quartz.CFMachPortCreateRunLoopSource(
                None,
                self._tap,
                0,
            )

            self._run_loop = Quartz.CFRunLoopGetCurrent()

            Quartz.CFRunLoopAddSource(
                self._run_loop,
                self._source,
                Quartz.kCFRunLoopCommonModes,
            )

            Quartz.CGEventTapEnable(self._tap, True)
            self._ready.set()

            Quartz.CFRunLoopRun()

        except Exception as exc:
            self.error = str(exc)
            self._ready.set()

    def start(self, cancel_event: threading.Event) -> bool:
        """Start monitoring physical input events on a background CFRunLoop."""
        self.stop()

        self._cancel_event = cancel_event
        self.error = None
        self.last_trigger = None
        self._move_accum = 0
        self._last_move_at = 0.0
        self._started_at = time.monotonic()
        self._ready.clear()

        self._thread = threading.Thread(
            target=self._run_event_loop,
            name="EVO-UserTakeoverMonitor",
            daemon=True,
        )
        self._thread.start()
        self._ready.wait(timeout=3)

        return (
            self.error is None
            and self._run_loop is not None
        )

    def stop(self):
        """Stop the Quartz event tap and background run loop."""
        if (
            self._run_loop is not None
            and Quartz is not None
        ):
            try:
                Quartz.CFRunLoopStop(self._run_loop)
            except Exception:
                pass

        if (
            self._thread is not None
            and self._thread.is_alive()
        ):
            self._thread.join(timeout=1)

        self._thread = None
        self._run_loop = None
        self._tap = None
        self._source = None
        self._cancel_event = None

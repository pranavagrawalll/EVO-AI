"""Siri-style always-on-top floating overlay for EVO AI on macOS.

Uses a non-activating AppKit NSPanel at NSScreenSaverWindowLevel so the
indicator remains visible above all applications, browser tabs, Spaces,
and full-screen windows while EVO is activated/listening/working, and
disappears immediately when EVO stops.
"""

from __future__ import annotations

import math
import signal
import threading
import time
from typing import Callable, Optional

import AppKit
import Foundation
import objc
import Quartz


_STATE_STYLES = {
    "verifying": {
        "title": "EVO  •  Verifying",
        "primary": (0.35, 0.65, 1.0),
        "secondary": (0.55, 0.38, 1.0),
    },
    "listening": {
        "title": "EVO  •  Listening",
        "primary": (0.18, 0.85, 1.0),
        "secondary": (0.72, 0.34, 1.0),
    },
    "thinking": {
        "title": "EVO  •  Thinking",
        "primary": (0.58, 0.42, 1.0),
        "secondary": (0.25, 0.78, 0.98),
    },
    "acting": {
        "title": "EVO  •  Working",
        "primary": (0.20, 0.90, 0.68),
        "secondary": (0.18, 0.72, 1.0),
    },
    "confirming": {
        "title": "EVO  •  Confirm",
        "primary": (1.0, 0.72, 0.22),
        "secondary": (1.0, 0.42, 0.32),
    },
}


class _OverlayView(AppKit.NSView):
    """Custom CoreGraphics/AppKit view rendering the animated Siri-style pill."""

    def initWithFrame_(self, frame):
        self = objc.super(_OverlayView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._state = "listening"
        self._subtitle = "Say a command..."
        self._level = 0.0
        self._phase = 0.0
        return self

    def setOverlayState_subtitle_level_(self, state, subtitle, level):
        self._state = state or "listening"
        self._subtitle = subtitle or ""
        self._level = max(0.0, min(1.0, float(level)))
        self.setNeedsDisplay_(True)

    def advancePhase_(self, delta):
        self._phase = (self._phase + float(delta)) % (2.0 * math.pi * 100.0)
        self.setNeedsDisplay_(True)

    def isOpaque(self):
        return False

    def drawRect_(self, dirty_rect):
        bounds = self.bounds()
        w = bounds.size.width
        h = bounds.size.height
        radius = h / 2.0

        style = _STATE_STYLES.get(self._state, _STATE_STYLES["listening"])
        r1, g1, b1 = style["primary"]
        r2, g2, b2 = style["secondary"]

        pill_path = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            AppKit.NSMakeRect(2.0, 2.0, w - 4.0, h - 4.0),
            radius - 2.0,
            radius - 2.0,
        )
        AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(
            0.07, 0.08, 0.12, 0.92
        ).setFill()
        pill_path.fill()

        rim_pulse = 0.45 + 0.25 * math.sin(self._phase * 1.8) + 0.30 * self._level
        AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(
            r1, g1, b1, min(0.95, rim_pulse)
        ).setStroke()
        pill_path.setLineWidth_(1.5)
        pill_path.stroke()

        cx = 30.0
        cy = h / 2.0
        base_r = 10.5
        wave = 0.5 + 0.5 * math.sin(self._phase * 2.6)
        amp = 2.0 * wave + 7.5 * self._level

        halo_r = base_r + 4.0 + amp
        halo = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
            AppKit.NSMakeRect(cx - halo_r, cy - halo_r, halo_r * 2.0, halo_r * 2.0)
        )
        AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(
            r2, g2, b2, 0.24 + 0.20 * self._level
        ).setFill()
        halo.fill()

        mid_r = base_r + 1.5 + amp * 0.55
        mid = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
            AppKit.NSMakeRect(cx - mid_r, cy - mid_r, mid_r * 2.0, mid_r * 2.0)
        )
        AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(
            r1, g1, b1, 0.45 + 0.25 * wave
        ).setFill()
        mid.fill()

        core_r = base_r * (0.72 + 0.14 * math.cos(self._phase * 3.1) + 0.18 * self._level)
        core = AppKit.NSBezierPath.bezierPathWithOvalInRect_(
            AppKit.NSMakeRect(cx - core_r, cy - core_r, core_r * 2.0, core_r * 2.0)
        )
        AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(
            min(1.0, r1 + 0.22),
            min(1.0, g1 + 0.22),
            min(1.0, b1 + 0.22),
            0.95,
        ).setFill()
        core.fill()

        if self._state in ("listening", "verifying", "confirming"):
            bar_x0 = w - 44.0
            for idx in range(4):
                bar_wave = 0.35 + 0.65 * abs(math.sin(self._phase * 3.2 + idx * 0.9))
                bar_h = max(4.0, (6.0 + 18.0 * self._level) * bar_wave)
                bx = bar_x0 + idx * 7.0
                by = cy - bar_h / 2.0
                bar = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    AppKit.NSMakeRect(bx, by, 3.5, bar_h),
                    1.75,
                    1.75,
                )
                color = (r1, g1, b1) if idx % 2 == 0 else (r2, g2, b2)
                AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(
                    color[0], color[1], color[2], 0.90
                ).setFill()
                bar.fill()

        text_x = 54.0
        text_w = w - text_x - 54.0

        pstyle = AppKit.NSMutableParagraphStyle.alloc().init()
        pstyle.setLineBreakMode_(AppKit.NSLineBreakByTruncatingTail)

        title_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.boldSystemFontOfSize_(13.0),
            AppKit.NSForegroundColorAttributeName: AppKit.NSColor.whiteColor(),
            AppKit.NSParagraphStyleAttributeName: pstyle,
        }
        title_str = Foundation.NSString.stringWithString_(style["title"])
        title_str.drawInRect_withAttributes_(
            AppKit.NSMakeRect(text_x, h - 25.0, text_w, 18.0),
            title_attrs,
        )

        sub_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(11.5),
            AppKit.NSForegroundColorAttributeName: (
                AppKit.NSColor.colorWithCalibratedWhite_alpha_(0.86, 0.85)
            ),
            AppKit.NSParagraphStyleAttributeName: pstyle,
        }
        sub_text = self._subtitle or "Speak naturally..."
        sub_str = Foundation.NSString.stringWithString_(sub_text)
        sub_str.drawInRect_withAttributes_(
            AppKit.NSMakeRect(text_x, 9.0, text_w, 16.0),
            sub_attrs,
        )


class _MainThreadBridge(Foundation.NSObject):
    """Objective-C bridge dispatching overlay updates, heartbeats, and shutdown on Main Thread."""

    def initWithOverlay_(self, overlay):
        self = objc.super(_MainThreadBridge, self).init()
        if self is None:
            return None
        self._overlay = overlay
        return self

    def applyPendingState_(self, _sender):
        self._overlay._apply_state_on_main()

    def animationTick_(self, _timer):
        self._overlay._tick_on_main()

    def signalHeartbeat_(self, _timer):
        self._overlay._check_signal_on_main()

    def stopApp_(self, _sender):
        self._overlay._shutdown_on_main()


class EvoOverlay:
    """Thread-safe controller for the Siri-style always-on-top EVO overlay."""

    PILL_WIDTH = 368.0
    PILL_HEIGHT = 56.0
    TOP_MARGIN = 12.0

    def __init__(self):
        self._lock = threading.Lock()
        self._visible = False
        self._state = "listening"
        self._subtitle = ""
        self._level = 0.0
        self._stopped = False
        self._interrupt_requested = threading.Event()
        self._on_interrupt: Optional[Callable[[], None]] = None

        self._app = None
        self._panel = None
        self._view = None
        self._timer = None
        self._heartbeat_timer = None
        self._bridge = None
        self._ready = threading.Event()

    def _build_panel_on_main(self):
        screen = AppKit.NSScreen.mainScreen() or AppKit.NSScreen.screens()[0]
        visible = screen.visibleFrame()
        x = visible.origin.x + (visible.size.width - self.PILL_WIDTH) / 2.0
        y = visible.origin.y + visible.size.height - self.PILL_HEIGHT - self.TOP_MARGIN
        frame = AppKit.NSMakeRect(x, y, self.PILL_WIDTH, self.PILL_HEIGHT)

        style_mask = (
            AppKit.NSWindowStyleMaskBorderless
            | AppKit.NSWindowStyleMaskNonactivatingPanel
        )
        panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            frame,
            style_mask,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        panel.setLevel_(Quartz.NSScreenSaverWindowLevel)
        panel.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary
            | AppKit.NSWindowCollectionBehaviorIgnoresCycle
        )
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(True)
        panel.setIgnoresMouseEvents_(True)
        panel.setHidesOnDeactivate_(False)
        panel.setFloatingPanel_(True)
        panel.setBecomesKeyOnlyIfNeeded_(True)
        # Keep EVO's pill invisible to screencapture / Vision OCR so EVO never clicks itself.
        panel.setSharingType_(AppKit.NSWindowSharingNone)

        view = _OverlayView.alloc().initWithFrame_(
            AppKit.NSMakeRect(0.0, 0.0, self.PILL_WIDTH, self.PILL_HEIGHT)
        )
        panel.setContentView_(view)
        panel.orderOut_(None)

        self._panel = panel
        self._view = view

    def _reposition_on_main(self):
        if self._panel is None:
            return
        screens = AppKit.NSScreen.screens()
        if not screens:
            return
        screen = AppKit.NSScreen.mainScreen() or screens[0]
        visible = screen.visibleFrame()
        x = visible.origin.x + (visible.size.width - self.PILL_WIDTH) / 2.0
        y = visible.origin.y + visible.size.height - self.PILL_HEIGHT - self.TOP_MARGIN
        self._panel.setFrameOrigin_(AppKit.NSMakePoint(x, y))

    def _start_timer_on_main(self):
        if self._timer is not None:
            return
        self._timer = AppKit.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0 / 30.0,
            self._bridge,
            "animationTick:",
            None,
            True,
        )

    def _stop_timer_on_main(self):
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None

    def _tick_on_main(self):
        if self._view is not None and self._panel is not None and self._panel.isVisible():
            self._view.advancePhase_(0.09)

    def _check_signal_on_main(self):
        if self._interrupt_requested.is_set() and not self._stopped:
            if self._on_interrupt is not None:
                try:
                    self._on_interrupt()
                except Exception:
                    pass
            self._shutdown_on_main()

    def _apply_state_on_main(self):
        if self._panel is None or self._view is None or self._stopped:
            return

        with self._lock:
            visible = self._visible
            state = self._state
            subtitle = self._subtitle
            level = self._level

        self._view.setOverlayState_subtitle_level_(state, subtitle, level)

        if visible:
            if not self._panel.isVisible():
                self._reposition_on_main()
                self._panel.orderFrontRegardless()
            self._start_timer_on_main()
        else:
            self._stop_timer_on_main()
            if self._panel.isVisible():
                self._panel.orderOut_(None)

    def _shutdown_on_main(self):
        self._stopped = True
        self._stop_timer_on_main()
        if self._heartbeat_timer is not None:
            self._heartbeat_timer.invalidate()
            self._heartbeat_timer = None
        if self._panel is not None:
            self._panel.orderOut_(None)
        if self._app is not None:
            self._app.stop_(None)
            event = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                AppKit.NSEventTypeApplicationDefined,
                AppKit.NSMakePoint(0.0, 0.0),
                0,
                0.0,
                0,
                None,
                0,
                0,
                0,
            )
            self._app.postEvent_atStart_(event, True)

    def _dispatch_update(self):
        if self._bridge is None or self._stopped:
            return
        self._bridge.performSelectorOnMainThread_withObject_waitUntilDone_(
            "applyPendingState:",
            None,
            False,
        )

    def show(self, state: str = "listening", subtitle: str = "", level: float = 0.0):
        """Show the always-on-top overlay in the requested visual state."""
        with self._lock:
            self._visible = True
            self._state = state
            self._subtitle = subtitle
            self._level = level
        self._dispatch_update()

    def update(
        self,
        state: Optional[str] = None,
        subtitle: Optional[str] = None,
        level: Optional[float] = None,
    ):
        """Update overlay state, text, or live mic level without changing visibility."""
        with self._lock:
            if state is not None:
                self._state = state
            if subtitle is not None:
                self._subtitle = subtitle
            if level is not None:
                self._level = level
        self._dispatch_update()

    def hide(self):
        """Hide the overlay immediately when EVO stops working or listening."""
        with self._lock:
            self._visible = False
            self._level = 0.0
        self._dispatch_update()

    def stop(self):
        """Hide the overlay and exit the AppKit main event loop."""
        with self._lock:
            self._visible = False
            self._stopped = True
        if self._bridge is not None:
            self._bridge.performSelectorOnMainThread_withObject_waitUntilDone_(
                "stopApp:",
                None,
                False,
            )

    def run_with_worker(
        self,
        worker_fn: Callable[[], None],
        on_interrupt: Optional[Callable[[], None]] = None,
    ):
        """Run the AppKit main loop on the main thread and worker_fn in a thread."""
        app = AppKit.NSApplication.sharedApplication()
        app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)

        self._app = app
        self._on_interrupt = on_interrupt
        self._bridge = _MainThreadBridge.alloc().initWithOverlay_(self)
        self._build_panel_on_main()

        self._heartbeat_timer = AppKit.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            0.2,
            self._bridge,
            "signalHeartbeat:",
            None,
            True,
        )
        self._ready.set()

        def handle_signal(_signum, _frame):
            self._interrupt_requested.set()
            if on_interrupt is not None:
                try:
                    on_interrupt()
                except Exception:
                    pass
            self.stop()

        prev_sigint = signal.getsignal(signal.SIGINT)
        prev_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)

        def runner():
            try:
                worker_fn()
            finally:
                self.stop()

        worker = threading.Thread(
            target=runner,
            name="EVO-RuntimeWorker",
            daemon=True,
        )
        worker.start()

        try:
            app.run()
        finally:
            signal.signal(signal.SIGINT, prev_sigint)
            signal.signal(signal.SIGTERM, prev_sigterm)
            worker.join(timeout=2)


if __name__ == "__main__":
    overlay = EvoOverlay()

    def demo():
        overlay.show(state="verifying", subtitle="Verifying speaker...")
        time.sleep(0.8)
        for step in range(12):
            overlay.show(
                state="listening",
                subtitle="Listening... Say a command",
                level=(step % 5) * 0.2,
            )
            time.sleep(0.06)
        overlay.update(state="thinking", subtitle="Understanding command...", level=0.0)
        time.sleep(0.5)
        overlay.update(state="acting", subtitle="Opening Safari...", level=0.0)
        time.sleep(0.5)
        overlay.hide()
        time.sleep(0.3)

    overlay.run_with_worker(demo)
    print("Overlay self-test completed cleanly.")

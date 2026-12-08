import re
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

from src.core.paths import get_data_dir

try:
    import AppKit
except ImportError:
    AppKit = None

try:
    import Quartz
except ImportError:
    Quartz = None


class MacController:
    """Control macOS applications, browsers, tabs, websites, timers, volume, media, keyboard, and mouse."""

    BROWSER_ALIASES = {
        "brave": "Brave Browser",
        "brave browser": "Brave Browser",
        "safari": "Safari",
        "chrome": "Google Chrome",
        "google chrome": "Google Chrome",
        "arc": "Arc",
        "edge": "Microsoft Edge",
        "microsoft edge": "Microsoft Edge",
        "firefox": "Firefox",
    }

    SEARCH_ENGINE_URLS = {
        "google": ("Google", "https://www.google.com/search?q={q}"),
        "youtube": ("YouTube", "https://www.youtube.com/results?search_query={q}"),
        "amazon": ("Amazon", "https://www.amazon.in/s?k={q}"),
        "flipkart": ("Flipkart", "https://www.flipkart.com/search?q={q}"),
        "github": ("GitHub", "https://github.com/search?q={q}"),
        "wikipedia": ("Wikipedia", "https://en.wikipedia.org/w/index.php?search={q}"),
        "reddit": ("Reddit", "https://www.reddit.com/search/?q={q}"),
        "maps": ("Google Maps", "https://www.google.com/maps/search/{q}"),
        "google maps": ("Google Maps", "https://www.google.com/maps/search/{q}"),
        "stackoverflow": ("Stack Overflow", "https://stackoverflow.com/search?q={q}"),
        "twitter": ("X", "https://x.com/search?q={q}"),
        "x": ("X", "https://x.com/search?q={q}"),
        "linkedin": ("LinkedIn", "https://www.linkedin.com/search/results/all/?keywords={q}"),
    }

    # Sites whose desktop web UI focuses the search bar via '/'.
    SLASH_SEARCH_SITES = {"youtube", "github", "reddit", "twitter", "x"}

    SITE_TITLE_KEYWORDS = (
        ("youtube", ("youtube",)),
        ("instagram", ("instagram",)),
        ("whatsapp", ("whatsapp",)),
        ("github", ("github",)),
        ("amazon", ("amazon",)),
        ("flipkart", ("flipkart",)),
        ("wikipedia", ("wikipedia",)),
        ("reddit", ("reddit",)),
        ("linkedin", ("linkedin",)),
        ("twitter", ("x.com", "twitter", " / x")),
        ("spotify", ("spotify",)),
        ("chatgpt", ("chatgpt",)),
        ("claude", ("claude",)),
        ("gmail", ("gmail", "inbox -")),
        ("netflix", ("netflix",)),
        ("google", ("google",)),
    )

    COMMON_ALIASES = {
        "finder": "Finder",
        "safari": "Safari",
        "chrome": "Google Chrome",
        "google chrome": "Google Chrome",
        "brave": "Brave Browser",
        "brave browser": "Brave Browser",
        "edge": "Microsoft Edge",
        "firefox": "Firefox",
        "arc": "Arc",
        "whatsapp": "WhatsApp",
        "mail": "Mail",
        "apple mail": "Mail",
        "notes": "Notes",
        "music": "Music",
        "apple music": "Music",
        "spotify": "Spotify",
        "calendar": "Calendar",
        "reminders": "Reminders",
        "clock": "Clock",
        "messages": "Messages",
        "facetime": "FaceTime",
        "photos": "Photos",
        "preview": "Preview",
        "settings": "System Settings",
        "system settings": "System Settings",
        "system preferences": "System Settings",
        "vscode": "Visual Studio Code",
        "vs code": "Visual Studio Code",
        "visual studio code": "Visual Studio Code",
        "code": "Visual Studio Code",
        "antigravity": "Antigravity IDE",
        "antigravity ide": "Antigravity IDE",
        "terminal": "Terminal",
        "iterm": "iTerm",
        "chatgpt": "ChatGPT",
        "claude": "Claude",
        "discord": "Discord",
        "slack": "Slack",
        "zoom": "zoom.us",
        "android studio": "Android Studio",
        "davinci": "DaVinci Resolve",
        "davinci resolve": "DaVinci Resolve",
        "activity monitor": "Activity Monitor",
        "calculator": "Calculator",
        "app store": "App Store",
    }

    APP_SEARCH_DIRS = (
        Path("/Applications"),
        Path("/System/Applications"),
        Path("/System/Applications/Utilities"),
        Path.home() / "Applications",
    )

    def __init__(self):
        self.data_dir = get_data_dir() / "screenshots"

        self.cancel_event = None
        self._automation_lock = threading.RLock()
        self._automation_depth = 0

        self._timers_lock = threading.Lock()
        self._active_timers: list[dict] = []

        self._installed_apps: dict[str, str] = {}
        self.allowed_apps: dict[str, str] = {}
        self.refresh_installed_apps()

        try:
            import pyautogui
            self.gui = pyautogui
            self.gui.FAILSAFE = False
        except ImportError:
            self.gui = None

    # --------------------------------------------------
    # INSTALLED APPLICATION & WINDOW CONTEXT DISCOVERY
    # --------------------------------------------------

    @staticmethod
    def _normalize_app_key(name: str) -> str:
        cleaned = re.sub(r"[\u200e\u200f\u202a-\u202e]", "", str(name))
        return re.sub(r"[^a-z0-9]+", " ", cleaned.lower()).strip()

    def refresh_installed_apps(self):
        """Scan standard macOS application folders for installed .app bundles."""
        discovered: dict[str, str] = {}

        for base_dir in self.APP_SEARCH_DIRS:
            if not base_dir.is_dir():
                continue
            try:
                for entry in base_dir.iterdir():
                    if entry.suffix.lower() == ".app":
                        norm = self._normalize_app_key(entry.stem)
                        if norm:
                            discovered.setdefault(norm, entry.stem)
                    elif entry.is_dir() and not entry.name.startswith("."):
                        try:
                            for sub in entry.iterdir():
                                if sub.suffix.lower() == ".app":
                                    norm = self._normalize_app_key(sub.stem)
                                    if norm:
                                        discovered.setdefault(norm, sub.stem)
                        except OSError:
                            continue
            except OSError:
                continue

        self._installed_apps = discovered

        merged = dict(discovered)
        for alias, target in self.COMMON_ALIASES.items():
            target_norm = self._normalize_app_key(target)
            if target_norm in discovered:
                merged[self._normalize_app_key(alias)] = discovered[target_norm]
            else:
                merged[self._normalize_app_key(alias)] = target
        self.allowed_apps = merged

    def resolve_app_name(self, app_name: str) -> str | None:
        """Resolve a user-spoken app name to an installed macOS application."""
        query = self._normalize_app_key(app_name)
        if not query:
            return None

        if query in self._installed_apps:
            return self._installed_apps[query]

        if query in self.COMMON_ALIASES:
            alias_target = self.COMMON_ALIASES[query]
            alias_norm = self._normalize_app_key(alias_target)
            if alias_norm in self._installed_apps:
                return self._installed_apps[alias_norm]

        self.refresh_installed_apps()

        if query in self._installed_apps:
            return self._installed_apps[query]

        if query in self.COMMON_ALIASES:
            alias_target = self.COMMON_ALIASES[query]
            alias_norm = self._normalize_app_key(alias_target)
            if alias_norm in self._installed_apps:
                return self._installed_apps[alias_norm]

        compact_query = query.replace(" ", "")
        for norm, stem in self._installed_apps.items():
            if norm.replace(" ", "") == compact_query:
                return stem

        word_pattern = re.compile(rf"(^|\s){re.escape(query)}(\s|$)")
        candidates = [
            stem for norm, stem in self._installed_apps.items()
            if word_pattern.search(norm)
        ]
        if candidates:
            return min(candidates, key=len)

        if len(query) >= 4:
            substr_candidates = [
                stem for norm, stem in self._installed_apps.items()
                if query in norm
            ]
            if substr_candidates:
                return min(substr_candidates, key=len)

        return None

    def resolve_browser_name(self, browser_name: str | None) -> str | None:
        """Resolve a browser name independently (e.g. Brave vs Safari)."""
        if not browser_name:
            return None
        key = self._normalize_app_key(browser_name)
        if key in self.BROWSER_ALIASES:
            canonical = self.BROWSER_ALIASES[key]
            return self.resolve_app_name(canonical) or canonical
        resolved = self.resolve_app_name(browser_name)
        if resolved and self._normalize_app_key(resolved) in {
            self._normalize_app_key(v) for v in self.BROWSER_ALIASES.values()
        }:
            return resolved
        return None

    def is_app_running(self, app_name: str) -> bool:
        """Return True if an app with localized name matching `app_name` is running."""
        target = self._normalize_app_key(app_name)
        if not target or AppKit is None:
            return False
        try:
            for app in AppKit.NSWorkspace.sharedWorkspace().runningApplications():
                loc = self._normalize_app_key(app.localizedName() or "")
                if loc == target:
                    return True
        except Exception:
            pass
        return False

    def get_frontmost_app(self) -> str | None:
        """Return the localized name of the frontmost macOS application."""
        if AppKit is not None:
            try:
                front = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
                if front is not None:
                    name = front.localizedName() or ""
                    cleaned = re.sub(r"[\u200e\u200f\u202a-\u202e]", "", str(name)).strip()
                    if cleaned:
                        return cleaned
            except Exception:
                pass
        return None

    def get_frontmost_browser(self) -> str | None:
        """Return the frontmost app if it is a known web browser, else None."""
        front = self.get_frontmost_app()
        if not front:
            return None
        return self.resolve_browser_name(front)

    def get_frontmost_window_title(self, owner_name: str | None = None) -> str:
        """Return the active window title (including browser tab title) via Quartz."""
        if Quartz is None:
            return ""
        target_owner = owner_name or self.get_frontmost_app()
        target_norm = self._normalize_app_key(target_owner) if target_owner else ""
        try:
            wins = Quartz.CGWindowListCopyWindowInfo(
                Quartz.kCGWindowListOptionOnScreenOnly
                | Quartz.kCGWindowListExcludeDesktopElements,
                Quartz.kCGNullWindowID,
            )
            for w in wins or ():
                if w.get("kCGWindowLayer", 0) != 0:
                    continue
                owner = str(w.get("kCGWindowOwnerName", "") or "")
                title = str(w.get("kCGWindowName", "") or "").strip()
                if not title:
                    continue
                if not target_norm or self._normalize_app_key(owner) == target_norm:
                    return title
        except Exception:
            pass
        return ""

    def detect_active_context(self) -> dict:
        """Identify the frontmost app, browser, active window title, and active site."""
        front_app = self.get_frontmost_app()
        front_browser = self.resolve_browser_name(front_app) if front_app else None
        title = self.get_frontmost_window_title(front_app)
        title_lower = title.lower()

        active_site = None
        if front_browser and title_lower:
            for site, keywords in self.SITE_TITLE_KEYWORDS:
                if any(kw in title_lower for kw in keywords):
                    active_site = site
                    break

        return {
            "front_app": front_app,
            "front_browser": front_browser,
            "window_title": title,
            "active_site": active_site,
        }

    def wait_for_context(self, expected_app=None, expected_site=None, timeout=2.5):
        """Wait briefly for a launched app or website tab to come into focus."""
        deadline = time.monotonic() + max(0.2, float(timeout))
        exp_app_norm = self._normalize_app_key(expected_app) if expected_app else None
        exp_site_norm = str(expected_site or "").lower().strip() or None

        while time.monotonic() < deadline:
            self._check_cancelled()
            ctx = self.detect_active_context()
            if exp_site_norm and ctx.get("active_site") == exp_site_norm:
                return ctx
            if exp_app_norm:
                front_norm = self._normalize_app_key(ctx.get("front_app") or "")
                if front_norm == exp_app_norm or (exp_app_norm in front_norm):
                    if not exp_site_norm:
                        return ctx
            time.sleep(0.15)
        return self.detect_active_context()

    # --------------------------------------------------
    # SESSION CANCELLATION
    # --------------------------------------------------

    def set_cancel_event(self, event):
        self.cancel_event = event

    def _check_cancelled(self):
        if (
            self.cancel_event is not None
            and self.cancel_event.is_set()
        ):
            raise InterruptedError(
                "EVO stopped because manual user input was detected."
            )

    @property
    def automation_active(self):
        with self._automation_lock:
            return self._automation_depth > 0

    @contextmanager
    def automation_context(self):
        self._check_cancelled()
        with self._automation_lock:
            self._automation_depth += 1
        try:
            yield
        finally:
            with self._automation_lock:
                self._automation_depth = max(0, self._automation_depth - 1)

    # --------------------------------------------------
    # COMMON HELPERS
    # --------------------------------------------------

    def _success(self, message, **extra):
        return {"success": True, "message": message, **extra}

    def _failure(self, message):
        return {"success": False, "message": message}

    def _require_gui(self):
        self._check_cancelled()
        if self.gui is None:
            raise RuntimeError(
                "PyAutoGUI is not installed. Install it using the integrated terminal."
            )

    # --------------------------------------------------
    # APPLICATION CONTROL
    # --------------------------------------------------

    def open_app(self, app_name):
        """Open any installed macOS application by name or alias."""
        self._check_cancelled()

        raw_name = str(app_name).strip()
        actual_name = self.resolve_app_name(raw_name) or raw_name

        if not actual_name:
            return self._failure("No application name provided.")

        try:
            self._check_cancelled()
            subprocess.run(
                ["open", "-a", actual_name],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            return self._success(f"Opened {actual_name}.", app=actual_name)

        except InterruptedError:
            raise

        except subprocess.CalledProcessError as error:
            stderr = error.stderr.strip()
            if "Unable to find application" in stderr:
                return self._failure(f"Could not find app {raw_name}.")
            return self._failure(stderr or str(error))

        except Exception as error:
            return self._failure(str(error))

    def close_app(self, app_name):
        """Quit any installed macOS application (except Finder)."""
        self._check_cancelled()

        raw_name = str(app_name).strip()
        actual_name = self.resolve_app_name(raw_name)

        if not actual_name:
            return self._failure(f"Could not find installed app {raw_name}.")

        if actual_name == "Finder":
            return self._failure("Finder cannot be closed using this controller.")

        script = f'tell application "{actual_name}" to quit'

        try:
            self._check_cancelled()
            subprocess.run(
                ["osascript", "-e", script],
                check=True,
                capture_output=True,
                text=True,
                timeout=8,
            )
            return self._success(f"Closed {actual_name}.", app=actual_name)

        except InterruptedError:
            raise

        except Exception as error:
            return self._failure(str(error))

    # --------------------------------------------------
    # FILE AND FOLDER CONTROL
    # --------------------------------------------------

    def open_path(self, path):
        self._check_cancelled()
        try:
            target = Path(path).expanduser().resolve(strict=True)
            self._check_cancelled()
            subprocess.run(
                ["open", str(target)],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            return self._success(f"Opened {target.name}.")

        except InterruptedError:
            raise

        except FileNotFoundError:
            return self._failure("File or folder does not exist.")

        except Exception as error:
            return self._failure(str(error))

    def open_folder(self, folder_path):
        self._check_cancelled()
        target = Path(folder_path).expanduser()
        if not target.is_dir():
            return self._failure("Folder does not exist.")
        return self.open_path(target)

    def open_file(self, file_path):
        self._check_cancelled()
        target = Path(file_path).expanduser()
        if not target.is_file():
            return self._failure("File does not exist.")
        return self.open_path(target)

    # --------------------------------------------------
    # WEB & BROWSER TAB CONTROL
    # --------------------------------------------------

    def open_website(self, url, browser=None):
        """Open a website URL in the requested browser, active browser, or default."""
        self._check_cancelled()

        url = url.strip()
        if not url:
            return self._failure("Website address is empty.")

        if not re.match(r"^https?://", url, re.IGNORECASE):
            url = "https://" + url

        if any(char.isspace() for char in url):
            return self._failure("Invalid website address.")

        target_browser = (
            self.resolve_browser_name(browser)
            if browser
            else self.get_frontmost_browser()
        )

        try:
            self._check_cancelled()
            cmd = ["open"]
            if target_browser:
                cmd.extend(["-a", target_browser])
            cmd.append(url)

            subprocess.run(
                cmd,
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            display_host = re.sub(r"^https?://(www\.)?", "", url, flags=re.I).split("/")[0]
            if target_browser:
                return self._success(
                    f"Opened {display_host} in {target_browser}.",
                    url=url,
                    browser=target_browser,
                )
            return self._success(f"Opened {display_host}.", url=url)

        except InterruptedError:
            raise

        except Exception as error:
            return self._failure(str(error))

    def search_web(self, query, engine="google", browser=None):
        """Open a web search on Google, YouTube, Amazon, GitHub, Wikipedia, etc."""
        self._check_cancelled()
        cleaned = str(query).strip()
        if not cleaned:
            return self._failure("Nothing to search.")

        engine_key = str(engine or "google").lower().strip()
        label, template = self.SEARCH_ENGINE_URLS.get(
            engine_key,
            self.SEARCH_ENGINE_URLS["google"],
        )
        url = template.format(q=quote_plus(cleaned))

        res = self.open_website(url, browser=browser)
        if res.get("success"):
            if res.get("browser"):
                return self._success(
                    f"Searched {label} for {cleaned} in {res['browser']}.",
                    url=url,
                )
            return self._success(f"Searched {label} for {cleaned}.", url=url)
        return res

    def _focus_target_browser(self, browser=None):
        """Ensure the requested browser is frontmost before sending a tab shortcut."""
        frontmost = self.get_frontmost_app()

        if browser:
            target = self.resolve_browser_name(browser)
            if not target:
                return None, f"Browser {browser} is not installed."
            if (
                not frontmost
                or self._normalize_app_key(frontmost) != self._normalize_app_key(target)
            ):
                subprocess.run(
                    ["open", "-a", target],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                time.sleep(0.18)
            return target, None

        return self.get_frontmost_browser() or frontmost, None

    def close_tab(self, browser=None, position=None):
        """Close the active, left, or right tab in the specified or frontmost browser."""
        try:
            self._require_gui()
            target, err = self._focus_target_browser(browser)
            if err:
                return self._failure(err)

            pos = str(position).lower().strip() if position else None

            with self.automation_context():
                if pos == "left":
                    self.gui.hotkey("ctrl", "shift", "tab")
                    time.sleep(0.08)
                    self.gui.hotkey("command", "w")
                elif pos == "right":
                    self.gui.hotkey("ctrl", "tab")
                    time.sleep(0.08)
                    self.gui.hotkey("command", "w")
                else:
                    self.gui.hotkey("command", "w")

            label = f"{pos} tab" if pos in ("left", "right") else "tab"
            if target:
                return self._success(f"Closed {label} in {target}.", browser=target)
            return self._success(f"Closed {label}.")

        except InterruptedError:
            raise

        except Exception as error:
            return self._failure(str(error))

    def switch_tab(self, direction="right", browser=None):
        """Switch to the left (previous) or right (next) tab."""
        try:
            self._require_gui()
            target, err = self._focus_target_browser(browser)
            if err:
                return self._failure(err)

            dir_norm = str(direction).lower().strip()
            with self.automation_context():
                if dir_norm == "left":
                    self.gui.hotkey("ctrl", "shift", "tab")
                else:
                    self.gui.hotkey("ctrl", "tab")

            if target:
                return self._success(f"Switched to {dir_norm} tab in {target}.", browser=target)
            return self._success(f"Switched to {dir_norm} tab.")

        except InterruptedError:
            raise

        except Exception as error:
            return self._failure(str(error))

    def new_tab(self, browser=None):
        """Open a new tab in the specified or frontmost browser."""
        try:
            self._require_gui()
            target, err = self._focus_target_browser(browser)
            if err:
                return self._failure(err)

            with self.automation_context():
                self.gui.hotkey("command", "t")

            if target:
                return self._success(f"Opened new tab in {target}.", browser=target)
            return self._success("Opened new tab.")

        except InterruptedError:
            raise

        except Exception as error:
            return self._failure(str(error))

    # --------------------------------------------------
    # KEYBOARD CONTROL
    # --------------------------------------------------

    def type_text(self, text, press_enter=False):
        """Paste text cleanly into the focused field and optionally press Enter."""
        try:
            self._require_gui()
            if not isinstance(text, str):
                return self._failure("Text must be a string.")
            if not text:
                return self._failure("Nothing to type.")

            self._check_cancelled()
            old_clipboard = subprocess.run(
                ["pbpaste"],
                capture_output=True,
                timeout=3,
            ).stdout

            try:
                self._check_cancelled()
                subprocess.run(
                    ["pbcopy"],
                    input=text.encode("utf-8"),
                    check=True,
                    timeout=3,
                )
                time.sleep(0.05)
                self._check_cancelled()
                with self.automation_context():
                    self.gui.hotkey("command", "v")
                    time.sleep(0.22)
                    if press_enter:
                        self.gui.press("return")
            finally:
                subprocess.run(
                    ["pbcopy"],
                    input=old_clipboard,
                    check=True,
                    timeout=3,
                )

            if press_enter:
                return self._success(f"Typed {text} and pressed enter.")
            return self._success(f"Typed {text}.")

        except InterruptedError:
            raise

        except Exception as error:
            return self._failure(str(error))

    def clear_text(self):
        """Select all text in the focused input and clear it."""
        try:
            self._require_gui()
            with self.automation_context():
                self.gui.hotkey("command", "a")
                time.sleep(0.05)
                self.gui.press("backspace")
            return self._success("Cleared text.")
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    def press_shortcut(self, *keys):
        try:
            self._require_gui()
            allowed_keys = {
                "command", "shift", "option", "ctrl",
                "enter", "return", "escape", "tab",
                "space", "backspace", "delete",
                "up", "down", "left", "right",
                "home", "end", "pageup", "pagedown",
                "[", "]", "=", "-", "+", "/", "~", ",", ".",
                "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
                "a", "b", "c", "d", "e", "f", "g", "h", "i", "j",
                "k", "l", "m", "n", "o", "p", "q", "r", "s", "t",
                "u", "v", "w", "x", "y", "z",
            }
            normalized = [key.lower().strip() for key in keys]
            if not normalized:
                return self._failure("No keys provided.")
            if any(key not in allowed_keys for key in normalized):
                return self._failure("Shortcut contains an unsupported key.")

            with self.automation_context():
                if len(normalized) == 1:
                    self.gui.press(normalized[0])
                else:
                    self.gui.hotkey(*normalized)

            return self._success(f"Pressed {' + '.join(normalized)}.")

        except InterruptedError:
            raise

        except Exception as error:
            return self._failure(str(error))

    # --------------------------------------------------
    # MOUSE CONTROL
    # --------------------------------------------------

    def move_mouse(self, x, y):
        """Move the mouse pointer smoothly to (x, y) without clicking."""
        try:
            self._require_gui()
            width, height = self.gui.size()
            if not (0 <= x < width and 0 <= y < height):
                return self._failure("Coordinates are outside the screen.")
            with self.automation_context():
                self.gui.moveTo(x=x, y=y, duration=0.2)
            return self._success(f"Moved mouse to ({x}, {y}).")
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    def click(self, x, y, button="left"):
        try:
            self._require_gui()
            if button not in ("left", "right", "middle"):
                return self._failure("Unsupported mouse button.")
            width, height = self.gui.size()
            if not (0 <= x < width and 0 <= y < height):
                return self._failure("Coordinates are outside the screen.")
            with self.automation_context():
                self.gui.click(x=x, y=y, button=button)
            return self._success(f"Clicked at ({x}, {y}).")
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    def click_current(self, button="left", clicks=1):
        """Click at the current mouse pointer position."""
        try:
            self._require_gui()
            with self.automation_context():
                self.gui.click(button=button, clicks=clicks)
            return self._success("Clicked at current position.")
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    def double_click(self, x, y):
        try:
            self._require_gui()
            width, height = self.gui.size()
            if not (0 <= x < width and 0 <= y < height):
                return self._failure("Coordinates are outside the screen.")
            with self.automation_context():
                self.gui.doubleClick(x=x, y=y)
            return self._success(f"Double-clicked at ({x}, {y}).")
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    def scroll(self, direction, amount=5):
        try:
            self._require_gui()
            if not isinstance(amount, int) or not 1 <= amount <= 20:
                return self._failure("Scroll amount must be between 1 and 20.")
            direction = direction.lower().strip()
            if direction not in ("up", "down"):
                return self._failure("Direction must be up or down.")
            scroll_amount = amount if direction == "up" else -amount
            with self.automation_context():
                self.gui.scroll(scroll_amount)
            return self._success(f"Scrolled {direction}.")
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    # --------------------------------------------------
    # TIMERS, NOTES, REMINDERS, AUDIO & MEDIA
    # --------------------------------------------------

    @staticmethod
    def _format_duration(seconds: int) -> str:
        seconds = max(0, int(seconds))
        if seconds >= 3600:
            hrs = seconds // 3600
            rem = (seconds % 3600) // 60
            return f"{hrs} hour{'s' if hrs != 1 else ''}" + (f" {rem} minutes" if rem else "")
        if seconds >= 60:
            mins = seconds // 60
            rem = seconds % 60
            return f"{mins} minute{'s' if mins != 1 else ''}" + (f" {rem} seconds" if rem else "")
        return f"{seconds} second{'s' if seconds != 1 else ''}"

    def set_timer(self, seconds: int, label: str = "EVO Timer", open_clock: bool = False):
        """Start a local countdown timer that alerts via notification and macOS `say`."""
        self._check_cancelled()
        try:
            total = int(seconds)
        except (TypeError, ValueError):
            return self._failure("Invalid timer duration.")

        if not 1 <= total <= 86400:
            return self._failure("Timer duration must be between 1 second and 24 hours.")

        if open_clock:
            try:
                subprocess.run(["open", "-a", "Clock"], capture_output=True, timeout=5)
            except Exception:
                pass

        human_dur = self._format_duration(total)
        end_at = time.monotonic() + total

        def on_expire():
            msg = f"{human_dur} timer finished."
            print(f"\n[EVO TIMER] {msg}")
            try:
                subprocess.run(
                    [
                        "osascript",
                        "-e",
                        f'display notification "{msg}" with title "EVO AI Timer" sound name "Glass"',
                    ],
                    capture_output=True,
                    timeout=5,
                )
            except Exception:
                pass
            try:
                subprocess.run(["say", "-r", "205", msg], capture_output=True, timeout=10)
            except Exception:
                pass

        timer = threading.Timer(total, on_expire)
        timer.daemon = True
        with self._timers_lock:
            self._active_timers = [r for r in self._active_timers if r["timer"].is_alive()]
            self._active_timers.append(
                {
                    "timer": timer,
                    "end_at": end_at,
                    "duration": total,
                    "label": label,
                }
            )
        timer.start()

        return self._success(f"Timer set for {human_dur}.")

    def show_timers(self, open_clock: bool = True):
        """Report remaining time on active EVO timers and optionally open Clock."""
        self._check_cancelled()
        now = time.monotonic()
        with self._timers_lock:
            self._active_timers = [r for r in self._active_timers if r["timer"].is_alive()]
            records = list(self._active_timers)

        if open_clock:
            try:
                subprocess.run(["open", "-a", "Clock"], capture_output=True, timeout=5)
            except Exception:
                pass

        if not records:
            if open_clock:
                return self._success("No active EVO timers. Opened Clock app.")
            return self._success("No active EVO timers right now.")

        summaries = []
        for idx, rec in enumerate(records, start=1):
            rem = max(0, round(rec["end_at"] - now))
            orig = self._format_duration(rec["duration"])
            rem_str = self._format_duration(rem)
            if len(records) == 1:
                summaries.append(f"{rem_str} remaining on your {orig} timer")
            else:
                summaries.append(f"Timer {idx} ({orig}): {rem_str} left")

        return self._success(". ".join(summaries) + ".")

    def cancel_timers(self):
        """Cancel any active EVO timers."""
        with self._timers_lock:
            count = len([r for r in self._active_timers if r["timer"].is_alive()])
            for r in self._active_timers:
                r["timer"].cancel()
            self._active_timers.clear()
        if count:
            return self._success(f"Cancelled {count} timer{'s' if count != 1 else ''}.")
        return self._success("No active timers.")

    def create_note(self, text: str):
        """Create a new local note in Apple Notes."""
        self._check_cancelled()
        body = str(text or "").strip()
        if not body:
            return self._failure("No note text provided.")
        escaped = body.replace("\\", "\\\\").replace('"', '\\"')
        script = (
            'tell application "Notes"\n'
            f'    make new note at folder "Notes" with properties {{body:"{escaped}"}}\n'
            'end tell'
        )
        try:
            subprocess.run(
                ["osascript", "-e", script],
                check=True,
                capture_output=True,
                text=True,
                timeout=8,
            )
            return self._success("Saved note in Notes.")
        except Exception as error:
            return self._failure(f"Could not create note: {error}")

    def create_reminder(self, title: str):
        """Create a local reminder in Apple Reminders."""
        self._check_cancelled()
        name = str(title or "").strip()
        if not name:
            return self._failure("No reminder text provided.")
        escaped = name.replace("\\", "\\\\").replace('"', '\\"')
        script = (
            'tell application "Reminders"\n'
            f'    make new reminder with properties {{name:"{escaped}"}}\n'
            'end tell'
        )
        try:
            subprocess.run(
                ["osascript", "-e", script],
                check=True,
                capture_output=True,
                text=True,
                timeout=8,
            )
            return self._success(f"Added reminder: {name}.")
        except Exception as error:
            return self._failure(f"Could not create reminder: {error}")

    def get_volume_status(self) -> dict:
        """Read current macOS output volume (0-100) and muted state."""
        res = subprocess.run(
            ["osascript", "-e", "get volume settings"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        raw = res.stdout.strip()
        vol_match = re.search(r"output volume:(\d+)", raw)
        muted_match = re.search(r"output muted:(true|false)", raw, re.I)
        return {
            "volume": int(vol_match.group(1)) if vol_match else 50,
            "muted": (muted_match.group(1).lower() == "true") if muted_match else False,
        }

    def adjust_volume(self, mode=None, level=None, delta=None):
        """Adjust macOS output volume by mode ('up','down','mute','unmute','max','half','status'), exact level (0-100), or delta."""
        self._check_cancelled()
        mode_norm = str(mode or "").lower().strip()

        try:
            if level is not None:
                try:
                    target = int(level)
                except (TypeError, ValueError):
                    return self._failure("Invalid volume percentage.")
                target = max(0, min(100, target))
                script = (
                    f"set volume output volume {target} without output muted"
                    if target > 0
                    else "set volume output volume 0 with output muted"
                )
                subprocess.run(
                    ["osascript", "-e", script],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return self._success(f"Set volume to {target} percent.", volume=target)

            if mode_norm == "status":
                st = self.get_volume_status()
                mute_note = " (muted)" if st["muted"] else ""
                return self._success(f"Volume is at {st['volume']} percent{mute_note}.", **st)

            if mode_norm == "max":
                return self.adjust_volume(level=100)
            if mode_norm == "half":
                return self.adjust_volume(level=50)
            if mode_norm == "low":
                return self.adjust_volume(level=15)

            if mode_norm in ("mute", "unmute"):
                script = (
                    "set volume with output muted"
                    if mode_norm == "mute"
                    else "set volume without output muted"
                )
                subprocess.run(
                    ["osascript", "-e", script],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                msg = "Muted volume." if mode_norm == "mute" else "Unmuted volume."
                return self._success(msg)

            if mode_norm in ("up", "down") or delta is not None:
                st = self.get_volume_status()
                step = 15 if delta is None else abs(int(delta))
                step = max(1, min(100, step))
                if delta is not None and mode_norm not in ("up", "down"):
                    target = st["volume"] + int(delta)
                elif mode_norm == "down":
                    target = st["volume"] - step
                else:
                    target = st["volume"] + step
                target = max(0, min(100, target))

                script = (
                    f"set volume output volume {target} without output muted"
                    if mode_norm == "up" or (delta is not None and int(delta) > 0)
                    else f"set volume output volume {target}"
                )
                subprocess.run(
                    ["osascript", "-e", script],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                verb = "Increased" if target >= st["volume"] else "Decreased"
                return self._success(f"{verb} volume to {target} percent.", volume=target)

            return self._failure("Unsupported volume mode.")

        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    def _run_applescript_media(self, app_name: str, command: str, steps: int = 1) -> dict | None:
        """Control Spotify or Apple Music directly via AppleScript."""
        step_sec = max(5, min(120, int(steps) * 10))
        script_map = {
            "play_pause": f'tell application "{app_name}" to playpause',
            "play": f'tell application "{app_name}" to play',
            "pause": f'tell application "{app_name}" to pause',
            "stop": f'tell application "{app_name}" to pause',
            "next": f'tell application "{app_name}" to next track',
            "previous": f'tell application "{app_name}" to previous track',
            "seek_forward": (
                f'tell application "{app_name}" to set player position to '
                f'((player position) + {step_sec})'
            ),
            "seek_backward": (
                f'tell application "{app_name}" to set player position to '
                f'(if (player position) > {step_sec} then (player position) - {step_sec} else 0)'
            ),
            "mute": f'tell application "{app_name}" to set sound volume to 0',
            "unmute": f'tell application "{app_name}" to set sound volume to 80',
        }
        script = script_map.get(command)
        if not script:
            return None
        try:
            subprocess.run(
                ["osascript", "-e", script],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
            label = command.replace("_", " ").title()
            return self._success(f"{label} in {app_name}.")
        except Exception:
            return None

    def media_control(self, command: str, steps: int = 1):
        """Control playback in YouTube/browser, Spotify, Music, or active media player."""
        self._check_cancelled()
        cmd = str(command or "").lower().strip()
        try:
            repeat = max(1, min(10, int(steps or 1)))
        except (TypeError, ValueError):
            repeat = 1

        ctx = self.detect_active_context()
        front = ctx.get("front_app") or ""
        front_norm = self._normalize_app_key(front)
        active_site = ctx.get("active_site")
        front_browser = ctx.get("front_browser")

        # 1. Direct AppleScript when Spotify or Apple Music is frontmost, or running while no video site is focused.
        if "spotify" in front_norm or "music" in front_norm:
            app_name = "Spotify" if "spotify" in front_norm else "Music"
            res = self._run_applescript_media(app_name, cmd, steps=repeat)
            if res is not None:
                return res

        if not active_site and not front_browser:
            for candidate in ("Spotify", "Music"):
                if self.is_app_running(candidate):
                    res = self._run_applescript_media(candidate, cmd, steps=repeat)
                    if res is not None:
                        return res

        # 2. Browser / YouTube / video player keyboard controls.
        try:
            self._require_gui()
            with self.automation_context():
                if active_site == "youtube":
                    if cmd in ("play_pause", "play", "pause", "stop"):
                        self.gui.press("k")
                    elif cmd == "next":
                        self.gui.hotkey("shift", "n")
                    elif cmd == "previous":
                        self.gui.hotkey("shift", "p")
                    elif cmd == "seek_forward":
                        for _ in range(repeat):
                            self.gui.press("l")
                            time.sleep(0.05)
                    elif cmd == "seek_backward":
                        for _ in range(repeat):
                            self.gui.press("j")
                            time.sleep(0.05)
                    elif cmd in ("mute", "unmute"):
                        self.gui.press("m")
                    elif cmd == "fullscreen":
                        self.gui.press("f")
                    elif cmd == "exit_fullscreen":
                        self.gui.press("escape")
                    elif cmd == "theater_mode":
                        self.gui.press("t")
                    elif cmd == "captions":
                        self.gui.press("c")
                    elif cmd == "speed_up":
                        self.gui.hotkey("shift", ".")
                    elif cmd == "slow_down":
                        self.gui.hotkey("shift", ",")
                    else:
                        return self._failure("Unsupported media command.")
                    return self._success(f"Media {cmd.replace('_', ' ')} on YouTube.")

                if cmd in ("play_pause", "play", "pause", "stop"):
                    self.gui.press("space")
                elif cmd == "next":
                    self.gui.hotkey("shift", "n")
                elif cmd == "previous":
                    self.gui.hotkey("shift", "p")
                elif cmd == "seek_forward":
                    for _ in range(repeat):
                        self.gui.press("right")
                        time.sleep(0.05)
                elif cmd == "seek_backward":
                    for _ in range(repeat):
                        self.gui.press("left")
                        time.sleep(0.05)
                elif cmd in ("mute", "unmute"):
                    return self.adjust_volume(cmd)
                elif cmd == "fullscreen":
                    self.gui.press("f")
                elif cmd == "exit_fullscreen":
                    self.gui.press("escape")
                elif cmd == "captions":
                    self.gui.press("c")
                else:
                    return self._failure("Unsupported media command.")

            return self._success(f"Media {cmd.replace('_', ' ')}.")
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    # --------------------------------------------------
    # SCREEN OBSERVATION
    # --------------------------------------------------

    def take_screenshot(self):
        try:
            self._require_gui()
            self.data_dir.mkdir(parents=True, exist_ok=True)
            filename = (
                "screen_"
                + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                + ".png"
            )
            screenshot_path = self.data_dir / filename
            self._check_cancelled()
            screenshot = self.gui.screenshot()
            screenshot.save(screenshot_path)
            return self._success("Screenshot saved locally.", path=str(screenshot_path))
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

    def get_screen_size(self):
        try:
            self._require_gui()
            width, height = self.gui.size()
            return self._success(
                "Screen dimensions retrieved.",
                width=width,
                height=height,
            )
        except InterruptedError:
            raise
        except Exception as error:
            return self._failure(str(error))

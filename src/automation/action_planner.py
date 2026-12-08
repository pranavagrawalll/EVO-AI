import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from mlx_lm import stream_generate

_UNSET = object()


class ActionPlanner:
    """Fast hybrid (deterministic + screen-aware local Qwen3 + multi-step) planner."""

    MAX_STEPS = 15

    COMMON_FOLDERS = {
        "downloads": "~/Downloads",
        "download": "~/Downloads",
        "desktop": "~/Desktop",
        "documents": "~/Documents",
        "document": "~/Documents",
        "pictures": "~/Pictures",
        "photos folder": "~/Pictures",
        "movies": "~/Movies",
        "videos": "~/Movies",
        "home": "~",
    }

    COMMON_WEBSITES = {
        "youtube": "https://www.youtube.com",
        "google": "https://www.google.com",
        "gmail": "https://mail.google.com",
        "google mail": "https://mail.google.com",
        "github": "https://github.com",
        "chatgpt": "https://chatgpt.com",
        "claude": "https://claude.ai",
        "gemini": "https://gemini.google.com",
        "instagram": "https://www.instagram.com",
        "facebook": "https://www.facebook.com",
        "twitter": "https://x.com",
        "x": "https://x.com",
        "linkedin": "https://www.linkedin.com",
        "reddit": "https://www.reddit.com",
        "netflix": "https://www.netflix.com",
        "amazon": "https://www.amazon.in",
        "flipkart": "https://www.flipkart.com",
        "wikipedia": "https://www.wikipedia.org",
        "google maps": "https://maps.google.com",
        "maps": "https://maps.google.com",
        "google drive": "https://drive.google.com",
        "drive": "https://drive.google.com",
        "google docs": "https://docs.google.com",
        "google sheets": "https://sheets.google.com",
        "stackoverflow": "https://stackoverflow.com",
        "stack overflow": "https://stackoverflow.com",
        "whatsapp web": "https://web.whatsapp.com",
        "notion": "https://www.notion.so",
        "canva": "https://www.canva.com",
    }

    SEARCH_SITES = {
        "youtube": "youtube",
        "google": "google",
        "amazon": "amazon",
        "flipkart": "flipkart",
        "github": "github",
        "wikipedia": "wikipedia",
        "reddit": "reddit",
        "google maps": "maps",
        "maps": "maps",
        "stackoverflow": "stackoverflow",
        "stack overflow": "stackoverflow",
        "twitter": "twitter",
        "x": "x",
        "linkedin": "linkedin",
    }

    SEARCHABLE_ACTIVE_SITES = {
        "youtube", "instagram", "whatsapp", "github", "amazon", "flipkart",
        "wikipedia", "reddit", "linkedin", "twitter", "spotify", "chatgpt", "claude",
    }

    SEARCHABLE_APPS = {
        "whatsapp": ("command", "f"),
        "spotify": ("command", "k"),
        "notes": ("command", "f"),
        "messages": ("command", "f"),
        "slack": ("command", "k"),
        "discord": ("command", "k"),
        "finder": ("command", "f"),
        "visual studio code": ("command", "p"),
        "antigravity ide": ("command", "p"),
        "mail": ("command", "f"),
    }

    BROWSER_NAMES = {
        "brave browser": "Brave Browser",
        "brave": "Brave Browser",
        "safari": "Safari",
        "google chrome": "Google Chrome",
        "chrome": "Google Chrome",
        "microsoft edge": "Microsoft Edge",
        "edge": "Microsoft Edge",
        "arc": "Arc",
        "firefox": "Firefox",
    }

    IN_PAGE_UI_SECTIONS = {
        "message", "messages", "dm", "dms", "direct", "inbox", "chat", "chats",
        "search", "search bar", "search box", "explore", "reels", "reel",
        "notifications", "notification", "profile", "home", "feed", "stories",
        "create", "subscriptions", "shorts", "library", "history", "trending",
        "liked", "saved",
    }

    SHORTCUT_MAP = {
        "copy": ["command", "c"],
        "copy that": ["command", "c"],
        "paste": ["command", "v"],
        "paste it": ["command", "v"],
        "cut": ["command", "x"],
        "undo": ["command", "z"],
        "redo": ["command", "shift", "z"],
        "select all": ["command", "a"],
        "save": ["command", "s"],
        "refresh": ["command", "r"],
        "reload": ["command", "r"],
        "refresh page": ["command", "r"],
        "reload page": ["command", "r"],
        "find": ["command", "f"],
        "go back": ["command", "["],
        "back": ["command", "["],
        "go forward": ["command", "]"],
        "forward": ["command", "]"],
        "reopen tab": ["command", "shift", "t"],
        "reopen closed tab": ["command", "shift", "t"],
        "zoom in": ["command", "="],
        "zoom out": ["command", "-"],
        "minimize window": ["command", "m"],
        "minimize": ["command", "m"],
        "full screen": ["ctrl", "command", "f"],
        "fullscreen": ["ctrl", "command", "f"],
        "switch window": ["command", "~"],
        "press enter": ["return"],
        "hit enter": ["return"],
        "enter": ["return"],
        "press escape": ["escape"],
        "escape": ["escape"],
        "press backspace": ["backspace"],
        "backspace": ["backspace"],
        "press tab": ["tab"],
        "press space": ["space"],
    }

    COMMAND_STARTER_WORDS = {
        "open", "launch", "start", "run", "show", "display", "close", "quit", "exit",
        "click", "tap", "press", "select", "double", "right", "move", "hover", "point",
        "type", "write", "dictate", "clear", "erase", "search", "google", "scroll",
        "set", "cancel", "stop", "create", "make", "take", "note", "remind", "pause",
        "play", "resume", "continue", "next", "previous", "prev", "skip", "rewind",
        "fast", "forward", "seek", "volume", "increase", "decrease", "lower", "raise",
        "louder", "quieter", "softer", "mute", "unmute", "silence", "turn", "switch",
        "new", "add", "reopen", "go", "copy", "paste", "cut", "undo", "redo",
        "refresh", "reload", "save", "minimize", "fullscreen", "full", "theater",
        "captions", "subtitles", "speed", "slow", "wait", "sleep", "repeat",
        "explain", "describe", "summarize", "what", "who", "how", "why",
    }

    SENSITIVE_INTENT_PATTERN = re.compile(
        r"\b(send|bhejo|bhej|delete\s+(?:the\s+|my\s+)?(?:file|folder|document|photo|video|email|message)|"
        r"remove\s+(?:the\s+|my\s+)?(?:file|folder)|purchase|buy|order|pay|payment|kharido|khareed)\b",
        re.IGNORECASE,
    )

    SPATIAL_CLEANER = re.compile(
        r"\b(?:from|on|in|at)?\s*(?:the\s+)?(?:left|right|top|bottom)\s*(?:side|column|panel|corner|part|half)?\b",
        re.IGNORECASE,
    )

    CHAT_PREFIX_CLEANER = re.compile(
        r"^(?:the\s+)?(?:chat\s+named|chat\s+with|group\s+named|contact\s+named|"
        r"person\s+named|user\s+named|channel\s+named|account\s+named|"
        r"chat\s+of|chat|group|contact)\s+",
        re.IGNORECASE,
    )

    UI_NOISE_CLEANER = re.compile(
        r"\b(?:the|a|an|displayed\s+on\s+the\s+screen|visible\s+on\s+the\s+screen|"
        r"shown\s+on\s+the\s+screen|on\s+the\s+screen|on\s+screen|"
        r"displayed|visible|shown|showing|appearing|currently|present|once|"
        r"(?:of|in|on)\s+(?:instagram|youtube|whatsapp|google|spotify|github|the\s+page|this\s+page|this\s+app)|"
        r"section|button|btn|option|icon|menu|link|page|panel|field|bar|box)\b",
        re.IGNORECASE,
    )

    ASR_FIXES = (
        (re.compile(r"\bpositive\s+video\b", re.IGNORECASE), "pause the video"),
        (re.compile(r"\bclose\s+(this|the|my|left|right)\s+cup\b", re.IGNORECASE), r"close \1 tab"),
        (re.compile(r"\bstop\s+evil\b", re.IGNORECASE), "stop evo"),
        (re.compile(r"\bhey\s+evil\b", re.IGNORECASE), "hey evo"),
    )

    def __init__(self, brain, controller, screen_interaction=None):
        self.brain = brain
        self.controller = controller
        self.screen_interaction = screen_interaction
        self.last_plan = None
        self.last_target = None

        self.system_prompt = (
            "You are EVO AI, a smart screen-aware local macOS assistant. Return JSON only.\n"
            "For a single command return ONE action object. For a multi-step command (2 to 15 steps) return:\n"
            '{"steps":[<action1>,<action2>,...]}\n'
            "Supported action objects:\n"
            '- {"action":"click_text","target":"<visible text>","region":"left|right|top|bottom|null"}\n'
            '- {"action":"click_viewport","x":0.4,"y":0.42,"label":"video"}\n'
            '- {"action":"move_to_text","target":"<visible text>","region":null}\n'
            '- {"action":"double_click_text","target":"<visible text>"}\n'
            '- {"action":"right_click_text","target":"<visible text>"}\n'
            '- {"action":"type_text","text":"...","target":"<optional visible field>","press_enter":false}\n'
            '- {"action":"clear_text","target":null}\n'
            '- {"action":"search_active_page","query":"..."}\n'
            '- {"action":"search_web","query":"...","engine":"google|youtube|amazon|flipkart|github|wikipedia|reddit|maps|twitter|linkedin","browser":null}\n'
            '- {"action":"search_in_app","app":"<app name or null>","query":"..."}\n'
            '- {"action":"open_app","app":"<any macOS app>"}\n'
            '- {"action":"open_website","url":"https://...","browser":null}\n'
            '- {"action":"close_tab","browser":null,"position":"left|right|null"}\n'
            '- {"action":"switch_tab","direction":"left|right","browser":null}\n'
            '- {"action":"new_tab","browser":null}\n'
            '- {"action":"open_folder","path":"~/Downloads"}\n'
            '- {"action":"open_file","path":"~/..."}\n'
            '- {"action":"scroll","direction":"up|down","amount":5}\n'
            '- {"action":"press_shortcut","keys":["command","r"]}\n'
            '- {"action":"set_timer","seconds":30,"open_clock":false}\n'
            '- {"action":"show_timers","open_clock":true}\n'
            '- {"action":"cancel_timers"}\n'
            '- {"action":"create_note","text":"..."}\n'
            '- {"action":"create_reminder","title":"..."}\n'
            '- {"action":"adjust_volume","mode":"up|down|mute|unmute|max|half|low|status|null","level":null,"delta":null}\n'
            '- {"action":"media_control","command":"play|pause|play_pause|next|previous|seek_forward|seek_backward|mute|unmute|fullscreen|exit_fullscreen|theater_mode|captions|speed_up|slow_down","steps":1}\n'
            '- {"action":"wait","seconds":1.0}\n'
            '- {"action":"take_screenshot"}\n'
            '- {"action":"describe_screen","question":"..."}\n'
            '- {"action":"answer","response":"<concise helpful answer>"}\n'
            '- {"action":"close_app","app":"<app name>"}\n'
            '- {"action":"none","message":"<brief reason>"}\n'
            "Rules: Use Visible Screen Elements, Frontmost App, and Active Window Title! "
            "When user asks to search WITHOUT naming Google while YouTube/Instagram/WhatsApp/Spotify is already open, use search_active_page! "
            "For general questions or explanations (not asking to automate), return action='answer'. "
            "Never substitute Safari for Brave. Never delete files, make purchases, or send messages/emails autonomously. Output valid JSON only."
        )

    def _check_cancelled(self):
        event = getattr(self.controller, "cancel_event", None)
        if event is not None and event.is_set():
            raise InterruptedError(
                "EVO session cancelled by manual user input."
            )

    @staticmethod
    def _strip_punctuation(text: str) -> str:
        return re.sub(r"[.!?,।]+$", "", text.strip()).strip()

    @classmethod
    def _normalize_spoken_command(cls, text: str) -> str:
        cleaned = str(text or "").strip()
        for pattern, repl in cls.ASR_FIXES:
            cleaned = pattern.sub(repl, cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()

    @classmethod
    def _extract_region(cls, text: str) -> tuple[str | None, str]:
        lower = text.lower()
        region = None
        if re.search(r"\b(?:left|lift)\b", lower):
            region = "left"
        elif re.search(r"\bright\b", lower):
            region = "right"
        elif re.search(r"\btop\b", lower):
            region = "top"
        elif re.search(r"\bbottom\b", lower):
            region = "bottom"

        cleaned = cls.SPATIAL_CLEANER.sub(" ", text)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return region, cleaned

    @classmethod
    def _clean_ui_target(cls, text: str) -> tuple[str, str | None]:
        region, without_spatial = cls._extract_region(text)
        cleaned = cls.UI_NOISE_CLEANER.sub(" ", without_spatial)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        cleaned = cls.CHAT_PREFIX_CLEANER.sub("", cleaned).strip()
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned.lower() in {"magnifying glass", "search glass", "magnifying"}:
            cleaned = "search"
        return cleaned, region

    @classmethod
    def _extract_browser(cls, text: str) -> tuple[str | None, str]:
        lower = text.lower()
        for key in sorted(cls.BROWSER_NAMES.keys(), key=len, reverse=True):
            pattern = re.compile(
                rf"\b(?:in|on|from|inside|me|mein|ke|ka)?\s*{re.escape(key)}\b(?:\s+(?:me|mein|par|pe|ke|ka))?",
                re.IGNORECASE,
            )
            if re.search(rf"\b{re.escape(key)}\b", lower):
                stripped = pattern.sub(" ", text, count=1)
                stripped = re.sub(r"\s+", " ", stripped).strip()
                return cls.BROWSER_NAMES[key], stripped
        return None, text

    @staticmethod
    def _parse_timer_seconds(text: str) -> int | None:
        total = 0
        matched = False
        for num_str, unit in re.findall(
            r"(\d+)\s*(hours?|hrs?|hr|h|minutes?|mins?|min|m|seconds?|secs?|sec|s)\b",
            text,
            re.IGNORECASE,
        ):
            matched = True
            val = int(num_str)
            u = unit.lower()
            if u.startswith("h"):
                total += val * 3600
            elif u.startswith("m"):
                total += val * 60
            else:
                total += val
        return total if matched and total > 0 else None

    @staticmethod
    def _extract_tab_side(text: str) -> str | None:
        lower = text.lower()
        if re.search(r"\b(left|lift|previous|prev|baayein|bayan|pichla)\b", lower):
            return "left"
        if re.search(r"\b(right|write|next|daayein|dayan|agla)\b", lower):
            return "right"
        return None

    def _starts_like_command(self, clause: str) -> bool:
        cleaned = re.sub(r"^(?:step\s*\d+\s*[:.)-]?\s*|\d+\s*[.):-]\s*|please\s+)+", "", clause.strip(), flags=re.I)
        if not cleaned:
            return False
        words = re.findall(r"[a-z]+", cleaned.lower())
        if not words:
            return False
        if words[0] in self.COMMAND_STARTER_WORDS:
            return True
        if len(words) >= 2 and words[0] in {"first", "second", "third", "last"}:
            return words[1] in self.COMMAND_STARTER_WORDS
        # Hinglish clauses ending with action verbs ("youtube kholo", "awaaz badhao", "video pause karo")
        if re.search(r"\b(?:kholo|khol\s*do|band\s*karo|band\s*kardo|badhao|kam\s*karo|roko|chalao|dabao|click\s*karo|dikhao|scroll\s*karo)\b", cleaned, re.I):
            return True
        return False

    def _split_compound_clauses(self, raw: str) -> list[str]:
        """Split a multi-step instruction into sequential ordered clauses while protecting single commands."""
        text = str(raw or "").strip()
        if not text:
            return []

        # Strip polite sentence lead-ins like "First ", "Afterwards ", etc. when splitting numbered steps
        numbered = re.split(r"(?:^|\s+)(?:\d+[.)]\s+|step\s+\d+\s*[:.)-]\s*)", text, flags=re.I)
        numbered = [self._strip_punctuation(c) for c in numbered if c and c.strip()]
        if len(numbered) >= 2 and all(self._starts_like_command(c) for c in numbered):
            return numbered[: self.MAX_STEPS]

        # Split on explicit sequence markers first: ';', newline, ', then', 'then', 'and then', 'after that', 'uske baad', 'aur fir'
        seq_parts = re.split(
            r"\s*(?:;|\n+|,\s*(?:and\s+)?then\s+|\band\s+then\s+|\bafter\s+that\s+|\buske\s+baad\s+|\baur\s+ph?ir\s+|,\s*ph?ir\s+|\s+then\s+)\s*",
            text,
            flags=re.IGNORECASE,
        )

        # Further split individual parts on ', and ', ', ', or ' and ' ONLY if both sides look like separate commands.
        final_clauses: list[str] = []
        for part in seq_parts:
            sub_parts = re.split(r"\s*(?:,\s*(?:and\s+)?|\s+and\s+)\s*", part, flags=re.IGNORECASE)
            merged: list[str] = []
            for seg in sub_parts:
                seg_clean = self._strip_punctuation(seg)
                if not seg_clean:
                    continue
                if merged and not self._starts_like_command(seg_clean):
                    # Belongs with the previous phrase (e.g. "search Tom and Jerry", "type apples and bananas")
                    merged[-1] = f"{merged[-1]} and {seg_clean}"
                elif merged and re.match(r"^(?:press\s+enter|hit\s+enter|enter)$", seg_clean, re.I) and re.match(r"^(?:type|write|dictate)\b", merged[-1], re.I):
                    merged[-1] = f"{merged[-1]} and {seg_clean}"
                else:
                    merged.append(seg_clean)
            final_clauses.extend(merged)

        final_clauses = [self._strip_punctuation(c) for c in final_clauses if c and c.strip()]
        if len(final_clauses) >= 2 and all(self._starts_like_command(c) for c in final_clauses):
            return final_clauses[: self.MAX_STEPS]
        return [text]

    def _looks_multi_step(self, text: str) -> bool:
        return len(self._split_compound_clauses(text)) >= 2

    def _resolve_open_target(
        self,
        target: str,
        browser: str | None = None,
        context: dict | None = None,
    ) -> dict | None:
        ctx = context or {}
        front_browser = ctx.get("front_browser")
        front_app = ctx.get("front_app")

        cleaned = self._strip_punctuation(target)
        cleaned = re.sub(
            r"\b(?:in\s+)?(?:a\s+)?new\s+tab\b",
            "",
            cleaned,
            flags=re.I,
        ).strip()

        if re.search(
            r"\b(section|button|btn|option|menu|link|page|icon|panel|screen|bar|box|chat|group|contact|video)\b",
            cleaned,
            re.IGNORECASE,
        ):
            ui_target, region = self._clean_ui_target(cleaned)
            if ui_target:
                return {"action": "click_text", "target": ui_target, "region": region}

        cleaned = re.sub(r"\b(app|application|website|site|folder)\b", "", cleaned, flags=re.I).strip()
        if not cleaned:
            return None

        lower = cleaned.lower()
        lower_no_the = re.sub(r"^(?:the|my)\s+", "", lower).strip()

        if (front_browser or browser) and lower_no_the in self.IN_PAGE_UI_SECTIONS:
            return {"action": "click_text", "target": lower_no_the, "region": None}

        if lower_no_the in self.COMMON_FOLDERS:
            return {"action": "open_folder", "path": self.COMMON_FOLDERS[lower_no_the]}

        if re.match(r"^https?://", lower) or re.match(
            r"^[a-z0-9-]+(\.[a-z0-9-]+)+(/.*)?$", lower
        ):
            return {"action": "open_website", "url": cleaned, "browser": browser}

        if browser is not None and lower_no_the in self.COMMON_WEBSITES:
            return {
                "action": "open_website",
                "url": self.COMMON_WEBSITES[lower_no_the],
                "browser": browser,
            }

        resolved_app = self.controller.resolve_app_name(lower_no_the)
        if resolved_app is not None:
            return {"action": "open_app", "app": resolved_app}

        if lower_no_the in self.COMMON_WEBSITES:
            return {
                "action": "open_website",
                "url": self.COMMON_WEBSITES[lower_no_the],
                "browser": browser,
            }

        ui_target, region = self._clean_ui_target(cleaned)
        if ui_target and (front_app or front_browser or region):
            return {"action": "click_text", "target": ui_target, "region": region}

        return None

    def _fast_plan_volume(self, lower: str) -> dict | None:
        if re.search(r"\b(?:what|check|current|kitna|status)\b.*\bvolume\b|\bvolume\s+(?:kitna|status|level)\b", lower):
            return {"action": "adjust_volume", "mode": "status"}

        m_exact = re.match(
            r"^(?:please\s+)?(?:(?:set|keep|put|make)\s+(?:the\s+)?(?:volume|sound|awaaz)\s+(?:to|at)?|volume(?:\s+ko)?)\s+(\d{1,3})\s*(?:%|percent)?(?:\s+kar\s*do|\s+kardo|\s+pe|\s+par)?$",
            lower,
        )
        if m_exact:
            lvl = max(0, min(100, int(m_exact.group(1))))
            return {"action": "adjust_volume", "level": lvl}

        if re.match(r"^(?:full|max|maximum)\s+(?:volume|sound)$|^volume\s+(?:full|max)\s*(?:kar\s*do|karo)?$", lower):
            return {"action": "adjust_volume", "mode": "max", "level": 100}
        if re.match(r"^half\s+(?:volume|sound)$|^volume\s+(?:half|aadha)\s*(?:kar\s*do|karo)?$", lower):
            return {"action": "adjust_volume", "mode": "half", "level": 50}
        if re.match(r"^(?:min|minimum|lowest)\s+(?:volume|sound)$", lower):
            return {"action": "adjust_volume", "mode": "low", "level": 15}

        if re.match(r"^(?:mute(?:\s+(?:the\s+)?(?:volume|sound|audio|system|mac))?|silence|awaaz\s+band\s*(?:karo|kardo)?)$", lower):
            return {"action": "adjust_volume", "mode": "mute"}
        if re.match(r"^(?:unmute(?:\s+(?:the\s+)?(?:volume|sound|audio|system|mac))?|sound\s+on|awaaz\s+chalu\s*(?:karo|kardo)?)$", lower):
            return {"action": "adjust_volume", "mode": "unmute"}

        m_up = re.match(
            r"^(?:please\s+)?(?:increase|raise|turn\s+up|volume\s+up|louder|make\s+it\s+louder|awaaz\s+(?:thod[ia]\s+)?badhao)"
            r"(?:\s+(?:the\s+)?(?:volume|sound|audio))?(?:\s+(?:by\s+)?(\d{1,2})\s*(?:%|percent)?)?$",
            lower,
        )
        if m_up or re.match(r"^volume\s+(?:up|badhao|increase|more|higher)$", lower):
            delta = int(m_up.group(1)) if (m_up and m_up.group(1)) else None
            return {"action": "adjust_volume", "mode": "up", "delta": delta}

        m_down = re.match(
            r"^(?:please\s+)?(?:decrease|lower|reduce|turn\s+down|volume\s+down|quieter|softer|make\s+it\s+quieter|awaaz\s+(?:thod[ia]\s+)?kam\s*(?:karo|kardo)?)"
            r"(?:\s+(?:the\s+)?(?:volume|sound|audio))?(?:\s+(?:by\s+)?(\d{1,2})\s*(?:%|percent)?)?$",
            lower,
        )
        if m_down or re.match(r"^volume\s+(?:down|kam\s*(?:karo|kardo)?|decrease|lower)$", lower):
            delta = int(m_down.group(1)) if (m_down and m_down.group(1)) else None
            return {"action": "adjust_volume", "mode": "down", "delta": delta}

        return None

    def _fast_plan_media(self, lower: str) -> dict | None:
        media_nouns = r"(?:the\s+|this\s+|current\s+|my\s+)?(?:video|song|track|music|playback|audio|player|it)"

        if re.match(rf"^(?:please\s+)?pause(?:\s+{media_nouns})?$|^stop\s+(?:the\s+|this\s+)?(?:video|song|music|playback)$|^(?:video|gaana|gana)\s+(?:pause\s*karo|roko|band\s*karo)$", lower):
            return {"action": "media_control", "command": "pause"}

        if re.match(rf"^(?:please\s+)?(?:play|resume|continue)(?:\s+{media_nouns})?$|^(?:video|gaana|gana)\s+(?:play\s*karo|chalu\s*karo|chalao)$", lower):
            return {"action": "media_control", "command": "play"}

        if re.match(r"^(?:play\s*pause|toggle\s+playback)$", lower):
            return {"action": "media_control", "command": "play_pause"}

        if re.match(r"^(?:next\s+(?:song|track|video|episode)|skip\s+(?:this\s+|the\s+)?(?:song|track|video)|agla\s+(?:gaana|gana|video))$", lower):
            return {"action": "media_control", "command": "next"}

        if re.match(r"^(?:(?:previous|prev|last)\s+(?:song|track|video|episode)|pichla\s+(?:gaana|gana|video))$", lower):
            return {"action": "media_control", "command": "previous"}

        m_fwd = re.match(
            r"^(?:please\s+)?(?:fast\s+forward|seek\s+forward|forward|skip\s+(?:ahead|forward))"
            r"(?:\s+(?:by\s+)?(\d+)\s*(?:seconds?|secs?|s)?)?(?:\s+(?:the\s+|this\s+)?video)?$",
            lower,
        )
        if m_fwd or re.match(r"^(?:video\s+)?aage\s+badhao$", lower):
            secs = int(m_fwd.group(1)) if (m_fwd and m_fwd.group(1)) else 10
            steps = max(1, min(10, round(secs / 10)))
            return {"action": "media_control", "command": "seek_forward", "steps": steps}

        m_rev = re.match(
            r"^(?:please\s+)?(?:rewind|seek\s+backward|backward|skip\s+back(?:ward)?|go\s+back)"
            r"(?:\s+(?:by\s+)?(\d+)\s*(?:seconds?|secs?|s))(?:\s+(?:in\s+(?:the\s+|this\s+)?video))?$",
            lower,
        )
        if m_rev or re.match(r"^(?:rewind(?:\s+(?:the\s+|this\s+)?video)?|video\s+peeche\s+karo|peeche\s+karo)$", lower):
            secs = int(m_rev.group(1)) if (m_rev and m_rev.group(1)) else 10
            steps = max(1, min(10, round(secs / 10)))
            return {"action": "media_control", "command": "seek_backward", "steps": steps}

        if re.match(r"^(?:mute\s+(?:the\s+|this\s+)?(?:video|player|youtube|tab))$", lower):
            return {"action": "media_control", "command": "mute"}
        if re.match(r"^(?:unmute\s+(?:the\s+|this\s+)?(?:video|player|youtube|tab))$", lower):
            return {"action": "media_control", "command": "unmute"}
        if re.match(r"^(?:full\s*screen\s+(?:the\s+|this\s+)?video|video\s+full\s*screen)$", lower):
            return {"action": "media_control", "command": "fullscreen"}
        if re.match(r"^(?:exit|leave|close)\s+full\s*screen$", lower):
            return {"action": "media_control", "command": "exit_fullscreen"}
        if re.match(r"^(?:theater|theatre)\s+mode$", lower):
            return {"action": "media_control", "command": "theater_mode"}
        if re.match(r"^(?:(?:turn\s+(?:on|off)|toggle|show|hide)\s+)?(?:captions|subtitles)$", lower):
            return {"action": "media_control", "command": "captions"}
        if re.match(r"^(?:speed\s+up(?:\s+(?:the\s+|this\s+)?video)?|play\s+faster)$", lower):
            return {"action": "media_control", "command": "speed_up"}
        if re.match(r"^(?:slow\s+down(?:\s+(?:the\s+|this\s+)?video)?|play\s+slower)$", lower):
            return {"action": "media_control", "command": "slow_down"}

        return None

    def _fast_plan(self, user_command: str, context: dict | None = None, allow_compound_guard: bool = True) -> dict | None:
        """Resolve direct English/Hinglish single commands deterministically in <2ms."""
        ctx = context or {}
        front_app = ctx.get("front_app")
        active_site = ctx.get("active_site")

        raw = self._strip_punctuation(self._normalize_spoken_command(user_command))
        lower = raw.lower()

        if allow_compound_guard and self._looks_multi_step(raw):
            return None

        if self.SENSITIVE_INTENT_PATTERN.search(lower):
            return None

        if re.match(r"^(?:repeat(?:\s+(?:that|last\s+command))?|do\s+(?:that|it)\s+again|fir\s+se\s+karo)$", lower):
            if isinstance(self.last_plan, dict):
                return dict(self.last_plan)

        m_wait = re.match(r"^(?:please\s+)?(?:wait|pause)\s+(?:for\s+)?(\d+(?:\.\d+)?)\s*(seconds?|secs?|s)$", lower)
        if m_wait:
            secs = max(0.2, min(30.0, float(m_wait.group(1))))
            return {"action": "wait", "seconds": secs}

        # Timer show/create/cancel
        if re.search(r"\btimer\b", lower):
            if re.search(r"\b(cancel|stop|clear|delete|band)\b", lower):
                return {"action": "cancel_timers"}
            if re.search(r"\b(display|show|check|dikhao|saved|remaining|status)\b", lower) and not re.search(r"\bset\b", lower):
                return {"action": "show_timers", "open_clock": True}
            secs = self._parse_timer_seconds(lower)
            if secs is not None:
                open_clock = bool(re.search(r"\b(?:clock|display|show)\b", lower))
                return {"action": "set_timer", "seconds": secs, "open_clock": open_clock}

        # Volume & Media (checked BEFORE generic click/open rules)
        vol_plan = self._fast_plan_volume(lower)
        if vol_plan is not None:
            return vol_plan

        media_plan = self._fast_plan_media(lower)
        if media_plan is not None:
            return media_plan

        # Screen description / summarize
        if re.match(r"^(?:please\s+)?(?:describe|explain|summarize)\s+(?:my\s+|the\s+|this\s+)?(?:screen|page|window).*$", lower):
            return {"action": "describe_screen", "question": raw}

        m_rem = re.match(
            r"^(?:please\s+)?(?:remind\s+me\s+to|set\s+(?:a\s+)?reminder\s+(?:to|for)?|create\s+(?:a\s+)?reminder\s+(?:to|for)?)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_rem:
            return {"action": "create_reminder", "title": m_rem.group(1).strip()}

        m_note = re.match(
            r"^(?:please\s+)?(?:take\s+(?:a\s+)?note|create\s+(?:a\s+)?note|make\s+(?:a\s+)?note|note\s+down)(?:\s+(?:that|saying|:))?\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_note:
            return {"action": "create_note", "text": m_note.group(1).strip()}

        m_clear = re.match(
            r"^(?:please\s+)?(?:clear|erase|delete|remove|empty)\s+(?:the\s+|this\s+|all\s+)?(?:text|search|input|box|query|everything|it)"
            r"(?:\s+(?:in|from|on)\s+(.+))?$",
            raw,
            re.IGNORECASE,
        )
        if m_clear:
            target_part = m_clear.group(1)
            target = self._clean_ui_target(target_part)[0] if target_part else None
            return {"action": "clear_text", "target": target or None}

        if re.match(r"^(?:text\s+(?:clear|saaf|hata|mita)\s*karo|clear\s+it|erase\s+it)$", lower):
            return {"action": "clear_text", "target": None}

        m_move = re.match(
            r"^(?:please\s+)?(?:move(?:\s+(?:the\s+)?(?:mouse\s+pointer|mouse\s+cursor|mouse|cursor|pointer))?\s+(?:to|over|on)|hover(?:\s+(?:over|on))?|point\s+(?:to|at))\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_move:
            target, region = self._clean_ui_target(m_move.group(1))
            if target:
                return {"action": "move_to_text", "target": target, "region": region}

        if re.match(r"^(?:double\s*click|right\s*click|click)\s*(?:here)?$", lower):
            if lower.startswith("double"):
                return {"action": "click_current", "button": "left", "clicks": 2}
            if lower.startswith("right"):
                return {"action": "click_current", "button": "right", "clicks": 1}
            return {"action": "click_current", "button": "left", "clicks": 1}

        if re.match(r"^(?:please\s+)?click\s+(?:on\s+)?(?:the\s+|this\s+)?(?:video|player)(?:\s+once)?$", lower):
            return {"action": "click_viewport", "x": 0.4, "y": 0.42, "label": "video"}

        m_dclick = re.match(r"^(?:please\s+)?double\s+click(?:\s+on)?\s+(.+)$", raw, re.IGNORECASE)
        if m_dclick:
            target, region = self._clean_ui_target(m_dclick.group(1))
            if target:
                return {"action": "double_click_text", "target": target, "region": region}

        m_rclick = re.match(r"^(?:please\s+)?right\s+click(?:\s+on)?\s+(.+)$", raw, re.IGNORECASE)
        if m_rclick:
            target, region = self._clean_ui_target(m_rclick.group(1))
            if target:
                return {"action": "right_click_text", "target": target, "region": region}

        m_go_ui = re.match(
            r"^(?:please\s+)?go\s+(?:in|into|to)\s+(?:the\s+)?(.+?\b(?:bar|box|section|button|menu|icon|field|panel|area)\b.*)$",
            raw,
            re.IGNORECASE,
        )
        if m_go_ui:
            target, region = self._clean_ui_target(m_go_ui.group(1))
            if target:
                return {"action": "click_text", "target": target, "region": region}

        m_click = re.match(
            r"^(?:please\s+)?(?:again\s+)?(?:click(?:\s+on)?|tap(?:\s+on)?|press(?:\s+on)?|select|go\s+to)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_click:
            cand = m_click.group(1).strip()
            if f"press {cand.lower()}" in self.SHORTCUT_MAP:
                return {"action": "press_shortcut", "keys": self.SHORTCUT_MAP[f"press {cand.lower()}"]}
            target, region = self._clean_ui_target(cand)
            if target and target.lower() not in self.COMMON_WEBSITES:
                return {"action": "click_text", "target": target, "region": region}

        m_click_hi = re.match(
            r"^(.+?)\s+(?:par\s+click\s+karo|pe\s+click\s+karo|dabao|click\s+karo)$",
            raw,
            re.IGNORECASE,
        )
        if m_click_hi:
            target, region = self._clean_ui_target(m_click_hi.group(1))
            if target:
                return {"action": "click_text", "target": target, "region": region}

        if re.match(r"^(?:take\s+(?:a\s+)?)?screenshot(?:\s+lo)?$", lower):
            return {"action": "take_screenshot"}

        if lower in self.SHORTCUT_MAP:
            return {"action": "press_shortcut", "keys": self.SHORTCUT_MAP[lower]}

        m_open_new_tab = re.match(
            r"^(?:please\s+)?(?:open|launch)\s+(.+?)\s+(?:in|on)\s+(?:a\s+)?new\s+tab(?:\s+(?:in|on)\s+(.+))?$",
            raw,
            re.IGNORECASE,
        )
        if m_open_new_tab:
            site_part = m_open_new_tab.group(1).strip()
            browser_part = m_open_new_tab.group(2)
            browser, stripped_site = self._extract_browser(
                f"{site_part} {browser_part or ''}".strip()
            )
            plan = self._resolve_open_target(
                stripped_site if browser else site_part,
                browser=browser,
                context=ctx,
            )
            if plan is not None:
                return plan

        if re.search(r"\b(tab|tabs)\b", lower):
            browser, remainder = self._extract_browser(raw)
            rem_lower = remainder.lower()
            side = self._extract_tab_side(rem_lower)

            if re.search(
                r"\b(close|shut|band\s*karo|band\s*kardo|band\s*kr|band|hat[ao]+)\b",
                rem_lower,
            ):
                return {"action": "close_tab", "browser": browser, "position": side}

            if re.search(r"\b(new|open|add|naya|kholo|khol\s*do|launch)\b", rem_lower):
                if side == "right" and re.search(r"\bto\s+write\b", rem_lower):
                    return {"action": "new_tab", "browser": browser}
                if re.search(r"\b(new|add|naya)\b", rem_lower):
                    return {"action": "new_tab", "browser": browser}

            if re.search(r"\b(switch|go\s+to|move\s+to|next|previous|prev)\b", rem_lower) or side in (
                "left",
                "right",
            ):
                return {
                    "action": "switch_tab",
                    "direction": side or "right",
                    "browser": browser,
                }

            if re.search(r"\b(new|open|add|naya|kholo|khol\s*do|launch)\b", rem_lower):
                return {"action": "new_tab", "browser": browser}

        m_search_target = re.match(
            r"^(?:please\s+)?search(?:\s+for)?\s+(.+?)\s+(?:on|in)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_search_target:
            query_part = m_search_target.group(1).strip()
            dest_raw = m_search_target.group(2).strip()
            browser, dest_no_browser = self._extract_browser(dest_raw)
            dest_clean = re.sub(
                r"\b(?:app|website|site|dot\s*com|\.com)\b",
                "",
                dest_no_browser or dest_raw,
                flags=re.I,
            ).strip().lower()

            if active_site and dest_clean == active_site:
                return {"action": "search_active_page", "query": query_part}

            if dest_clean in self.SEARCH_SITES:
                return {
                    "action": "search_web",
                    "query": query_part,
                    "engine": self.SEARCH_SITES[dest_clean],
                    "browser": browser,
                }

            app_match = self.controller.resolve_app_name(dest_clean)
            if app_match is not None:
                return {"action": "search_in_app", "app": app_match, "query": query_part}

            return {"action": "search_in_app", "app": None, "query": query_part, "site": dest_clean}

        if re.match(r"^search\s+youtube$", lower):
            return {"action": "open_website", "url": self.COMMON_WEBSITES["youtube"], "browser": None}
        if re.match(r"^search\s+google$", lower):
            return {"action": "open_website", "url": self.COMMON_WEBSITES["google"], "browser": None}

        m_google = re.match(
            r"^(?:search\s+(?:on\s+)?google(?:\s+for)?|google)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_google:
            browser, query = self._extract_browser(m_google.group(1).strip())
            return {
                "action": "search_web",
                "query": query or m_google.group(1).strip(),
                "engine": "google",
                "browser": browser,
            }

        m_yt = re.match(
            r"^(?:search\s+(?:on\s+)?youtube\s+(?:for\s+)?|youtube\s+(?:par|pe)\s+search\s+(?:karo\s+)?)(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_yt:
            query_part = m_yt.group(1).strip()
            if active_site == "youtube":
                return {"action": "search_active_page", "query": query_part}
            browser, query = self._extract_browser(query_part)
            return {
                "action": "search_web",
                "query": query or query_part,
                "engine": "youtube",
                "browser": browser,
            }

        m_search = re.match(
            r"^(?:please\s+)?search(?:\s+for)?\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_search:
            q_raw = m_search.group(1).strip()
            if re.match(r"^(?:section|bar|box|icon)\b", q_raw, re.IGNORECASE):
                return {"action": "click_text", "target": "search", "region": None}

            if active_site in self.SEARCHABLE_ACTIVE_SITES:
                return {"action": "search_active_page", "query": q_raw}

            front_norm = self.controller._normalize_app_key(front_app or "")
            if front_norm in self.SEARCHABLE_APPS:
                return {"action": "search_active_page", "query": q_raw}

            browser, query = self._extract_browser(q_raw)
            return {
                "action": "search_web",
                "query": query or q_raw,
                "engine": "google",
                "browser": browser,
            }

        m_open = re.match(
            r"^(?:please\s+)?(?:open|launch|start|run|show)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_open:
            target_part = m_open.group(1).strip()
            browser, stripped_target = self._extract_browser(target_part)
            if browser is not None and not stripped_target:
                return {"action": "open_app", "app": browser}
            plan = self._resolve_open_target(
                stripped_target if browser else target_part,
                browser=browser,
                context=ctx,
            )
            if plan is not None:
                return plan

        m_kholo = re.match(r"^(.+?)\s+(?:kholo|khol\s+do|open\s+karo)$", raw, re.IGNORECASE)
        if m_kholo:
            target_part = m_kholo.group(1).strip()
            browser, stripped_target = self._extract_browser(target_part)
            if browser is not None and not stripped_target:
                return {"action": "open_app", "app": browser}
            plan = self._resolve_open_target(
                stripped_target if browser else target_part,
                browser=browser,
                context=ctx,
            )
            if plan is not None:
                return plan

        m_close = re.match(
            r"^(?:please\s+)?(?:close|quit|exit)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_close:
            target = re.sub(r"\b(app|application)\b", "", m_close.group(1), flags=re.I).strip()
            resolved = self.controller.resolve_app_name(target)
            if resolved is not None:
                return {"action": "close_app", "app": resolved}

        m_band = re.match(r"^(.+?)\s+(?:band\s+karo|band\s+kardo)$", raw, re.IGNORECASE)
        if m_band:
            target = re.sub(r"\b(app|application)\b", "", m_band.group(1), flags=re.I).strip()
            resolved = self.controller.resolve_app_name(target)
            if resolved is not None:
                return {"action": "close_app", "app": resolved}

        m_scroll = re.match(
            r"^(?:please\s+)?scroll\s+(up|down)(?:\s+(?:by\s+)?(\d+))?$",
            lower,
        )
        if m_scroll:
            amount = int(m_scroll.group(2)) if m_scroll.group(2) else 5
            amount = max(1, min(20, amount))
            return {"action": "scroll", "direction": m_scroll.group(1), "amount": amount}

        if re.match(r"^(?:upar|up)\s+scroll\s+karo$", lower):
            return {"action": "scroll", "direction": "up", "amount": 5}
        if re.match(r"^(?:neeche|niche|down)\s+scroll\s+karo$", lower):
            return {"action": "scroll", "direction": "down", "amount": 5}

        m_type = re.match(r"^(?:please\s+)?(?:type|write|dictate)\s+(.+)$", raw, re.IGNORECASE)
        if m_type:
            body = m_type.group(1).strip()
            press_enter = False
            m_enter = re.match(
                r"^(.+?)\s+(?:and\s+)?(?:press\s+enter|hit\s+enter|and\s+search|and\s+enter)$",
                body,
                re.IGNORECASE,
            )
            if m_enter:
                body = m_enter.group(1).strip()
                press_enter = True

            target = None
            m_in = re.match(
                r"^(.+?)\s+(?:in|into)\s+(?:the\s+)?(search(?:\s+bar|\s+box|\s+section)?|message\s+box|chat\s+box)$",
                body,
                re.IGNORECASE,
            )
            if m_in:
                body = m_in.group(1).strip()
                target = self._clean_ui_target(m_in.group(2))[0] or "search"

            return {
                "action": "type_text",
                "text": body,
                "target": target,
                "press_enter": press_enter,
            }

        if len(raw.split()) == 1 and lower not in self.SHORTCUT_MAP:
            return {"action": "none", "message": "Please give a complete command."}

        return None

    @staticmethod
    def _extract_complete_json(text: str) -> str | None:
        start = text.find("{")
        if start == -1:
            return None
        depth = 0
        in_string = False
        escape = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if escape:
                escape = False
                continue
            if ch == "\\" and in_string:
                escape = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if not in_string:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        return text[start : idx + 1]
        return None

    def _ask_llm_plan(self, user_command: str, ctx: dict, include_screen: bool = True, max_tokens: int = 160) -> dict:
        screen_summary = ""
        if include_screen and self.screen_interaction is not None:
            screen_summary = self.screen_interaction.get_screen_context(max_items=30)

        context_lines = [
            f"Frontmost app: {ctx.get('front_app') or 'unknown'}.",
            f"Active window title: {ctx.get('window_title') or 'unknown'}.",
            (
                f"Active frontmost browser: {ctx.get('front_browser')} (site: {ctx.get('active_site') or 'unknown'})."
                if ctx.get("front_browser")
                else "No browser is currently frontmost."
            ),
        ]
        if screen_summary:
            context_lines.append(f"Visible screen elements: {screen_summary}")

        messages = [
            {"role": "system", "content": f"{self.system_prompt}\n" + "\n".join(context_lines)},
            {"role": "user", "content": user_command},
        ]

        try:
            prompt = self.brain.tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
        except TypeError:
            prompt = self.brain.tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
            )

        generated = ""

        for chunk in stream_generate(
            self.brain.model,
            self.brain.tokenizer,
            prompt=prompt,
            max_tokens=max_tokens,
        ):
            self._check_cancelled()
            generated += chunk.text
            cleaned = re.sub(r"<think>.*?</think>", "", generated, flags=re.DOTALL)
            json_blob = self._extract_complete_json(cleaned)
            if json_blob is not None:
                return json.loads(json_blob)

        generated = re.sub(
            r"<think>.*?</think>",
            "",
            generated,
            flags=re.DOTALL,
        ).strip()

        json_blob = self._extract_complete_json(generated)
        if not json_blob:
            raise ValueError("Could not understand the command.")

        return json.loads(json_blob)

    def _get_plan(
        self,
        user_command,
        front_browser=_UNSET,
        active_site=_UNSET,
        front_app=_UNSET,
        include_screen: bool = True,
    ):
        self._check_cancelled()
        normalized_cmd = self._normalize_spoken_command(user_command)

        ctx = self.controller.detect_active_context()
        if front_browser is not _UNSET:
            ctx["front_browser"] = front_browser
        if active_site is not _UNSET:
            ctx["active_site"] = active_site
        if front_app is not _UNSET:
            ctx["front_app"] = front_app

        fast = self._fast_plan(normalized_cmd, context=ctx)
        if fast is not None:
            return fast

        return self._ask_llm_plan(
            normalized_cmd,
            ctx=ctx,
            include_screen=include_screen,
            max_tokens=520 if self._looks_multi_step(normalized_cmd) else 180,
        )

    def _confirmation_prompt(self, user_command, plan):
        """Require explicit confirmation ONLY for genuinely sensitive commands."""
        action = plan.get("action")

        if action == "close_app":
            app = str(plan.get("app", "")).strip()
            return f"Close {app}? Say yes or no."

        if self.SENSITIVE_INTENT_PATTERN.search(user_command):
            if action == "type_text":
                return "Type this text for a sensitive action? Say yes or no."
            if action in {"open_website", "open_folder", "open_file"}:
                return "Proceed with this sensitive action? Say yes or no."

        return None

    def _request_confirmation(self, prompt_text, confirm_fn):
        self._check_cancelled()
        if confirm_fn is None:
            return False
        return bool(confirm_fn(prompt_text))

    def _execute_click_with_fallbacks(self, target, confirm_fn=None, region=None):
        """Click matching screen text; handle search-bar shortcut and WhatsApp chat search fallbacks."""
        if self.screen_interaction is None:
            return self._failure("Screen interaction is not initialized.")

        res = self.screen_interaction.click_text(
            target,
            confirm_fn=confirm_fn,
            region=region,
        )
        if res.get("success"):
            return res

        if res.get("not_found_on_screen"):
            clean = res.get("cleaned_query", target).lower().strip()
            ctx = self.controller.detect_active_context()
            active_site = ctx.get("active_site")
            front_app = ctx.get("front_app") or ""
            front_norm = self.controller._normalize_app_key(front_app)

            if clean == "search" and active_site in self.controller.SLASH_SEARCH_SITES:
                self.controller.press_shortcut("/")
                return self.controller._success(f"Focused search bar in {active_site}.")

            if clean == "search" and front_norm in self.SEARCHABLE_APPS:
                self.controller.press_shortcut(*self.SEARCHABLE_APPS[front_norm])
                return self.controller._success(f"Focused search in {front_app}.")

            if "whatsapp" in front_norm:
                self.controller.press_shortcut("command", "f")
                time.sleep(0.15)
                self.controller.clear_text()
                type_res = self.controller.type_text(clean, press_enter=False)
                if type_res.get("success"):
                    time.sleep(0.45)
                    self.controller.press_shortcut("down")
                    time.sleep(0.08)
                    self.controller.press_shortcut("enter")
                    return self.controller._success(f"Opened WhatsApp chat {clean}.")
        return res

    def _execute_search_active_page(self, query):
        """Search inside the currently open browser page or app without opening a new tab."""
        query = str(query or "").strip()
        if not query:
            return self._failure("Nothing to search.")

        ctx = self.controller.detect_active_context()
        active_site = ctx.get("active_site")
        front_app = ctx.get("front_app") or "current window"
        front_norm = self.controller._normalize_app_key(front_app)

        if self.screen_interaction is not None:
            click_res = self.screen_interaction.click_text("search")
            if click_res.get("success"):
                time.sleep(0.15)
                self.controller.clear_text()
                type_res = self.controller.type_text(query, press_enter=True)
                if type_res.get("success"):
                    label = active_site or front_app
                    return self.controller._success(f"Searched {label} for {query}.")
                return type_res

        if active_site in self.controller.SLASH_SEARCH_SITES:
            self.controller.press_shortcut("/")
            time.sleep(0.15)
            self.controller.clear_text()
            type_res = self.controller.type_text(query, press_enter=True)
            if type_res.get("success"):
                return self.controller._success(f"Searched {active_site} for {query}.")
            return type_res

        if front_norm in self.SEARCHABLE_APPS:
            shortcut = self.SEARCHABLE_APPS[front_norm]
            self.controller.press_shortcut(*shortcut)
            time.sleep(0.15)
            self.controller.clear_text()
            type_res = self.controller.type_text(query, press_enter=True)
            if type_res.get("success"):
                return self.controller._success(f"Searched {front_app} for {query}.")
            return type_res

        if active_site in self.controller.SEARCH_ENGINE_URLS:
            return self.controller.search_web(
                query,
                engine=active_site,
                browser=ctx.get("front_browser"),
            )

        return self.controller.search_web(
            query,
            engine="google",
            browser=ctx.get("front_browser"),
        )

    def _execute_search_in_app(self, app_name, query, site=None):
        """Focus target app/site, locate its Search UI or shortcut, type query, and press Enter."""
        query = str(query or "").strip()
        if not query:
            return self._failure("Nothing to search.")

        if app_name:
            res = self.controller.open_app(app_name)
            if not res.get("success"):
                return res
            self.controller.wait_for_context(expected_app=app_name, timeout=2.0)
        elif site and site in self.COMMON_WEBSITES:
            ctx = self.controller.detect_active_context()
            if ctx.get("active_site") != site:
                self.controller.open_website(
                    self.COMMON_WEBSITES[site],
                    browser=ctx.get("front_browser"),
                )
                self.controller.wait_for_context(expected_site=site, timeout=2.5)

        if self.screen_interaction is not None:
            click_res = self.screen_interaction.click_text("search")
            if click_res.get("success"):
                time.sleep(0.18)
                self.controller.clear_text()
                type_res = self.controller.type_text(query, press_enter=True)
                if type_res.get("success"):
                    target_label = app_name or site or "current window"
                    return self._success(f"Searched for {query} in {target_label}.")
                return type_res

        app_norm = self.controller._normalize_app_key(app_name or "")
        shortcut = self.SEARCHABLE_APPS.get(app_norm, ("command", "k"))
        self.controller.press_shortcut(*shortcut)
        time.sleep(0.15)
        self.controller.clear_text()
        type_res = self.controller.type_text(query, press_enter=True)
        if type_res.get("success"):
            target_label = app_name or site or "current window"
            return self._success(f"Searched for {query} in {target_label}.")
        return type_res

    def _execute_describe_screen(self, question: str) -> dict:
        """Read visible screen elements and summarize them via LocalBrain."""
        screen_summary = ""
        if self.screen_interaction is not None:
            screen_summary = self.screen_interaction.get_screen_context(max_items=35)
        ctx = self.controller.detect_active_context()
        if not screen_summary and not ctx.get("front_app"):
            return self._failure("Could not read screen contents.")

        if self.brain is not None and getattr(self.brain, "model", None) is not None:
            prompt = (
                f"Active app: {ctx.get('front_app') or 'unknown'}. "
                f"Window title: {ctx.get('window_title') or 'unknown'}. "
                f"Visible elements: {screen_summary or 'none'}.\n"
                f"User question: {question}\n"
                "Respond concisely in 1-2 sentences without markdown."
            )
            try:
                ans = self.brain.stream_think(prompt)
                if ans:
                    return self.controller._success(ans)
            except Exception:
                pass

        return self.controller._success(
            f"Frontmost app is {ctx.get('front_app') or 'unknown'}. "
            f"Visible items: {screen_summary or 'none'}."
        )

    def _wait_after_step(self, plan: dict):
        """Wait adaptively after a step so UI/app/page transitions finish before the next step."""
        action = plan.get("action")
        if action == "open_app":
            self.controller.wait_for_context(expected_app=plan.get("app"), timeout=2.2)
        elif action in {"open_website", "search_web"}:
            url = str(plan.get("url") or "").lower()
            site_hint = next(
                (site for site in self.SEARCHABLE_ACTIVE_SITES if site in url),
                None,
            )
            if not site_hint and action == "search_web":
                site_hint = str(plan.get("engine") or "").lower() or None
            self.controller.wait_for_context(
                expected_app=plan.get("browser"),
                expected_site=site_hint,
                timeout=2.5,
            )
            time.sleep(0.55)
        elif action in {"search_active_page", "search_in_app"}:
            time.sleep(1.0)
        elif action in {"click_text", "double_click_text", "new_tab", "switch_tab", "close_tab"}:
            time.sleep(0.45)
        elif action in {"scroll", "press_shortcut", "media_control"}:
            time.sleep(0.25)

    def _validate_and_execute(self, plan, user_command="", confirm_fn=None):
        self._check_cancelled()

        if not isinstance(plan, dict):
            return self._failure("Invalid action plan.")

        action = plan.get("action")

        if action == "none":
            msg = str(plan.get("message", "")).strip()
            if not msg or msg.lower() == "explain what is unsupported.":
                msg = "I cannot perform that action safely."
            return self._failure(msg)

        if action == "answer":
            resp = str(plan.get("response") or plan.get("message") or "").strip()
            return self.controller._success(resp) if resp else self._failure("No answer generated.")

        if action == "describe_screen":
            return self._execute_describe_screen(str(plan.get("question") or user_command))

        if action == "wait":
            try:
                secs = max(0.1, min(30.0, float(plan.get("seconds", 1.0))))
            except (TypeError, ValueError):
                secs = 1.0
            end_at = time.monotonic() + secs
            while time.monotonic() < end_at:
                self._check_cancelled()
                time.sleep(min(0.1, max(0.0, end_at - time.monotonic())))
            return self.controller._success(f"Waited {secs:g} seconds.")

        prompt_text = self._confirmation_prompt(user_command, plan)
        if prompt_text is not None:
            if not self._request_confirmation(prompt_text, confirm_fn):
                return self._failure(
                    "Action cancelled because confirmation was not given."
                )

        if action == "click_text":
            return self._execute_click_with_fallbacks(
                str(plan.get("target", "")).strip(),
                confirm_fn=confirm_fn,
                region=plan.get("region"),
            )

        if action == "click_viewport":
            if self.screen_interaction is None:
                return self._failure("Screen interaction is not initialized.")
            return self.screen_interaction.click_viewport_point(
                x_frac=plan.get("x", 0.4),
                y_frac=plan.get("y", 0.42),
                label=str(plan.get("label", "video")),
            )

        if action == "double_click_text":
            if self.screen_interaction is None:
                return self._failure("Screen interaction is not initialized.")
            return self.screen_interaction.double_click_text(
                str(plan.get("target", "")).strip(),
                confirm_fn=confirm_fn,
                region=plan.get("region"),
            )

        if action == "right_click_text":
            if self.screen_interaction is None:
                return self._failure("Screen interaction is not initialized.")
            return self.screen_interaction.right_click_text(
                str(plan.get("target", "")).strip(),
                confirm_fn=confirm_fn,
                region=plan.get("region"),
            )

        if action == "move_to_text":
            if self.screen_interaction is None:
                return self._failure("Screen interaction is not initialized.")
            return self.screen_interaction.move_to_text(
                str(plan.get("target", "")).strip(),
                region=plan.get("region"),
            )

        if action == "click_current":
            return self.controller.click_current(
                button=plan.get("button", "left"),
                clicks=plan.get("clicks", 1),
            )

        if action == "clear_text":
            target = plan.get("target")
            if target and self.screen_interaction is not None:
                click_res = self.screen_interaction.click_text(
                    str(target),
                    confirm_fn=confirm_fn,
                )
                if not click_res.get("success"):
                    return click_res
            return self.controller.clear_text()

        if action == "search_active_page":
            return self._execute_search_active_page(plan.get("query", ""))

        if action == "search_in_app":
            return self._execute_search_in_app(
                plan.get("app"),
                plan.get("query"),
                site=plan.get("site"),
            )

        if action == "open_app":
            app = str(plan.get("app", "")).strip()
            if not app:
                return self._failure("No application was specified.")
            resolved = self.controller.resolve_app_name(app)
            if resolved is None:
                web_url = self.COMMON_WEBSITES.get(app.lower())
                if web_url:
                    return self.controller.open_website(web_url)
                return self._failure(f"{app} is not installed on this Mac.")
            self._check_cancelled()
            return self.controller.open_app(resolved)

        if action == "open_website":
            url = str(plan.get("url", "")).strip()
            browser = plan.get("browser")
            if not url:
                return self._failure("No website was provided.")
            if url.lower() in self.COMMON_WEBSITES:
                url = self.COMMON_WEBSITES[url.lower()]
            elif not re.match(r"^https?://", url, re.IGNORECASE):
                url = "https://" + url
            parsed = urlparse(url)
            if not parsed.hostname or "." not in parsed.hostname:
                return self._failure("Invalid website address.")
            self._check_cancelled()
            return self.controller.open_website(url, browser=browser)

        if action == "search_web":
            query = str(plan.get("query", "")).strip()
            engine = str(plan.get("engine", "google")).lower().strip()
            browser = plan.get("browser")
            return self.controller.search_web(query, engine=engine, browser=browser)

        if action == "close_tab":
            return self.controller.close_tab(
                browser=plan.get("browser"),
                position=plan.get("position"),
            )

        if action == "switch_tab":
            return self.controller.switch_tab(
                direction=plan.get("direction", "right"),
                browser=plan.get("browser"),
            )

        if action == "new_tab":
            return self.controller.new_tab(browser=plan.get("browser"))

        if action == "open_folder":
            folder = str(plan.get("path", "")).strip()
            if not folder:
                return self._failure("No folder was specified.")
            target = Path(folder).expanduser().resolve()
            home = Path.home().resolve()
            try:
                target.relative_to(home)
            except ValueError:
                return self._failure(
                    "Access outside your home folder is not allowed."
                )
            if not target.is_dir():
                return self._failure("That folder does not exist.")
            self._check_cancelled()
            return self.controller.open_folder(str(target))

        if action == "open_file":
            file_path = str(plan.get("path", "")).strip()
            if not file_path:
                return self._failure("No file was specified.")
            target = Path(file_path).expanduser().resolve()
            home = Path.home().resolve()
            try:
                target.relative_to(home)
            except ValueError:
                return self._failure(
                    "Access outside your home folder is not allowed."
                )
            if not target.is_file():
                return self._failure("That file does not exist.")
            self._check_cancelled()
            return self.controller.open_file(str(target))

        if action == "type_text":
            text = plan.get("text")
            if not isinstance(text, str) or not text.strip():
                return self._failure("There is no text to type.")
            target = plan.get("target")
            if target and self.screen_interaction is not None:
                click_res = self.screen_interaction.click_text(
                    str(target),
                    confirm_fn=confirm_fn,
                )
                if not click_res.get("success"):
                    return click_res
                time.sleep(0.12)
            self._check_cancelled()
            return self.controller.type_text(
                text,
                press_enter=bool(plan.get("press_enter", False)),
            )

        if action == "scroll":
            direction = str(plan.get("direction", "")).lower().strip()
            amount = plan.get("amount", 5)
            if direction not in ("up", "down"):
                return self._failure("Invalid scroll direction.")
            if (
                not isinstance(amount, int)
                or isinstance(amount, bool)
                or not 1 <= amount <= 20
            ):
                return self._failure("Invalid scroll amount.")
            self._check_cancelled()
            return self.controller.scroll(direction, amount)

        if action == "press_shortcut":
            keys = plan.get("keys")
            if not isinstance(keys, list) or not keys:
                return self._failure("No shortcut keys provided.")
            self._check_cancelled()
            return self.controller.press_shortcut(*keys)

        if action == "set_timer":
            return self.controller.set_timer(
                plan.get("seconds"),
                open_clock=bool(plan.get("open_clock", False)),
            )

        if action == "show_timers":
            return self.controller.show_timers(
                open_clock=bool(plan.get("open_clock", True)),
            )

        if action == "cancel_timers":
            return self.controller.cancel_timers()

        if action == "create_note":
            return self.controller.create_note(plan.get("text", ""))

        if action == "create_reminder":
            return self.controller.create_reminder(plan.get("title", ""))

        if action == "adjust_volume":
            return self.controller.adjust_volume(
                mode=plan.get("mode"),
                level=plan.get("level"),
                delta=plan.get("delta"),
            )

        if action == "media_control":
            return self.controller.media_control(
                plan.get("command", ""),
                steps=plan.get("steps", 1),
            )

        if action == "take_screenshot":
            return self.controller.take_screenshot()

        if action == "close_app":
            app = str(plan.get("app", "")).strip()
            resolved = self.controller.resolve_app_name(app)
            if resolved is None:
                return self._failure(f"{app} is not installed on this Mac.")
            self._check_cancelled()
            return self.controller.close_app(resolved)

        return self._failure("Unsupported action.")

    def _run_step_with_retry(self, plan: dict, clause_text: str, confirm_fn=None) -> dict:
        """Execute a single step; retry transient click/UI misses once after brief UI settle."""
        res = self._validate_and_execute(plan, user_command=clause_text, confirm_fn=confirm_fn)
        if not res.get("success") and res.get("not_found_on_screen") and plan.get("action") in {
            "click_text",
            "double_click_text",
            "right_click_text",
            "move_to_text",
        }:
            time.sleep(0.8)
            self._check_cancelled()
            res = self._validate_and_execute(plan, user_command=clause_text, confirm_fn=confirm_fn)
        return res

    def _execute_clause_sequence(self, clauses: list[str], confirm_fn=None, on_step=None) -> dict:
        """Execute sequential spoken clauses closed-loop, refreshing screen & app context per step."""
        total = len(clauses)
        completed_msgs: list[str] = []

        for idx, clause in enumerate(clauses, start=1):
            self._check_cancelled()
            if on_step is not None:
                on_step(idx, total, clause, "running")

            # Live context right before this step runs (sees apps/sites opened by earlier steps).
            plan = self._get_plan(clause)
            res = self._run_step_with_retry(plan, clause, confirm_fn=confirm_fn)

            if not res.get("success"):
                err = res.get("message", f"Failed at step {idx}.")
                if on_step is not None:
                    on_step(idx, total, clause, "failed")
                if completed_msgs:
                    return self._failure(
                        f"Completed {len(completed_msgs)} of {total} steps. "
                        f"Stopped at step {idx}: {err}"
                    )
                return res

            self.last_plan = plan
            completed_msgs.append(res.get("message", "Done"))
            if on_step is not None:
                on_step(idx, total, clause, "done")

            if idx < total:
                self._wait_after_step(plan)

        return self.controller._success(
            f"Completed all {total} steps. {completed_msgs[-1]}",
            steps_completed=total,
            step_results=completed_msgs,
        )

    def _execute_plan_list(self, steps: list[dict], user_command: str, confirm_fn=None, on_step=None) -> dict:
        """Execute an explicit JSON array of step plans (up to MAX_STEPS) safely."""
        trimmed = [s for s in steps if isinstance(s, dict)][: self.MAX_STEPS]
        total = len(trimmed)
        if total == 0:
            return self._failure("No valid action steps were generated.")

        completed_msgs: list[str] = []
        for idx, step_plan in enumerate(trimmed, start=1):
            self._check_cancelled()
            label = str(step_plan.get("target") or step_plan.get("query") or step_plan.get("app") or step_plan.get("action") or f"Step {idx}")
            if on_step is not None:
                on_step(idx, total, label, "running")

            res = self._run_step_with_retry(step_plan, user_command, confirm_fn=confirm_fn)
            if not res.get("success"):
                err = res.get("message", f"Failed at step {idx}.")
                if on_step is not None:
                    on_step(idx, total, label, "failed")
                if completed_msgs:
                    return self._failure(
                        f"Completed {len(completed_msgs)} of {total} steps. "
                        f"Stopped at step {idx}: {err}"
                    )
                return res

            self.last_plan = step_plan
            completed_msgs.append(res.get("message", "Done"))
            if on_step is not None:
                on_step(idx, total, label, "done")

            if idx < total:
                self._wait_after_step(step_plan)

        return self.controller._success(
            f"Completed all {total} steps. {completed_msgs[-1]}",
            steps_completed=total,
            step_results=completed_msgs,
        )

    def _success(self, message, **extra):
        return self.controller._success(message, **extra)

    def _failure(self, message):
        return {"success": False, "message": message}

    def execute(self, user_command, confirm_fn=None, on_step=None):
        """Plan and execute single or multi-step (up to 15 steps) user commands safely."""
        try:
            self._check_cancelled()
            normalized_cmd = self._normalize_spoken_command(user_command)
            clauses = self._split_compound_clauses(normalized_cmd)

            if len(clauses) >= 2:
                return self._execute_clause_sequence(
                    clauses,
                    confirm_fn=confirm_fn,
                    on_step=on_step,
                )

            plan = self._get_plan(normalized_cmd)
            self._check_cancelled()

            if isinstance(plan, dict) and isinstance(plan.get("steps"), list):
                return self._execute_plan_list(
                    plan["steps"],
                    user_command=normalized_cmd,
                    confirm_fn=confirm_fn,
                    on_step=on_step,
                )

            result = self._validate_and_execute(
                plan,
                user_command=normalized_cmd,
                confirm_fn=confirm_fn,
            )
            if result.get("success") and isinstance(plan, dict):
                self.last_plan = plan
            return result

        except InterruptedError:
            raise

        except Exception as error:
            return self._failure(str(error))

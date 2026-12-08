from difflib import SequenceMatcher
import math
import re
import time


class ScreenInteraction:
    """Locate visible on-screen UI text via local Vision OCR and click, hover, or inspect it."""

    SENSITIVE_LABELS = {
        "send", "delete", "remove", "pay", "purchase",
        "transfer", "confirm", "submit", "buy", "place order",
    }

    NOISE_PREFIXES = re.compile(
        r"^(?:chat\s+named|chat\s+with|group\s+named|contact\s+named|"
        r"person\s+named|user\s+named|channel\s+named|account\s+named|named|called)\s+",
        re.IGNORECASE,
    )

    UI_NOISE_WORDS = re.compile(
        r"\b(the|a|an|this|that|section|button|btn|option|icon|tab|menu|link|page|panel|"
        r"area|box|field|bar|screen|column|side|displayed|visible|shown|showing|appearing|"
        r"currently|present|once|from|on|in|at|of|to|"
        r"instagram|youtube|whatsapp|google|spotify|github|browser|brave|safari|chrome)\b",
        re.IGNORECASE,
    )

    TRAILING_MEDIA_NOUNS = re.compile(
        r"\s+(?:videos?|songs?|tracks?|reels?|posts?|articles?|stories|channels?|playlists?|items?|results?)$",
        re.IGNORECASE,
    )

    PILL_STATES = ("thinking", "listening", "working", "verifying", "responding")

    def __init__(self, controller, screen_reader):
        self.controller = controller
        self.screen_reader = screen_reader

    @staticmethod
    def _normalize(value):
        text = str(value).strip()
        # Split camelCase / PascalCase boundaries (e.g. OrthogonalMatrices -> Orthogonal Matrices)
        text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
        text = re.sub(r"(\d)([A-Za-z])", r"\1 \2", text)
        # Repair common Vision OCR misreads inside words such as '(' for 'c' in MATRI(ES
        text = re.sub(r"(?<=[A-Za-z])\((?=[A-Za-z])", "c", text)
        text = text.casefold()
        text = re.sub(r"[|/_]+", " ", text)
        text = re.sub(r"[^\w\s]", " ", text)
        return " ".join(text.split())

    @classmethod
    def _clean_query(cls, query):
        text = str(query).strip()
        text = cls.NOISE_PREFIXES.sub("", text)
        text = cls.UI_NOISE_WORDS.sub(" ", text)
        norm = cls._normalize(text)
        if norm in {"magnifying glass", "search glass", "magnifying"}:
            return "search"
        return norm

    @staticmethod
    def _stem_variants(word):
        variants = {word}
        if word.endswith("s") and len(word) > 3:
            variants.add(word[:-1])
        else:
            variants.add(word + "s")
        if word.endswith("ix") and len(word) > 3:
            variants.add(word[:-2] + "ices")
        if word.endswith("ices") and len(word) > 5:
            variants.add(word[:-4] + "ix")
        return variants

    @classmethod
    def _token_matches(cls, query_tok, ocr_tokens):
        """Check exact, stem, prefix, fused-word substring, or >=0.78 fuzzy token match."""
        q_vars = cls._stem_variants(query_tok)
        for otok in ocr_tokens:
            if otok in q_vars:
                return True
            if len(query_tok) >= 4 and len(otok) >= len(query_tok) + 2:
                # Handles OCR-glued tokens such as 'firstyear' or 'matriceslmathematics'
                if any(qv in otok for qv in q_vars if len(qv) >= 4):
                    return True
            if len(query_tok) >= 5 and len(otok) >= 5 and query_tok[:5] == otok[:5]:
                return True
            if len(query_tok) >= 4 and len(otok) >= 4:
                if SequenceMatcher(None, query_tok, otok).ratio() >= 0.78:
                    return True
        return False

    def _is_sensitive(self, text):
        normalized = self._normalize(text)
        for label in self.SENSITIVE_LABELS:
            if normalized == label:
                return True
            if re.search(rf"(?<!\w){re.escape(label)}(?!\w)", normalized):
                return True
        return False

    @staticmethod
    def _in_region(item, screen_size, region):
        if not region or not screen_size:
            return True
        w = screen_size.get("width", 0)
        h = screen_size.get("height", 0)
        if w <= 0 or h <= 0:
            return True
        pos = item.get("position", {})
        cx = pos.get("x", 0) + pos.get("width", 0) / 2
        cy = pos.get("y", 0) + pos.get("height", 0) / 2
        if region == "left":
            return cx <= w * 0.48
        if region == "right":
            return cx >= w * 0.52
        if region == "top":
            return cy <= h * 0.45
        if region == "bottom":
            return cy >= h * 0.55
        return True

    @classmethod
    def _detect_pill_band(cls, items, screen_size):
        """Detect EVO's floating pill vertical band (header + subtitle) if captured in OCR."""
        w = (screen_size or {}).get("width", 0)
        h = (screen_size or {}).get("height", 0)
        if w <= 0 or h <= 0:
            return None
        for item in items:
            norm = cls._normalize(item.get("text", ""))
            pos = item.get("position", {})
            cx = pos.get("x", 0) + pos.get("width", 0) / 2
            cy = pos.get("y", 0) + pos.get("height", 0) / 2
            if w * 0.30 <= cx <= w * 0.70 and cy <= h * 0.14:
                if norm.startswith("evo ") or (
                    norm.startswith("evo") and any(s in norm for s in cls.PILL_STATES)
                ):
                    top = pos.get("y", 0) - h * 0.015
                    bottom = pos.get("y", 0) + h * 0.095
                    return (w * 0.30, w * 0.70, top, bottom)
        return None

    @classmethod
    def _is_overlay_pill(cls, item, norm, screen_size, pill_band=None):
        """Defensive filter in case EVO's floating pill ever appears in a screenshot."""
        pos = item.get("position", {})
        w = (screen_size or {}).get("width", 0)
        h = (screen_size or {}).get("height", 0)
        if norm.startswith("evo ") and pos.get("y", 999) < 180:
            return True
        if pill_band is not None:
            left, right, top, bottom = pill_band
            cx = pos.get("x", 0) + pos.get("width", 0) / 2
            cy = pos.get("y", 0) + pos.get("height", 0) / 2
            if left <= cx <= right and top <= cy <= bottom:
                return True
        if w > 0 and h > 0:
            cx = pos.get("x", 0) + pos.get("width", 0) / 2
            cy = pos.get("y", 0) + pos.get("height", 0) / 2
            if w * 0.35 <= cx <= w * 0.65 and h * 0.03 <= cy <= h * 0.12:
                if any(k in norm for k in cls.PILL_STATES):
                    return True
        return False

    def get_screen_context(self, max_items=30):
        """Return a concise summary of visible on-screen text for LLM planning."""
        try:
            screen = self.screen_reader.read_screen()
            if not screen.get("success"):
                return ""
            items = screen.get("items", [])
            size = screen.get("screen_size", {})
            w = max(1, size.get("width", 1))
            h = max(1, size.get("height", 1))
            pill_band = self._detect_pill_band(items, size)

            labels = []
            seen = set()
            for item in items:
                raw = item.get("text", "").strip()
                norm = self._normalize(raw)
                if not norm or norm in seen or len(raw) > 45:
                    continue
                if self._is_overlay_pill(item, norm, size, pill_band):
                    continue
                seen.add(norm)
                pos = item.get("position", {})
                cx = pos.get("x", 0) + pos.get("width", 0) / 2
                cy = pos.get("y", 0) + pos.get("height", 0) / 2
                horiz = "left" if cx < w * 0.35 else ("right" if cx > w * 0.65 else "center")
                vert = "top" if cy < h * 0.3 else ("bottom" if cy > h * 0.7 else "mid")
                labels.append(f"{raw} ({vert}-{horiz})")
                if len(labels) >= max_items:
                    break
            return ", ".join(labels)
        except Exception:
            return ""

    def _find_best_match(self, items, query, region=None, screen_size=None):
        """Rank OCR items with exact, word, token-stem, cluster-partial, substring, and fuzzy matching."""
        queries_to_try = [query]
        stripped_media = self.TRAILING_MEDIA_NOUNS.sub("", query).strip()
        if stripped_media and stripped_media != query:
            queries_to_try.append(stripped_media)

        w = (screen_size or {}).get("width", 0)
        h = (screen_size or {}).get("height", 0)
        pill_band = self._detect_pill_band(items, screen_size)

        def collect_for_query(pool_items, q):
            q_variants = self._stem_variants(q)
            q_tokens = [t for t in q.split() if len(t) > 1] or q.split()
            word_re = re.compile(
                r"(?<!\w)(?:" + "|".join(re.escape(v) for v in q_variants) + r")(?!\w)"
            )

            exact, word_hits, token_hits, substr_hits = [], [], [], []
            valid_entries = []
            fuzzy_best = None
            fuzzy_score = 0.0

            for item in pool_items:
                raw_text = item.get("text", "")
                norm = self._normalize(raw_text)
                if not norm or self._is_overlay_pill(item, norm, screen_size, pill_band):
                    continue

                otoks = norm.split()
                valid_entries.append((item, norm, otoks))

                if norm in q_variants:
                    exact.append(item)
                elif word_re.search(norm):
                    word_hits.append(item)
                elif q_tokens and all(self._token_matches(qt, otoks) for qt in q_tokens):
                    token_hits.append(item)
                elif any(v in norm for v in q_variants):
                    substr_hits.append(item)
                elif len(q) >= 4:
                    ratio = SequenceMatcher(None, q, norm).ratio()
                    if ratio >= 0.78 and ratio > fuzzy_score:
                        fuzzy_score = ratio
                        fuzzy_best = item

            primary = exact or word_hits or token_hits or substr_hits
            if primary:
                return primary, {}

            # Multi-word thumbnail/card cluster fallback: e.g. 'first year engineering matrix'
            # split across stacked thumbnail & video title OCR boxes inside one card.
            if len(q_tokens) >= 2 and valid_entries:
                min_cluster_hits = max(2, math.ceil(len(q_tokens) * 0.5))
                dy_lim = max(260, h * 0.16) if h > 0 else 280
                dx_lim = max(480, w * 0.28) if w > 0 else 500
                cluster_scores = {}
                cluster_hits_list = []

                for item, norm, otoks in valid_entries:
                    item_matched = {
                        qt for qt in q_tokens if self._token_matches(qt, otoks)
                    }
                    if not item_matched:
                        continue
                    pos_a = item.get("position", {})
                    cx_a = pos_a.get("x", 0) + pos_a.get("width", 0) / 2
                    cy_a = pos_a.get("y", 0) + pos_a.get("height", 0) / 2

                    cluster_matched = set(item_matched)
                    for item_b, _, otoks_b in valid_entries:
                        pos_b = item_b.get("position", {})
                        cx_b = pos_b.get("x", 0) + pos_b.get("width", 0) / 2
                        cy_b = pos_b.get("y", 0) + pos_b.get("height", 0) / 2
                        if abs(cy_b - cy_a) <= dy_lim and abs(cx_b - cx_a) <= dx_lim:
                            for qt in q_tokens:
                                if qt not in cluster_matched and self._token_matches(qt, otoks_b):
                                    cluster_matched.add(qt)

                    if len(cluster_matched) >= min_cluster_hits:
                        cluster_scores[id(item)] = (len(cluster_matched), len(item_matched))
                        cluster_hits_list.append(item)

                if cluster_hits_list:
                    return cluster_hits_list, cluster_scores

            return ([fuzzy_best] if fuzzy_best is not None else []), {}

        base_pool = (
            [it for it in items if self._in_region(it, screen_size, region)]
            if region
            else items
        )

        pool, cluster_scores = [], {}
        for q in queries_to_try:
            pool, cluster_scores = collect_for_query(base_pool, q)
            if pool:
                break
        if not pool and region:
            for q in queries_to_try:
                pool, cluster_scores = collect_for_query(items, q)
                if pool:
                    break

        if not pool:
            return None

        # Prefer higher cluster/item coverage inside page content (below top chrome ~13% of screen).
        def sort_key(it):
            pos = it.get("position", {})
            c_hits, i_hits = cluster_scores.get(id(it), (0, 0))
            in_top_chrome = 1 if (region != "top" and h > 0 and pos.get("y", 0) < h * 0.13) else 0
            return (
                in_top_chrome,
                -c_hits,
                -i_hits,
                len(self._normalize(it.get("text", ""))),
                pos.get("y", 0),
            )

        return min(pool, key=sort_key)

    def _locate_and_act(self, query, mode="click", region=None, confirm_fn=None):
        if not isinstance(query, str) or not query.strip():
            return {
                "success": False,
                "message": "No target text was provided.",
            }

        cleaned_query = self._clean_query(query)
        if not cleaned_query:
            return {
                "success": False,
                "message": "No valid screen target specified.",
            }

        screen = self.screen_reader.read_screen()
        if not screen.get("success"):
            return screen

        items = screen.get("items", [])
        screenshot_size = screen.get("screen_size", {})
        selected = self._find_best_match(
            items,
            cleaned_query,
            region=region,
            screen_size=screenshot_size,
        )

        if selected is None:
            return {
                "success": False,
                "message": f"Could not find {cleaned_query} on the screen.",
                "not_found_on_screen": True,
                "cleaned_query": cleaned_query,
            }

        visible_text = selected.get("text", "").strip()

        if mode != "move" and self._is_sensitive(visible_text):
            if confirm_fn is None or not bool(
                confirm_fn(f"Click {visible_text}? Say yes or no.")
            ):
                return {
                    "success": False,
                    "message": (
                        f"Cancelled clicking {visible_text} because confirmation was not given."
                    ),
                    "requires_confirmation": True,
                }

        position = selected.get("position", {})

        try:
            x = position["x"] + position["width"] / 2
            y = position["y"] + position["height"] / 2

            screenshot_width = screenshot_size["width"]
            screenshot_height = screenshot_size["height"]

            logical_screen = self.controller.get_screen_size()
            if not logical_screen.get("success"):
                return logical_screen

            logical_width = logical_screen["width"]
            logical_height = logical_screen["height"]

            if min(
                screenshot_width,
                screenshot_height,
                logical_width,
                logical_height,
            ) <= 0:
                raise ValueError("Invalid screen dimensions.")

            logical_x = round(x * logical_width / screenshot_width)
            logical_y = round(y * logical_height / screenshot_height)

            if mode == "move":
                result = self.controller.move_mouse(logical_x, logical_y)
                if result.get("success"):
                    result["message"] = f"Moved pointer to {visible_text}."
                    result["target_text"] = visible_text
                return result

            # Move smoothly to target first so Chromium/macOS registers hover before click.
            self.controller.move_mouse(logical_x, logical_y)
            time.sleep(0.05)

            if mode == "double_click":
                result = self.controller.double_click(logical_x, logical_y)
                if result.get("success"):
                    result["message"] = f"Double-clicked {visible_text}."
                    result["clicked_text"] = visible_text
                return result

            if mode == "right_click":
                result = self.controller.click(logical_x, logical_y, button="right")
                if result.get("success"):
                    result["message"] = f"Right-clicked {visible_text}."
                    result["clicked_text"] = visible_text
                return result

            result = self.controller.click(logical_x, logical_y)
            if result.get("success"):
                result["message"] = f"Clicked {visible_text}."
                result["clicked_text"] = visible_text
            return result

        except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
            return {
                "success": False,
                "message": f"Could not process screen coordinates: {error}",
            }

    def click_viewport_point(self, x_frac=0.4, y_frac=0.42, label="video"):
        """Click a relative screen coordinate (e.g., center of the active video player)."""
        logical = self.controller.get_screen_size()
        if not logical.get("success"):
            return logical
        lx = round(logical["width"] * float(x_frac))
        ly = round(logical["height"] * float(y_frac))
        self.controller.move_mouse(lx, ly)
        time.sleep(0.05)
        res = self.controller.click(lx, ly)
        if res.get("success"):
            res["message"] = f"Clicked {label}."
            res["clicked_text"] = label
        return res

    def click_text(self, query, confirm_fn=None, region=None):
        return self._locate_and_act(query, mode="click", region=region, confirm_fn=confirm_fn)

    def double_click_text(self, query, confirm_fn=None, region=None):
        return self._locate_and_act(query, mode="double_click", region=region, confirm_fn=confirm_fn)

    def right_click_text(self, query, confirm_fn=None, region=None):
        return self._locate_and_act(query, mode="right_click", region=region, confirm_fn=confirm_fn)

    def move_to_text(self, query, region=None):
        return self._locate_and_act(query, mode="move", region=region)

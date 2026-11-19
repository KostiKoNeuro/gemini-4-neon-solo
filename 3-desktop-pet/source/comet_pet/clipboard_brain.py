"""Offline clipboard content classifier & witty reaction generator for Comet the Fox.

Recognizes:
  - link      : URLs, domains, localhost links, mailto links
  - number    : integers, floats, currencies, percentages, hex, IPs, phones, math expressions
  - code      : Python, JS/TS, C/C++/C#/Java/Rust/Go, SQL, HTML/CSS, JSON, shell commands, stack traces
  - long_text : walls of prose, long paragraphs, copied articles (>= 180 chars or >= 30 words)

Never echoes raw private clipboard text verbatim into on-screen bubbles.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse


@dataclass(frozen=True)
class ClipboardReaction:
    category: str       # "link" | "number" | "code" | "long_text"
    pose: str           # "react_link" | "react_number" | "react_code" | "react_longtext"
    message: str        # Funny short caption for the speech bubble
    particle_kind: str  # "link" | "number" | "code" | "long_text"
    duration_s: float = 4.6


# --- Regex patterns ---

_URL_SCHEME_RE = re.compile(
    r"^(?:https?|ftp|file|mailto|ws|wss)://\S+$|^mailto:[^\s@]+@[^\s@]+\.[^\s@]+$",
    re.IGNORECASE,
)
_WWW_OR_HOST_RE = re.compile(
    r"^(?:www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?"
    r"|localhost(?::\d{1,5})?(?:/\S*)?"
    r"|(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|ai|app|gov|edu|co|me|gg|tv|uk|de|ru|jp|fr|ca|au|sh|so|xyz)(?::\d{1,5})?(?:/\S*)?)$",
    re.IGNORECASE,
)

# Numbers: plain, signed, thousands-separated, decimals, scientific, currency, %, hex, binary, IP, phone, simple arithmetic
_CURRENCY_NUM_RE = re.compile(
    r"^[+-]?\s*(?:[$€£¥₽₩₹]\s*)?\d{1,3}(?:[,\s_]\d{3})*(?:\.\d+)?(?:\s*(?:[%kKmMbB]|USD|EUR|GBP|RUB|JPY|CHF|CAD|AUD))?$"
    r"|^[+-]?\s*(?:[$€£¥₽₩₹]\s*)?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?:\s*(?:[%kKmMbB]|USD|EUR|GBP|RUB|JPY))?$"
    r"|^[+-]?\s*\d+(?:[.,]\d+)?\s*[$€£¥₽₩₹%]$"
)
_HEX_BIN_RE = re.compile(r"^(?:0x[0-9a-fA-F_]+|0b[01_]+|0o[0-7_]+)$")
_IPV4_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?$")
_PHONE_RE = re.compile(r"^\+?\d[\d\s().-]{6,18}\d$")
_MATH_EXPR_RE = re.compile(r"^[\d\s.,+\-*/^()%]+$")

# Code heuristics
_CODE_LINE_STARTERS = re.compile(
    r"^\s*(?:"
    r"def\s+\w+\s*\(|async\s+def\s+\w+|class\s+\w+[\s(:{]|"
    r"import\s+[\w{*]|from\s+[\w.]+\s+import\s+|"
    r"function\s+\w*\s*\(|(?:export\s+)?(?:const|let|var)\s+\w+\s*=|"
    r"(?:public|private|protected|internal|static)\s+(?:static\s+)?(?:async\s+)?[\w<>\[\]]+\s+\w+|"
    r"#include\s*[<\"']|using\s+[\w.]+;|package\s+[\w.]+|"
    r"(?:pub\s+)?fn\s+\w+|impl\s+\w+|struct\s+\w+|enum\s+\w+|"
    r"SELECT\s+.+\s+FROM\s+|INSERT\s+INTO\s+|UPDATE\s+\w+\s+SET\s+|DELETE\s+FROM\s+|CREATE\s+(?:TABLE|INDEX|VIEW)\s+|DROP\s+TABLE\s+|"
    r"<!DOCTYPE\s+html|<html\b|<div\b|<span\b|<script\b|<style\b|<section\b|"
    r"(?:git|docker|kubectl|npm|pnpm|yarn|pip|python|cargo|curl|ffmpeg|ssh)\s+\S+|"
    r"Traceback\s+\(most\s+recent\s+call\s+last\):|"
    r"return\s+.+[;)]?$|if\s*\(.+\)\s*\{?|for\s*\(.+\)\s*\{?|while\s*\(.+\)\s*\{?"
    r")",
    re.IGNORECASE | re.MULTILINE,
)

_CODE_TOKENS_RE = re.compile(
    r"(?:=>|::|!==|===|!=|<=|>=|&&|\|\||console\.log\s*\(|print\s*\(|printf\s*\(|fmt\.Print|System\.out|"
    r"std::|document\.querySelector|addEventListener|useState\s*\(|useEffect\s*\(|"
    r"\b(?:elif|nullptr|typeof|instanceof|async|await|lambda|yield|try\s*:|except\s+\w+|finally\s*:)\b|"
    r"</[a-zA-Z][\w-]*>|\$\{[^}]+\}|@\w+\(|^\s*//|/\*|\*/)",
    re.MULTILINE,
)

_CSS_RULE_RE = re.compile(
    r"[.#a-zA-Z0-9_-]+\s*\{[^}]*[a-z-]+\s*:\s*[^;]+;",
    re.DOTALL,
)


class ClipboardBrain:
    """Classifies clipboard text and picks fresh non-repeating funny quips."""

    def __init__(self) -> None:
        self._recent_lines: list[str] = []

    def _pick(self, options: list[str]) -> str:
        fresh = [opt for opt in options if opt not in self._recent_lines]
        choice = random.choice(fresh or options)
        self._recent_lines.append(choice)
        if len(self._recent_lines) > 8:
            self._recent_lines.pop(0)
        return choice

    def analyze(self, raw_text: str) -> Optional[ClipboardReaction]:
        if not raw_text:
            return None
        text = raw_text.strip()
        if not text:
            return None

        # 1. Link check (single-line URL or domain)
        if "\n" not in text and len(text) <= 2048 and self._is_link(text):
            return self._react_link(text)

        # 2. Number check (single-line numeric value / currency / IP / math)
        if "\n" not in text and len(text) <= 80 and self._is_number(text):
            return self._react_number(text)

        # 3. Code check
        if self._is_code(text):
            return self._react_code(text)

        # 4. Long text check
        words = text.split()
        line_count = len([ln for ln in text.splitlines() if ln.strip()])
        if len(text) >= 180 or len(words) >= 30 or line_count >= 4:
            return self._react_long_text(text, len(words))

        return None

    # --- Classifiers ---

    def _is_link(self, text: str) -> bool:
        if " " in text:
            return False
        if _URL_SCHEME_RE.match(text):
            return True
        if _WWW_OR_HOST_RE.match(text):
            return True
        return False

    def _is_number(self, text: str) -> bool:
        if not any(ch.isdigit() for ch in text):
            return False
        if _CURRENCY_NUM_RE.match(text):
            return True
        if _HEX_BIN_RE.match(text):
            return True
        if _IPV4_RE.match(text):
            return True
        if _PHONE_RE.match(text) and sum(c.isdigit() for c in text) >= 7:
            return True
        if (
            _MATH_EXPR_RE.match(text)
            and any(op in text for op in "+-*/^")
            and len(re.findall(r"\d+", text)) >= 2
        ):
            return True
        return False

    def _is_code(self, text: str) -> bool:
        # Pure JSON object or array
        if (text.startswith("{") and text.endswith("}")) or (
            text.startswith("[") and text.endswith("]")
        ):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, (dict, list)):
                    return True
            except Exception:
                pass

        if _CSS_RULE_RE.search(text):
            return True

        starter_hits = len(_CODE_LINE_STARTERS.findall(text))
        token_hits = len(_CODE_TOKENS_RE.findall(text))

        if starter_hits >= 1 and (token_hits >= 1 or "\n" in text or len(text) < 220):
            return True
        if token_hits >= 2:
            return True

        # Multi-line structural syntax score (curly braces, semicolons, indentation, assignments)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) >= 2:
            codey_lines = 0
            for ln in lines[:30]:
                s = ln.strip()
                if (
                    s.endswith((";", "{", "}", "):", "],"))
                    or re.search(r"\b\w+\s*\([^)]{0,60}\)", s)
                    or re.match(r"^[\w.\[\]]+\s*=\s*\S+", s)
                ):
                    codey_lines += 1
            if codey_lines >= 2 and (codey_lines / min(len(lines), 30)) >= 0.45:
                return True

        # Single-line obvious function call / assignment like foo.bar(1, 2) or x = [1, 2, 3]
        if len(lines) == 1 and len(text) < 160:
            if re.search(r"\b[a-zA-Z_]\w*\.[a-zA-Z_]\w*\s*\(.*\)", text):
                return True
            if re.match(r"^[a-zA-Z_]\w*\s*=\s*[\[{\"'0-9a-zA-Z_]", text) and (
                "(" in text or "[" in text or "{" in text or ";" in text
            ):
                return True

        return False

    # --- Reaction builders ---

    def _react_link(self, text: str) -> ClipboardReaction:
        url = text if "://" in text or text.lower().startswith("mailto:") else f"https://{text}"
        host = (urlparse(url).hostname or "").lower()

        if any(d in host for d in ("github.com", "gitlab.com", "bitbucket.org")):
            msg = self._pick([
                "Ooh, a repo! Contributing or 'borrowing'?",
                "Starring this repo to revisit... eventually!",
                "GitHub link! I smell fresh commits.",
            ])
        elif any(d in host for d in ("youtube.com", "youtu.be", "twitch.tv", "tiktok.com")):
            msg = self._pick([
                "Aha! Caught red-pawed procrastinating!",
                "'Just one quick video,' they said...",
                "Ooh, entertainment! Save me a front-row pixel!",
            ])
        elif any(d in host for d in ("stackoverflow.com", "stackexchange.com", "reddit.com")):
            msg = self._pick([
                "Ancient forum wisdom! Check the date first!",
                "Sniffing the comment section for answers...",
                "Wait—is that the accepted answer or the top reply?",
            ])
        elif host in ("localhost", "127.0.0.1", "0.0.0.0") or host.endswith(".local"):
            msg = self._pick([
                "Localhost! Hey, it works on my taskbar!",
                "Ooh, sneaking into your own dev server!",
                "Home sweet 127.0.0.1!",
            ])
        elif any(d in host for d in ("wikipedia.org", "docs.", "developer.", "learn.microsoft.com")):
            msg = self._pick([
                "Actually reading the docs?! Gold star!",
                "Ooh, knowledge portal! My ears are perked!",
                "Rabbit-hole alert! See you in 3 hours!",
            ])
        else:
            msg = self._pick([
                "Ooh, a shiny portal! Where are we teleporting?",
                "Another tab to join the 47 already open?",
                "Detective Comet is on the trail of this link!",
                "My whiskers say that link goes somewhere wild.",
            ])

        return ClipboardReaction(
            category="link",
            pose="react_link",
            message=msg,
            particle_kind="link",
            duration_s=4.8,
        )

    def _react_number(self, text: str) -> ClipboardReaction:
        low = text.lower()
        has_currency = any(sym in text for sym in ("$", "€", "£", "¥", "₽", "₩", "₹")) or any(
            cur in text.upper() for cur in ("USD", "EUR", "GBP", "RUB")
        )

        # Try parsing numeric magnitude safely
        numeric_val: Optional[float] = None
        cleaned = re.sub(r"[$€£¥₽₩₹%,\s_]|USD|EUR|GBP|RUB|JPY|CHF|CAD|AUD", "", text, flags=re.IGNORECASE)
        try:
            if low.startswith("0x"):
                numeric_val = float(int(low, 16))
            elif low.startswith("0b"):
                numeric_val = float(int(low, 2))
            else:
                numeric_val = float(cleaned)
        except Exception:
            numeric_val = None

        if _IPV4_RE.match(text):
            msg = self._pick([
                "An IP address! Knock knock, ping pong!",
                "Ooh, secret coordinates in cyberspace!",
            ])
        elif low.startswith("0x"):
            msg = self._pick([
                "Hexadecimal! Fancy robot numbers!",
                "0x... ooh, are we painting pixels or hacking memory?",
            ])
        elif has_currency:
            msg = self._pick([
                "Whoa, money! How many fish biscuits is that?!",
                "Big spender! Don't forget the 10% fox tax!",
                "Cha-ching! My treat budget just perked up!",
            ])
        elif numeric_val is not None and numeric_val == 42:
            msg = "42! The answer to life, code, and snacks!"
        elif numeric_val is not None and numeric_val == 404:
            msg = "404! Fox not found—wait, I'm right here!"
        elif numeric_val is not None and numeric_val == 0:
            msg = "Zero?! Even my treat bowl isn't that empty!"
        elif numeric_val is not None and abs(numeric_val - 3.14159) < 0.01:
            msg = "Mmm, Pi! Wait... edible pie or math pi?!"
        elif numeric_val is not None and int(numeric_val) in (3000, 5173, 5432, 8000, 8080, 8443, 6379):
            msg = self._pick([
                "Ooh, a dev port! Anybody listening in there?",
                "Wait—is something already running on that port?!",
            ])
        elif numeric_val is not None and numeric_val < 0:
            msg = self._pick([
                "Negative?! Put warm socks on that number!",
                "Brr, below zero! I'm curling my tail tighter!",
            ])
        elif numeric_val is not None and abs(numeric_val) >= 1_000_000:
            msg = self._pick([
                "Whoa! I only have 18 toes, I can't count that high!",
                "That's either a huge budget or a Unix timestamp!",
                "So many digits—my tiny fox abacus just smoked!",
            ])
        elif "%" in text:
            msg = self._pick([
                "Percentages! I give you 110% paw approval!",
                "Hmm, let me crunch that percent... looks shiny!",
            ])
        else:
            msg = self._pick([
                "Carry the two... hang on, I ran out of paws!",
                "Ooh, a crunchy number! Taxes or wizardry?",
                "My fox math says... roughly 7 snacks.",
                "Calculating... beep boop... brain fluff overload!",
            ])

        return ClipboardReaction(
            category="number",
            pose="react_number",
            message=msg,
            particle_kind="number",
            duration_s=4.8,
        )

    def _react_code(self, text: str) -> ClipboardReaction:
        low = text.lower()

        if any(k in low for k in ("traceback", "exception", "error:", "typeerror", "syntaxerror", "nullpointer", "segfault")):
            msg = self._pick([
                "Uh oh, a bug! Stand back, I'm a hunter!",
                "A stack trace! Have we tried petting the fox?",
                "Ooh, spicy error! Let's sniff out that root cause!",
            ])
        elif any(k in text for k in ("TODO", "FIXME", "HACK", "XXX")):
            msg = self._pick([
                "A TODO! A promise to future-you that'll wait forever!",
                "FIXME spotted! My glasses are practically glowing!",
            ])
        elif re.search(r"\b(select|insert\s+into|drop\s+table|create\s+table|update\s+\w+\s+set)\b", low):
            msg = self._pick([
                "Careful with that SQL! Don't DROP TABLE snacks!",
                "Ooh, a database query! Hope it has a WHERE clause!",
            ])
        elif (text.startswith("{") and text.endswith("}")) or (text.startswith("[") and text.endswith("]")):
            msg = self._pick([
                "Fresh JSON! Watch out for sneaky trailing commas!",
                "Ooh, crisp brackets! Almost as tidy as my fur!",
            ])
        elif any(k in text for k in ("def ", "import ", "elif ", "print(")):
            msg = self._pick([
                "Ooh, Python! Indentation looks crisp, 9/10!",
                "Ssssweet Python! Smells like clean logic!",
                "Reviewing your Python... LGTM, ship it!",
            ])
        elif any(k in text for k in ("const ", "let ", "=>", "console.log", "function ")):
            msg = self._pick([
                "JavaScript! Where [] + {} is pure woodland chaos!",
                "Ooh, JS! Did you check for undefined sneaking around?",
                "Console logging like a true artisan!",
            ])
        elif _CSS_RULE_RE.search(text) or "<div" in low or "</" in text:
            msg = self._pick([
                "Centering a div again? Stay strong, friend!",
                "Ooh, styling! Almost as sharp as my star bandana!",
            ])
        else:
            msg = self._pick([
                "Hmm, code review complete: LGTM, ship it!",
                "Ctrl+C, Ctrl+V — the ancient engineering art!",
                "Ooh, spicy code! Needs 20% more fox.",
                "I give this snippet 4 out of 5 glowing paws!",
            ])

        return ClipboardReaction(
            category="code",
            pose="react_code",
            message=msg,
            particle_kind="code",
            duration_s=5.0,
        )

    def _react_long_text(self, text: str, word_count: int) -> ClipboardReaction:
        char_count = len(text)
        msg = self._pick([
            f"{word_count} words?! I'm just a little guy, TL;DR please!",
            f"Whoa, {char_count} characters! My tiny brain buffer is full!",
            f"Hold on, I need snacks for this {word_count}-word novel!",
            "So many words... I got dizzy by sentence two!",
            "My ears went completely flat under this wall of text!",
            f"Did you just copy War and Peace?! ({word_count} words!)",
        ])
        return ClipboardReaction(
            category="long_text",
            pose="react_longtext",
            message=msg,
            particle_kind="long_text",
            duration_s=5.0,
        )

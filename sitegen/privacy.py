"""Look for email addresses, phone numbers and street addresses in text that is about to be built."""
from __future__ import annotations

import html
import re

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
PHONE = re.compile(r"(?<![\w.-])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-])")
STREET = re.compile(r"\b\d{1,6} (?:[NSEW]\.? )?(?:[A-Z][\w']+ ){1,3}"
                    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct|Highway|Hwy|"
                    r"Parkway|Pkwy|Way|Place|Pl)\b")


def visible(page):
    """The words a reader sees, plus link addresses (a mailto: link is as public as the text)."""
    page = re.sub(r"<(style|script)\b.*?</\1>", " ", page, flags=re.S)
    links = " ".join(re.findall(r'(?:href|src)="([^"]*)"', page))
    return html.unescape(re.sub(r"<[^>]+>", " ", page) + " " + links)


def scan(text):
    return [m.group(0) for rx in (EMAIL, PHONE, STREET) for m in rx.finditer(text)]

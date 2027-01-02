"""A small Markdown-to-HTML renderer, standard library only.

It exists so the site can show the failure reports and the corrections file AS WRITTEN, instead of a
retyped copy that could drift from them. It covers what those files use: headings, paragraphs,
nested lists, tables, block quotes, code fences, rules, links, bold, italics and code. All text is
escaped. Raw HTML in the source is shown as text, never passed through.
"""
from __future__ import annotations

import html
import re

_ITEM = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")
_HEAD = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_RULE = re.compile(r"^\s*(-{3,}|\*{3,})\s*$")


def inline(text, link):
    """link(url) -> the address to use, or None to show the label as plain text."""
    held = []

    def hold(s):
        held.append(s)
        return f"\x00{len(held) - 1}\x00"

    text = re.sub(r"(`+)(.+?)\1", lambda m: hold(f"<code>{html.escape(m.group(2).strip())}</code>"), text)
    text = re.sub(r"\\([|*_`\[\]])", lambda m: hold(html.escape(m.group(1))), text)

    def anchor(m):
        url = link(m.group(2))
        label = emphasis(html.escape(m.group(1)))
        return (hold(f'<a href="{html.escape(url)}">') + label + hold("</a>")) if url else label

    def emphasis(s):
        s = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", s)
        return re.sub(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])", r"<em>\1</em>", s)

    parts, last = [], 0
    for m in re.finditer(r"\[([^\]]+)\]\(([^)\s]+)\)", text):
        parts += [html.escape(text[last:m.start()]), anchor(m)]
        last = m.end()
    out = emphasis("".join(parts) + html.escape(text[last:]))
    while "\x00" in out:
        out = re.sub("\x00(\\d+)\x00", lambda m: held[int(m.group(1))], out)
    return out


def _cells(line):
    line = line.strip()
    line = line[1:] if line.startswith("|") else line
    line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
    return [c.strip() for c in re.split(r"(?<!\\)\|", line)]


def slug(text):
    m = re.match(r"(C-\d{3})\b", text)
    return m.group(1) if m else re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def render(source, link=lambda u: u, shift=0):
    """shift moves every heading down that many levels, so a page keeps a single h1."""
    return _blocks(source.replace("\r\n", "\n").split("\n"), link, shift)


def _blocks(lines, link, shift):
    out, i, n = [], 0, len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.lstrip().startswith("```"):
            body, i = [], i + 1
            while i < n and not lines[i].lstrip().startswith("```"):
                body.append(lines[i])
                i += 1
            i += 1
            out.append("<pre><code>" + html.escape("\n".join(body)) + "</code></pre>")
            continue
        m = _HEAD.match(line)
        if m:
            level = min(6, len(m.group(1)) + shift)
            out.append(f'<h{level} id="{html.escape(slug(m.group(2)))}">{inline(m.group(2), link)}</h{level}>')
            i += 1
            continue
        if _RULE.match(line):
            out.append("<hr>")
            i += 1
            continue
        if line.lstrip().startswith(">"):
            body = []
            while i < n and lines[i].lstrip().startswith(">"):
                body.append(re.sub(r"^\s*> ?", "", lines[i]))
                i += 1
            out.append("<blockquote>" + _blocks(body, link, shift) + "</blockquote>")
            continue
        if "|" in line and i + 1 < n and re.fullmatch(r"\s*\|?[\s:|-]*-[\s:|-]*\|?\s*", lines[i + 1]) \
                and "|" in lines[i + 1]:
            rows = ["<tr>" + "".join(f"<th>{inline(c, link)}</th>" for c in _cells(line)) + "</tr>"]
            i += 2
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append("<tr>" + "".join(f"<td>{inline(c, link)}</td>" for c in _cells(lines[i])) + "</tr>")
                i += 1
            out.append('<div class="scroll"><table>' + "".join(rows) + "</table></div>")
            continue
        m = _ITEM.match(line)
        if m:
            html_list, i = _list(lines, i, link, shift)
            out.append(html_list)
            continue
        body = [line.strip()]
        i += 1
        while i < n and lines[i].strip() and not _starts_block(lines[i]):
            body.append(lines[i].strip())
            i += 1
        out.append("<p>" + inline(" ".join(body), link) + "</p>")
    return "\n".join(out)


def _starts_block(line):
    return bool(_HEAD.match(line) or _RULE.match(line) or line.lstrip().startswith((">", "```"))
                or line.startswith("|") or _ITEM.match(line))


def _list(lines, i, link, shift):
    first = _ITEM.match(lines[i])
    base, ordered = len(first.group(1)), first.group(2)[0].isdigit()
    start = int(first.group(2)[:-1]) if ordered else 1
    items, n = [], len(lines)
    while i < n:
        m = _ITEM.match(lines[i])
        if not m or len(m.group(1)) != base or m.group(2)[0].isdigit() != ordered:
            break
        width = m.start(3)
        body = [m.group(3)]
        i += 1
        while i < n:
            if not lines[i].strip():
                # A blank line stays in the item only if indented text follows it.
                j = i
                while j < n and not lines[j].strip():
                    j += 1
                if j < n and len(lines[j]) - len(lines[j].lstrip()) >= width:
                    body.append("")
                    i += 1
                    continue
                break
            indent = len(lines[i]) - len(lines[i].lstrip())
            if indent <= base and _starts_block(lines[i]):
                break
            body.append(lines[i][min(indent, width):])
            i += 1
        inner = _blocks(body, link, shift)
        if inner.startswith("<p>") and inner.count("<p>") == 1:
            inner = inner.replace("<p>", "", 1).replace("</p>", "", 1)
        items.append(f"<li>{inner}</li>")
        while i < n and not lines[i].strip() and i + 1 < n and _ITEM.match(lines[i + 1]) \
                and len(_ITEM.match(lines[i + 1]).group(1)) == base:
            i += 1
    tag = "ol" if ordered else "ul"
    attr = f' start="{start}"' if ordered and start != 1 else ""
    return f"<{tag}{attr}>" + "".join(items) + f"</{tag}>", i

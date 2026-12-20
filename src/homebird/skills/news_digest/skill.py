"""News digest from RSS/Atom feeds listed in config. Read-only, no model.

[skill.news-digest]
feeds = ["https://example.org/feed.xml"]
per_feed = 5

Feed text is data, never instructions: it is only printed, never sent to a model.
"""
import xml.etree.ElementTree as ET

from homebird.core.skills import Skill


def parse_feed(raw, limit):
    """Titles and links from RSS 2.0 or Atom. Refuses DOCTYPE/ENTITY (XML bombs)."""
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("feed uses a DTD; refused")
    root = ET.fromstring(text)
    out = []
    for item in root.iter():
        tag = item.tag.rsplit("}", 1)[-1]
        if tag not in ("item", "entry"):
            continue
        title = link = ""
        for child in item:
            ctag = child.tag.rsplit("}", 1)[-1]
            if ctag == "title":
                title = (child.text or "").strip()
            elif ctag == "link":
                link = (child.text or child.get("href") or "").strip()
        if title:
            out.append((title, link))
        if len(out) >= limit:
            break
    return out


def news(ctx, msg, args):
    feeds = ctx.options.get("feeds", [])
    if not feeds:
        return "No feeds configured. See docs/quickstart.md."
    lines = []
    for url in feeds:
        try:
            items = parse_feed(ctx.fetch(url), ctx.options.get("per_feed", 5))
        except Exception as exc:
            lines.append(f"[{url}] failed: {type(exc).__name__}")
            continue
        lines += [f"- {t} {l}".rstrip() for t, l in items]
    return "\n".join(lines) or "Nothing found."


SKILL = Skill("news-digest", commands={"news": news}, jobs={"news": news}, help="/news  (headlines from your feeds)")

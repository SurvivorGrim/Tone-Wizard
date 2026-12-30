"""Look things up on the web: a few searches, the most useful parts of the best pages."""
import re
from concurrent.futures import ThreadPoolExecutor

from . import web

TONE = re.compile(r"\b(amps?|amplifier|head|cab|cabinet|speakers?|pedals?|gain|drive|bass|mids?|treble|presence|pickups?|humbucker|"
                  r"single.coil|tun(?:ed|ing)|distortion|overdrive|fuzz|delay|reverb|chorus|phaser|flanger|compress\w*|ratio|settings?|"
                  r"clean|lead|solo|rhythm|marshall|mesa|boogie|fender|vox|orange|peavey|bogner|soldano|guitar|strat|les paul|"
                  r"active|passive|output|ohm|frequency|bright|dark|warm|scooped|recorded)\b", re.I)
SKIP = re.compile(r"youtube\.com|facebook\.com|instagram|tiktok|pinterest|spotify|amazon\.|ebay\.|songsterr|\.pdf$", re.I)


def _results(query, n):
    try:
        page = web.web_search(query, n)
    except (OSError, ValueError):
        return None
    return [(m[1].strip(), m[2].strip(), m[3].strip())
            for m in re.finditer(r"^\d+\. (.*)\n   (\S+)\n   (.*)$", page, re.M)]


def _page(url, words):
    """The paragraphs that talk about gear or the thing we searched for."""
    try:
        t = web.fetch_url(url, 50000)
    except (OSError, ValueError, LookupError):
        return ""
    t = t.replace(web.NOTE, "")
    scored = []
    for i, p in enumerate(re.split(r"\n\s*\n|\n", t)):
        p = " ".join(p.split())
        if len(p) < 25:
            continue
        s = len({m.lower() for m in TONE.findall(p)}) + 2 * sum(w in p.lower() for w in words)
        if s >= 2:
            scored.append((s / (1 + len(p) / 900), i, p[:700]))
    best = sorted(sorted(scored, reverse=True)[:9], key=lambda x: x[1])
    return "\n".join(p for _, _, p in best)[:2200]


def gather(queries, words, pages=4, on_status=lambda s: None):
    """-> (text for the AI with numbered sources, [urls]) ; ('', []) when nothing could be reached"""
    words = [w.lower() for w in words if len(w) > 2]
    on_status("searching the web")
    with ThreadPoolExecutor(4) as ex:
        found = [r for r in ex.map(lambda q: _results(q, 7), queries) if r]
    seen, hits = set(), []
    for rank in range(7):                          # best result of every search first
        for r in found:
            if rank < len(r) and r[rank][1] not in seen and not SKIP.search(r[rank][1]):
                seen.add(r[rank][1])
                hits.append(r[rank])
    # not the same site over and over
    per, picked = {}, []
    for h in hits:
        site = re.sub(r"^https?://(www\.)?|/.*", "", h[1])
        if per.get(site, 0) < 1:
            per[site] = per.get(site, 0) + 1
            picked.append(h)
    picked = picked[:pages + 3]
    on_status("reading %d pages" % min(pages, len(picked)))
    with ThreadPoolExecutor(6) as ex:
        bodies = list(ex.map(lambda h: _page(h[1], words), picked[:pages]))
    text, urls = [], []
    for i, (title, url, snip) in enumerate(picked):
        body = bodies[i] if i < len(bodies) else ""
        urls.append(url)
        text.append("[%d] %s (%s)\n%s\n%s" % (i + 1, title, url, snip, body))
    return "\n\n".join(text)[:13000], urls

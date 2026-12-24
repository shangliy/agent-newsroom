"""Public sources: Wikipedia and arXiv. Only the search text is sent; the preference memory never is."""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

USER_AGENT = "personal-info-agent-prototype/0.1"
CACHE = Path(".cache/http")
WIKI = "https://en.wikipedia.org/w/api.php"
ARXIV = "https://export.arxiv.org/api/query"
# Wikipedia limits unidentified clients. Raise this for batch runs.
WIKI_GAP = float(os.environ.get("PIA_WIKI_GAP", "0.5"))
_last_call = {}


@dataclass
class Document:
    source: str
    title: str
    url: str
    text: str
    version: str = ""
    popularity: int = 0

    @property
    def summary(self):
        return self.text[:400]


@dataclass
class Passage:
    doc: Document
    text: str
    score: float = 0.0


def _get(url, params, gap):
    full = url + "?" + urllib.parse.urlencode(params)
    path = CACHE / (hashlib.sha256(full.encode()).hexdigest() + ".txt")
    if path.exists():
        return path.read_text(encoding="utf8")
    for attempt in range(5):
        wait = _last_call.get(url, 0) + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _last_call[url] = time.time()
        try:
            req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=20) as r:
                body = r.read().decode("utf8")
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == 4:
                raise
            after = e.headers.get("Retry-After", "")
            time.sleep(min(int(after) + 1 if after.isdigit() else 5 * (attempt + 1), 60))
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf8")
    return body


def _wiki(params):
    data = json.loads(_get(WIKI, {"action": "query", "format": "json", "formatversion": 2, "redirects": 1,
                                  "explaintext": 1, "inprop": "url", "pvipdays": 30, **params}, WIKI_GAP))
    pages = sorted(data.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    return [Document("wikipedia", p["title"], p["fullurl"], p["extract"], f"revision {p['lastrevid']}",
                     sum(v or 0 for v in p.get("pageviews", {}).values()))
            for p in pages if not p.get("missing") and p.get("extract")]


def wiki_pages(titles):
    """Full text. Wikipedia returns one full page per request."""
    return [d for t in titles for d in _wiki({"titles": t, "prop": "extracts|info|pageviews"})]


def search_wikipedia(query, limit=6):
    """Matching pages with their introductions only, in one request."""
    return _wiki({"generator": "search", "gsrsearch": query, "gsrlimit": limit, "exintro": 1,
                  "exlimit": "max", "prop": "extracts|info|pageviews"})


def search_arxiv(query, limit=3):
    words = re.findall(r"[A-Za-z0-9]+", query)[:8]
    if not words:
        return []
    root = ET.fromstring(_get(ARXIV, {"search_query": " AND ".join("all:" + w for w in words),
                                      "max_results": limit, "sortBy": "relevance"}, 3.0))
    ns = {"a": "http://www.w3.org/2005/Atom"}
    clean = lambda s: re.sub(r"\s+", " ", s or "").strip()
    docs = []
    for e in root.findall("a:entry", ns):
        url = clean(e.findtext("a:id", "", ns)).replace("http://", "https://")
        docs.append(Document("arxiv", clean(e.findtext("a:title", "", ns)), url,
                             clean(e.findtext("a:summary", "", ns)), url.rsplit("/", 1)[-1]))
    return docs


def passages(doc, words=110):
    """Split a document into passages, dropping reference-style tail sections."""
    body = re.split(r"\n=+ (?:See also|References|Notes|External links|Further reading) =+", doc.text)[0]
    out, cur, n = [], [], 0
    for sent in re.split(r"(?<=[.!?])\s+|\n+", body):
        sent = sent.strip()
        if not sent or sent.startswith("=="):
            continue
        cur.append(sent)
        n += len(sent.split())
        if n >= words:
            out.append(Passage(doc, " ".join(cur)))
            cur, n = [], 0
    if cur:
        out.append(Passage(doc, " ".join(cur)))
    return out

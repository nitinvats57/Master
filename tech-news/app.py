"""Tech news reader. Run: python3 app.py, then open http://localhost:8000"""
import html, json, re, subprocess, time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse

FEEDS = {
    "BBC Science": "http://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    "New Scientist": "https://www.newscientist.com/feed/home",
    "Science News": "https://www.sciencenews.org/feed",
    "Popular Science": "https://www.popsci.com/rss.xml",
    "Science": "https://www.science.org/rss/news_current.xml",
    "Science Daily": "https://www.sciencedaily.com/rss/all.xml",
    "Phys.org": "https://phys.org/rss-feed/",
    "MIT Tech Review": "https://www.technologyreview.com/feed/",
    "Quanta Magazine": "https://www.quantamagazine.org/feed/",
    "TechCrunch": "https://techcrunch.com/feed/",
    "TechRadar": "https://www.techradar.com/rss",
    "VentureBeat": "https://venturebeat.com/feed/",
}
CACHE_SECONDS = 600
cache, lock = {"time": 0, "data": None}, Lock()

def clean(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))
    return re.sub(r"\s+", " ", s).strip()

def to_iso(s):
    for parse in (parsedate_to_datetime, lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))):
        try:
            d = parse(s.strip())
            return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()
        except (ValueError, TypeError, IndexError):
            pass
    m = re.match(r"\d{4}-\d\d-\d\d", s.strip())  # date only (Science); noon keeps the day stable in most time zones
    return m.group() + "T12:00:00+00:00" if m else ""

def fetch(feed):
    name, url = feed
    try:
        r = subprocess.run(["curl", "-sSfL", "--compressed", "--max-time", "20", "-A", "TechNewsReader/1.0", url], capture_output=True)
        if r.returncode:
            raise RuntimeError(r.stderr.decode(errors="replace").strip())
        out = []
        for item in ET.fromstring(r.stdout.strip()).iter():
            if item.tag.split("}")[-1] not in ("item", "entry"):
                continue
            f = {}
            for c in item:
                f.setdefault(c.tag.split("}")[-1], (c.text or "").strip() or c.get("href", ""))
            link = f.get("link", "")
            if not link.startswith(("http://", "https://")):
                continue
            desc = clean(f.get("description") or f.get("summary"))
            out.append({"title": clean(f.get("title")), "link": link, "source": name,
                        "desc": desc[:220] + "…" if len(desc) > 220 else desc,
                        "date": to_iso(f.get("pubDate") or f.get("date") or f.get("published") or f.get("updated") or ""),
                        "domain": (urlparse(link).hostname or "").removeprefix("www.")})
        return out, None if out else f"{name}: no articles"
    except Exception as e:
        return [], f"{name}: {e}"

def get_news(force=False):
    with lock:
        if force or not cache["data"] or time.time() - cache["time"] > CACHE_SECONDS:
            with ThreadPoolExecutor(12) as ex:
                results = list(ex.map(fetch, FEEDS.items()))
            unique = {a["link"]: a for items, _ in results for a in items}
            cache.update(time=time.time(), data={"articles": list(unique.values()),
                         "sources": list(FEEDS), "errors": [e for _, e in results if e]})
        return cache["data"]

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/api/news":
            body, kind = json.dumps(get_news(query == "refresh=1")).encode(), "application/json"
        elif path == "/":
            body, kind = Path(__file__).with_name("index.html").read_bytes(), "text/html; charset=utf-8"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass

if __name__ == "__main__":
    print("Open http://localhost:8000  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()

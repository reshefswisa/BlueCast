import feedparser

def fetch_rss(urls, max_items=5):
    out = []
    for u in urls:
        try:
            feed = feedparser.parse(u)
            for e in (feed.entries or [])[:max_items]:
                title = getattr(e, "title", "") or ""
                link = getattr(e, "link", "") or ""
                summary = getattr(e, "summary", "") or ""
                out.append({
                    "provider": "rss",
                    "source": u,
                    "title": title,
                    "text": summary or title,
                    "url": link
                })
        except Exception as e:
            print(f"[ingest] rss error {u}: {e}")
    return out

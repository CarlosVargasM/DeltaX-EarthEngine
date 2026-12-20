"""Read the documented public CDS STAC collections catalogue, metadata only."""
import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

URL = "https://cds.climate.copernicus.eu/api/catalogue/v1/collections"
DOCS = "https://cds.climate.copernicus.eu/api/catalogue/v1/docs"
PATTERN = re.compile(r"climate[\s_-]*set|climate hazard screening", re.IGNORECASE)


def allowed(url):
    origin = urlsplit(url)
    return origin.scheme == "https" and origin.netloc == "cds.climate.copernicus.eu" and origin.path == "/api/catalogue/v1/collections"


def fetch(url):
    if not allowed(url):
        raise ValueError("Unexpected catalogue URL")
    with urlopen(Request(url, headers={"Accept": "application/json", "User-Agent": "DeltaX-CDS-metadata/1.0"}), timeout=30) as response:
        if not allowed(response.geturl()):
            raise ValueError("Unexpected catalogue redirect")
        body = response.read(30_000_001)
    if len(body) > 30_000_000:
        raise ValueError("Catalogue response too large")
    return json.loads(body)


def check_catalogue(fetch_page=fetch):
    """A candidate still needs human review of documentation, licence and API form."""
    url, visited, found, seen = URL, set(), [], set()
    while url:
        if not allowed(url) or url in visited or len(visited) >= 100:
            raise ValueError("Invalid or incomplete catalogue pagination")
        visited.add(url)
        data = fetch_page(url)
        if not isinstance(data, dict) or not isinstance(data.get("collections"), list):
            raise ValueError("Invalid STAC collections response")
        for item in data["collections"]:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                raise ValueError("Invalid catalogue item")
            key = item["id"]
            if key in seen:
                continue
            seen.add(key)
            fields = [key, item.get("title") or "", item.get("description") or ""]
            if any(PATTERN.search(str(field)) for field in fields):
                found.append({"id": key, "title": item.get("title"), "licence": item.get("license"),
                              "collection_url": URL + "/" + key})
        next_links = [x["href"] for x in data.get("links", []) if x.get("rel") == "next" and isinstance(x.get("href"), str)]
        if len(next_links) > 1:
            raise ValueError("Ambiguous catalogue pagination")
        url = urljoin(url, next_links[0]) if next_links else None
    if not seen:
        raise ValueError("Unexpected empty catalogue; no availability conclusion")
    return {"status": "candidate_requires_validation" if found else "no_matching_collection_in_catalogue",
            "catalogue": URL, "documentation": DOCS,
            "checked_utc": datetime.now(timezone.utc).isoformat(), "pages": len(visited),
            "collections_scanned": len(seen), "candidates": found, "data_downloaded": False}


if __name__ == "__main__":
    print(json.dumps(check_catalogue(), ensure_ascii=False, indent=2))

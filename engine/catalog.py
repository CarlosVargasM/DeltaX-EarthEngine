"""Read-only discovery of the official Earth Engine STAC metadata."""
import argparse
import json
from urllib.parse import urljoin, urlsplit
from urllib.request import urlopen

ROOT = "https://storage.googleapis.com/earthengine-stac/catalog/catalog.json"

def trusted(url):
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc != "storage.googleapis.com" or not p.path.startswith("/earthengine-stac/catalog/") or not p.path.endswith(".json") or ".." in p.path.split("/"):
        raise ValueError("URL outside official catalog")
    return url

def load(url):
    with urlopen(trusted(url), timeout=25) as response:
        trusted(response.geturl())
        return json.load(response)

def children(doc, url):
    return [(link.get("title", link["href"]), trusted(urljoin(url, link["href"])))
            for link in doc.get("links", []) if link.get("rel") in ("child", "item")]

def providers(fetch=load):
    return children(fetch(ROOT), ROOT)

def datasets(provider, fetch=load):
    choices = dict(providers(fetch))
    if provider not in choices:
        raise ValueError("Unknown catalog provider")
    seen, pending, rows = set(), [choices[provider]], []
    while pending:
        url = pending.pop()
        if url in seen:
            continue
        if len(seen) >= 2000:
            raise RuntimeError("Traversal limit reached; catalog not complete")
        seen.add(url)
        doc = fetch(url)
        if doc.get("gee:type"):
            rows.append({"id": doc.get("id"), "title": doc.get("title"),
                         "type": doc["gee:type"], "metadata_url": url})
        else:
            pending.extend(u for _, u in children(doc, url))
    return sorted(rows, key=lambda r: r["id"] or "")

def describe(url, fetch=load):
    doc = fetch(trusted(url))
    if not doc.get("gee:type"):
        raise ValueError("Not an Earth Engine dataset")
    return {"id": doc.get("id"), "title": doc.get("title"),
            "type": doc["gee:type"], "description": doc.get("description"),
            "extent": doc.get("extent"), "keywords": doc.get("keywords"),
            "providers": doc.get("providers"), "license": doc.get("license"),
            "terms": doc.get("gee:terms_of_use"),
            "bands": doc.get("summaries", {}).get("eo:bands"),
            "metadata_url": url}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("providers")
    ls = sub.add_parser("datasets")
    ls.add_argument("provider")
    ls.add_argument("--search", default="")
    d = sub.add_parser("describe")
    d.add_argument("url")
    args = parser.parse_args()
    if args.command == "providers":
        result = providers()
    elif args.command == "datasets":
        result = [r for r in datasets(args.provider) if args.search.casefold() in json.dumps(r, ensure_ascii=False).casefold()]
    else:
        result = describe(args.url)
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

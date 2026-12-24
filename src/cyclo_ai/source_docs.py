"""Read the rendered public manual. Web tables are for reference only."""

import re
from html.parser import HTMLParser
from urllib.parse import unquote

from .web_search import SITEMAP, docs_results

DOCS = "https://docs.robotis.com/docs/"
MODELS = DOCS + "dxl/model_reference/"


class Article(HTMLParser):
    """Collect text blocks and tables, including compact HTML with implicit cell ends."""

    def __init__(self, body):
        super().__init__()
        self.blocks = []
        self.tables = []
        self.links = {}
        self.buffer = []
        self.heading = self.skip = self.anchor = ""
        self.inside = False
        self.labels = []
        self.breadcrumb = False
        self.rows = self.cells = None
        self.feed(body.decode("utf-8"))
        self.close()
        if not self.blocks:
            raise ValueError("Missing article text")
        self.headings = {i: (a, t) for i, (a, t, level) in enumerate(self.blocks) if level}

    def flush(self):
        value = " ".join("".join(self.buffer).replace("\u200b", "").split())
        self.buffer = []
        if value:
            self.blocks.append((self.anchor, value, int(self.heading[1]) if self.heading else 0))

    def row(self):
        if self.cells:
            cells = [" ".join("".join(c).split()) for c in self.cells]
            self.rows.append(cells)
            self.blocks.append((self.anchor, " | ".join(cells), False))
            self.cells = None

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.inside = True
        if self.inside and self.skip == "nav" and tag == "li":
            self.breadcrumb = (
                "breadcrumbs__item--active" in (dict(attrs).get("class") or "").split()
            )
        if not self.inside or self.skip:
            return
        if tag in ("style", "script", "nav", "button", "svg", "footer"):
            self.skip = tag
        elif tag == "table":
            self.flush()
            self.rows = []
        elif self.rows is not None:
            if tag == "tr":
                self.row()
                self.cells = []
            elif tag in ("th", "td") and self.cells is not None:
                self.cells.append([])
            elif tag == "a" and self.cells:
                href = dict(attrs).get("href") or ""
                if href.startswith("#"):
                    self.links[len(self.tables), len(self.rows), len(self.cells) - 1] = href[1:]
            elif tag == "br":
                self.handle_data(" ")
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.flush()
            self.heading = tag
            self.anchor = dict(attrs).get("id") or ""
        elif tag in ("p", "li", "br", "pre"):
            self.flush()

    def handle_data(self, data):
        if self.inside and (self.breadcrumb or self.heading == "h1"):
            self.labels.append(data.strip())
        if self.inside and not self.skip:
            if self.cells:
                self.cells[-1].append(data)
            elif self.rows is None:
                self.buffer.append(data)

    def handle_endtag(self, tag):
        if not self.inside:
            return
        if self.skip:
            if self.skip == tag:
                self.breadcrumb = False
                self.skip = ""
        elif tag == "table" and self.rows is not None:
            self.row()
            if self.rows:
                self.tables.append((self.anchor, self.rows))
            self.rows = None
        elif tag == "tr" and self.rows is not None:
            self.row()
        elif tag == self.heading:
            self.flush()
            self.heading = ""
        elif tag == "article":
            self.flush()
            self.inside = False

    def registers(self, full):
        items = []
        omitted = 0
        anchors = {anchor: i for i, (anchor, _) in self.headings.items() if anchor}
        titles = {norm(text): i for i, (_, text) in self.headings.items()}
        for table, (anchor, rows) in enumerate(self.tables):
            fields = [v.lower().replace(" ", "") for v in rows[0]]
            if not {"address", "dataname", "access"} <= set(fields):
                continue
            for index, cells in enumerate(rows[1:], 1):
                if len(cells) != len(fields):
                    raise ValueError("Inconsistent table columns")
                row = dict(zip(fields, cells))
                if row["address"] in ("…", "...") and row["dataname"] in ("…", "..."):
                    omitted += 1
                    continue
                item = {"address": row["address"], "name": row["dataname"], "access": row["access"]}
                for key, column in (
                    ("width", "size(byte)"),
                    ("modbusAddress", "modbusaddress"),
                    ("memory", "area"),
                    ("min", "min"),
                    ("max", "max"),
                    ("initial", "initialvalue"),
                    ("range", "range"),
                    ("unit", "unit"),
                    ("description", "description"),
                ):
                    if column in row:
                        item[key] = row[column]
                for key in ("address", "width"):
                    if str(item.get(key)).isdecimal():
                        item[key] = int(item[key])
                if full:
                    item["rawCells"] = row
                if "memory" not in item and ("eeprom" in anchor or "ram" in anchor):
                    item["memory"] = "EEPROM" if "eeprom" in anchor else "RAM"
                link = self.links.get((table, index, fields.index("dataname")))
                # Several registers can share one linked section. Without a link,
                # require a whole heading to avoid mixing Moving and Moving Status.
                start = anchors.get(link)
                if start is None:
                    start = titles.get(
                        norm(item["name"] + row["address"]), titles.get(norm(item["name"]))
                    )
                if start is not None:
                    item["anchor"] = self.blocks[start][0]
                items.append((item, start))
        return items, omitted

    def specs(self):
        for anchor, rows in self.tables:
            if anchor.startswith("specification") or "Specifications" in rows[0]:
                return [{"item": r[0], "value": " | ".join(r[1:])} for r in rows[1:] if len(r) > 1]
        return []

    def match(self, query):
        words = query.casefold().replace("_", " ").split()
        key = norm(query)
        if not key:
            return None
        exact = next((i for i, (_, t) in self.headings.items() if norm(t) == key), None)
        if exact is not None:
            return exact
        best = None
        for i, (_, text, heading) in enumerate(self.blocks):
            if all(w in text.casefold() for w in words):
                if heading:
                    return i
                if best is None:
                    best = i
        return best


def page(url, reader):
    if not url.startswith(DOCS):
        raise ValueError("Unknown documentation host")
    return Article(reader(url.rstrip("/") + "/"))


def norm(text):
    return re.sub(r"[^\w+]|_", "", text.casefold().replace("(2.0)", "-2"))


def alias_base(name):
    """Match connector variants to a page while retaining its protocol version."""
    if name.endswith("+"):
        return norm(name[:-1] + "A")
    stem = re.sub(
        r"-?(?:AT|AR|T|R)(?:/(?:AT|AR|T|R))*(?=\(2\.0\)$|$)", "", name, flags=re.IGNORECASE
    )
    return norm(stem)


def models(routes):
    for link in routes:
        if not link.startswith(MODELS):
            continue
        cid = unquote(link.removeprefix(MODELS)).rstrip("/")
        if link.endswith("/") and not any(c.isdigit() for c in cid.rsplit("/", 1)[-1]):
            continue
        yield {
            "id": cid,
            "title": cid.rsplit("/", 1)[-1].upper(),
            "family": cid.split("/")[0],
            "canonicalCandidateUrl": link,
        }


def candidates(routes, name):
    """Use the sitemap slug first. Confirm suffix variants on the selected page."""
    key = norm(name)
    entries = list(models(routes))
    exact = [m for m in entries if key == norm(m["title"]) or name == m["id"]]
    if exact:
        return exact
    base = alias_base(name)
    return [m for m in entries if base == norm(m["title"])]


def aliases(doc, model):
    """Keep labels tied to this sitemap path. Headings may omit a protocol suffix."""
    values = {model["title"]}
    slug = norm(model["title"])
    for label in doc.labels:
        for name in label.split(","):
            name = name.strip()
            if slug not in (norm(name), alias_base(name)):
                continue
            values.add(name)
            parts = re.fullmatch(r"(.+?)(AT|AR|T|R)((?:/(?:AT|AR|T|R))+)(.*)", name)
            if parts:
                for suffix in (parts[2] + parts[3]).split("/"):
                    values.add(parts[1] + suffix + parts[4])
    return sorted(values)


def resolve(a, routes):
    if "guide" in a:
        ident = a["guide"].rstrip("/")
        url = "https://docs.robotis.com/" + ident
        if url not in {u.rstrip("/") for u in routes}:
            raise ValueError("Unknown Docs path")
        return {"id": ident, "title": ident, "canonicalCandidateUrl": url}
    if "catalogId" in a:
        hits = [m for m in models(routes) if m["id"] == a["catalogId"]]
    else:
        hits = candidates(routes, a["model"])
    if len(hits) != 1:
        raise ValueError("Select a unique model or an exact catalogId from the current sitemap")
    return hits[0]


def paginate(items, a, key):
    start = a["offset"]
    end = start + a["limit"]
    return {
        key: items[start:end],
        "totalMatched": len(items),
        "nextOffset": end if end < len(items) else None,
    }


def reference(m):
    return {
        "title": m["title"],
        "url": m["canonicalCandidateUrl"].rstrip("/") + "/",
        "catalogId": m["id"],
    }


def list_models(a, routes, reader):
    query = a.get("query", "")
    key = norm(query)
    entries = list(models(routes))
    if not entries:
        raise ValueError("Missing model paths in the current sitemap")
    matches = [m for m in entries if not query or (key and key in norm(m["id"]))]
    if query and not matches:
        for m in candidates(routes, query):
            names = aliases(page(m["canonicalCandidateUrl"], reader), m)
            if key in map(norm, names):
                matches.append(dict(m, aliases=names))
    result = paginate(matches, a, "models")
    result["sources"] = [reference(m) for m in result["models"]]
    return result


def documents(a, reader):
    routes = docs_results(reader(SITEMAP))
    if a["action"] == "models" and not ("model" in a or "catalogId" in a):
        return list_models(a, routes, reader)
    m = resolve(a, routes)
    return read_page(a, m, reader)


def read_page(a, m, reader):
    result = {"sources": [reference(m)], "catalogId": m["id"]}
    doc = page(m["canonicalCandidateUrl"], reader)
    if (
        "model" in a
        and a["model"] != m["id"]
        and norm(a["model"]) not in map(norm, aliases(doc, m))
    ):
        raise ValueError("The published model page does not confirm this alias")
    if a["action"] == "models":
        result.update(specifications=doc.specs(), model=reference(m), aliases=aliases(doc, m))
    else:
        if "guide" not in a:
            result["model"] = m["title"]
        manual(a, doc, result)
    return result


def excerpt(doc, start, a, *, bounded=True):
    """Stop before a sibling heading. Keep line numbers relative to the full article."""
    full = a["detail"] == "full"
    count = min(a["lineCount"], 160 if full else 20)
    budget = 12000 if full else 5000
    stop = len(doc.blocks)
    if bounded:
        level = doc.blocks[start][2] or 6
        stop = next((i for i in doc.headings if i > start and doc.blocks[i][2] <= level), stop)
    first = max(start, a.get("startLine", 1) - 1)
    rows = []
    for i in range(first, min(first + count, stop)):
        text = doc.blocks[i][1]
        if rows and len(text) > budget:
            break
        rows.append({"line": i + 1, "text": text[:12000]})
        budget -= len(text)
    end = first + len(rows)
    return {"sourceLines": rows, "nextLine": end + 1 if end < stop else None}


def register_matches(rows, term, partial):
    key = norm(term)
    if not key:
        return []
    exact = [
        row
        for row in rows
        if key in (norm(row[0]["name"]), norm(row[0]["name"] + str(row[0]["address"])))
    ]
    if exact or not partial:
        return exact
    return [row for row in rows if key in norm(row[0]["name"])]


def select_topics(a, doc, rows, terms, batch):
    topics = []
    selected = []
    for term in terms:
        matches = register_matches(rows, term, partial=not batch)
        if matches:
            selected.extend(row for row in matches if row not in selected)
            topics.append(
                {
                    "query": term,
                    "matched": True,
                    "kind": "register",
                    "names": [item["name"] for item, _ in matches],
                }
            )
            continue
        start = doc.match(term)
        if start is None:
            topics.append({"query": term, "matched": False, "kind": "missing"})
        else:
            topics.append(
                {
                    "query": term,
                    "matched": True,
                    "kind": "text",
                    "anchor": doc.blocks[start][0],
                    **excerpt(doc, start, a),
                }
            )

    return selected, topics


def manual(a, doc, result):
    rows, omitted = doc.registers(a["detail"] == "full")
    if omitted:
        result["omittedEllipsisRows"] = omitted
    if rows:
        result["execution"] = "Reference only. Device operations use the reviewed catalog."
    query = a.get("topic") or a.get("query", "")
    batch = isinstance(query, list)
    if query:
        selected, topics = select_topics(a, doc, rows, query if batch else [query], batch)
    else:
        selected, topics = rows, []
        result["toc"] = [
            {"line": i + 1, "title": title, "anchor": anchor}
            for i, (anchor, title) in doc.headings.items()
        ]
    result.update(paginate(selected, a, "items"), format="Rendered article blocks")
    items = []
    for item, start in result["items"]:
        if query and start is not None:
            item["section"] = excerpt(doc, start, a)
            if start + 1 < len(doc.blocks) and not doc.blocks[start + 1][2]:
                item.setdefault("description", doc.blocks[start + 1][1][:1000])
        items.append(item)
    result["items"] = items
    result["matched"] = a.get("startLine", 1) <= len(doc.blocks) and (
        not query or any(t["matched"] for t in topics)
    )
    if batch:
        result.update(topics=topics, missing=[t["query"] for t in topics if not t["matched"]])
    else:
        single_excerpt(a, doc, result, topics)


def single_excerpt(a, doc, result, topics):
    """Keep the top-level text and absolute line cursor for single-topic clients."""
    matches = result["items"] or topics
    first = matches[0] if matches else {}
    page = first.get("section", first)
    anchor = first.get("anchor", "")
    lines = page.get("sourceLines", [])
    if not topics or ("startLine" in a and (not lines or lines[0]["line"] != a["startLine"])):
        start = a.get("startLine", 1) - 1
        page = excerpt(doc, start, a, bounded=False)
        anchor = doc.blocks[start][0] if start < len(doc.blocks) else ""
        result["matched"] = bool(page["sourceLines"])
    result.update(sourceLines=page.get("sourceLines", []), nextLine=page.get("nextLine"))
    if anchor:
        result["sources"][0]["url"] += "#" + anchor

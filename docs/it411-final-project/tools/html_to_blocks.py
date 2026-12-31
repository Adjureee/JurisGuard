"""Turn the generated IT411_FinalProject.html into a JSON block list for generate_docx.js.

Used by build_docx.py. Diagrams (inline SVG) are exported as PNG files so the Word
file contains pictures; every other element becomes editable Word content.
"""
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

VOID = {"br", "img", "meta", "hr", "input", "link"}


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []

    def cls(self):
        return self.attrs.get("class", "").split()


class Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", [])
        self.cur = self.root
        self.skip_depth = 0  # inside <style>, <head>, <script>

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "title"):
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        if self.skip_depth:
            return
        if tag in ("path", "rect", "text", "marker"):
            return  # SVG internals are handled by exporting the whole <svg>
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)

    def handle_endtag(self, tag):
        if tag in ("style", "script", "title"):
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth or tag in VOID:
            return
        node = self.cur
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.cur = node.parent

    def handle_data(self, data):
        if self.skip_depth:
            return
        self.cur.children.append(data)


def parse(path):
    builder = Builder()
    builder.feed(Path(path).read_text(encoding="utf-8"))
    return builder.root


def find(node, tag):
    for child in node.children:
        if isinstance(child, Node):
            if child.tag == tag:
                return child
            hit = find(child, tag)
            if hit:
                return hit
    return None


def text_of(node):
    if isinstance(node, str):
        return node
    if node.tag in ("svg", "style"):
        return ""
    if node.tag == "br":
        return " "
    return "".join(text_of(c) for c in node.children)


def clean(text):
    return re.sub(r"\s+", " ", text).strip()


def inline(node, fmt=None, out=None):
    """Flatten inline content into runs: {text, bold, code, fill} and {br: true}."""
    fmt = fmt or {}
    out = [] if out is None else out
    for child in node.children:
        if isinstance(child, str):
            text = re.sub(r"\s+", " ", child)
            if text:
                out.append({"text": text, **fmt})
        elif child.tag == "br":
            out.append({"br": True})
        elif child.tag == "svg":
            continue
        else:
            sub = dict(fmt)
            if child.tag in ("b", "strong", "th"):
                sub["bold"] = True
            if child.tag == "code":
                sub["code"] = True
            if "fill" in child.cls():
                sub["fill"] = True
            inline(child, sub, out)
    # trim leading/trailing spaces of the paragraph
    while out and "text" in out[0] and not out[0]["text"].strip():
        out.pop(0)
    while out and "text" in out[-1] and not out[-1]["text"].strip():
        out.pop()
    if out and "text" in out[0]:
        out[0] = {**out[0], "text": out[0]["text"].lstrip()}
    if out and "text" in out[-1]:
        out[-1] = {**out[-1], "text": out[-1]["text"].rstrip()}
    return out


def pct(style):
    m = re.search(r"width:\s*([\d.]+)%", style or "")
    return float(m.group(1)) if m else None


class Converter:
    def __init__(self):
        self.svg_count = 0
        self.ol_count = 0

    def table(self, node, landscape):
        caption = ""
        rows = []
        classes = node.cls()
        for child in node.children:
            if not isinstance(child, Node):
                continue
            if child.tag == "caption":
                caption = clean(text_of(child))
            elif child.tag in ("thead", "tbody"):
                rows += [r for r in child.children if isinstance(r, Node) and r.tag == "tr"]
            elif child.tag == "tr":
                rows.append(child)
        out_rows, widths = [], []
        for row in rows:
            cells = []
            for cell in [c for c in row.children if isinstance(c, Node) and c.tag in ("td", "th")]:
                cells.append({"runs": inline(cell), "header": cell.tag == "th", "fill": "fill" in cell.cls()})
                if cell.tag == "th":
                    widths.append(pct(cell.attrs.get("style")))
            out_rows.append(cells)
        if not widths or any(w is None for w in widths):
            widths = None
        return {"type": "table", "caption": caption, "rows": out_rows, "widths": widths,
                "log": "long" in classes and landscape, "signoff": "signoff" in classes}

    def block(self, node, landscape=False):
        out = []
        for child in node.children:
            if isinstance(child, str):
                continue
            tag, cls = child.tag, child.cls()
            if tag in ("h1", "h2", "h3"):
                out.append({"type": "heading", "level": int(tag[1]), "runs": inline(child), "toc": "data-toc" in child.attrs})
            elif tag == "p":
                out.append({"type": "p", "runs": inline(child), "cls": cls})
            elif tag in ("ul", "ol"):
                ordered = tag == "ol"
                if ordered:
                    self.ol_count += 1
                items = [inline(li) for li in child.children if isinstance(li, Node) and li.tag == "li"]
                out.append({"type": "list", "ordered": ordered, "ref": f"ol{self.ol_count}" if ordered else "bullets", "items": items})
            elif tag == "table":
                out.append(self.table(child, landscape))
            elif tag == "figure":
                svg = find(child, "svg")
                img = find(child, "img")
                cap = find(child, "figcaption")
                if svg is not None:
                    self.svg_count += 1
                    out.append({"type": "image", "svg_index": self.svg_count - 1, "caption": inline(cap) if cap else []})
                elif img is not None:
                    out.append({"type": "image", "src": img.attrs["src"], "caption": inline(cap) if cap else []})
            elif tag == "div" and "shot" in cls:
                img = find(child, "img")
                caps = [c for c in child.children if isinstance(c, Node) and c.tag == "div"]
                out.append({"type": "image", "src": img.attrs["src"], "alt": img.attrs.get("alt", ""),
                            "caption": inline(caps[0]) if caps else []})
            elif tag == "div" and "toc-row" in cls:
                continue
            else:
                out += self.block(child, landscape)
        return out


def convert(html_path):
    root = parse(html_path)
    body = find(root, "body")
    conv = Converter()
    sections = []
    for sec in [c for c in body.children if isinstance(c, Node) and c.tag == "section"]:
        cls = sec.cls()
        landscape = "logsheet" in cls
        blocks = conv.block(sec, landscape)
        kind = "title" if "title" in cls else "logsheet" if landscape else "part" if "part" in cls else "plain"
        sections.append({"kind": kind, "blocks": blocks})
    return sections, conv.svg_count


if __name__ == "__main__":
    sections, svgs = convert(sys.argv[1])
    Path(sys.argv[2]).write_text(json.dumps({"sections": sections, "svg_count": svgs}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(sections), "sections,", svgs, "diagrams,", sum(len(s["blocks"]) for s in sections), "blocks")

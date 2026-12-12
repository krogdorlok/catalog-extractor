"""L1 layout: PyMuPDF pages, blocks, lines and spans, with block ids `p####:b###` (the template's own convention),
running header/footer detection and per-page text-quality diagnostics. No catalog-specific rules here."""
import collections
import re
from dataclasses import dataclass, field

import pymupdf

SUPERSCRIPT = 1  # PyMuPDF span flag bit 0
BOLD = 16        # PyMuPDF span flag bit 4
PLAIN_PUNCT = set(".,;:!?()[]{}'\"-/&%$#@*+=<>|_~^`\u2013\u2014\u2018\u2019\u201c\u201d\u2022\u00a7\u00b0\u00a9\u00ae\u2122\u00b7")  # ordinary print punctuation


@dataclass
class Span:
    text: str
    size: float
    flags: int
    font: str
    bbox: tuple

    @property
    def bold(self):
        return bool(self.flags & BOLD) or "bold" in self.font.lower()

    @property
    def superscript(self):
        return bool(self.flags & SUPERSCRIPT)


@dataclass
class Line:
    spans: list
    bbox: tuple

    @property
    def text(self):
        return "".join(s.text for s in self.spans)


@dataclass
class Block:
    id: str          # p####:b###, b### = index in get_text("blocks") / dict "number"
    page: int        # 1-based PDF page
    number: int
    bbox: tuple
    text: str        # exactly get_text("blocks") text, so template char offsets stay valid
    lines: list = field(default_factory=list)
    kind: str = "text"   # text | image | header | footer


@dataclass(frozen=True)
class LocalLink:
    bbox: tuple
    target_page: int      # 1-based PDF page
    target_y: float


@dataclass
class Page:
    number: int
    label: str
    width: float
    height: float
    blocks: list
    diagnostics: dict = field(default_factory=dict)
    local_links: list[LocalLink] = field(default_factory=list)


def block_id(page, number):
    return f"p{page:04d}:b{number:03d}"


def _norm(text):
    return re.sub(r"\d+", "#", " ".join(text.split())).lower()


def load(path, pages=None):
    """Return a list of Page. `pages` limits to an iterable of 1-based page numbers (tests, sampling)."""
    doc = pymupdf.open(path)
    out = []
    for i in (p - 1 for p in pages) if pages else range(doc.page_count):
        pg = doc[i]
        raw = {b[5]: b for b in pg.get_text("blocks")}
        blocks = []
        for b in pg.get_text("dict")["blocks"]:
            n = b["number"]
            if b.get("type", 0) == 1:
                blocks.append(Block(block_id(i + 1, n), i + 1, n, tuple(b["bbox"]), "", [], "image"))
                continue
            lines = [Line([Span(s["text"], s["size"], s["flags"], s["font"], tuple(s["bbox"])) for s in l["spans"]], tuple(l["bbox"]))
                     for l in b.get("lines", [])]
            text = raw[n][4] if n in raw else "\n".join(l.text for l in lines) + "\n"
            blocks.append(Block(block_id(i + 1, n), i + 1, n, tuple(b["bbox"]), text, lines))
        links = [LocalLink(tuple(link["from"]), link["page"] + 1, round(float(link["to"].y), 2))
                 for link in pg.get_links() if link.get("kind") == pymupdf.LINK_GOTO
                 and link.get("page", -1) >= 0 and link.get("to") is not None]
        page = Page(i + 1, pg.get_label() or str(i + 1), pg.rect.width, pg.rect.height, blocks, local_links=links)
        page.diagnostics = diagnostics(page)
        out.append(page)
    mark_running_bands(out)
    return out


def mark_running_bands(pages, band=0.08, min_share=0.2):
    """Header/footer = a block inside the top or bottom `band` of the page whose digit-normalized first line repeats
    on at least `min_share` of pages. Learned per document, so it works for any producer."""
    def edge(p, b):
        if b.kind != "text":
            return None
        if b.bbox[3] <= p.height * band:
            return "header"
        if b.bbox[1] >= p.height * (1 - band):
            return "footer"
        return None
    counts = collections.Counter()
    for p in pages:
        seen = {(edge(p, b), _norm(b.text.split("\n")[0])) for b in p.blocks if edge(p, b)}
        counts.update(seen)
    need = max(2, int(len(pages) * min_share))
    for p in pages:
        for b in p.blocks:
            e = edge(p, b)
            if e and counts[(e, _norm(b.text.split("\n")[0]))] >= need:
                b.kind = e


def running_title(page):
    """Text of a running header besides the page number and repeated name, e.g. '596 Curriculum in Aerospace Engineering'."""
    for b in page.blocks:
        if b.kind == "header":
            rest = [l.strip() for l in b.text.split("\n")[1:] if l.strip()]
            if rest:
                return " ".join(rest)
    return ""


def diagnostics(page):
    """Text-quality signals that route a page to OCR (D1). The pilot never runs OCR (D23 R1): pages are only flagged."""
    text = re.sub(r"([._\-\u2026])\1{3,}|\u2026{2,}", " ", "".join(b.text for b in page.blocks))  # drop dot leaders (tables of contents)
    area = page.width * page.height or 1
    img = sum((b.bbox[2] - b.bbox[0]) * (b.bbox[3] - b.bbox[1]) for b in page.blocks if b.kind == "image") / area
    chars = len(text.strip())
    bad = sum(1 for c in text if c == "�" or 0xE000 <= ord(c) <= 0xF8FF)
    odd = sum(1 for c in text if not (c.isalnum() or c.isspace() or c in PLAIN_PUNCT)) / chars if chars else 0.0
    reasons = []
    if chars == 0:
        reasons.append("no_text_layer")
    if img > 0.3 and chars < 200:
        reasons.append("image_without_text")
    if chars and bad / chars > 0.01:
        reasons.append("replacement_or_private_use_chars")
    if chars > 200 and odd > 0.2:
        reasons.append("implausible_character_mix")
    return {"chars": chars, "image_area_share": round(img, 3), "bad_char_share": round(bad / chars, 4) if chars else 0.0,
            "odd_char_share": round(odd, 3), "needs_ocr": bool(reasons), "reasons": reasons}

"""Fixture PDFs generated with PyMuPDF itself: small, deterministic, built in milliseconds.

`book_pdf()` is a three-page book exercising every block kind:

    page 1  running header + page number · `Chapter 1 Stocks` · a hyphenated paragraph
            `1.1 Flows` · a Courier listing + `Listing 1.1` · two bullets · a centred
            formula · a ruled 3x3 table + `Table 1.1`
    page 2  an image + `Figure 1.1` · a shaded `Key point` box · `Chapter 2 Loops`
            a paragraph + a small-type footnote at the page bottom
    page 3  two columns, two paragraphs each
"""

# mypy: disallow-untyped-calls=False

from pathlib import Path

import pymupdf

HEADER = "Thinking in Systems"
TOC = [[1, "Chapter 1 Stocks", 1], [2, "1.1 Flows", 1], [1, "Chapter 2 Loops", 2]]
CODE = "def flow(stock):\n    return stock * 0.5"
TABLE_HEADER = ["Name", "Kind", "Rate"]
TABLE_ROWS = [["Bathtub", "stock", "0.5"], ["Faucet", "flow", "2.0"]]
LEFT = ["Left column opens here.", "Left column closes here."]
RIGHT = ["Right column opens here.", "Right column closes here."]


def _text(page: pymupdf.Page, x: float, y: float, text: str, size: float = 11, **kw) -> None:
    page.insert_text((x, y), text, fontsize=size, **kw)


def _book_page(doc: pymupdf.Document, number: int) -> pymupdf.Page:
    page = doc.new_page()  # A4: 595 x 842
    _text(page, 72, 40, HEADER, 9)
    _text(page, 290, 810, str(number), 9)
    return page


def _page_one(page: pymupdf.Page) -> None:
    _text(page, 72, 100, "Chapter 1 Stocks", 20, fontname="hebo")
    _text(page, 72, 140, "A stock is the memory of a system and this opening para-")
    _text(page, 72, 154, "graph wraps across two lines.")
    _text(page, 72, 190, "1.1 Flows", 14, fontname="hebo")
    for i, line in enumerate(CODE.split("\n")):
        _text(page, 72, 220 + 12 * i, line, 10, fontname="cour")
    _text(page, 72, 254, "Listing 1.1 A flow function", 10)
    _text(page, 72, 284, "\u2022 inflows fill the stock", 11)
    _text(page, 72, 298, "\u2022 outflows drain the stock", 11)
    _text(page, 250, 330, "E = m \u00d7 c^2")
    for r, row in enumerate([TABLE_HEADER, *TABLE_ROWS]):
        for c, cell in enumerate(row):
            rect = pymupdf.Rect(72 + c * 100, 360 + r * 20, 172 + c * 100, 380 + r * 20)
            page.draw_rect(rect, color=(0, 0, 0), width=0.5)
            _text(page, rect.x0 + 4, rect.y1 - 6, cell, 10)
    _text(page, 72, 440, "Table 1.1 Stocks and their rates", 10)


def _page_two(page: pymupdf.Page) -> None:
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 16, 16), False)
    pixmap.clear_with(120)
    page.insert_image(pymupdf.Rect(72, 80, 272, 200), pixmap=pixmap)
    _text(page, 72, 215, "Figure 1.1 A stock drawn as a bathtub", 10)
    page.draw_rect(pymupdf.Rect(60, 250, 500, 320), color=(0, 0, 0), fill=(0.9, 0.9, 0.9))
    _text(page, 72, 270, "Key point", fontname="hebo")
    _text(page, 72, 290, "Stocks change only through flows.")
    _text(page, 72, 360, "Chapter 2 Loops", 20, fontname="hebo")
    _text(page, 72, 400, "A loop feeds back on itself.")
    _text(page, 72, 760, "1 Meadows calls these feedback loops.", 8)


def _page_three(page: pymupdf.Page) -> None:
    for x, sentences in ((72, LEFT), (320, RIGHT)):
        for i, sentence in enumerate(sentences):
            y = 80 + i * 60
            _text(page, x, y, sentence)
            _text(page, x, y + 14, "More words follow on.")


def book_pdf(path: Path, *, toc: bool = True) -> Path:
    doc = pymupdf.open()
    for number, fill in enumerate((_page_one, _page_two, _page_three), 1):
        fill(_book_page(doc, number))
    if toc:
        doc.set_toc(TOC)
    doc.set_metadata({"title": HEADER, "author": "Meadows, Donella", "creationDate": "D:2008"})
    doc.save(path)
    return path


def diagram_pdf(path: Path) -> Path:
    """A vector diagram (boxes, arrows, a circle) with a caption and a label inside it."""
    doc = pymupdf.open()
    page = doc.new_page()
    _text(page, 72, 80, "Chapter 1 Loops", 20, fontname="hebo")
    _text(page, 72, 110, "The diagram below shows a reinforcing loop.")
    page.draw_rect(pymupdf.Rect(100, 150, 180, 190), color=(0, 0, 0))
    page.draw_rect(pymupdf.Rect(300, 150, 380, 190), color=(0, 0, 0))
    page.draw_line((180, 170), (300, 170), color=(0, 0, 0))
    page.draw_circle((240, 235), 25, color=(0, 0, 0))
    _text(page, 232, 240, "R1", 9)
    _text(page, 72, 310, "Figure 2.1 A reinforcing loop", 10)
    doc.save(path)
    return path


def clipped_figure_pdf(path: Path) -> Path:
    """An embedded figure as drawing tools export it: a white background nearly the size of
    the page, clipped to the figure's frame. Text and a heading follow below the frame."""
    art = pymupdf.open()
    canvas = art.new_page(width=600, height=780)
    canvas.draw_rect(pymupdf.Rect(5, 5, 555, 720), color=None, fill=(1, 1, 1))
    canvas.draw_rect(pymupdf.Rect(60, 40, 180, 100), color=(0, 0, 0))
    canvas.draw_rect(pymupdf.Rect(300, 40, 420, 100), color=(0, 0, 0))
    canvas.draw_line((180, 70), (300, 70), color=(0, 0, 0))
    doc = pymupdf.open()
    page = doc.new_page()
    frame = pymupdf.Rect(60, 60, 540, 200)
    page.show_pdf_page(frame, art, 0, clip=pymupdf.Rect(0, 0, 480, 140))
    _text(page, 72, 225, "Figure 1: Two boxes in a frame", 10)
    _text(page, 72, 300, "Chapter 2 Background", 20, fontname="hebo")
    _text(page, 72, 330, "This paragraph sits well below the figure.")
    doc.save(path)
    return path


def sparse_grid_pdf(path: Path) -> Path:
    """A diagram drawn on a ruled grid (a model architecture of stacked token boxes): a 5x6
    ruled grid with a label in only a few cells, captioned as a figure."""
    doc = pymupdf.open()
    page = doc.new_page()
    _text(page, 72, 80, "Chapter 1 Models", 20, fontname="hebo")
    labels = {(1, 1): "E[CLS]", (1, 2): "E1", (3, 3): "Model"}
    for r in range(5):
        for c in range(6):
            rect = pymupdf.Rect(72 + c * 60, 120 + r * 24, 132 + c * 60, 144 + r * 24)
            page.draw_rect(rect, color=(0, 0, 0), width=0.5)
            if (r, c) in labels:
                _text(page, rect.x0 + 4, rect.y1 - 8, labels[(r, c)], 9)
    _text(page, 72, 270, "Figure 1: Overall pre-training procedure", 10)
    doc.save(path)
    return path


def figure_with_grid_pdf(path: Path) -> Path:
    """A figure whose middle is a small ruled grid of labelled boxes (an input-embedding
    diagram), framed by other shapes, with a `Figure N` caption and no `Table N` one."""
    doc = pymupdf.open()
    page = doc.new_page()
    _text(page, 72, 80, "Chapter 1 Inputs", 20, fontname="hebo")
    for r, row in enumerate([["Tok", "Seg", "Pos"], ["E1", "EA", "E0"]]):
        for c, cell in enumerate(row):
            rect = pymupdf.Rect(200 + c * 40, 150 + r * 20, 240 + c * 40, 170 + r * 20)
            page.draw_rect(rect, color=(0, 0, 0), width=0.5)
            _text(page, rect.x0 + 4, rect.y1 - 6, cell, 9)
    page.draw_rect(pymupdf.Rect(100, 130, 160, 210), color=(0, 0, 0))
    page.draw_rect(pymupdf.Rect(360, 130, 420, 210), color=(0, 0, 0))
    page.draw_line((160, 140), (360, 140), color=(0, 0, 0))
    page.draw_line((160, 200), (360, 200), color=(0, 0, 0))
    _text(page, 72, 240, "Figure 3: Input embeddings", 10)
    doc.save(path)
    return path


def scanned_pdf(path: Path) -> Path:
    """A page that is only an image of text, like a scan: no text layer at all."""
    source = pymupdf.open()
    page = source.new_page(width=300, height=200)
    _text(page, 20, 60, "The quick brown fox jumps over the lazy dog.", 11)
    image = page.get_pixmap(dpi=150)
    doc = pymupdf.open()
    doc.new_page(width=300, height=200).insert_image(pymupdf.Rect(0, 0, 300, 200), pixmap=image)
    doc.save(path)
    return path


Segment = tuple[float, str]  # (x, text) drawn on the row's baseline


def list_pdf(path: Path, rows: list[list[Segment]]) -> Path:
    """An intro paragraph, then one row per list line, set in MuPDF's built-in Unicode font
    (base-14 fonts cannot encode bullet glyphs). A row may hold several segments, e.g. a
    bullet glyph drawn apart from its text."""
    doc = pymupdf.open()
    page = doc.new_page()
    font = pymupdf.Font("cjk")
    writer = pymupdf.TextWriter(page.rect)
    writer.append((72, 100), "Stocks respond to flows in three ways.", font=font, fontsize=11)
    for i, row in enumerate(rows):
        for x, text in row:
            writer.append((x, 130 + 16 * i), text, font=font, fontsize=11)
    writer.write_text(page)
    doc.save(path)
    return path


LONG_LABEL = "A stock accumulates its net flows"
CAPTION = "Figure 3.1 A stock and its inflow"


def boxed_diagram_pdf(
    path: Path, *, connected: bool = True, caption: bool = True, label: str = "Stock"
) -> Path:
    """A stroked box holding a label, optionally joined to a second box and captioned."""
    doc = pymupdf.open()
    page = doc.new_page()
    _text(page, 72, 80, "The stock and its inflow are drawn below.")
    page.draw_rect(pymupdf.Rect(100, 120, 250, 180), color=(0, 0, 0))
    _text(page, 104, 155, label, 7)
    if connected:
        page.draw_line((250, 150), (320, 150), color=(0, 0, 0))
        page.draw_rect(pymupdf.Rect(320, 120, 470, 180), color=(0, 0, 0))
        _text(page, 375, 155, "Flow", 10)
    if caption:
        _text(page, 72, 205, CAPTION, 10)
    doc.save(path)
    return path


ARROW_BEFORE = "Out of the garage: the myth that every great product starts small."
ARROW_AFTER = "Being the builder: the story of what you made with your own hands."


def decorated_text_pdf(path: Path) -> Path:
    """Text whose decorations are vector drawings: a list with bullets drawn as dots, a
    table of contents with underlined links, and a lone centred arrow between paragraphs."""
    doc = pymupdf.open()
    page = doc.new_page()
    _text(page, 72, 80, "Signals interviewers look for.")
    for i, item in enumerate(["Scope of the work", "Ownership of results", "Ambiguity"]):
        y = 110 + 16 * i
        page.draw_circle((76, y - 4), 2, color=(0, 0, 0), fill=(0, 0, 0))
        _text(page, 86, y, item)
    for i, entry in enumerate(["Key Takeaways", "Common Pitfalls", "Symbols used"]):
        y = 200 + 16 * i
        _text(page, 72, y, entry)
        page.draw_line((72, y + 2), (160, y + 2), color=(0, 0, 1), width=0.8)
    font = pymupdf.Font("cjk")  # base-14 fonts cannot encode the arrow
    writer = pymupdf.TextWriter(page.rect)
    column = font.text_length(ARROW_BEFORE, fontsize=11)
    arrow_x = 72 + (column - font.text_length("→", fontsize=11)) / 2  # centred
    for x, y, text in [(72, 280, ARROW_BEFORE), (arrow_x, 300, "→"), (72, 320, ARROW_AFTER)]:
        writer.append((x, y), text, font=font, fontsize=11)
    writer.write_text(page)
    doc.save(path)
    return path

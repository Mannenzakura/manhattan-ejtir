"""Export the six-section City Model Note with ReportLab 4.4.9 and built-in fonts."""
from pathlib import Path
import re
from xml.sax.saxutils import escape, quoteattr

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, Table, TableStyle


CITY = Path(__file__).resolve().parents[1]
INK = HexColor("#172B35")
TEAL = HexColor("#205667")
MUTED = HexColor("#45636A")
RULE = HexColor("#B6CACA")
PALE = HexColor("#EAF2F1")
MARGIN = 72
BODY = ParagraphStyle("body", fontName="Times-Roman", fontSize=12, leading=16.4, textColor=INK)
SUBHEAD = ParagraphStyle("subhead", fontName="Helvetica-Bold", fontSize=12, leading=18, textColor=TEAL)
TITLE = ParagraphStyle("title", fontName="Times-Bold", fontSize=24, leading=28, textColor=INK)
CELL = ParagraphStyle("cell", parent=BODY)
HEADER = ParagraphStyle("table_header", parent=BODY, fontName="Times-Bold", textColor=TEAL)


def inline(line):
    tokens = re.split(r"(\[[^\]]+\]\([^)]+\)|`[^`]+`)", line)
    fragments = []
    for token in tokens:
        link = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", token)
        if link:
            label, target = link.groups()
            if target.startswith("https://"):
                fragments.append("<link href=" + quoteattr(target) + ">" + escape(label) + "</link>")
            else:
                if not (CITY / target).is_file():
                    raise ValueError(f"Missing evidence reference: {target}")
                # Print the path itself so a standalone PDF works in an offline review.
                display = target if label == target else f"{label} ({target})"
                fragments.append('<font color="#205667">' + escape(display) + "</font>")
        elif token.startswith("`"):
            fragments.append(escape(token[1:-1]))
        else:
            fragments.append(escape(token))
    return "".join(fragments)


def make_table(block, width):
    lines = [line.strip().strip("|").split("|") for line in block.splitlines()]
    header = [s.strip() for s in lines[0]]
    if not all(re.fullmatch(r":?-{3,}:?", col.strip()) for col in lines[1]):
        raise ValueError("Invalid Markdown table rule")
    rows = [header] + [[s.strip() for s in row] for row in lines[2:]]
    if any(len(row) != len(header) for row in rows):
        raise ValueError("Inconsistent table width")
    # Give the numeric V column less space than the network description column.
    if len(header) == 2:
        proportions = (0.80, 0.20) if header[1].startswith("Local V") else (0.18, 0.82)
    elif len(header) == 3:
        proportions = (0.20, 0.26, 0.54) if header[0] == "Object" else (0.25, 0.28, 0.47)
    else:
        raise ValueError(f"Unsupported table size {len(header)}")
    formatted = [[Paragraph(inline(s), HEADER if i == 0 else CELL) for s in row]
                 for i, row in enumerate(rows)]
    table = Table(formatted, colWidths=[width * f for f in proportions])
    table.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [HexColor("#FFFFFF"), HexColor("#F4F7F7")]),
        ("BACKGROUND", (0, 0), (-1, 0), PALE),
        ("LINEBELOW", (0, 0), (-1, 0), 0.65, TEAL),
        ("LINEBELOW", (0, 1), (-1, -1), 0.35, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return table


def render():
    source = (CITY / "CITY_MODEL_NOTE.md").read_text(encoding="utf-8")
    sections = source.split('<div style="break-after:page"></div>')
    if len(sections) != 6:
        raise ValueError("Expected six sections")
    canvas = Canvas(str(CITY / "CITY_MODEL_NOTE.pdf"), pagesize=letter, invariant=1)
    canvas.setTitle("Manhattan weekday travel model")
    canvas.setAuthor("Team SZU")
    width, height = letter
    body_width = width - 2 * MARGIN
    for i, section in enumerate(sections, 1):
        blocks = [chunk.strip() for chunk in section.strip().split("\n\n")
                  if chunk.strip() and not chunk.startswith("# ")]
        canvas.bookmarkPage(f"page{i}")
        heading = blocks.pop(0).removeprefix("## ")
        canvas.addOutlineEntry(heading, f"page{i}")
        canvas.setFillColor(TEAL)
        canvas.rect(MARGIN, height - 62, 28, 3, fill=1, stroke=0)
        canvas.setFillColor(MUTED)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(MARGIN, height - 80, "MANHATTAN  /  WEEKDAY TRAVEL MODEL")
        canvas.setFont("Helvetica", 10)
        canvas.drawRightString(width - MARGIN, height - 80, f"TEAM SZU     {i} / 6")
        canvas.setStrokeColor(RULE)
        canvas.line(MARGIN, height - 89, width - MARGIN, height - 89)
        y = height - 100
        items = [(Paragraph(escape(heading), TITLE), 8)]
        for block in blocks:
            if block.startswith("### "):
                items.append((Paragraph(escape(block[4:]), SUBHEAD), 2))
            elif block.startswith("|"):
                items.append((make_table(block, body_width), 7))
            else:
                items.append((Paragraph(inline(block.replace("\n", " ")), BODY), 7))
        for item, gap in items:
            _, size = item.wrap(body_width, height)
            y -= size
            if y < MARGIN:
                raise ValueError(f"Page {i} exceeds 1-inch margin by {MARGIN-y:.1f} points.")
            item.drawOn(canvas, MARGIN, y)
            y -= gap
        print(f"Page {i}: {y+gap:.1f} pt bottom clearance")
        canvas.showPage()
    canvas.save()


if __name__ == "__main__":
    render()


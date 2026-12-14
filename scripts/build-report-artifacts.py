# -*- coding: utf-8 -*-
"""Rebuild the course report and the presentation.

Run from the repository root:

    python scripts/build-report-artifacts.py

Needs python-docx and python-pptx installed locally. They are not
project dependencies.
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Twips
from pptx import Presentation
from pptx.dml.color import RGBColor as PptRGB
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt as PptPt

ROOT = Path(__file__).resolve().parents[1]
REPORT_MD = ROOT / "docs" / "06-report" / "team-report-full.md"
SLIDES_MD = ROOT / "docs" / "06-report" / "presentation-full.md"
IMAGE = ROOT / "docs" / "06-report" / "login-screen.png"
DOCX = ROOT / "docs" / "06-report" / "team-report-full.docx"
PPTX = ROOT / "docs" / "06-report" / "presentation-full.pptx"

TEAL = "0F6A70"
TEAL_SOFT = "E7F4F4"
INK = RGBColor(0x17, 0x34, 0x3A)
TEAL_RGB = RGBColor(0x0F, 0x6A, 0x70)
DEEP_RGB = RGBColor(0x0C, 0x3C, 0x46)

P_DEEP = PptRGB(0x0C, 0x3C, 0x46)
P_TEAL = PptRGB(0x0F, 0x6A, 0x70)
P_BRIGHT = PptRGB(0x1F, 0xB5, 0xB0)
P_PAPER = PptRGB(0xF7, 0xFB, 0xFA)
P_INK = PptRGB(0x17, 0x34, 0x3A)
P_MUTED = PptRGB(0x5D, 0x73, 0x78)
P_WHITE = PptRGB(0xFF, 0xFF, 0xFF)
P_LINE = PptRGB(0xD3, 0xE4, 0xE4)
P_CARD = PptRGB(0xFF, 0xFF, 0xFF)
P_MIST = PptRGB(0xE7, 0xF4, 0xF4)

THEME = "Платформа керованого обміну медичними даними між закладами"
DISCIPLINE = "Проєктування інформаційних систем"
TEAM = [
    ("Орест Бляхар", "Scrum-майстер, бізнес-аналітик, QA"),
    ("Дидик Станіслав Володимирович", "архітектор системи, backend / integration"),
    ("Коваль Максим Миколайович", "Data Governance Engineer, frontend / UX"),
]


def set_run_font(run, name, size, bold=False, color=None, italic=False):
    run.bold = bold
    run.italic = italic
    run.font.name = name
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), name)
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), "uk-UA")


def shade_cell(cell, hex_color):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color)
    shd.set(qn("w:val"), "clear")
    tc_pr.append(shd)


def set_cell_borders(cell, color="D3E4E4"):
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:color"), color)
        borders.append(el)
    tc_pr.append(borders)


def set_cell_margins(cell):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for edge, value in (("top", "60"), ("left", "100"), ("bottom", "60"), ("right", "100")):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:w"), value)
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def add_inline(paragraph, text, size, bold=False, color=None, italic=False, font="Times New Roman"):
    pattern = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")
    pos = 0
    for match in pattern.finditer(text):
        if match.start() > pos:
            run = paragraph.add_run(text[pos:match.start()])
            set_run_font(run, font, size, bold, color, italic)
        token = match.group(0)
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            set_run_font(run, font, size, True, color, italic)
        elif token.startswith("`"):
            run = paragraph.add_run(token[1:-1])
            set_run_font(run, "Consolas", max(size - 2, 10), False, color, False)
        else:
            label = token[1:token.index("]")]
            run = paragraph.add_run(label)
            set_run_font(run, font, size, bold, TEAL_RGB, italic)
        pos = match.end()
    if pos < len(text):
        run = paragraph.add_run(text[pos:])
        set_run_font(run, font, size, bold, color, italic)


def style_paragraph(paragraph, before=0, after=8, line=1.5, indent=0, align=None):
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(before)
    fmt.space_after = Pt(after)
    fmt.line_spacing = line
    fmt.first_line_indent = Cm(indent)
    if align is not None:
        paragraph.alignment = align


def parse_blocks(text):
    lines = text.splitlines()
    blocks = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("|"):
            rows = []
            while index < len(lines) and lines[index].startswith("|"):
                rows.append(lines[index])
                index += 1
            blocks.append(("table", rows))
            continue
        if line.startswith("### "):
            blocks.append(("h3", line[4:].strip()))
        elif line.startswith("## "):
            blocks.append(("h2", line[3:].strip()))
        elif line.startswith("# "):
            blocks.append(("h1", line[2:].strip()))
        elif line.startswith("- "):
            items = []
            while index < len(lines) and lines[index].startswith("- "):
                items.append(lines[index][2:].strip())
                index += 1
            blocks.append(("ul", items))
            continue
        elif re.match(r"^\d+\.\s", line):
            items = []
            while index < len(lines) and re.match(r"^\d+\.\s", lines[index]):
                items.append(re.sub(r"^\d+\.\s", "", lines[index]).strip())
                index += 1
            blocks.append(("ol", items))
            continue
        elif line.strip() == "":
            pass
        else:
            parts = [line.strip()]
            index += 1
            while (
                index < len(lines)
                and lines[index].strip()
                and not lines[index].startswith(("#", "|", "- "))
                and not re.match(r"^\d+\.\s", lines[index])
            ):
                parts.append(lines[index].strip())
                index += 1
            blocks.append(("p", " ".join(parts)))
            continue
        index += 1
    return blocks


def split_row(line):
    raw = line.strip()[1:-1] if line.strip().endswith("|") else line.strip()[1:]
    return [cell.strip() for cell in raw.split("|")]


def is_separator(cells):
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells)


def table_rows(payload):
    parsed = [split_row(row) for row in payload]
    parsed = [row for row in parsed if not is_separator(row)]
    if parsed and all(cell == "" for cell in parsed[0]):
        parsed = parsed[1:]
        return parsed, False
    return parsed, True


def load_report():
    raw = REPORT_MD.read_text(encoding="utf-8")
    lines = raw.splitlines()
    link = ""
    if lines and lines[0].startswith("Бінарний файл"):
        link = lines[0]
        raw = "\n".join(lines[2:] if len(lines) > 1 and lines[1].strip() == "" else lines[1:])
    return link, parse_blocks(raw)


def configure_styles(doc):
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(14)
    normal.font.color.rgb = INK
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), "Times New Roman")
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), "uk-UA")

    specs = {
        "Heading 1": (16, 18, 8, TEAL_RGB),
        "Heading 2": (14, 14, 6, TEAL_RGB),
        "Heading 3": (14, 12, 4, DEEP_RGB),
    }
    for name, (size, before, after, color) in specs.items():
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.italic = False
        style.font.color.rgb = color
        fmt = style.paragraph_format
        fmt.space_before = Pt(before)
        fmt.space_after = Pt(after)
        fmt.line_spacing = 1.15
        fmt.first_line_indent = Cm(0)
        fmt.keep_with_next = True
        srpr = style.element.get_or_add_rPr()
        srfonts = srpr.find(qn("w:rFonts"))
        if srfonts is None:
            srfonts = OxmlElement("w:rFonts")
            srpr.append(srfonts)
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            srfonts.set(qn(attr), "Times New Roman")


def add_page_field(paragraph):
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    run._r.append(begin)
    run2 = paragraph.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    run2._r.append(instr)
    run3 = paragraph.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run3._r.append(end)
    for item in (run, run2, run3):
        set_run_font(item, "Times New Roman", 11, False, RGBColor(0x5D, 0x73, 0x78))


def paragraph_bottom_border(paragraph):
    ppr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), TEAL)
    borders.append(bottom)
    ppr.append(borders)


def setup_section(doc):
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(3.0)
    section.right_margin = Cm(1.5)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.header_distance = Cm(0.6)
    section.footer_distance = Cm(0.6)
    section.different_first_page_header_footer = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    style_paragraph(header, after=2, line=1.0)
    add_inline(header, "ПІС — обмін медичними даними", 10, False, TEAL_RGB)
    paragraph_bottom_border(header)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style_paragraph(footer, after=0, line=1.0)
    add_page_field(footer)
    return Cm(16.5)


def banner(doc, text, fill=TEAL):
    table = doc.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style_paragraph(paragraph, before=4, after=4, line=1.0)
    add_inline(paragraph, text, 12, True, RGBColor(0xFF, 0xFF, 0xFF))
    shade_cell(cell, fill)
    set_cell_margins(cell)
    set_cell_borders(cell, fill)


def add_cover(doc):
    banner(doc, DISCIPLINE)
    spacer = doc.add_paragraph()
    style_paragraph(spacer, after=18, line=1.0)
    kicker = doc.add_paragraph()
    kicker.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style_paragraph(kicker, before=28, after=8, line=1.0)
    add_inline(kicker, "ЗВІТ КОМАНДИ", 14, True, TEAL_RGB)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style_paragraph(title, before=10, after=4, line=1.15)
    add_inline(title, THEME, 20, True, DEEP_RGB)

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style_paragraph(sub, before=2, after=16, line=1.0)
    add_inline(sub, "(за мотивами EHDS)", 14, False, TEAL_RGB)

    for label in ("Група: ___", "Дата захисту: ___"):
        line = doc.add_paragraph()
        line.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style_paragraph(line, before=2, after=2, line=1.0)
        add_inline(line, label, 14, False, INK)

    team_label = doc.add_paragraph()
    team_label.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style_paragraph(team_label, before=22, after=8, line=1.0)
    add_inline(team_label, "Команда", 14, True, TEAL_RGB)
    for name, role in TEAM:
        name_p = doc.add_paragraph()
        name_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style_paragraph(name_p, before=8, after=0, line=1.0)
        add_inline(name_p, name, 14, True, INK)
        role_p = doc.add_paragraph()
        role_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style_paragraph(role_p, before=0, after=2, line=1.0)
        add_inline(role_p, role, 12, False, RGBColor(0x5D, 0x73, 0x78))

    tail = doc.add_paragraph()
    style_paragraph(tail, before=28, after=0, line=1.0)
    banner(doc, "Номер групи і дату захисту не заповнено")


def toc_entries(blocks):
    page = 3
    used = 0.0
    cap = 22.5
    entries = []

    def place(height):
        nonlocal page, used
        if used > 0 and used + height > cap:
            page += 1
            used = 0.0
        current = page
        used += height
        return current

    for kind, payload in blocks:
        if kind == "h1":
            entries.append((1, payload, place(1.8)))
        elif kind == "h2":
            entries.append((2, payload, place(1.4)))
        elif kind == "h3":
            entries.append((3, payload, place(1.15)))
        elif kind == "p":
            lines = max(1, (len(payload) + 85) // 86)
            extra = 9.2 if "login-screen.png" in payload else 0
            place(lines * 0.78 + 0.15 + extra)
        elif kind in ("ul", "ol"):
            height = 0.0
            for item in payload:
                height += max(1, (len(item) + 80) // 81) * 0.72
            place(height)
        elif kind == "table":
            rows, _has_header = table_rows(payload)
            place(len(rows) * 0.85 + 0.45)
    return entries


def add_toc(doc, entries):
    label = doc.add_paragraph()
    label.alignment = WD_ALIGN_PARAGRAPH.LEFT
    style_paragraph(label, before=0, after=10, line=1.0)
    add_inline(label, "Зміст", 18, True, DEEP_RGB)

    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = ' TOC \\o "1-3" \\h \\z \\u '
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")

    first = True
    last_paragraph = None
    for level, title, page in entries:
        paragraph = doc.add_paragraph()
        style_paragraph(paragraph, before=1, after=1, line=1.15)
        paragraph.paragraph_format.left_indent = Cm(0.5 * (level - 1))
        paragraph.paragraph_format.tab_stops.add_tab_stop(Cm(16.0), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        if first:
            run_b = paragraph.add_run()
            run_b._r.append(begin)
            run_i = paragraph.add_run()
            run_i._r.append(instr)
            run_s = paragraph.add_run()
            run_s._r.append(separate)
            first = False
        add_inline(paragraph, f"{title}\t{page}", 14 if level == 1 else 13, level == 1, INK)
        last_paragraph = paragraph
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    end_run = last_paragraph.add_run()
    end_run._r.append(end)

    note = doc.add_paragraph()
    style_paragraph(note, before=8, after=4, line=1.0)
    add_inline(note, "Поле змісту оновлює номери сторінок під час відкриття у Word.", 11, False, RGBColor(0x5D, 0x73, 0x78), True)


def add_table(doc, payload, width):
    rows, has_header = table_rows(payload)
    if not rows:
        return
    cols = max(len(row) for row in rows)
    table = doc.add_table(rows=len(rows), cols=cols)
    table.autofit = False
    table.allow_autofit = False
    tbl = table._tbl
    tbl_pr = tbl.tblPr
    for child in list(tbl_pr):
        if child.tag == qn("w:tblW"):
            tbl_pr.remove(child)
    tbl_w = OxmlElement("w:tblW")
    tbl_w.set(qn("w:w"), str(int(width.twips)))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_pr.append(tbl_w)
    col_w = int(width.twips / cols)
    grid = tbl.find(qn("w:tblGrid"))
    if grid is None:
        grid = OxmlElement("w:tblGrid")
        tbl_pr.addnext(grid)
    else:
        for child in list(grid):
            grid.remove(child)
    for _ in range(cols):
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(col_w))
        grid.append(gc)
    for r_index, row in enumerate(rows):
        for c_index in range(cols):
            cell = table.cell(r_index, c_index)
            cell.text = ""
            value = row[c_index] if c_index < len(row) else ""
            paragraph = cell.paragraphs[0]
            style_paragraph(paragraph, before=1, after=1, line=1.05)
            header = has_header and r_index == 0
            key = (not has_header) and c_index == 0
            color = RGBColor(0xFF, 0xFF, 0xFF) if header else INK
            add_inline(paragraph, value, 12, header or key, color)
            set_cell_borders(cell, "C5D8D8")
            set_cell_margins(cell)
            if header:
                shade_cell(cell, TEAL)
            elif r_index % 2 == 1:
                shade_cell(cell, TEAL_SOFT)
            elif key:
                shade_cell(cell, "F7FBFA")
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = OxmlElement("w:tcW")
            tc_w.set(qn("w:w"), str(col_w))
            tc_w.set(qn("w:type"), "dxa")
            tc_pr.append(tc_w)
    spacer = doc.add_paragraph()
    style_paragraph(spacer, after=6, line=1.0)


def add_figure(doc):
    picture = doc.add_paragraph()
    picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style_paragraph(picture, before=6, after=2, line=1.0)
    run = picture.add_run()
    run.add_picture(str(IMAGE), width=Cm(14.2))
    caption = doc.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    style_paragraph(caption, before=2, after=12, line=1.0)
    add_inline(caption, "Рисунок 1. Екран входу локального прототипу", 12, False, TEAL_RGB, True)


def write_body(doc, blocks, width):
    shown = False
    for kind, payload in blocks:
        if kind in ("h1", "h2", "h3"):
            paragraph = doc.add_paragraph(style=f"Heading {kind[1]}")
            add_inline(paragraph, payload, 16 if kind == "h1" else 14, True, TEAL_RGB if kind != "h3" else DEEP_RGB)
        elif kind == "p":
            paragraph = doc.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            style_paragraph(paragraph, after=8, line=1.5, indent=1.25)
            add_inline(paragraph, payload, 14, False, INK)
            if (not shown) and "login-screen.png" in payload:
                add_figure(doc)
                shown = True
        elif kind in ("ul", "ol"):
            for number, item in enumerate(payload, start=1):
                paragraph = doc.add_paragraph()
                style_paragraph(paragraph, after=3, line=1.15, indent=0)
                paragraph.paragraph_format.left_indent = Cm(1.0)
                prefix = f"{number}. " if kind == "ol" else "• "
                run = paragraph.add_run(prefix)
                set_run_font(run, "Times New Roman", 14, False, TEAL_RGB)
                add_inline(paragraph, item, 14, False, INK)
        elif kind == "table":
            add_table(doc, payload, width)
    if not shown:
        raise SystemExit("login screen was not placed in the report")


def enable_field_update(doc):
    settings = doc.settings.element
    node = OxmlElement("w:updateFields")
    node.set(qn("w:val"), "true")
    settings.append(node)


def build_docx():
    link, blocks = load_report()
    entries = toc_entries(blocks)
    doc = Document()
    configure_styles(doc)
    width = setup_section(doc)
    add_cover(doc)
    doc.add_page_break()
    add_toc(doc, entries)
    if link:
        note = doc.add_paragraph()
        style_paragraph(note, before=4, after=4, line=1.0)
        add_inline(note, link, 11, False, RGBColor(0x5D, 0x73, 0x78), True)
    doc.add_page_break()
    write_body(doc, blocks, width)
    enable_field_update(doc)
    core = doc.core_properties
    core.title = THEME
    core.subject = "Звіт команди з дисципліни «Проєктування інформаційних систем»"
    core.author = ", ".join(name for name, _role in TEAM)
    core.language = "uk-UA"
    doc.save(DOCX)


def load_notes():
    text = SLIDES_MD.read_text(encoding="utf-8")
    preamble, *chunks = re.split(r"(?m)^## Слайд \d+\. .+\n", text)
    numbers = [int(n) for n in re.findall(r"(?m)^## Слайд (\d+)\. ", text)]
    if numbers != list(range(1, 14)) or len(chunks) != 13:
        raise SystemExit(f"unexpected slides: {numbers}")
    notes = {}
    speakers = {}
    for number, chunk in zip(numbers, chunks):
        clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", chunk).replace("`", "").strip()
        notes[number] = clean
        match = re.search(r"Хвилина:\s*([0-9:]+).*?Говорить:\s*(.+)", clean)
        if not match:
            raise SystemExit(f"speaker line missing on slide {number}")
        speakers[number] = (match.group(1), match.group(2).strip().rstrip("."))
    pre = re.sub(r"^Бінарний файл презентації:.*\n+", "", preamble.strip())
    pre = re.sub(r"\*\*([^*]+)\*\*", r"\1", pre).replace("`", "").strip()
    return pre, notes, speakers


def paint(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def box(slide, left, top, width, height, text, size, bold, color, align=PP_ALIGN.LEFT, font="Calibri"):
    shape = slide.shapes.add_textbox(left, top, width, height)
    frame = shape.text_frame
    frame.word_wrap = True
    frame.auto_size = None
    paragraph = frame.paragraphs[0]
    paragraph.alignment = align
    run = paragraph.add_run()
    run.text = text
    run.font.size = PptPt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = font
    return shape


def rect(slide, left, top, width, height, fill, line=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    shape.adjustments[0] = 0.08
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = PptPt(1.25)
    return shape


def content_chrome(slide, title, who, when, number, total):
    paint(slide, P_PAPER)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.12), Inches(7.5))
    bar.fill.solid()
    bar.fill.fore_color.rgb = P_TEAL
    bar.line.fill.background()
    top = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(13.333), Inches(0.08))
    top.fill.solid()
    top.fill.fore_color.rgb = P_DEEP
    top.line.fill.background()
    box(slide, Inches(0.48), Inches(0.28), Inches(12.3), Inches(0.62), title, 30, True, P_INK)
    rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.48), Inches(0.98), Inches(1.7), Inches(0.045))
    rule.fill.solid()
    rule.fill.fore_color.rgb = P_BRIGHT
    rule.line.fill.background()
    box(slide, Inches(0.48), Inches(1.08), Inches(12.3), Inches(0.32), f"{who}    ·    {when}", 15, False, P_MUTED)
    foot = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.48), Inches(6.95), Inches(12.3), Inches(0.015))
    foot.fill.solid()
    foot.fill.fore_color.rgb = P_LINE
    foot.line.fill.background()
    box(slide, Inches(0.48), Inches(7.05), Inches(8.5), Inches(0.32), "ПІС — обмін медичними даними", 13, False, P_MUTED)
    box(slide, Inches(11.3), Inches(7.05), Inches(1.5), Inches(0.32), f"{number:02d}  /  {total:02d}", 13, False, P_MUTED, PP_ALIGN.RIGHT)


def write_notes(slide, text):
    frame = slide.notes_slide.notes_text_frame
    frame.text = text


def add_bullets(slide, points, top=1.55, size=22, left=0.48, width=12.3, height=5.2):
    shape = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    frame = shape.text_frame
    frame.word_wrap = True
    for index, point in enumerate(points):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = PP_ALIGN.LEFT
        paragraph.space_after = PptPt(16)
        marker = paragraph.add_run()
        marker.text = "▸   "
        marker.font.size = PptPt(size)
        marker.font.color.rgb = P_TEAL
        marker.font.name = "Calibri"
        marker.font.bold = True
        run = paragraph.add_run()
        run.text = point
        run.font.size = PptPt(size)
        run.font.color.rgb = P_INK
        run.font.name = "Calibri"


def add_title_slide(prs, notes):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    paint(slide, P_DEEP)
    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.18), Inches(7.5))
    accent.fill.solid()
    accent.fill.fore_color.rgb = P_BRIGHT
    accent.line.fill.background()
    box(slide, Inches(0.7), Inches(0.85), Inches(11.8), Inches(0.4), DISCIPLINE.upper(), 15, True, P_BRIGHT)
    box(slide, Inches(0.7), Inches(1.45), Inches(11.8), Inches(1.85), THEME, 36, True, P_WHITE)
    box(slide, Inches(0.7), Inches(3.45), Inches(11.8), Inches(0.45), "Навчальний прототип за мотивами EHDS", 20, False, PptRGB(0xD5, 0xEE, 0xEC))
    rule = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.7), Inches(4.1), Inches(2.1), Inches(0.045))
    rule.fill.solid()
    rule.fill.fore_color.rgb = P_BRIGHT
    rule.line.fill.background()
    for index, (name, role) in enumerate(TEAM):
        left = 0.7 + index * 4.05
        card = rect(slide, Inches(left), Inches(4.35), Inches(3.85), Inches(1.55), PptRGB(0x14, 0x4E, 0x58))
        frame = card.text_frame
        frame.word_wrap = True
        frame.margin_left = Inches(0.16)
        frame.margin_right = Inches(0.12)
        frame.margin_top = Inches(0.16)
        paragraph = frame.paragraphs[0]
        run = paragraph.add_run()
        run.text = name
        run.font.size = PptPt(14)
        run.font.bold = True
        run.font.color.rgb = P_WHITE
        run.font.name = "Calibri"
        second = frame.add_paragraph()
        role_run = second.add_run()
        role_run.text = role
        role_run.font.size = PptPt(12)
        role_run.font.color.rgb = PptRGB(0xD5, 0xEE, 0xEC)
        role_run.font.name = "Calibri"
    box(slide, Inches(0.7), Inches(6.15), Inches(11.8), Inches(0.4), "Група: ___          Дата захисту: ___", 18, False, P_WHITE)
    box(slide, Inches(0.7), Inches(6.85), Inches(11.8), Inches(0.32), "Командний проєкт  ·  синтетичні дані", 14, False, PptRGB(0x8F, 0xC9, 0xC6))
    write_notes(slide, notes)


def add_divider(prs, number, total, title, line, notes):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    paint(slide, P_DEEP)
    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.18), Inches(7.5))
    accent.fill.solid()
    accent.fill.fore_color.rgb = P_BRIGHT
    accent.line.fill.background()
    box(slide, Inches(0.75), Inches(2.15), Inches(11), Inches(0.4), "РОЗДІЛ", 15, True, P_BRIGHT)
    box(slide, Inches(0.75), Inches(2.65), Inches(11.5), Inches(1.2), title, 40, True, P_WHITE)
    box(slide, Inches(0.75), Inches(4.05), Inches(10.5), Inches(0.8), line, 20, False, PptRGB(0xD5, 0xEE, 0xEC))
    box(slide, Inches(11.3), Inches(6.9), Inches(1.5), Inches(0.32), f"{number:02d}  /  {total:02d}", 14, False, PptRGB(0x8F, 0xC9, 0xC6), PP_ALIGN.RIGHT)
    write_notes(slide, notes)


def add_role_slide(prs, spec, number, total, who, when, notes):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    content_chrome(slide, spec["title"], who, when, number, total)
    for index, (name, role) in enumerate(TEAM):
        top = 1.6 + index * 1.55
        card = rect(slide, Inches(0.48), Inches(top), Inches(12.3), Inches(1.4), P_CARD, P_LINE)
        stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.48), Inches(top), Inches(0.1), Inches(1.4))
        stripe.fill.solid()
        stripe.fill.fore_color.rgb = P_TEAL
        stripe.line.fill.background()
        frame = card.text_frame
        frame.word_wrap = True
        frame.margin_left = Inches(0.38)
        frame.margin_top = Inches(0.28)
        paragraph = frame.paragraphs[0]
        run = paragraph.add_run()
        run.text = name
        run.font.size = PptPt(22)
        run.font.bold = True
        run.font.color.rgb = P_INK
        run.font.name = "Calibri"
        second = frame.add_paragraph()
        role_run = second.add_run()
        role_run.text = role
        role_run.font.size = PptPt(16)
        role_run.font.color.rgb = P_MUTED
        role_run.font.name = "Calibri"
    write_notes(slide, notes)


def add_bullet_slide(prs, spec, number, total, who, when, notes):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    content_chrome(slide, spec["title"], who, when, number, total)
    add_bullets(slide, spec["points"], size=spec.get("size", 22))
    write_notes(slide, notes)


def add_split_slide(prs, spec, number, total, who, when, notes):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    content_chrome(slide, spec["title"], who, when, number, total)
    for index, column in enumerate(spec["columns"]):
        left = 0.48 + index * 6.35
        card = rect(slide, Inches(left), Inches(1.6), Inches(6.1), Inches(4.55), P_CARD, P_LINE)
        frame = card.text_frame
        frame.word_wrap = True
        frame.margin_left = Inches(0.28)
        frame.margin_right = Inches(0.22)
        frame.margin_top = Inches(0.24)
        title = frame.paragraphs[0]
        title_run = title.add_run()
        title_run.text = column["title"]
        title_run.font.size = PptPt(22)
        title_run.font.bold = True
        title_run.font.color.rgb = P_TEAL
        title_run.font.name = "Calibri"
        for point in column["points"]:
            paragraph = frame.add_paragraph()
            paragraph.space_before = PptPt(12)
            marker = paragraph.add_run()
            marker.text = "▸  "
            marker.font.size = PptPt(18)
            marker.font.bold = True
            marker.font.color.rgb = P_BRIGHT
            marker.font.name = "Calibri"
            run = paragraph.add_run()
            run.text = point
            run.font.size = PptPt(18)
            run.font.color.rgb = P_INK
            run.font.name = "Calibri"
    foot = box(slide, Inches(0.48), Inches(6.3), Inches(12.3), Inches(0.5), spec["foot"], 16, False, P_MUTED)
    write_notes(slide, notes)


def add_swot_slide(prs, spec, number, total, who, when, notes):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    content_chrome(slide, spec["title"], who, when, number, total)
    cards = [
        (0.48, 1.58, "Сила", spec["strength"]),
        (6.78, 1.58, "Загроза", spec["threat"]),
        (0.48, 3.85, "Можливість", spec["chance"]),
        (6.78, 3.85, "Слабкість", spec["weakness"]),
    ]
    for left, top, label, text in cards:
        card = rect(slide, Inches(left), Inches(top), Inches(6.05), Inches(2.1), P_CARD, P_LINE)
        frame = card.text_frame
        frame.word_wrap = True
        frame.margin_left = Inches(0.24)
        frame.margin_top = Inches(0.18)
        paragraph = frame.paragraphs[0]
        run = paragraph.add_run()
        run.text = label
        run.font.size = PptPt(16)
        run.font.bold = True
        run.font.color.rgb = P_TEAL
        run.font.name = "Calibri"
        body = frame.add_paragraph()
        body.space_before = PptPt(8)
        body_run = body.add_run()
        body_run.text = text
        body_run.font.size = PptPt(18)
        body_run.font.color.rgb = P_INK
        body_run.font.name = "Calibri"
    action = rect(slide, Inches(0.48), Inches(6.12), Inches(12.35), Inches(0.7), P_MIST, P_LINE)
    frame = action.text_frame
    frame.word_wrap = True
    frame.margin_left = Inches(0.2)
    frame.margin_top = Inches(0.12)
    paragraph = frame.paragraphs[0]
    run = paragraph.add_run()
    run.text = "Дія.  " + spec["action"]
    run.font.size = PptPt(16)
    run.font.color.rgb = P_DEEP
    run.font.name = "Calibri"
    write_notes(slide, notes)


def add_picture_slide(prs, spec, number, total, who, when, notes):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    content_chrome(slide, spec["title"], who, when, number, total)
    add_bullets(slide, spec["points"], top=1.65, size=18, width=6.45, height=5.0)
    # bullets text box is full width; cover the right side with the picture card
    card = rect(slide, Inches(7.15), Inches(1.58), Inches(5.65), Inches(5.05), P_CARD, P_LINE)
    slide.shapes.add_picture(str(IMAGE), Inches(7.35), Inches(1.78), Inches(5.25), Inches(3.82))
    cap = box(slide, Inches(7.35), Inches(5.72), Inches(5.25), Inches(0.7), "Екран входу. Локальний Vite, не макет Figma.", 14, False, P_MUTED)
    cap.text_frame.word_wrap = True
    write_notes(slide, notes)


def add_open_slide(prs, spec, number, total, who, when, notes):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    content_chrome(slide, spec["title"], who, when, number, total)
    for index, point in enumerate(spec["points"]):
        top = 1.58 + index * 1.02
        card = rect(slide, Inches(0.48), Inches(top), Inches(12.35), Inches(0.92), P_CARD, P_LINE)
        frame = card.text_frame
        frame.word_wrap = True
        frame.margin_left = Inches(0.2)
        frame.margin_top = Inches(0.16)
        paragraph = frame.paragraphs[0]
        num = paragraph.add_run()
        num.text = f"{index + 1:02d}    "
        num.font.size = PptPt(18)
        num.font.bold = True
        num.font.color.rgb = P_TEAL
        num.font.name = "Calibri"
        run = paragraph.add_run()
        run.text = point
        run.font.size = PptPt(18)
        run.font.color.rgb = P_INK
        run.font.name = "Calibri"
    write_notes(slide, notes)


def deck():
    return [
        {"kind": "roles", "script": 1, "title": "Назва і склад"},
        {
            "kind": "bullets",
            "script": 2,
            "title": "Два контури і чому opt-in",
            "points": [
                "Лікування: ідентифікований FHIR Bundle за епізодом і згодою.",
                "Дослідження: один псевдонімізований знімок за дозволом DG.",
                "Opt-out не беремо: відповідність псевдоніма і пацієнта зберігається.",
                "Це збігається із Законом України про захист персональних даних.",
                "Платформа не замінює медичну інформаційну систему закладу.",
            ],
        },
        {
            "kind": "bullets",
            "script": 3,
            "title": "Команда, Scrum, дошка",
            "points": [
                "Адаптований Scrum, спринт два тижні. Окремого Product Owner немає.",
                "Стендап тричі на тиждень, не більше двох задач у роботі.",
                "Дошка Jira, проєкт PIS: To Do, In Progress, Review, Done.",
                "Kickoff — 9 листопада 2026.",
                "У main лише через pull request. Force-push закритий.",
            ],
        },
        {
            "kind": "split",
            "script": 4,
            "title": "UC-04 і UC-06",
            "columns": [
                {
                    "title": "UC-04  ·  лікування",
                    "points": [
                        "Лікар просить дані для лікування.",
                        "API перевіряє роль, епізод і згоду.",
                        "Немає згоди — deny, без клінічного тіла.",
                        "Аварійний доступ — розширення UC-04.",
                    ],
                },
                {
                    "title": "UC-06  ·  дослідження",
                    "points": [
                        "Дослідник відкриває свій дозвіл.",
                        "Поріг — 5 різних пацієнтів.",
                        "Менше — denied_small_cell, файлу немає.",
                        "Інакше один псевдонімізований знімок.",
                    ],
                },
            ],
            "foot": "Усі вісім прецедентів зібрані на діаграмі use case. Потоки UC-04 і UC-06 — на activity і sequence.",
        },
        {
            "kind": "bullets",
            "script": 5,
            "title": "Вимоги, які тримають обмін",
            "points": [
                "Перед видачею: роль, мета, згода або аварійний виняток, якість.",
                "Якість відсікає порожній набір, невідомий код і дату в майбутньому.",
                "Стек: FastAPI, PostgreSQL 16, React (Vite).",
                "Чернетка тримає стелю 3 с. Прототип тримає 500 мс і 2 с.",
                "Одну стелю команда ще не обрала.",
            ],
        },
        {
            "kind": "swot",
            "script": 6,
            "title": "SWOT",
            "strength": "Fail-closed аудит. Немає рядка журналу — немає видачі.",
            "threat": "Opt-out EHDS, доки зберігається відповідність псевдонімів.",
            "chance": "На синтетиці можна показати і дозвіл, і відмову.",
            "weakness": "Троє людей, імітоване джерело, без КЕП і без НСЗУ.",
            "action": "Лишити opt-in і не додавати ресурс FHIR без data dictionary.",
        },
        {
            "kind": "divider",
            "title": "Архітектура і прототип",
            "line": "Компоненти, матриця Захмана і три рішення, які код уже виконує.",
            "notes": "Переходимо до архітектури. Далі говорить Дидик Станіслав Володимирович: компоненти, послідовність лікування, Захман і ADR.",
        },
        {
            "kind": "bullets",
            "script": 7,
            "title": "Компоненти і послідовність лікування",
            "points": [
                "UI не ходить у базу. API стоїть між екраном і EHR.",
                "EHR у прототипі — таблиці схеми clinical.",
                "Немає згоди — deny. Частина категорій — partial. Усі — allow.",
                "Bundle віддається після запису журналу в тій самій транзакції.",
                "React, uvicorn на порту 8000, PostgreSQL 16 на порту 5432.",
            ],
        },
        {
            "kind": "bullets",
            "script": 8,
            "title": "Захман і ADR",
            "points": [
                "Матриця 6×6 — нашої теми, не приклад із методички.",
                "Who і Why заповнив Коваль. What, How, Where і When — Дидик.",
                "Канон обміну — FHIR R4 JSON. CSV лише похідний файл.",
                "Рішення і журнал — одна транзакція PostgreSQL.",
                "Псевдоніми і секрет HMAC лежать у vault і в браузер не потрапляють.",
            ],
        },
        {
            "kind": "bullets",
            "script": 9,
            "title": "Згода, класи, псевдонім",
            "points": [
                "Класи від публічних назв закладів до секрету відповідності.",
                "Згода на лікування і згода на дослідження — різні рішення.",
                "Категорії: алергії, стани, ліки, спостереження.",
                "Знімок без дозволу DG не віддається. Дозвіл — до 90 діб.",
                "Псевдонім HMAC-SHA256. Менше ніж 5 пацієнтів — файлу немає.",
            ],
        },
        {
            "kind": "picture",
            "script": 10,
            "title": "Екрани",
            "points": [
                "Екрани в коді, окремого Figma немає.",
                "Пацієнт бачить згоду і свій журнал.",
                "Лікар бачить запит і відповідь.",
                "Дослідник забирає CSV або відмову порога.",
                "Загальний журнал є лише в пацієнта і в DG.",
            ],
        },
        {
            "kind": "bullets",
            "script": 11,
            "title": "Демо",
            "points": [
                "Живий прогін 14.12.2026, запис у demo-run.md.",
                "PostgreSQL 16.16, backend :8000, frontend :5173.",
                "Зі згодою: allow, Bundle, якість ok.",
                "Без згоди: deny, без клінічного тіла.",
                "Межа: синтетичні пацієнти, без КЕП і без НСЗУ.",
            ],
        },
        {
            "kind": "open",
            "script": 12,
            "title": "Відкриті питання",
            "points": [
                "Лабораторії в аварійному доступі: A-07 і UC-04 AC2.",
                "Код організації в дослідницькому знімку.",
                "500 мс і 2 с проти стелі 3 с. Прогін час не міряв.",
                "Зсув дат, місяць і рік, зміщення на кілька діб.",
                "Хто читає секрет HMAC: A-17 чи клас K5.",
            ],
        },
        {
            "kind": "bullets",
            "script": 13,
            "title": "Висновок",
            "points": [
                "Без згоди і без рядка аудиту даних немає.",
                "Два контури розділені. Дослідник не бачить імені.",
                "Група менша за 5 не дає файлу.",
                "Навчального прототипу на синтетиці для цього досить.",
                "Групу, дату і п’ять питань закриває окреме рішення команди.",
            ],
        },
    ]


def build_pptx():
    preamble, notes, speakers = load_notes()
    slides = deck()
    total = 1 + len(slides)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    add_title_slide(prs, preamble)
    number = 2
    for spec in slides:
        if spec["kind"] == "divider":
            add_divider(prs, number, total, spec["title"], spec["line"], spec["notes"])
        else:
            who, when = speakers[spec["script"]]
            spoken = notes[spec["script"]]
            kind = spec["kind"]
            if kind == "roles":
                add_role_slide(prs, spec, number, total, who, when, spoken)
            elif kind == "bullets":
                add_bullet_slide(prs, spec, number, total, who, when, spoken)
            elif kind == "split":
                add_split_slide(prs, spec, number, total, who, when, spoken)
            elif kind == "swot":
                add_swot_slide(prs, spec, number, total, who, when, spoken)
            elif kind == "picture":
                add_picture_slide(prs, spec, number, total, who, when, spoken)
            elif kind == "open":
                add_open_slide(prs, spec, number, total, who, when, spoken)
            else:
                raise SystemExit(kind)
        number += 1
    prs.core_properties.title = THEME
    prs.core_properties.subject = "Презентація команди, ПІС"
    prs.core_properties.author = ", ".join(name for name, _role in TEAM)
    prs.core_properties.language = "uk-UA"
    prs.save(PPTX)


def main():
    build_docx()
    build_pptx()
    print(f"docx {DOCX.stat().st_size}")
    print(f"pptx {PPTX.stat().st_size}")


if __name__ == "__main__":
    main()

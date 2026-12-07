"""Build EJTIR_Manuscript_Anonymous.docx and EJTIR_Title_Page.docx from the official EJTIR-template.dotx."""
import io
import pathlib
import re
import zipfile
import docx
from docx.shared import Inches

PM = pathlib.Path(r"D:\Antigravity\manhattan-ejtir\paper_materials")
DOTX = PM / "EJTIR-template.dotx"


def open_clean_template():
    z = zipfile.ZipFile(DOTX)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as oz:
        for item in z.infolist():
            data = z.read(item.filename)
            if item.filename == "[Content_Types].xml":
                data = data.replace(
                    b"wordprocessingml.template.main+xml",
                    b"wordprocessingml.document.main+xml",
                )
            oz.writestr(item, data)
    buf.seek(0)
    doc = docx.Document(buf)
    body = doc._body._body
    for child in list(body):
        if child.tag.endswith("}p") or child.tag.endswith("}tbl"):
            body.remove(child)
    return doc


def anonymize_headers_and_meta(doc, short_title):
    doc.core_properties.author = ""
    doc.core_properties.last_modified_by = ""
    doc.core_properties.title = short_title
    doc.core_properties.comments = ""
    for sec in doc.sections:
        for hdr in (sec.header, sec.first_page_header, sec.even_page_header):
            if hdr is not None:
                for p in hdr.paragraphs:
                    if p.text.strip():
                        p.text = short_title if "Anonymous" not in short_title else ""


def add_p(doc, text, style):
    p = doc.add_paragraph(text)
    if style in [s.name for s in doc.styles]:
        p.style = doc.styles[style]
    return p


def build_manuscript():
    doc = open_clean_template()
    anonymize_headers_and_meta(doc, "When complete zone reachability conceals river-crossing access failures in Manhattan")
    lines = (PM / "manuscript_anonymous.md").read_text(encoding="utf-8").splitlines()
    title = lines[0].lstrip("# ").strip()
    add_p(doc, title, "Paper title")

    sec_num = 0
    in_table = []
    figures = [
        ("01_gateway_reach.png", "Figure 1. Supported movements satisfying the one-terminal and every-terminal criteria. Source: directed endpoint audit."),
        ("02_flow_change.png", "Figure 2. Morning change in physical link flow, repaired minus baseline. Grey marks changes below one vehicle per hour in absolute value. Source: paired assignments."),
        ("03_diagnostic_agreement.png", "Figure 3. Morning assigned household-car flows against all-vehicle counts at previously exposed locations. Source: historic site records and municipal traffic counts."),
        ("04_sample_sensitivity.png", "Figure 4. Sensitivity of morning agreement to the diagnostic sample. Source: paired matches in the admission ledger."),
        ("05_am_pm_crossings.png", "Figure 5. Morning and evening changes at all eight affected directional landings. Source: peak-specific assignments on identical physical links."),
    ]
    fig_inserted = False

    def flush_table():
        if not in_table:
            return
        rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in in_table if not re.fullmatch(r"[\s|:-]+", r)]
        add_p(doc, "Table 1. Equilibrium assignment summary across morning and evening peaks.", "Table caption EJTIR")
        tbl = doc.add_table(rows=len(rows), cols=len(rows[0]))
        if "Table Grid" in [s.name for s in doc.styles]:
            tbl.style = doc.styles["Table Grid"]
        for i, row in enumerate(rows):
            for j, val in enumerate(row):
                cell_p = tbl.cell(i, j).paragraphs[0]
                cell_p.text = val
                if "Table EJTIR" in [s.name for s in doc.styles]:
                    cell_p.style = doc.styles["Table EJTIR"]
                if i == 0 and cell_p.runs:
                    cell_p.runs[0].bold = True
        in_table.clear()

    i = 1
    in_refs = False
    in_captions = False
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line:
            flush_table()
            continue
        if line.startswith("|"):
            in_table.append(line)
            continue
        flush_table()
        if line.startswith("## "):
            heading = line[3:].strip()
            if heading == "Figure captions":
                in_captions = True
                continue
            in_captions = False
            if heading == "Abstract":
                add_p(doc, "Abstract", "Heading 1")
            elif heading == "References":
                in_refs = True
                add_p(doc, "References", "Heading 1")
            else:
                sec_num += 1
                add_p(doc, f"{sec_num}. {heading}", "Heading 1")
            continue
        if in_captions:
            continue
        if in_refs:
            add_p(doc, line, "Reference EJTIR")
            continue
        if line.startswith("**Keywords.**"):
            add_p(doc, line.replace("**", ""), "Abstract EJTIR - keywords")
        elif sec_num == 0:
            add_p(doc, line, "Abstract EJTIR")
        else:
            add_p(doc, line, "Normal EJTIR")
            if sec_num == 4 and not fig_inserted and "Figures 3 and 4" in line:
                fig_inserted = True
                for fname, cap in figures:
                    fp = PM / "figures" / fname
                    if fp.exists():
                        p_img = doc.add_paragraph()
                        if "Figure EJTIR" in [s.name for s in doc.styles]:
                            p_img.style = doc.styles["Figure EJTIR"]
                        p_img.alignment = 1
                        p_img.add_run().add_picture(str(fp), width=Inches(5.6))
                        add_p(doc, cap, "Figure caption EJTIR")

    out = PM / "EJTIR_Manuscript_Anonymous.docx"
    doc.save(out)
    print("Saved:", out)


def build_title_page():
    doc = open_clean_template()
    doc.core_properties.author = "Haoyu Wu"
    doc.core_properties.title = "Title Page - Manhattan River-Crossing Access Failures"
    raw = (PM / "title_page_and_checklist.md").read_text(encoding="utf-8").splitlines()
    add_p(doc, "When complete zone reachability conceals river-crossing access failures in Manhattan", "Paper title")
    add_p(doc, "Haoyu Wu", "Author name")
    add_p(doc, "College of Civil and Transportation Engineering, Shenzhen University, Shenzhen, China", "Author affiliation")
    add_p(doc, "ORCID: https://orcid.org/0009-0004-6507-0103", "Author affiliation")
    add_p(doc, "Corresponding author: 2025095026@mails.szu.edu.cn", "Author email")
    add_p(doc, "Declarations and Author Statements", "Heading 1")
    for line in raw:
        if line.startswith(("CRediT contributions:", "Funding:", "Competing interests:", "Acknowledgements:", "AI disclosure:", "Code and data availability:")):
            add_p(doc, line, "Normal EJTIR")
    out = PM / "EJTIR_Title_Page.docx"
    doc.save(out)
    print("Saved:", out)


if __name__ == "__main__":
    build_manuscript()
    build_title_page()

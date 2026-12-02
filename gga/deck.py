"""PowerPoint (.pptx) version of the full audit report, built with python-pptx (the standard open-source library for .pptx files).

python-pptx draws shapes but ships no designs, so the design system is defined here: a navy title slide with the Havas CSA logo, a navy header band on
content slides, KPI cards, a native bar chart for the scorecard, severity-coloured finding slides with speaker notes, and paged tables.
Every deck carries "Prepared by Havas CSA". Input is the document dict from consultant.build.
"""
import io
import os

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

LOGO = os.path.join(os.path.dirname(__file__), "assets", "havas_csa_logo.png")
BRAND = "Prepared by Havas CSA"
NAVY, INK, MUTE, LINE, SOFT = "16264A", "171717", "667085", "E5E7EB", "F6F7F9"
SEV = {"P0": "EE0000", "P1": "D97706", "P2": "0070F3", "Legal": "7928CA"}
TONE = {"good": "0A7D33", "warn": "B45309", "bad": "EE0000", "info": "667085"}
RATING = {"Good": "0A7D33", "Fair": "B45309", "Poor": "D97706", "Critical": "EE0000"}
W, H = 13.333, 7.5
FONT = "Calibri"


def _rgb(h):
    return RGBColor.from_string(h)


def _cut(t, n):
    t = " ".join(str(t).split())
    return t if len(t) <= n else t[:n - 1].rstrip() + "..."


def _text(slide, x, y, w, h, text, size=14, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, italic=False):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    lines = text if isinstance(text, list) else [text]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = str(line)
        r.font.size, r.font.bold, r.font.italic, r.font.name = Pt(size), bold, italic, FONT
        r.font.color.rgb = _rgb(color)
    return box


def _bullets(slide, x, y, w, h, items, size=12, color=INK, gap=4):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.04)
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        r = p.add_run()
        r.text = "•  " + str(it)
        r.font.size, r.font.name = Pt(size), FONT
        r.font.color.rgb = _rgb(color)
    return box


def _rect(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = _rgb(fill)
    if line:
        s.line.color.rgb = _rgb(line)
        s.line.width = Pt(0.75)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    return s


def _chip(slide, x, y, label, fill, w=0.8, h=0.3, size=11):
    s = _rect(slide, x, y, w, h, fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    s.adjustments[0] = 0.5
    tf = s.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = label
    r.font.size, r.font.bold, r.font.name = Pt(size), True, FONT
    r.font.color.rgb = _rgb("FFFFFF")


class Deck:
    def __init__(self, doc):
        self.doc = doc
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self.blank = self.prs.slide_layouts[6]
        self.n = 0
        cp = self.prs.core_properties
        cp.author, cp.title, cp.subject = "Havas CSA", f"{doc['host']} analytics and tag management audit", BRAND

    # -------------------------------------------------------------- frames
    def slide(self, title, kicker=""):
        s = self.prs.slides.add_slide(self.blank)
        self.n += 1
        _rect(s, 0, 0, W, 1.0, NAVY)
        if kicker:
            _text(s, 0.6, 0.12, 9, 0.3, kicker.upper(), 10, True, "9DB2E0")
        _text(s, 0.6, 0.36, 10.8, 0.6, _cut(title, 80), 26, True, "FFFFFF", anchor=MSO_ANCHOR.MIDDLE)
        if os.path.exists(LOGO):
            s.shapes.add_picture(LOGO, Inches(W - 1.55), Inches(0.08), height=Inches(0.84))
        _text(s, 0.6, 7.08, 9, 0.3, f"{BRAND}  |  {self.doc['host']}  |  {self.doc['when']}", 9, False, MUTE)
        _text(s, W - 1.6, 7.08, 1.0, 0.3, str(self.n), 9, False, MUTE, PP_ALIGN.RIGHT)
        return s

    def table(self, s, x, y, w, head, rows, cols, size=10.5, row_h=0.42, sev_col=None, rating_col=None):
        shape = s.shapes.add_table(len(rows) + 1, len(head), Inches(x), Inches(y), Inches(w), Inches(row_h * (len(rows) + 1)))
        tbl = shape.table
        tot = float(sum(cols))
        for i, c in enumerate(cols):
            tbl.columns[i].width = Emu(int(Inches(w) * c / tot))
        for r in range(len(rows) + 1):
            tbl.rows[r].height = Inches(row_h)
            for c in range(len(head)):
                cell = tbl.cell(r, c)
                cell.margin_left = cell.margin_right = Inches(0.08)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                txt = head[c] if r == 0 else str(rows[r - 1][c])
                cell.fill.solid()
                cell.fill.fore_color.rgb = _rgb(NAVY if r == 0 else ("FFFFFF" if r % 2 else SOFT))
                p = cell.text_frame.paragraphs[0]
                run = p.add_run()
                run.text = txt
                run.font.size, run.font.name = Pt(size), FONT
                run.font.bold = r == 0
                col = "FFFFFF" if r == 0 else INK
                if r and sev_col is not None and c == sev_col and txt in SEV:
                    col, run.font.bold = SEV[txt], True
                if r and rating_col is not None and c == rating_col:
                    col, run.font.bold = RATING.get(txt.split(" ")[0], INK), True
                run.font.color.rgb = _rgb(col)
        return shape

    def notes(self, s, text):
        s.notes_slide.notes_text_frame.text = text

    # -------------------------------------------------------------- content
    def title_slide(self):
        s = self.prs.slides.add_slide(self.blank)
        self.n += 1
        _rect(s, 0, 0, W, H, NAVY)
        _rect(s, 0, 0, 0.25, H, "3B6FE0")
        if os.path.exists(LOGO):
            s.shapes.add_picture(LOGO, Inches(0.8), Inches(0.6), height=Inches(2.1))
        _text(s, 0.9, 3.0, 11.2, 0.4, "ANALYTICS AND TAG MANAGEMENT AUDIT", 14, True, "9DB2E0")
        _text(s, 0.9, 3.4, 11.5, 1.6, _cut(self.doc["host"], 60), 44, True, "FFFFFF")
        _text(s, 0.9, 5.0, 11, 0.5, f"Audit report  |  {self.doc['when']}", 18, False, "C9D6F2")
        _rect(s, 0.9, 5.75, 1.2, 0.04, "3B6FE0")
        _text(s, 0.9, 5.95, 11, 0.5, BRAND, 20, True, "FFFFFF")
        self.notes(s, f"{BRAND}. Read-only audit of {self.doc['host']}. Overall health {self.doc['score']} out of 100 ({self.doc['rating']}).")

    def block_table(self, after):
        """First table after the heading that starts with `after`: (head, rows) or None."""
        seen = False
        for b in self.doc["blocks"]:
            if b[0] == "h" and b[2].startswith(after):
                seen = True
            elif seen and b[0] == "h" and b[1] == 2:
                return None
            elif seen and b[0] == "table":
                return b[1], b[2]
        return None

    def kpis(self):
        for b in self.doc["blocks"]:
            if b[0] == "kpis":
                return b[1]
        return []

    def summary_slide(self):
        s = self.slide("Executive summary", "Where things stand")
        ks = self.kpis()
        cw = (W - 1.2 - 0.2 * (len(ks) - 1)) / max(1, len(ks))
        for i, (lab, val, tone, sub) in enumerate(ks):
            x = 0.6 + i * (cw + 0.2)
            _rect(s, x, 1.3, cw, 1.35, "FFFFFF", LINE)
            _rect(s, x, 1.3, 0.08, 1.35, TONE[tone])
            _text(s, x + 0.2, 1.38, cw - 0.3, 0.3, lab.upper(), 9.5, True, MUTE)
            _text(s, x + 0.2, 1.65, cw - 0.3, 0.7, val, 34, True, TONE[tone])
            _text(s, x + 0.2, 2.3, cw - 0.3, 0.3, sub, 10, False, MUTE)
        qa = self.block_table("1. Executive summary")
        if qa:
            rows = [[_cut(r[0], 60), _cut(r[1], 230)] for r in qa[1]][:5]
            self.table(s, 0.6, 2.95, W - 1.2, ["Question", "Answer"], rows, [3, 9], size=11, row_h=0.62)
        self.notes(s, "Direct answers from the audit. Full wording is in the PDF or HTML report.")

    def scorecard_slide(self):
        sc = None
        seen = False
        for b in self.doc["blocks"]:
            if b[0] == "h" and b[2] == "Scorecard":
                seen = True
            elif seen and b[0] == "table":
                sc = b
                break
        if not sc or not sc[2]:
            return
        s = self.slide("Scorecard by area", "Health")
        cd = CategoryChartData()
        areas = [r[0] for r in sc[2]]
        vals = [int(r[1].split("(")[-1].rstrip(")")) if "(" in r[1] else 0 for r in sc[2]]
        cd.categories = areas
        cd.add_series("Score", vals)
        gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.6), Inches(1.3), Inches(5.6), Inches(5.5), cd)
        ch = gf.chart
        ch.has_legend = False
        ch.has_title = False
        ch.value_axis.maximum_scale, ch.value_axis.minimum_scale = 100, 0
        ch.value_axis.has_major_gridlines = False
        ch.value_axis.tick_labels.font.size = Pt(9)
        ch.category_axis.tick_labels.font.size = Pt(10)
        ch.category_axis.reverse_order = True
        pl = ch.plots[0]
        pl.gap_width = 60
        pl.has_data_labels = True
        pl.data_labels.font.size = Pt(10)
        pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
        for i, r in enumerate(sc[2]):
            pt = pl.series[0].points[i]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = _rgb(RATING.get(r[1].split(" ")[0], NAVY))
        rows = [[r[0], r[1], _cut(r[2], 60)] for r in sc[2]][:10]
        self.table(s, 6.5, 1.3, W - 7.1, ["Area", "Rating", "Why"], rows, [2.2, 1.5, 3], size=10.5, row_h=0.5, rating_col=1)
        _text(s, 6.5, 6.55, W - 7.1, 0.4, "Scores: 100 minus 20 per failed check and 5 per warning, warnings capped at 40 per area.", 9, False, MUTE, italic=True)
        self.notes(s, "Rating bands: Good 85 and above, Fair 70 to 84, Poor 50 to 69, Critical under 50.")

    def register_slides(self):
        iss = self.doc["issues"]
        if not iss:
            s = self.slide("Issue register", "Findings")
            _text(s, 0.6, 1.6, 12, 1, "No issues were found.", 24, True, "0A7D33")
            return
        per = 10
        for i in range(0, len(iss), per):
            chunk = iss[i:i + per]
            s = self.slide(f"Issue register ({i // per + 1} of {(len(iss) + per - 1) // per})", "Findings")
            rows = [[x["id"], "Legal" if x["legal"] else x["sev"], _cut(x["check"], 52), _cut(x["area"], 22), _cut(x["owner"], 26), x["effort"]] for x in chunk]
            self.table(s, 0.6, 1.3, W - 1.2, ["ID", "Severity", "Finding", "Area", "Owner", "Effort"], rows, [0.7, 1, 4.2, 2.2, 2.6, 0.8], size=11, row_h=0.46, sev_col=1)
            _text(s, 0.6, 6.75, 12, 0.3, "Effort: S under 2 days, M up to 2 weeks, L more than 2 weeks.", 10, False, MUTE, italic=True)

    def finding_slide(self, i, ev):
        label = "Legal" if i["legal"] else i["sev"]
        col = SEV[label]
        s = self.slide(f"{i['id']}  {i['check']}", f"{label} finding  |  {i['area']}")
        _chip(s, 0.6, 1.2, label, col)
        _text(s, 1.5, 1.17, 11, 0.36, f"Status {i['status']}   |   Owner: {i['owner']}   |   Effort: {i['effort']}", 12, False, MUTE, anchor=MSO_ANCHOR.MIDDLE)
        _rect(s, 0.6, 1.7, 6.1, 4.0, "FFFFFF", LINE)
        _rect(s, 0.6, 1.7, 0.08, 4.0, col)
        _text(s, 0.85, 1.78, 5.7, 0.3, "EVIDENCE", 10, True, MUTE)
        _bullets(s, 0.85, 2.1, 5.7, 3.5, [_cut(e, 190) for e in ev[:5]], 11.5)
        _rect(s, 6.95, 1.7, 5.8, 1.95, "FFFFFF", LINE)
        _text(s, 7.15, 1.78, 5.4, 0.3, "WHY IT MATTERS", 10, True, MUTE)
        _text(s, 7.15, 2.1, 5.4, 1.5, _cut(i["why"], 300), 12)
        _rect(s, 6.95, 3.75, 5.8, 1.95, "FFFFFF", LINE)
        _text(s, 7.15, 3.83, 5.4, 0.3, "FIX", 10, True, MUTE)
        _text(s, 7.15, 4.15, 5.4, 1.5, _cut(i["fix"], 300), 12)
        _rect(s, 0.6, 5.9, 12.15, 0.9, "F0FDF4", "BBF7D0")
        _text(s, 0.8, 5.95, 11.8, 0.3, "DONE WHEN", 10, True, "0A7D33")
        _text(s, 0.8, 6.25, 11.8, 0.5, _cut(i["done"], 200), 12, False, "14532D")
        src = f"Source: {i['source'][0]} {i['source'][1]}" if i["source"] else ""
        self.notes(s, f"{i['id']} {i['check']} ({label}, {i['status']}).\n\nEvidence:\n" + "\n".join(f"- {e}" for e in ev) + f"\n\nWhy: {i['why']}\n\nFix: {i['fix']}\n\nDone when: {i['done']}\n{src}")

    def compact_slides(self, items, title, ev_of):
        per = 5
        for k in range(0, len(items), per):
            s = self.slide(f"{title} ({k // per + 1} of {(len(items) + per - 1) // per})", "Findings")
            rows = [[x["id"], _cut(x["check"], 34), _cut(ev_of(x)[0] if ev_of(x) else "", 170), _cut(x["fix"], 150)] for x in items[k:k + per]]
            self.table(s, 0.6, 1.3, W - 1.2, ["ID", "Finding", "Evidence", "Fix"], rows, [0.7, 2.4, 4.2, 4.8], size=10.5, row_h=0.95)
            self.notes(s, "\n\n".join(f"{x['id']} {x['check']}\n" + "\n".join(f"- {e}" for e in ev_of(x)) + f"\nWhy: {x['why']}\nDone when: {x['done']}" for x in items[k:k + per]))

    def findings(self, evidence_fn):
        iss = self.doc["issues"]
        big = [i for i in iss if not i["legal"] and i["sev"] in ("P0", "P1")]
        for i in big[:14]:
            self.finding_slide(i, evidence_fn(i))
        rest = big[14:] + [i for i in iss if not i["legal"] and i["sev"] == "P2"]
        if rest:
            self.compact_slides(rest, "P2 and other findings", evidence_fn)

    def legal_slide(self, evidence_fn):
        lg = [i for i in self.doc["issues"] if i["legal"]]
        s = self.slide("Legal and consent track", "Parallel to the technical plan")
        if not lg:
            _text(s, 0.6, 1.5, 12, 1, "No consent or privacy issue was detected. Confirm with a clean browser profile.", 18, False, INK)
        else:
            rows = [[x["id"], _cut(x["check"], 34), _cut((evidence_fn(x) or [""])[0], 130), _cut(x["fix"], 200), x["effort"]] for x in lg[:6]]
            self.table(s, 0.6, 1.3, W - 1.2, ["ID", "Finding", "Evidence", "Fix", "Effort"], rows, [0.7, 2.3, 4, 4.5, 0.8], size=10.5, row_h=0.8)
            if len(lg) > 6:
                _text(s, 0.6, 6.5, 12, 0.3, f"{len(lg) - 6} more consent items are in the full report.", 10, False, MUTE, italic=True)
        _text(s, 0.6, 6.7, 12, 0.3, "This audit is technical and is not legal advice. Legal and privacy owners confirm the lawful basis and wording.", 10, False, MUTE, italic=True)
        self.notes(s, "\n\n".join(f"{x['id']} {x['check']}: {x['why']} Fix: {x['fix']}" for x in lg))

    def roadmap_slide(self):
        t = self.block_table("8. Fix plan") or self.block_table(f"{self.roadmap_no()}. Fix plan")
        s = self.slide("Fix plan and roadmap", "What to do and when")
        if t:
            self.table(s, 0.6, 1.3, W - 1.2, t[0], [[r[0], r[1], _cut(r[2], 90)] for r in t[1]], [1.6, 3.2, 7], size=12, row_h=0.7)
        _text(s, 0.6, 5.5, 12, 0.3, "TARGETS TO TRACK", 10, True, MUTE)
        _bullets(s, 0.6, 5.8, 12, 1.2, ["Health score of 85 or more on every audited page and property.", "Zero P0 and zero failed checks.", "The audit runs weekly and the score never drops."], 12)

    def roadmap_no(self):
        for b in self.doc["blocks"]:
            if b[0] == "h" and b[1] == 2 and "Fix plan" in b[2]:
                return b[2].split(".")[0]
        return "8"

    def table_slide(self, heading_prefix, title, kicker, cols, size=11, row_h=0.45, maxrows=11, trim=80):
        t = self.block_table(heading_prefix)
        if not t or not t[1]:
            return
        for k in range(0, len(t[1]), maxrows):
            s = self.slide(title if k == 0 else f"{title} (continued)", kicker)
            rows = [[_cut(c, trim) for c in r] for r in t[1][k:k + maxrows]]
            self.table(s, 0.6, 1.3, W - 1.2, t[0], rows, cols or [1] * len(t[0]), size=size, row_h=row_h)

    def numbered(self, key):
        for b in self.doc["blocks"]:
            if b[0] == "h" and b[1] == 2 and key in b[2]:
                return b[2]
        return None

    def context_slides(self):
        h = self.numbered("Scope, method")
        if h:
            s = self.slide("Scope, method and limits", "How this audit was done")
            t = self.block_table(h)
            if t:
                self.table(s, 0.6, 1.3, W - 1.2, t[0], [[r[0], _cut(r[1], 200)] for r in t[1]][:6], [2, 10], size=11, row_h=0.6)
            _bullets(s, 0.6, 5.4, 12.1, 1.6, ["Read-only: nothing was changed in any account.", "One browser visit per page. Other templates, devices or consent choices can behave differently.",
                                             "A draft that is not published, and traffic that has not happened yet, are outside what the audit can see."], 11)
        self.arch_slide()
        h = self.numbered("GA4 data profile")
        if h:
            self.table_slide(h, "GA4 data profile", "From the events export", [4, 2, 2], size=10.5, row_h=0.42)

    def after(self, heading, kind):
        """First block of this kind after the heading with this exact text."""
        seen = False
        for b in self.doc["blocks"]:
            if b[0] == "h" and b[2] == heading:
                seen = True
            elif seen and b[0] == "h" and b[1] <= 3:
                return None
            elif seen and b[0] == kind:
                return b
        return None

    def arch_slide(self):
        h = self.numbered("Measurement architecture")
        t = self.block_table(h) if h else None
        if not t:
            return
        s = self.slide("Measurement architecture", "Containers, tags and third parties")
        rows = [[_cut(c, 44) for c in r] for r in t[1][:4]]
        self.table(s, 0.6, 1.3, W - 1.2, t[0], rows, [2, 2, 1, 1, 1, 1, 3.5], size=10.5, row_h=0.45)
        y = 1.3 + 0.45 * (len(rows) + 1) + 0.35
        inv = self.after("Tag inventory by type", "table")
        if inv:
            _text(s, 0.6, y, 5.8, 0.3, "TAG INVENTORY BY TYPE", 10, True, MUTE)
            self.table(s, 0.6, y + 0.32, 5.8, ["Tag type", "Count"], [[_cut(r[0], 40), r[1]] for r in inv[2][:8]], [4, 1], size=10.5, row_h=0.4)
        tp = self.after("Third parties seen at runtime", "ul")
        if tp:
            _text(s, 6.9, y, 5.8, 0.3, "THIRD PARTIES SEEN AT RUNTIME", 10, True, MUTE)
            _bullets(s, 6.9, y + 0.32, 5.8, 3.2, [_cut(x, 60) for x in tp[1][:9]], 11, gap=2)

    def app_slide(self):
        h = self.numbered("Android app audit")
        if h:
            self.table_slide(h, "Android app audit", "Static review of the app package", [2, 8], size=11, row_h=0.55, trim=180)

    def appendix(self):
        h = self.numbered("Appendix D")
        t = self.block_table(h) if h else None
        if not t:
            return
        per = 6
        for k in range(0, len(t[1]), per):
            s = self.slide(f"Fix register with acceptance tests ({k // per + 1} of {(len(t[1]) + per - 1) // per})", "Appendix")
            rows = [[r[0], _cut(r[1], 30), _cut(r[2], 130), r[3], _cut(r[4], 22), r[5]] for r in t[1][k:k + per]]
            self.table(s, 0.6, 1.3, W - 1.2, ["ID", "Fix", "Done when", "Window", "Owner", "Effort"], rows, [0.7, 2.2, 5.6, 1, 2, 0.8], size=10.5, row_h=0.75)

    def lens_slides(self):
        for t in self.doc.get("lens_titles") or []:
            self.part_two(max_slides=14, start_title=t)

    def part_two(self, max_slides=45, per=11, max_pages=3, start_title="Part II"):
        """Table slides for one part of the report (Part II by default, or a team view), so the deck covers the same ground."""
        blocks = self.doc["blocks"]
        start = next((i for i, b in enumerate(blocks) if b[0] == "h" and b[1] == 2 and b[2].startswith(start_title)), None)
        if start is None:
            return
        end = next((i for i in range(start + 1, len(blocks)) if blocks[i][0] == "h" and blocks[i][1] == 2 and start_title != "Part II"), len(blocks))
        blocks = blocks[:end]
        sec = sub = ""
        made = 0
        for b in blocks[start:]:
            if b[0] == "h":
                if b[1] == 2:
                    sec, sub = b[2], ""
                else:
                    sub = b[2]
            elif b[0] == "p" and b[1].startswith("**") and b[1].endswith("**"):
                sub = f"{sub.split(' | ')[0]} | {b[1].strip('*')}" if sub else b[1].strip("*")
            elif b[0] == "table" and b[2] and made < max_slides:
                head, rows = [_cut(h, 24) for h in b[1]], b[2]
                w = [min(max([len(str(r[i])) for r in rows[:per * max_pages]] + [len(head[i])]), 70) + 4 for i in range(len(head))]
                title = _cut(sub or sec, 60)
                for k in range(0, min(len(rows), per * max_pages), per):
                    if made >= max_slides:
                        break
                    sl = self.slide(title if k == 0 else f"{title} (continued)", sec.split(":")[0])
                    self.table(sl, 0.6, 1.3, W - 1.2, head, [[_cut(c, 90) for c in r] for r in rows[k:k + per]], w, size=10, row_h=0.45)
                    made += 1
                if len(rows) > per * max_pages and made <= max_slides:
                    _text(self.prs.slides[-1], 0.6, 6.75, 12, 0.3, f"{len(rows) - per * max_pages} more rows are in the PDF, HTML, Markdown and Excel downloads.", 10, False, MUTE)

    def closing(self):
        s = self.prs.slides.add_slide(self.blank)
        self.n += 1
        _rect(s, 0, 0, W, H, NAVY)
        if os.path.exists(LOGO):
            s.shapes.add_picture(LOGO, Inches(W / 2 - 1.3), Inches(1.6), height=Inches(2.6))
        _text(s, 1, 4.6, W - 2, 0.6, "Thank you", 32, True, "FFFFFF", PP_ALIGN.CENTER)
        _text(s, 1, 5.3, W - 2, 0.5, BRAND, 18, False, "C9D6F2", PP_ALIGN.CENTER)
        _text(s, 1, 5.8, W - 2, 0.4, f"{self.doc['host']}  |  {self.doc['when']}", 12, False, "9DB2E0", PP_ALIGN.CENTER)


def to_pptx(doc):
    """The audit as a .pptx file (bytes)."""
    d = Deck(doc)
    ev_map = {}
    for b in doc["blocks"]:
        if b[0] == "finding":
            ev_map[b[1]["id"]] = b[2]
    ev = lambda i: ev_map.get(i["id"]) or [str(r.get("detail", ""))[:200] for r in i["rows"][:5]]  # noqa: E731
    d.title_slide()
    d.summary_slide()
    d.scorecard_slide()
    d.register_slides()
    d.findings(ev)
    d.legal_slide(ev)
    d.roadmap_slide()
    d.context_slides()
    d.lens_slides()
    d.app_slide()
    d.appendix()
    d.part_two()
    d.closing()
    out = io.BytesIO()
    d.prs.save(out)
    return out.getvalue()

"""
Generates data/ct200_manual_v1.pdf -- a synthetic "CardioTrack CT-200 Home
Blood Pressure Monitor" manual, deliberately built with the kind of structural
mess real regulated-device manuals actually have. This is NOT a clean tutorial
PDF. Irregularities baked in on purpose (see APPROACH.md for the full list):

  1. Mixed numbering conventions ("1.", "Section 2:", bare bold text with no
     number at all) across headings of the same visual level.
  2. A duplicate heading title ("Calibration") appearing under two different
     parents (Setup vs. Maintenance) -- must produce two distinct node IDs.
  3. Non-sequential / skipped numbering (1, 2, 4 -- no 3) which a naive
     "expects contiguous numbers" parser would mis-handle.
  4. A heading that LOOKS like a heading (bold, larger font) but is actually
     a table caption / figure label, not a section -- a level-classifier that
     relies purely on font size will misclassify this.
  5. A real table (rendered as a reportlab Table, not text) with a caption.
  6. A section whose content is split across a page break mid-paragraph.
  7. A nested nested list (3 levels) inside a subsection.
  8. A nested subsection ("3.2.1") that has no visible parent text between it
     and its grandparent (i.e. 3.2 exists elsewhere but with awkward spacing).
"""
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, ListFlowable, ListItem
)
from reportlab.lib import colors

OUT = "/home/claude/ct200_project/data/ct200_manual_v2.pdf"

styles = {
    "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=22, leading=26, spaceAfter=18),
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=16, leading=20, spaceBefore=14, spaceAfter=8),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=13, leading=17, spaceBefore=10, spaceAfter=6),
    "h3": ParagraphStyle("h3", fontName="Helvetica-BoldOblique", fontSize=11, leading=14, spaceBefore=8, spaceAfter=4),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=14, spaceAfter=6, alignment=TA_LEFT),
    "caption": ParagraphStyle("caption", fontName="Helvetica-BoldOblique", fontSize=11, leading=14, spaceBefore=8, spaceAfter=10, textColor=colors.grey),
    "bare_bold": ParagraphStyle("bare_bold", fontName="Helvetica-Bold", fontSize=11, leading=14, spaceBefore=8, spaceAfter=4),
}

story = []

def h1(text): story.append(Paragraph(text, styles["h1"]))
def h2(text): story.append(Paragraph(text, styles["h2"]))
def h3(text): story.append(Paragraph(text, styles["h3"]))
def body(text): story.append(Paragraph(text, styles["body"]))
def bare(text): story.append(Paragraph(text, styles["bare_bold"]))
def caption(text): story.append(Paragraph(text, styles["caption"]))

# ---- Title page ----
story.append(Paragraph("CardioTrack CT-200", styles["title"]))
story.append(Paragraph("Home Blood Pressure Monitor -- User &amp; Service Manual", styles["h1"]))
body("Document Revision: 2.0 &nbsp;&nbsp;|&nbsp;&nbsp; Effective Date: 2025-08-01 &nbsp;&nbsp;|&nbsp;&nbsp; Classification: Class II Medical Device")
story.append(Spacer(1, 0.3 * inch))

# ---- 1. Overview (numbered "1.") ----
h1("1. Overview")
body("The CardioTrack CT-200 is a home-use oscillometric blood pressure monitor intended for adults with an arm "
     "circumference between 22 cm and 42 cm. This manual describes setup, operation, calibration, maintenance, "
     "and troubleshooting procedures for clinicians and trained caregivers.")

h2("1.1 Intended Use")
body("The device is intended to non-invasively measure systolic and diastolic blood pressure and pulse rate in "
     "the home environment. It is not intended for use on neonates or pregnant patients with preeclampsia.")

h2("1.2 Indications and Contraindications")
body("Indicated for adults 18 years and older. Contraindicated for patients with significant arrhythmia, where "
     "oscillometric measurement accuracy cannot be guaranteed.")

# ---- Section 2: Safety (uses "Section 2:" convention -- DIFFERENT from "1." convention) ----
h1("Section 2: Safety Information")
body("Read all warnings before use.")

h2("2.1 Warnings")
story.append(ListFlowable([
    ListItem(Paragraph("Do not use on an open wound or injured limb.", styles["body"])),
    ListItem(Paragraph("Do not apply the cuff over clothing.", styles["body"])),
    ListItem(Paragraph("Consult a physician if you have a pacemaker.", styles["body"])),
], bulletType="bullet"))

h2("2.2 Cuff Pressure Safety Limit")
body("The device enforces a hard safety ceiling of 300 mmHg cuff pressure. If pressure exceeds this limit for "
     "any reason, the device shall display error code E3 and initiate an automatic deflation sequence that must "
     "complete within 2 seconds of threshold detection.")

# A caption-styled paragraph that LOOKS like a heading (bold, similarly sized to h3)
# but is really a figure label, not a section. This is irregularity #4.
caption("Figure 1: Cuff placement relative to the brachial artery (see Section 3.2 for fitting instructions).")

# ---- 3. Setup (back to numeric "3.") ----
h1("3. Setup and Installation")
body("This section covers unpacking, battery installation, and initial cuff fitting.")

h2("3.1 Unpacking")
body("Verify the package contains: one monitor unit, one arm cuff (medium, 22-32 cm), one AC adapter, four AA "
     "batteries, and this manual.")

h2("3.2 Cuff Fitting")
body("Wrap the cuff snugly around the bare upper arm, positioning the artery mark over the brachial artery as "
     "shown in Figure 1. The cuff's lower edge should sit approximately 2 cm above the elbow.")

h3("3.2.1 Fitting for Larger Arms")
body("For arm circumference exceeding 32 cm, use the large cuff (CT-200-LC, sold separately). Using the "
     "standard cuff on a larger arm produces systematically low readings.")

# Duplicate heading title #1 -- "Calibration" under Setup
h2("3.3 Calibration")
body("Before first use, perform a zero-pressure calibration check as described in the Quick Start card. This "
     "check takes approximately 15 seconds and does not require tools.")

# ---- 4. Operation (skips "Section 4" naming style, back to plain numbers; also numbering JUMPS to 4, no explicit "3.4" gap acknowledgment) ----
h1("4. Operation")

h2("4.1 Taking a Measurement")
body("Sit quietly for 5 minutes before measurement. Press the START button. The device will inflate the cuff "
     "automatically, then begin deflation while measuring oscillations.")

h3("4.1.1 Measurement Sequence")
story.append(ListFlowable([
    ListItem(Paragraph("Cuff inflates to an estimated systolic-plus-margin pressure.", styles["body"])),
    ListItem(ListFlowable([
        ListItem(Paragraph("If the initial inflation is insufficient, the device re-inflates once automatically.", styles["body"])),
        ListItem(ListFlowable([
            ListItem(Paragraph("A second re-inflation failure triggers error code E1.", styles["body"])),
        ], bulletType="bullet")),
    ], bulletType="bullet")),
    ListItem(Paragraph("Deflation begins at a controlled rate of 3 mmHg/second.", styles["body"])),
    ListItem(Paragraph("Systolic, diastolic, and pulse values are computed and displayed.", styles["body"])),
], bulletType="bullet"))

h2("4.2 Reading the Display")
body("Results are shown as SYS/DIA mmHg and pulse in beats per minute (BPM). An irregular heartbeat icon "
     "appears if the device detects pulse irregularity during measurement.")

story.append(PageBreak())

# Section split across a page break mid-thought (irregularity #6) -- continuing 4.2 conceptually
# but this next paragraph is logically still part of 4.2's explanation despite a hard page break above.
body("(continued) The irregular heartbeat icon should not be interpreted as a clinical arrhythmia diagnosis; "
     "it indicates measurement variability only and the user should be advised to remeasure and consult a "
     "physician if the icon persists across three consecutive readings.")

h2("4.3 Error Codes")
data = [
    ["Code", "Meaning", "User Action"],
    ["E1", "Inflation failure", "Reposition cuff and retry"],
    ["E2", "Motion detected during measurement", "Remain still and retry"],
    ["E3", "Cuff pressure exceeded safety limit", "Stop use; contact service if recurring"],
    ["E4", "Low battery", "Replace batteries"],
]
t = Table(data, colWidths=[0.8*inch, 2.6*inch, 2.6*inch])
t.setStyle(TableStyle([
    ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#dddddd")),
    ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
    ("FONTSIZE", (0,0), (-1,-1), 9),
    ("GRID", (0,0), (-1,-1), 0.5, colors.grey),
    ("VALIGN", (0,0), (-1,-1), "TOP"),
]))
story.append(t)
caption("Table 1: CT-200 error codes and recommended user actions.")

# ---- 5. Maintenance (numbered "5." -- note there is no heading literally named "Section 4" or "4." top-level;
# top-level numbering sequence in the doc is 1, (Section 2), 3, 4, 5 -- a mixed/irregular top-level sequence)
h1("5. Maintenance")

# Duplicate heading title #2 -- "Calibration" again, this time under Maintenance, DIFFERENT body text/meaning
h2("5.1 Calibration")
body("Recalibration is required every 24 months or 10,000 measurement cycles, whichever comes first. Recalibration "
     "must be performed by a certified service technician using the CT-200 Calibration Rig (part CT-CAL-01).")

h2("5.2 Cleaning")
body("Wipe the monitor housing with a lint-free cloth dampened with 70% isopropyl alcohol. Do not submerge the "
     "device or cuff in liquid.")

# A bare bold "pseudo-heading" with NO number at all -- irregularity: inconsistent heading markup
bare("Battery Replacement")
body("Replace all four AA batteries simultaneously. Do not mix old and new batteries. Rechargeable NiMH "
     "batteries are supported but reduce standby time by approximately 15%.")

h2("5.3 Firmware Updates")
body("Firmware can be updated via the USB-C service port using the CT-200 Companion utility. Do not disconnect "
     "power during an update; interrupted updates may require factory service to recover.")

# ---- Numbering SKIPS: jump straight from 5 to 7, no "6" anywhere (irregularity #3) ----
h1("7. Troubleshooting")
body("If the device fails to power on, first verify battery orientation and contacts for corrosion.")

h1("8. Technical Specifications")
h2("8.1 Measurement Range")
body("Pressure range: 0-300 mmHg. Pulse range: 40-199 BPM. Accuracy: +/- 3 mmHg or 2% of reading, whichever is greater.")

h2("8.2 Environmental Conditions")
body("Operating temperature: 5C to 40C. Storage temperature: -20C to 60C. Relative humidity: 15% to 90%, "
     "non-condensing.")

h1("9. Regulatory &amp; Warranty Info")
body("The CT-200 complies with IEC 60601-1 and IEC 80601-2-30. Warranty period is 24 months from date of purchase, "
     "excluding cuffs and batteries.")

doc = SimpleDocTemplate(OUT, pagesize=LETTER, topMargin=0.9*inch, bottomMargin=0.9*inch,
                         leftMargin=0.9*inch, rightMargin=0.9*inch, title="CT-200 Manual v2")
doc.build(story)
print("wrote", OUT)

"""Build the revised service plan (企划书) as a Word document."""
import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "AI_Fridge_Chef_Service_Plan_v2.docx"
BRAND = RGBColor(0x1F, 0x7A, 0x5C)
INK = RGBColor(0x1D, 0x24, 0x30)
MUTED = RGBColor(0x66, 0x70, 0x85)
FONT = "Arial"

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
sec.left_margin = sec.right_margin = Cm(2.0)
sec.top_margin = sec.bottom_margin = Cm(2.0)
CONTENT_W = 17.0  # cm


def set_font(style, size, bold=False, color=INK, before=0, after=6, keep=False):
    style.font.name = FONT
    style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = color
    pf = style.paragraph_format
    pf.space_before, pf.space_after = Pt(before), Pt(after)
    pf.keep_with_next = keep


set_font(doc.styles["Normal"], 10.5, after=5)
doc.styles["Normal"].paragraph_format.line_spacing = 1.15
set_font(doc.styles["Title"], 22, bold=True, color=BRAND, after=4)
set_font(doc.styles["Heading 1"], 15, bold=True, color=BRAND, before=16, after=6, keep=True)
set_font(doc.styles["Heading 2"], 12, bold=True, color=INK, before=10, after=4, keep=True)
for name in ("List Bullet", "List Number"):
    set_font(doc.styles[name], 10.5, after=3)


def runs(p, text, size=None, color=None):
    """**bold** and `code` markup inside text."""
    for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\])", text):
        if not part:
            continue
        if part.startswith("[") and part.endswith("]"):
            r = p.add_run(part); r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        elif part.startswith("**"):
            r = p.add_run(part[2:-2]); r.bold = True
        elif part.startswith("`"):
            r = p.add_run(part[1:-1]); r.font.name = "Consolas"; r.font.size = Pt(9.5)
            r.element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
        else:
            r = p.add_run(part)
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = color
    return p


def para(text, style=None, size=None, color=None, align=None, after=None):
    p = doc.add_paragraph(style=style)
    runs(p, text, size, color)
    if align:
        p.alignment = align
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    return p


def bullet(text):
    return para(text, style="List Bullet")


def h1(text):
    return doc.add_heading(text, level=1)


def h2(text):
    return doc.add_heading(text, level=2)


def shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def cell_margins(table, top=60, bottom=60, left=90, right=90):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for k, v in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        e = OxmlElement(f"w:{k}"); e.set(qn("w:w"), str(v)); e.set(qn("w:type"), "dxa"); mar.append(e)
    tblPr.append(mar)


def no_split(row):
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:cantSplit"); trPr.append(e)


def repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    e = OxmlElement("w:tblHeader"); trPr.append(e)


def table(headers, rows, widths, size=9.5, first_col_bold=False, highlight_last=False):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    cell_margins(t)
    total = sum(widths)
    ws = [Cm(w * CONTENT_W / total) for w in widths]
    for i, h in enumerate(headers):
        c = t.rows[0].cells[i]
        c.width = ws[i]
        c.paragraphs[0].paragraph_format.space_after = Pt(0)
        runs(c.paragraphs[0], f"**{h}**", size, RGBColor(0xFF, 0xFF, 0xFF))
        shade(c, "1F7A5C")
    repeat_header(t.rows[0])
    for ri, row in enumerate(rows):
        cells = t.add_row().cells
        no_split(t.rows[-1])
        for i, v in enumerate(row):
            c = cells[i]
            c.width = ws[i]
            lines = v if isinstance(v, list) else [v]
            for li, line in enumerate(lines):
                p = c.paragraphs[0] if li == 0 else c.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.05
                txt = f"**{line}**" if (first_col_bold and i == 0 and "**" not in line) else line
                runs(p, txt, size)
            if ri % 2 == 1:
                shade(c, "F6F7F9")
            if highlight_last and ri == len(rows) - 1:
                shade(c, "ECFDF3")
    # 表格不跨页拆开表头：每一行都和下一行保持在同一页（最后一行除外）
    for row in t.rows[:-1] if len(t.rows) <= 9 else t.rows[:2]:
        for c in row.cells:
            for p in c.paragraphs:
                p.paragraph_format.keep_with_next = True
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def figure(path, caption, width_cm=CONTENT_W):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    para(caption, size=9, color=MUTED, align=WD_ALIGN_PARAGRAPH.CENTER, after=8)


def code_block(lines):
    t = doc.add_table(rows=1, cols=1); t.autofit = False
    c = t.rows[0].cells[0]; c.width = Cm(CONTENT_W); shade(c, "F2F4F7"); cell_margins(t, 90, 90, 140, 140)
    for i, line in enumerate(lines):
        p = c.paragraphs[0] if i == 0 else c.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(line); r.font.name = "Consolas"; r.font.size = Pt(9.5)
        r.element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def todo(text):
    """Highlighted placeholder the team must fill in."""
    return f"[{text}]"


# =====================================================================
# Title
p = doc.add_paragraph(style="Title"); p.add_run("AI Fridge Chef — Service Plan (Revised)")
para("A fridge inventory service for single-person households who buy in bulk and throw food away: "
     "it remembers what you have, predicts how many days each item has left, and plans meals so the "
     "items closest to spoiling get eaten first.", color=MUTED, after=4)
para("Team: Shi Junyi · Xu Haobo · Yao Guangtao · Cao Rang　|　Course: AI Programming (IS143111)　|　Revised: 2026-12-05",
     size=9.5, color=MUTED, after=10)

h2("What changed in this revision")
table(["Feedback on the first plan", "What we changed", "Section"], [
    ["No persistent inventory; unclear how it differs from photographing the fridge for ChatGPT",
     "Confirmed items are stored as a persistent inventory with a full lifecycle (bought → opened → used / thrown away). "
     "'Cooked it', delivered orders and a weekly waste report keep it current. Recommendations, alerts, orders and the "
     "model all run on that inventory. Side-by-side comparison with ChatGPT.",
     "2, 4"],
    ["How real data for XGBoost will be collected is not decided",
     "Concrete plan: four sources, labeling rule, censoring, sample-size targets, schedule, privacy, and the rule for "
     "switching from the shelf-life table to the model.", "6"],
    ["No complete service flow diagram, traceability table or demo scenarios",
     "End-to-end flow diagram (Figure 1), P→F→C→M→D traceability table, and seven demo scenarios with expected screens.",
     "3, 7, 8"],
    ["Cost per request not stated",
     "Token counts measured from our real prompts × current gpt-4o-mini prices, per endpoint and per user per month; "
     "verified in production by the cost-logging middleware.", "10"],
], [5.2, 9.8, 1.6], first_col_bold=False)

# =====================================================================
h1("1. Target users and stakeholders")
para("**Core user: single-person households who buy groceries in bulk and regularly throw food away** "
     "(office workers, students living alone). Typical pattern: one big shop on the weekend, cooking at home only "
     "2–4 days a week, so leafy vegetables, tofu and meat spoil before they are eaten. They do not remember what "
     "was bought when, and find spoiled food only when they open the fridge.")
EVIDENCE = todo("survey of single-person households: how often food is thrown away, which items, "
                "willingness to log with one tap; to be added")
para("Evidence: " + EVIDENCE, color=MUTED)
table(["Stakeholder", "Value they get", "How we measure it", "Revenue model"], [
    ["Single-person household", "Less food wasted and less money spent; no daily menu planning; allergy-safe dishes",
     "Discard rate, ₩ wasted per month (M5); allergy misses = 0 (M4)", "Free"],
    ["Grocery platform", "Orders with clear intent: only the items a chosen dish is missing, within the user's budget",
     "Orders from recommendations, cancel rate", "Referral share: 5% of order value (recorded per order)"],
    ["Appliance maker", "Smart fridges get a 'what to do next' feature; more daily engagement with the fridge app",
     "Feature usage, active days", "Per-unit licence, built into the fridge app"],
], [3.0, 5.6, 4.2, 4.0], first_col_bold=True)
para("The recommendation rule puts the user's value first: urgency (use what spoils soonest) has the largest weight, "
     "and missing ingredients are a penalty. The platform gets orders only for what is actually missing, and only "
     "within the weekly budget the user set.")

# =====================================================================
h1("2. Why not just send a photo to ChatGPT?")
para("A competitor can call the same vision model tomorrow. What a one-off chat cannot do is **remember the fridge over "
     "time** and **act on numbers it can stand behind**. That memory — the persistent inventory — is the product.")
table(["", "Photo → ChatGPT", "AI Fridge Chef"], [
    ["Memory", "Forgets after the chat; every day starts from zero", "Persistent inventory per user (Section 4)"],
    ["Days left", "Does not know when anything was bought; guesses",
     "Purchase date stored; remaining days from XGBoost vs a shelf-life baseline"],
    ["What to cook", "Free-text ideas, not tied to what spoils first",
     "Code-based ranking: items closest to spoiling first; returns exactly 2 dishes with sources"],
    ["After cooking", "Nothing changes", "'Cooked it' deducts the ingredients; the inventory stays current"],
    ["Allergies", "May suggest a dish with the user's allergen", "Filtered by code against the ingredient catalog (0 misses in tests)"],
    ["Storage questions", "Can invent storage times", "Answers only from a reviewed guide, with sources; otherwise 'not sure'"],
    ["Buying missing items", "'You could buy some soy sauce'",
     "Order draft → weekly budget check → user confirms the amount → undo within 30 min"],
    ["Learning", "Same answer for everyone", "Each 'thrown away' tap becomes a training label for the user base"],
], [2.6, 6.0, 8.4], first_col_bold=True)

# =====================================================================
h1("3. End-to-end service flow")
figure(HERE / "fig1_service_flow.png",
       "Figure 1. Service flow. Orange = LLM steps; green = code and database (all numbers, rules and money); "
       "grey = user actions; purple = external platforms.")
table(["Step", "What happens", "Who decides"], [
    ["1–3", "User photographs the fridge or new groceries. The vision model returns names (only from our catalog) with "
            "confidence; the service adds category, allergens and `needs_review`. Rows below 0.7 confidence or with "
            "the user's allergen are unticked by default.", "LLM proposes, user confirms"],
    ["4", "Confirmed items are written to the inventory with purchase date, storage and opened flag.", "Code"],
    ["5–6", "Every day the service predicts remaining days, shows 'use first' alerts and ranks 2 dishes.", "Code (XGBoost + rules)"],
    ["7–8", "User taps 'Cooked it' (ingredients deducted), 'Used' or 'Thrown away' (stored as a training label). "
            "A weekly report shows items and ₩ wasted.", "User"],
    ["9–10", "Missing ingredients → order draft → weekly budget check → user confirms the exact amount → "
             "platform order → undo within 30 minutes. Delivered orders are added to the inventory.", "User confirms; code enforces limits"],
], [1.4, 11.6, 4.0])

# =====================================================================
h1("4. Persistent inventory management")
para("The inventory is the single source of truth. Every feature reads from it and every user action writes back to it, "
     "so it stays accurate with a few taps a week.")
table(["Field", "Meaning", "Set by"], [
    ["name, category", "Must exist in our ingredient catalog; category decides the shelf-life baseline", "Catalog lookup (not the LLM)"],
    ["purchase_date, storage, opened, opened_date", "Fridge / freezer / pantry; opened and when", "User on the confirm screen (defaults: today, fridge, unopened)"],
    ["source, confidence", "Photo or manual; recognition confidence", "Service"],
    ["status, closed_date", "in_stock → used / thrown away", "User taps; 'Cooked it' marks a dish's ingredients as used"],
], [4.6, 7.4, 5.0], first_col_bold=True)
h2("How the inventory stays current")
table(["Event", "Effect on inventory", "Status"], [
    ["Photo / manual entry, then confirm", "Adds items (Steps 1–4)", "Built"],
    ["'Used' / 'Thrown away' on an item", "Closes the item; 'thrown away' also writes a discard record (training label)", "Built"],
    ["'Cooked it' on a recommended dish", "Closes one unit of each ingredient the dish uses, the most urgent unit first", "Built"],
    ["Grocery order delivered", "Platform delivery notice (mock webhook) adds the ordered items with the delivery date; "
                                "a delivered order can no longer be undone", "Built (mock platform)"],
    ["Daily expiry alert", "Banner listing items with ≤ 2 days left; expired items excluded from dishes", "Built (in-app list); push alert planned"],
    ["Weekly waste report", "Items used / thrown away this week, ₩ wasted vs last week, items to use first next week", "Built"],
], [5.0, 8.6, 3.4], first_col_bold=True)

# =====================================================================
h1("5. Recommendation and ordering logic")
h2("Ranking rule (code, weights fixed and auditable)")
code_block([
    "score    = 2.0 × urgency + 1.0 × coverage − 0.3 × missing",
    "urgency  = Σ 1 / (1 + remaining_days)   over ingredients we have",
    "           (0 days left = 1.0, 1 day = 0.5, 3 days = 0.25, 7 days = 0.125)",
    "coverage = ingredients we have / ingredients the dish needs",
    "missing  = number of ingredients to buy",
])
bullet("Expired items (remaining < 0) are excluded and the user is told to check and discard them.")
bullet("Dishes containing any of the user's registered allergens are removed by code before ranking.")
bullet("The top 2 dishes are returned with the near-expiry items they use, what is missing, the score breakdown and the recipe source. "
       "The LLM only writes one sentence of explanation, using only these facts.")
h2("Ordering missing ingredients: three safeguards")
table(["Safeguard", "Rule"], [
    ["Spending cap", "Confirmed orders this week + this order > weekly budget (user setting, default ₩30,000) → draft is "
                     "'over budget' and cannot be confirmed. Checked at draft time and again at confirmation."],
    ["Confirm before ordering", "A draft never reaches the platform. The user sees items and total; confirmation must "
                                "carry that exact amount, otherwise it is rejected (no stale confirmations)."],
    ["Undo", "Within 30 minutes of confirming (before dispatch) the order can be cancelled; the platform order is cancelled "
             "and the referral fee set to 0. Only the order's owner can confirm or cancel."],
], [3.6, 13.4], first_col_bold=True)
para("The grocery platform is mocked behind one class (`MockGroceryAPI`), so a real partner API replaces it without "
     "touching the rules. Every draft, confirmation and cancellation is logged.")

# =====================================================================
h1("6. Remaining-days model and real-data collection plan")
h2("Now: synthetic data proves the pipeline, not the accuracy")
para("As allowed, we generated data from our business process: 80 single-person households × 180 days "
     "(13,527 items with purchase, use and discard events; 901 platform orders). Assumptions are written down: category "
     "factors vs the shelf table (leafy greens 0.7, seafood 0.8, tofu 0.85, meat 0.9, cheese 1.2, eggs 1.1), summer × 0.85, "
     "the effect of opening, household variation and noise. XGBoost (0.4 quantile, so it over-estimates less) reaches "
     "MAE 0.75 days vs 0.97 for the shelf table on a household-level hold-out. These numbers only show the pipeline works.")
h2("Real data: where it comes from")
figure(HERE / "fig2_data_loop.png", "Figure 2. Real-data loop: four sources → labeled dataset → monthly retraining → switch rule.")
table(["Source", "What we get", "Plan and target"], [
    ["Team logging (now – 12/13)", "Every grocery item the 4 members buy: dates, storage, opened, used / spoiled",
     "Starts immediately through our own app; about 60–80 items"],
    ["Pilot panel (January, 3 weeks)", "Same data from 20 recruited single-person households",
     "About 600 items, about 150 spoiled events; small gift card for completing"],
    ["In-app events (after launch)", "'Thrown away' with reason (spoiled / didn't want / other) from every user",
     "Only 'spoiled' becomes an exact label"],
    ["Freshness check-ins", "One-tap question on day 3 / 5 / 7: 'Is the tofu still OK?'",
     "'Still OK' gives a lower bound (censored label)"],
    ["Grocery platform orders (partner)", "Exact purchase dates and product categories", "Removes manual date entry"],
], [4.0, 6.6, 6.4], first_col_bold=True)
h2("Labeling, training and switching rules")
bullet("**Label y** = date judged spoiled − purchase date. Spoiled means mold, slime or off smell, or past the use-by date "
       "for raw meat and fish (safety rule). Items thrown away for other reasons are not labels.")
bullet("**Censoring**: items used or still OK only tell us 'at least n days'. First version trains on spoiled events; "
       "the next version uses XGBoost's survival objective (`survival:aft`), which accepts these lower bounds.")
bullet("**Split by household** for training and testing so a household never appears in both.")
bullet("**Switch rule**: the service starts on the shelf-life table. A category switches to XGBoost only when it has ≥ 30 "
       "real spoiled labels and the model's MAE on real hold-out data is lower than the table's; otherwise it stays on the table.")
bullet("**Retraining**: monthly, with MAE, bias and over-estimation rate tracked per category.")
bullet("**Privacy**: users consent to logging; photos are not stored (only item names and dates); households are anonymous IDs.")

# =====================================================================
h1("7. Traceability table")
table(["Pain point (P)", "AI feature (F)", "Component (C)", "Metric (M)", "Demo (D)"], [
    ["P1 Don't remember what is in the fridge or when it was bought",
     "F1 Photo → list (confidence, needs_review, allergen flags) → confirm → inventory",
     "C1 `/advise/recognize`, `/inventory`", "M1 recognition precision / recall vs ChatGPT", "D1, D4"],
    ["P2 Food spoils and is thrown away", "F2 Remaining days per item (XGBoost + shelf-table baseline), expiry alerts",
     "C2 `/predict`, `/inventory`", "M2 MAE vs shelf table; M5 discard rate", "D2"],
    ["P3 Don't know what to cook first", "F3 Near-expiry-first ranking, 2 dishes, allergy filter by code, sources",
     "C3 `/advise/recommend`", "M4 dishes with allergens (target 0); M5", "D3"],
    ["P4 Unsure how to store food", "F4 RAG over a reviewed storage guide; 'not sure' without evidence",
     "C4 `/ask`", "M3 answer accuracy, refusal accuracy", "D6"],
    ["P5 One or two items missing for a dish", "F5 Order draft → budget cap → confirm → undo; agent runs the whole flow on request",
     "C5 `/order/*`, `/agent/*`", "M6 order safety checks; agent numbers grounded in tools", "D5, D7"],
    ["P1 + P2 The record goes stale after cooking", "F6 'Cooked it' deducts ingredients; delivered orders auto-added; weekly waste report",
     "C1 `/inventory/cook`, `/inventory/{user}/report`, `/order/{id}/deliver`", "M7 inventory upkeep checks", "D4"],
], [3.4, 4.6, 3.2, 3.6, 1.4], size=9)

# =====================================================================
h1("8. Demo scenarios")
para("Setup: user registered an egg allergy and a weekly budget of ₩30,000; the fridge holds pork, green pepper, cucumber, "
     "tofu, spinach, egg, potato, carrot and onion bought today.")
table(["ID", "Scenario", "Steps", "Expected result on screen"], [
    ["D1", "Photo → confirm → inventory", "Upload fridge photo → Recognize → review → Confirm & save",
     "Each row shows confidence and allergens; egg is flagged red and unticked (needs_review); 8 items saved"],
    ["D2", "Remaining days", "Open inventory",
     "Days left per item with range, 'XGBoost' vs 'shelf table' columns; pork ≈ 3 days, tofu / spinach ≈ 4"],
    ["D3", "Days pass → recommendation shifts", "Recommend → click '+3 days' on the demo clock",
     "Day 0: spinach-tofu soup, pepper pork. Day +3: pork 0.2 days, tofu / spinach 1 day → pepper pork and mapo tofu; "
     "4 egg dishes excluded for allergy"],
    ["D4", "Inventory stays current", "'Cooked it' on pepper pork; 'Thrown away' on spinach; weekly report",
     "Pork and pepper leave the inventory and dishes re-rank; spinach becomes a discard record; report: 2 used, 1 thrown away, ₩2,500 wasted"],
    ["D5", "Order with confirm and undo", "Mapo tofu → 'Order missing items' → Confirm ₩4,000 → Undo; then try beef + salmon + butter (₩33,000)",
     "Draft shows budget left; confirmed order gets a platform ID and undo deadline; undo works; the large order is "
     "'over budget' and cannot be confirmed; a second order is marked delivered and its items appear in the inventory"],
    ["D6", "Storage Q&A", "Ask 'How long does opened milk keep?' then 'What is Bitcoin's price?'",
     "First answer cites the storage guide; second answers 'not sure'"],
    ["D7", "Evaluation", "Results slide",
     "Recognition precision / recall vs the same photo sent to ChatGPT; XGBoost vs shelf-table MAE; discard rate 21.7% → 13.1%"],
], [1.0, 3.2, 5.6, 7.2], size=9)

# =====================================================================
h1("9. Evaluation plan and current results")
table(["Metric", "Method", "Result (2026-12-05)"], [
    ["M1 Recognition", "10–20 labeled fridge photos; precision / recall of our catalog-constrained recognition vs the same "
                       "photo sent to ChatGPT with no catalog", todo("to be measured — photos being collected")],
    ["M2 Remaining days", "MAE, bias, over-estimation rate; XGBoost vs shelf table; household-level hold-out",
     "MAE 0.75 vs 0.97 days; over-estimation 8.6% vs 13.1% (synthetic)"],
    ["M3 Storage Q&A", "12 golden questions (10 answerable, 2 out of scope)", "10/10 correct, 2/2 refused"],
    ["M4 Allergy", "8 cases; count recommended dishes containing the user's allergen; same cases sent to ChatGPT",
     "0 dishes (ours); " + todo("ChatGPT baseline to run")],
    ["M5 Business value", "Same synthetic households and purchases; habit vs near-expiry-first strategy",
     "Discard rate 21.7% → 13.1%; about ₩12,400 less waste per household per month (synthetic)"],
    ["M6 Order safety", "11 rule tests: draft never orders, amount mismatch, cap, undo, double undo, other user, "
                        "delivery only after confirmation, delivery adds to inventory, no undo after delivery", "11/11 passed"],
    ["M7 Inventory upkeep", "4 tests: 'Cooked it' deducts one unit per ingredient, items not in stock untouched, "
                            "'thrown away' writes a training label, weekly report totals", "4/4 passed"],
], [3.0, 7.8, 6.2], first_col_bold=True, size=9.5)

# =====================================================================
h1("10. Cost per request and who pays")
para("Model: gpt-4o-mini at $0.15 per 1M input tokens and $0.60 per 1M output tokens (published rates, checked 2026-12-05). "
     "Token counts below are measured from our actual prompts with OpenAI's tokenizer (o200k). A phone photo is resized "
     "to 1024×768 and costs 25,501 input tokens in high detail (4 tiles) or 2,833 in low detail.")
table(["Request", "LLM calls", "Input tokens", "Output tokens", "Cost per request"], [
    ["POST /advise/recognize (photo, high detail)", "1 vision", "25,658", "≈ 140", "$0.0039"],
    ["  same, low detail (option if accuracy holds)", "1 vision", "2,990", "≈ 140", "$0.0005"],
    ["POST /advise/recommend", "2 short explanations", "186", "≈ 60", "$0.00006"],
    ["POST /ask", "1", "244", "≈ 120", "$0.00011"],
    ["POST /agent/run (about 4 planning rounds)", "≈ 4", "≈ 4,260", "≈ 240", "$0.00078"],
    ["/predict, /inventory, /order", "0 (code only)", "0", "0", "$0 (server only)"],
], [6.0, 2.8, 2.6, 2.4, 3.2], size=9.5)
para("**Per active user per month** (4 photos, 30 recommendations, 8 questions, 8 agent runs): about **$0.025 in API cost**, "
     "plus about $0.01 of server cost (one small instance shared by 2,000 users) — **about $0.035 per user per month**.")
table(["Who pays", "Assumption", "Revenue per active user per month"], [
    ["Grocery platform (5% referral)", "40% of users order missing items through us, ₩25,000 per month on average", "≈ ₩500"],
    ["Appliance maker (licence)", "Per-unit licence; amount to be negotiated", todo("per-unit fee")],
    ["User", "Free", "—"],
], [4.6, 8.0, 4.4], first_col_bold=True)
para("Cost control: the photo is the only expensive step (≈ 80% of API cost), so we resize photos, cache results for the "
     "same ingredient set, and limit free photo scans per day. The middleware already writes every request's tokens and "
     "cost to `logs/cost_log.csv` and returns it in the `X-Cost-USD` header; we will replace these estimates with the "
     "measured average after 20 test runs. The model name is a setting, so a newer or cheaper model can be swapped in.")

# =====================================================================
h1("11. Team and schedule")
table(["Member", "Component", "Scope (from the course requirements)"], [
    [todo("name"), "C1 Recognition → confirmation → inventory", "1) photo → list → confirm; 2) inventory"],
    [todo("name"), "C2 Synthetic data, XGBoost, real-data plan", "3) /predict"],
    [todo("name"), "C3 Near-expiry ranking + allergy filter; C4 storage Q&A", "4) /advise; 5) /ask"],
    [todo("name"), "C5 Ordering (cap, confirm, undo) + agent + web page", "6) ordering"],
], [3.2, 7.0, 6.8])
table(["When", "Milestone"], [
    ["Now – 12/08", "Team starts logging real items in the app ('Cooked it', delivery sync and weekly report are built)"],
    ["12/08 – 12/10", "Collect and label fridge photos; run recognition evaluation and the ChatGPT comparison; measure cost"],
    ["12/10 – 12/12", "Record the demo (D1–D7); finalize document and slides"],
    ["12/13 23:59", "Submit (1_Document / 2_Code / 3_Demo)"],
    ["January", "Pilot panel of 20 households; first real-data retraining and switch-rule check"],
], [3.4, 13.6], first_col_bold=True)

doc.save(OUT)
print(OUT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

INK = "#1d2430"; MUTED = "#667085"; BRAND = "#1f7a5c"; LLM = "#b54708"
FILL = {"user": "#eef2f6", "code": "#ecfdf3", "llm": "#fff4e5", "ext": "#f4f3ff", "data": "#ffffff"}
EDGE = {"user": "#98a2b3", "code": BRAND, "llm": LLM, "ext": "#6941c6", "data": "#98a2b3"}
plt.rcParams["font.family"] = "Arial"


def box(ax, x, y, w, h, text, kind, num=None, fs=10.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=FILL[kind], ec=EDGE[kind], lw=1.6))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=INK, linespacing=1.35)
    if num:
        ax.add_patch(plt.Circle((x + 0.02, y + h - 0.02), 0.16, fc=INK, ec="none", zorder=5))
        ax.text(x + 0.02, y + h - 0.02, str(num), ha="center", va="center", fontsize=9, color="white",
                fontweight="bold", zorder=6)


def arrow(ax, p, q, label=None, color=INK, style="-|>", ls="-", rad=0.0, lx=0, ly=0.12):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=14, lw=1.4, color=color,
                                 linestyle=ls, connectionstyle=f"arc3,rad={rad}", shrinkA=2, shrinkB=2))
    if label:
        if abs(p[0] - q[0]) < 1e-6:  # 竖线：标签放在线右边
            ax.text(p[0] + 0.08, (p[1] + q[1]) / 2, label, ha="left", va="center",
                    fontsize=8.5, color=MUTED, style="italic")
        else:
            ax.text((p[0] + q[0]) / 2 + lx, (p[1] + q[1]) / 2 + ly, label, ha="center", va="bottom",
                    fontsize=8.5, color=MUTED, style="italic")


# ---------------- Figure 1: service flow ----------------
fig, ax = plt.subplots(figsize=(16, 8.6))
ax.set_xlim(0, 16); ax.set_ylim(0, 8.6); ax.axis("off")
lanes = [("User", 6.5, 8.3, "user"), ("AI Fridge Chef\n(FastAPI, rules, DB)", 2.9, 6.4, "code"),
         ("External services", 0.2, 2.8, "ext")]
for name, y0, y1, k in lanes:
    ax.add_patch(plt.Rectangle((0.0, y0), 16, y1 - y0, fc="#fafbfc", ec="#e4e7ec", lw=1))
    ax.text(0.15, (y0 + y1) / 2, name, rotation=90, ha="center", va="center", fontsize=10, color=MUTED,
            fontweight="bold")

# user lane
box(ax, 0.5, 7.0, 2.1, 0.95, "Photo of fridge\nor new groceries", "user", 1)
box(ax, 3.4, 7.0, 2.5, 0.95, "Review list: tick items,\nfix date / storage / opened", "user", 3)
box(ax, 7.0, 7.0, 2.3, 0.95, "Daily: see 'use first'\n+ 2 suggested dishes", "user", 6)
box(ax, 10.2, 7.0, 2.4, 0.95, "Tap 'Cooked it'\n(or 'Used' / 'Thrown away')", "user", 7)
box(ax, 13.3, 7.0, 2.4, 0.95, "Confirm order amount\n(undo within 30 min)", "user", 9)

# service lane
box(ax, 0.5, 4.75, 2.1, 1.2, "Recognition result\nconfidence · allergen flag\nneeds_review", "llm", 2)
box(ax, 3.4, 4.75, 2.5, 1.2, "INVENTORY (persistent)\nitem · category · bought\nstorage · opened · status", "code", 4)
box(ax, 7.0, 4.75, 2.3, 1.2, "Remaining days\nXGBoost (vs shelf table)\n→ expiry alerts", "code", 5)
box(ax, 7.0, 3.15, 2.3, 1.15, "Ranking rule (code)\n2×urgency + coverage\n− 0.3×missing; allergy filter", "code")
box(ax, 10.2, 4.75, 2.4, 1.2, "Deduct used items;\n'thrown away' → label\nfor model retraining", "code", 8)
box(ax, 13.3, 4.75, 2.4, 1.2, "Order draft for missing\nitems: weekly budget check\n→ confirm → undo", "code", 10)
box(ax, 10.2, 3.15, 2.4, 1.15, "Weekly report:\nwasted items & ₩\nvs last week", "code")

# external lane
box(ax, 0.5, 0.75, 2.1, 1.3, "OpenAI vision model\n(names only from\nour catalog)", "llm")
box(ax, 3.4, 0.75, 2.5, 1.3, "Grocery platform API\n(mock now): delivered\norders → inventory", "ext")
box(ax, 7.0, 0.75, 2.3, 1.3, "Reviewed storage guide\n→ RAG /ask\n('not sure' w/o evidence)", "data")
box(ax, 13.3, 0.75, 2.4, 1.3, "Grocery platform\nplaces / cancels order;\n5% referral fee", "ext")

arrow(ax, (1.55, 7.0), (1.55, 5.95))
arrow(ax, (1.55, 4.75), (1.55, 2.05), "image", color=LLM, style="<|-|>")
arrow(ax, (2.6, 5.6), (3.4, 7.3), "candidates", lx=-0.45, ly=0.05)
arrow(ax, (4.65, 7.0), (4.65, 5.95), "confirmed only")
arrow(ax, (5.9, 5.35), (7.0, 5.35))
arrow(ax, (8.15, 4.75), (8.15, 4.3))
arrow(ax, (8.15, 5.95), (8.15, 7.0))
arrow(ax, (9.3, 7.45), (10.2, 7.45))
arrow(ax, (11.4, 7.0), (11.4, 5.95))
def route(ax, pts, label=None, lpos=None, color=INK, ls="-", va="bottom"):
    xs, ys = zip(*pts[:-1])
    ax.plot(xs, ys, color=color, lw=1.4, ls=ls, solid_capstyle="round")
    arrow(ax, pts[-2], pts[-1], color=color, ls=ls)
    if label:
        ax.text(*lpos, label, ha="center", va=va, fontsize=8.5, color=MUTED, style="italic")


route(ax, [(10.7, 4.75), (10.7, 4.52), (5.3, 4.52), (5.3, 4.75)], "status update (used / thrown away)", (6.55, 4.55))
route(ax, [(8.15, 3.15), (8.15, 2.95), (12.95, 2.95), (12.95, 5.1), (13.3, 5.1)], "missing items", (10.9, 2.92), va="top")
arrow(ax, (14.5, 5.95), (14.5, 7.0), style="<|-|>")
arrow(ax, (14.5, 4.75), (14.5, 2.05), "after confirm", style="<|-|>")
arrow(ax, (4.65, 2.05), (4.65, 4.75), "auto-add", color="#6941c6")
arrow(ax, (11.4, 4.75), (11.4, 4.3))

# legend
for i, (k, t) in enumerate([("llm", "LLM step"), ("code", "Code / database (numbers, rules, money)"),
                            ("user", "User action / confirmation"), ("ext", "External platform")]):
    ax.add_patch(FancyBboxPatch((0.5 + i * 3.9, 0.15), 0.35, 0.25, boxstyle="round,pad=0.01", fc=FILL[k], ec=EDGE[k]))
    ax.text(0.95 + i * 3.9, 0.27, t, va="center", fontsize=9, color=MUTED)
plt.savefig("fig1_service_flow.png", dpi=200, bbox_inches="tight", facecolor="white")

# ---------------- Figure 2: real-data collection loop ----------------
fig, ax = plt.subplots(figsize=(16, 6.2))
ax.set_xlim(0, 16); ax.set_ylim(0, 6.2); ax.axis("off")
ax.text(1.75, 5.85, "SOURCES", ha="center", fontsize=10, color=MUTED, fontweight="bold")
src = [("In-app events (every user)\nbought · opened · used ·\nthrown away + reason", "code"),
       ("Freshness check-ins\n'Is the tofu still OK?'\n(1 tap, day 3 / 5 / 7)", "user"),
       ("Pilot panel (Dec–Jan)\n4 members + 20 single\nhouseholds, 3 weeks", "user"),
       ("Grocery platform orders\nexact purchase dates\n& categories", "ext")]
for i, (t, k) in enumerate(src):
    box(ax, 0.3, 4.4 - i * 1.4, 2.9, 1.15, t, k, fs=9.5)
box(ax, 4.2, 2.2, 3.0, 2.2, "LABELED DATASET\n\nthrown away (spoiled)\n→ exact label y\n\nused / still OK\n→ 'at least n days'\n(censored)", "data", fs=9.5)
box(ax, 8.2, 2.6, 2.8, 1.5, "Monthly retraining\nXGBoost, 0.4 quantile\nsplit by household", "code", fs=10)
box(ax, 12.0, 2.6, 3.6, 1.5, "Switch rule\nreal-data hold-out MAE:\nmodel < shelf table → model\notherwise → shelf table", "code", fs=10)
for i in range(4):
    arrow(ax, (3.2, 4.95 - i * 1.4), (4.2, 3.3))
arrow(ax, (7.2, 3.3), (8.2, 3.35))
arrow(ax, (11.0, 3.35), (12.0, 3.35))
route(ax, [(13.8, 2.6), (13.8, 1.3), (5.7, 1.3), (5.7, 2.2)],
      "better predictions → better alerts → users keep logging 'used / thrown away' → more labels",
      (9.75, 1.22), color=BRAND, ls="--", va="top")
ax.text(9.6, 5.6, "Today: synthetic data (80 households × 180 days) only proves the pipeline.\n"
        "The service starts on the shelf table and switches to XGBoost only when real data beats it.",
        ha="center", fontsize=10.5, color=INK)
plt.savefig("fig2_data_loop.png", dpi=200, bbox_inches="tight", facecolor="white")
print("ok")

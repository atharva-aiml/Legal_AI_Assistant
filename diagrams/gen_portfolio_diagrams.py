"""
Portfolio architecture diagrams — Legal AI Assistant (current system:
single FastAPI backend, Gemini LLM, ONNX embeddings/OCR).
Clean flow-diagram style: icon nodes, one-line subtitles, short edge labels.

Run:  python gen_portfolio_diagrams.py [name-filter...]
Writes diagrams/*.svg and renders each to a 2x JPG via headless Chrome.
"""
import html
import os
import re
import shutil
import subprocess
import sys
import time

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "diagrams")
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

BG = "#FFFFFF"
INK, SUB, FAINT, LINE, EDGE = "#0F172A", "#64748B", "#94A3B8", "#E2E8F0", "#94A3B8"
BLUE, INDIGO, VIOLET, TEAL, AMBER, GREEN, RED, SLATE = (
    "#2563EB", "#4F46E5", "#7C3AED", "#0D9488", "#D97706", "#16A34A", "#DC2626", "#475569")
TINT = {BLUE: "#EFF6FF", INDIGO: "#EEF2FF", VIOLET: "#F5F3FF", TEAL: "#F0FDFA",
        AMBER: "#FFFBEB", GREEN: "#F0FDF4", RED: "#FEF2F2", SLATE: "#F8FAFC"}
FONT = "'Segoe UI', 'Inter', system-ui, Arial, sans-serif"
MONO = "Consolas, 'JetBrains Mono', monospace"

# Icons: stroke paths in a 24x24 box centred on (0,0)
ICONS = {
    "browser": '<rect x="-10" y="-8" width="20" height="16" rx="2.5"/><line x1="-10" y1="-3" x2="10" y2="-3"/>'
               '<circle cx="-7" cy="-5.5" r=".6"/><circle cx="-4.5" cy="-5.5" r=".6"/>',
    "layout": '<rect x="-10" y="-9" width="20" height="18" rx="2.5"/><line x1="-10" y1="-3.5" x2="10" y2="-3.5"/>'
              '<line x1="-3" y1="-3.5" x2="-3" y2="9"/>',
    "code": '<polyline points="-4,-7 -10,0 -4,7"/><polyline points="4,-7 10,0 4,7"/>',
    "shield": '<path d="M0,-10 L8,-6.5 L8,0 C8,5 4.5,8.5 0,10 C-4.5,8.5 -8,5 -8,0 L-8,-6.5 Z"/><polyline points="-3.5,0 -1,2.5 4,-2.5"/>',
    "db": '<ellipse cx="0" cy="-6.5" rx="8.5" ry="3.2"/><path d="M-8.5,-6.5 V6.5 C-8.5,10.8 8.5,10.8 8.5,6.5 V-6.5"/>'
          '<path d="M-8.5,0 C-8.5,4.3 8.5,4.3 8.5,0"/>',
    "cloud": '<path d="M-6,7 H6.5 A5,5 0 0 0 6,-3 A7,7 0 0 0 -7,-1.5 A4.3,4.3 0 0 0 -6,7 Z"/>',
    "folder": '<path d="M-10,-6 V7 A1.5,1.5 0 0 0 -8.5,8.5 H8.5 A1.5,1.5 0 0 0 10,7 V-3 A1.5,1.5 0 0 0 8.5,-4.5 H0 L-2.5,-7.5 H-8.5 A1.5,1.5 0 0 0 -10,-6 Z"/>',
    "cpu": '<rect x="-7" y="-7" width="14" height="14" rx="2"/><rect x="-3" y="-3" width="6" height="6"/>'
           '<path d="M-3,-10 V-7 M3,-10 V-7 M-3,7 V10 M3,7 V10 M-10,-3 H-7 M-10,3 H-7 M7,-3 H10 M7,3 H10"/>',
    "clock": '<circle cx="0" cy="0" r="9.5"/><polyline points="0,-5.5 0,0 4,2.5"/>',
    "link": '<path d="M-2,3 L3,-2"/><path d="M-5,0 L-7,2 A3.5,3.5 0 0 0 -2,7 L0,5"/><path d="M5,0 L7,-2 A3.5,3.5 0 0 0 2,-7 L0,-5"/>',
    "spark": '<path d="M0,-10 L2.4,-2.4 L10,0 L2.4,2.4 L0,10 L-2.4,2.4 L-10,0 L-2.4,-2.4 Z"/>',
    "upload": '<polyline points="-5,-3 0,-8.5 5,-3"/><line x1="0" y1="-8.5" x2="0" y2="4"/><path d="M-9,3 V8 H9 V3"/>',
    "file": '<path d="M-6.5,-10 H3 L8,-5 V10 H-6.5 Z"/><polyline points="3,-10 3,-5 8,-5"/><line x1="-3" y1="1" x2="4.5" y2="1"/><line x1="-3" y1="5" x2="4.5" y2="5"/>',
    "image": '<rect x="-10" y="-8" width="20" height="16" rx="2.5"/><circle cx="-4" cy="-3" r="1.8"/><polyline points="-10,6 -3,0 2,4 5,1.5 10,6"/>',
    "layers": '<polygon points="0,-9 10,-4 0,1 -10,-4"/><polyline points="-10,0.5 0,5.5 10,0.5"/><polyline points="-10,5 0,10 10,5"/>',
    "vector": '<circle cx="-6" cy="5" r="2.4"/><circle cx="6" cy="-6" r="2.4"/><circle cx="6" cy="6" r="2.4"/>'
              '<line x1="-4" y1="3.6" x2="4" y2="-4.4"/><line x1="-3.6" y1="5.3" x2="3.6" y2="5.8"/>',
    "text": '<line x1="-9" y1="-6" x2="9" y2="-6"/><line x1="-9" y1="-1" x2="9" y2="-1"/><line x1="-9" y1="4" x2="3" y2="4"/>'
            '<circle cx="6.5" cy="6.5" r="2.5"/><line x1="8.3" y1="8.3" x2="10.5" y2="10.5"/>',
    "hash": '<line x1="-3" y1="-9" x2="-5" y2="9"/><line x1="5" y1="-9" x2="3" y2="9"/><line x1="-9" y1="-3.5" x2="9" y2="-3.5"/><line x1="-9" y1="3.5" x2="9" y2="3.5"/>',
    "funnel": '<path d="M-10,-8 H10 L2.5,1.5 V9 L-2.5,6.5 V1.5 Z"/>',
    "list": '<line x1="-4" y1="-6" x2="9" y2="-6"/><line x1="-4" y1="0" x2="9" y2="0"/><line x1="-4" y1="6" x2="9" y2="6"/>'
            '<circle cx="-8" cy="-6" r="1"/><circle cx="-8" cy="0" r="1"/><circle cx="-8" cy="6" r="1"/>',
    "chat": '<path d="M-9.5,-7 A2,2 0 0 1 -7.5,-9 H7.5 A2,2 0 0 1 9.5,-7 V3 A2,2 0 0 1 7.5,5 H-2 L-7,9 V5 H-7.5 A2,2 0 0 1 -9.5,3 Z"/>',
    "scissors": '<circle cx="-6" cy="-5.5" r="3"/><circle cx="-6" cy="5.5" r="3"/><line x1="-3.5" y1="-4" x2="9" y2="5"/><line x1="-3.5" y1="4" x2="9" y2="-5"/>',
    "check": '<circle cx="0" cy="0" r="9.5"/><polyline points="-4.5,0 -1,3.5 5,-3"/>',
    "x": '<circle cx="0" cy="0" r="9.5"/><line x1="-3.5" y1="-3.5" x2="3.5" y2="3.5"/><line x1="3.5" y1="-3.5" x2="-3.5" y2="3.5"/>',
    "refresh": '<path d="M8,-3 A8.5,8.5 0 1 0 8.5,3"/><polyline points="9,-9 9,-3 3,-3"/>',
    "lock": '<rect x="-7.5" y="-2" width="15" height="11" rx="2"/><path d="M-4.5,-2 V-5 A4.5,4.5 0 0 1 4.5,-5 V-2"/>',
    "save": '<path d="M-9,-9 H5 L9,-5 V9 H-9 Z"/><rect x="-5" y="-9" width="9" height="5"/><rect x="-5" y="2" width="10" height="7"/>',
    "user": '<circle cx="0" cy="-4" r="4.5"/><path d="M-8.5,9.5 A8.5,7 0 0 1 8.5,9.5"/>',
    "split": '<line x1="-9" y1="-6" x2="9" y2="-6"/><line x1="-9" y1="0" x2="4" y2="0"/><line x1="-9" y1="6" x2="7" y2="6"/>',
}


def esc(s):
    return html.escape(str(s), quote=True)


class SVG:
    def __init__(self, w, h):
        self.w, self.h, self.p = w, h, []

    def raw(self, s):
        self.p.append(s)

    def text(self, x, y, s, size=14, fill=INK, weight=400, anchor="start", family=FONT, spacing=None):
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        self.raw(f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
                 f'fill="{fill}" text-anchor="{anchor}"{ls}>{esc(s)}</text>')

    def icon(self, cx, cy, name, color, r=21):
        self.raw(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}"/>')
        self.raw(f'<g transform="translate({cx},{cy}) scale({r / 21 * 0.95})" fill="none" stroke="#fff" '
                 f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')

    def node(self, x, y, w, h, icon, title, sub=None, color=BLUE, tint=False):
        fill = TINT[color] if tint else "#FFFFFF"
        self.raw(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{LINE}" '
                 f'stroke-width="1.5" filter="url(#sh)"/>')
        cy = y + h / 2
        self.icon(x + 36, cy, icon, color)
        if sub:
            self.text(x + 70, cy - 4, title, size=16.5, weight=650)
            self.text(x + 70, cy + 17, sub, size=13, fill=SUB)
        else:
            self.text(x + 70, cy + 6, title, size=16.5, weight=650)

    def pill(self, x, y, w, h, s, color, icon=None):
        self.raw(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="{TINT[color]}" '
                 f'stroke="{color}" stroke-width="1.5"/>')
        if icon:
            self.icon(x + h / 2 + 2, y + h / 2, icon, color, r=h / 2 - 5)
            self.text(x + h + 6, y + h / 2 + 5, s, size=14, weight=650, fill=color)
        else:
            self.text(x + w / 2, y + h / 2 + 5, s, size=14, weight=650, fill=color, anchor="middle")

    def group(self, x, y, w, h, label, color):
        self.raw(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="20" fill="{TINT[color]}" '
                 f'stroke="{color}" stroke-opacity=".35" stroke-width="1.5" stroke-dasharray="6 5"/>')
        self.text(x + 22, y + 30, label.upper(), size=12, fill=color, weight=700, spacing="1.6")

    def diamond(self, cx, cy, w, h, s, sub=None, color=SLATE):
        pts = f"{cx},{cy - h / 2} {cx + w / 2},{cy} {cx},{cy + h / 2} {cx - w / 2},{cy}"
        self.raw(f'<polygon points="{pts}" fill="#FFFFFF" stroke="{color}" stroke-width="1.8" filter="url(#sh)"/>')
        if sub:
            self.text(cx, cy - 2, s, size=15, weight=650, anchor="middle")
            self.text(cx, cy + 17, sub, size=12.5, fill=SUB, anchor="middle")
        else:
            self.text(cx, cy + 5, s, size=15, weight=650, anchor="middle")

    def edge(self, pts, label=None, color=EDGE, dash=False, at=None, lcolor=None):
        d = ' stroke-dasharray="6 5"' if dash else ""
        mk = "m" + color[1:]
        pp = " ".join(f"{a},{b}" for a, b in pts)
        self.raw(f'<polyline points="{pp}" fill="none" stroke="{color}" stroke-width="2"{d} '
                 f'marker-end="url(#{mk})" stroke-linejoin="round" stroke-linecap="round"/>')
        if label:
            if at is None:
                (x1, y1), (x2, y2) = pts[len(pts) // 2 - 1], pts[len(pts) // 2]
                at = ((x1 + x2) / 2, (y1 + y2) / 2)
            self.tag(at[0], at[1], label, lcolor or (color if color != EDGE else SUB))

    def tag(self, x, y, s, color=SUB):
        w = len(s) * 6.9 + 18
        self.raw(f'<rect x="{x - w / 2}" y="{y - 12}" width="{w}" height="24" rx="12" fill="#FFFFFF" '
                 f'stroke="{LINE}" stroke-width="1.2"/>')
        self.text(x, y + 4.5, s, size=12.5, fill=color, weight=600, anchor="middle")

    def header(self, kicker, title, sub):
        self.text(48, 52, kicker.upper(), size=12.5, fill=INDIGO, weight=700, spacing="2.2")
        self.text(48, 88, title, size=28, weight=700)
        self.text(48, 116, sub, size=15, fill=SUB)

    def render(self):
        cols = {EDGE, BLUE, INDIGO, VIOLET, TEAL, AMBER, GREEN, RED, SLATE}
        mk = "".join(
            f'<marker id="m{c[1:]}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0,0.5 L9.5,5 L0,9.5 z" fill="{c}"/></marker>' for c in cols)
        sh = ('<filter id="sh" x="-10%" y="-20%" width="120%" height="150%">'
              '<feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0F172A" flood-opacity=".07"/></filter>')
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}"><defs>{mk}{sh}</defs>'
                f'<rect width="{self.w}" height="{self.h}" fill="{BG}"/>' + "\n".join(self.p) + "</svg>")

    def save(self, name):
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, name + ".svg"), "w", encoding="utf-8") as f:
            f.write(self.render())
        return name


# ============================================================ 01 system architecture
def d01():
    s = SVG(1640, 820)
    s.header("System architecture", "Legal AI Assistant — high-level architecture",
             "UI-only frontend · one FastAPI backend (auth, CRUD and AI in-process) · Postgres + pgvector")

    s.group(40, 160, 260, 620, "Client", SLATE)
    s.node(62, 220, 216, 80, "user", "Lawyer", "web browser", SLATE)
    s.node(62, 370, 216, 80, "layout", "Next.js 15", "UI only · no DB access", BLUE)
    s.edge([(170, 300), (170, 366)], "HTTPS")
    s.node(62, 610, 216, 80, "cloud", "Gemini API", "LLM · vision captions", AMBER, tint=True)
    s.text(62, 595, "EXTERNAL", size=11.5, fill=AMBER, weight=700, spacing="1.4")

    s.group(350, 160, 860, 620, "Backend · FastAPI · single process", INDIGO)
    s.node(380, 220, 800, 80, "shield", "REST API", "session auth · Client / Matter / Document / Deadline CRUD · firm isolation", INDIGO)
    s.edge([(278, 410), (320, 410), (320, 260), (376, 260)], "REST + cookie", at=(320, 335))

    s.raw(f'<rect x="380" y="350" width="800" height="200" rx="16" fill="#FFFFFF" stroke="{VIOLET}" '
          f'stroke-opacity=".45" stroke-width="1.5"/>')
    s.text(402, 378, "AI MODULE  ·  IN-PROCESS", size=12, fill=VIOLET, weight=700, spacing="1.6")
    s.node(405, 400, 360, 125, "file", "Document Ingestion", "extract · OCR · chunk · embed", VIOLET, tint=True)
    s.node(795, 400, 360, 125, "chat", "AI Chat", "retrieve · generate · verify citations", VIOLET, tint=True)
    s.edge([(780, 300), (780, 346)], "in-process call")

    s.node(380, 620, 390, 80, "cpu", "Local ML · ONNX", "MiniLM embeddings · RapidOCR", TEAL)
    s.node(790, 620, 390, 80, "clock", "Scheduler", "hourly deadline reminders", SLATE)
    s.edge([(575, 550), (575, 616)], "embed · OCR")

    s.edge([(405, 500), (320, 500), (320, 650), (282, 650)], "prompts · images", color=AMBER, at=(320, 575))

    s.group(1260, 160, 340, 620, "Data", TEAL)
    s.node(1282, 220, 296, 80, "folder", "Object storage", "uploaded files · R2-ready port", TEAL)
    s.raw(f'<rect x="1282" y="380" width="296" height="230" rx="14" fill="#FFFFFF" stroke="{LINE}" stroke-width="1.5" filter="url(#sh)"/>')
    s.icon(1318, 424, "db", TEAL)
    s.text(1352, 420, "PostgreSQL 16", size=16.5, weight=650)
    s.text(1352, 441, "+ pgvector · full-text", size=13, fill=SUB)
    s.raw(f'<line x1="1302" y1="470" x2="1558" y2="470" stroke="{LINE}"/>')
    for i, t in enumerate(["clients · matters · deadlines", "documents · chunks · vector(384)", "chat history · citations", "firm-scoped rows"]):
        s.text(1306, 500 + i * 26, "•  " + t, size=13.2, fill=SUB)
    s.edge([(1180, 245), (1278, 245)], "files")
    s.edge([(1180, 285), (1230, 285), (1230, 410), (1278, 410)], "SQL", at=(1230, 345))
    s.edge([(1180, 462), (1278, 462)], "chunks · search")
    s.edge([(1180, 660), (1230, 660), (1230, 580), (1278, 580)], "rows", at=(1230, 620))
    return s.save("01_system_architecture")


# ============================================================ 02 ingestion
def d02():
    s = SVG(1640, 740)
    s.header("Document ingestion", "From upload to searchable, citable chunks",
             "Runs once per document on a background thread — the upload request returns immediately.")

    y1, h = 200, 88
    s.node(48, y1, 250, h, "upload", "Upload", "PDF · DOCX · scan · text", BLUE)
    s.node(358, y1, 270, h, "shield", "API", "auth · store file · 'processing'", INDIGO)
    s.node(688, y1, 270, h, "refresh", "Background worker", "async — 201 sent at once", VIOLET)
    s.node(1018, y1, 290, h, "file", "Extract structure", "pages · headings · tables", VIOLET)
    s.edge([(298, y1 + 44), (354, y1 + 44)])
    s.edge([(628, y1 + 44), (684, y1 + 44)])
    s.edge([(958, y1 + 44), (1014, y1 + 44)])

    # format chips under extract
    for i, (t, c) in enumerate([("PDF", VIOLET), ("DOCX", VIOLET), ("Scan · OCR", VIOLET), ("Text", VIOLET)]):
        w = 62 if len(t) < 6 else 104
        x = [1018, 1088, 1166, 1278][i]
        s.raw(f'<rect x="{x}" y="{y1 + 104}" width="{w}" height="28" rx="14" fill="{TINT[c]}" stroke="{c}" stroke-opacity=".5"/>')
        s.text(x + w / 2, y1 + 123, t, size=12.5, fill=c, weight=650, anchor="middle")

    s.node(1368, y1, 230, h, "image", "Enrich images", "OCR + caption · deduped", AMBER)
    s.edge([(1308, y1 + 44), (1364, y1 + 44)])

    # connector down to row 2
    y2 = 470
    s.edge([(1483, y1 + h), (1483, 380), (173, 380), (173, y2 - 4)])

    s.node(48, y2, 250, h, "scissors", "Chunk", "≤1K chars · page-bounded", TEAL)
    s.node(378, y2, 270, h, "layers", "Label", "page · section · table · image", TEAL)
    s.node(728, y2, 270, h, "cpu", "Embed", "MiniLM · 384-d · local", TEAL)
    s.node(1078, y2, 270, h, "db", "Index", "pgvector + full-text", TEAL)
    s.edge([(298, y2 + 44), (374, y2 + 44)])
    s.edge([(648, y2 + 44), (724, y2 + 44)])
    s.edge([(998, y2 + 44), (1074, y2 + 44)])
    s.pill(1420, y2 + 24, 178, 40, "Ready", GREEN, icon="check")
    s.edge([(1348, y2 + 44), (1416, y2 + 44)], color=GREEN)


    # failure path
    s.pill(1420, 640, 178, 40, "Failed", RED, icon="x")
    for x in (258, 608, 958):
        s.raw(f'<line x1="{x}" y1="{y2 + h}" x2="{x}" y2="660" stroke="{RED}" stroke-width="2" stroke-dasharray="6 5"/>')
    s.edge([(258, 660), (1416, 660)], color=RED, dash=True)
    s.tag(780, 660, "any step fails → status + error shown in UI", RED)
    return s.save("02_document_ingestion")


# ============================================================ 03 retrieval
def d03():
    s = SVG(1640, 1000)
    s.header("Query pipeline · retrieval", "Two retrieval paths, chosen by the size of the case",
             "Small cases send every chunk to the model; large ones use exact + hybrid search with a relevance gate.")
    cy = 294
    s.node(48, cy - 44, 230, 88, "chat", "Question", "asked inside a Matter", BLUE)
    s.node(318, cy - 44, 230, 88, "shield", "Auth check", "own firm's Matter only", INDIGO)
    s.edge([(278, cy), (314, cy)])
    s.diamond(715, cy, 220, 116, "Docs ready?")
    s.edge([(548, cy), (601, cy)])
    s.pill(615, 410, 200, 40, "Ask to upload", RED, icon="x")
    s.edge([(715, cy + 58), (715, 406)], "no", color=RED)
    s.diamond(1010, cy, 270, 120, "Case ≤ 400K chars?", "≈ 100K tokens")
    s.edge([(825, cy), (871, cy)], "yes")

    s.group(1205, 170, 420, 250, "Path A · full context", TEAL)
    s.node(1230, 250, 370, 88, "layers", "Send all chunks", "nothing can be missed", TEAL, tint=True)
    s.text(1250, 384, "the common case", size=13, fill=SUB)
    s.edge([(1145, cy), (1226, cy)], "yes", color=TEAL)

    s.group(48, 500, 1130, 340, "Path B · ranked retrieval", VIOLET)
    s.edge([(1010, cy + 60), (1010, 496)], "no — large case", color=VIOLET, at=(1010, 440))
    s.node(78, 545, 290, 76, "hash", "Exact ID match", "“page 54” · “table 3”", VIOLET)
    s.node(78, 645, 290, 76, "vector", "Vector search", "pgvector · top 20", TEAL)
    s.node(78, 745, 290, 76, "text", "Keyword search", "full-text · top 20", TEAL)
    s.node(420, 695, 210, 76, "funnel", "RRF fusion", "merge rankings", TEAL)
    s.edge([(368, 683), (394, 683), (394, 720), (416, 720)], color=TEAL)
    s.edge([(368, 783), (394, 783), (394, 746), (416, 746)], color=TEAL)
    s.diamond(760, 733, 200, 104, "Relevant?", "score ≥ 0.01")
    s.edge([(630, 733), (656, 733)], color=TEAL)
    s.node(900, 695, 255, 76, "list", "Top 8 + exact", "low-confidence flag", VIOLET)
    s.edge([(860, 733), (896, 733)], "yes", color=VIOLET)
    s.edge([(368, 583), (1027, 583), (1027, 691)], "bypasses the gate", color=VIOLET, at=(700, 583))
    s.pill(650, 860, 300, 42, "Not found — LLM never called", RED, icon="x")
    s.edge([(760, 785), (760, 856)], "no", color=RED)

    s.node(1230, 860, 370, 92, "file", "Build prompt", "labelled sources · last 4 turns", GREEN, tint=True)
    s.edge([(1415, 338), (1415, 856)], color=TEAL)
    s.edge([(1155, 733), (1300, 733), (1300, 856)], color=VIOLET)
    s.text(1415, 980, "→ generation & grounding", size=13.5, fill=SUB, anchor="middle")
    return s.save("03_query_retrieval")


# ============================================================ 04 grounding
def d04():
    s = SVG(1640, 780)
    s.header("Generation & grounding", "Every sentence must cite a real source — enforced in code",
             "The model's citations are verified after generation, never trusted. An uncited answer cannot be saved.")
    cy = 390
    s.node(48, cy - 44, 210, 88, "file", "Prompt", "labelled sources", GREEN)
    s.node(298, cy - 44, 250, 88, "spark", "Gemini", "flash-lite · temp 0", AMBER)
    s.edge([(258, cy), (294, cy)])
    s.node(588, cy - 44, 250, 88, "split", "Split sentences", "abbreviation-aware", GREEN)
    s.edge([(548, cy), (584, cy)], "draft")
    s.diamond(1000, cy, 240, 120, "Cited [N]?", "N is a real source")
    s.edge([(838, cy), (876, cy)])
    s.pill(1160, cy - 22, 120, 44, "Keep", GREEN, icon="check")
    s.edge([(1120, cy), (1156, cy)], color=GREEN)
    s.pill(900, 490, 200, 42, "Drop sentence", RED, icon="x")
    s.edge([(1000, cy + 60), (1000, 486)], "no", color=RED)
    s.diamond(1460, cy, 200, 120, "All valid?")
    s.edge([(1280, cy), (1356, cy)])

    s.node(620, 170, 300, 80, "refresh", "Regenerate once", "kept only if fully cited", AMBER, tint=True)
    s.edge([(1460, cy - 60), (1460, 210), (924, 210)], "no", color=AMBER, at=(1460, 265))
    s.edge([(620, 210), (423, 210), (423, cy - 48)], "retry", color=AMBER, at=(423, 270))

    s.node(1330, 520, 260, 88, "lock", "Citation gate", "uncited → rejected", GREEN)
    s.edge([(1460, cy + 60), (1460, 516)], "yes", color=GREEN)
    s.node(1330, 660, 260, 88, "save", "Save", "message + citations", TEAL)
    s.edge([(1460, 608), (1460, 656)], color=GREEN)
    s.node(960, 660, 300, 88, "chat", "Answer", "clickable page · section", BLUE, tint=True)
    s.edge([(1330, 704), (1264, 704)], color=TEAL)

    s.pill(48, 542, 560, 44, "Allowed without citations: “not found” · “out of scope”", RED)
    s.edge([(608, 564), (1326, 564)], "exempt", color=RED, dash=True, at=(1180, 564))
    return s.save("04_generation_grounding")


def render(name):
    svg = os.path.join(OUT, name + ".svg")
    png = os.path.join(OUT, name + ".png")
    jpg = os.path.join(OUT, name + ".jpg")
    w, h = map(int, re.search(r'width="(\d+)" height="(\d+)"', open(svg, encoding="utf-8").read()).groups())
    prof = os.path.join(OUT, ".prof_" + name)
    for _ in range(3):
        try:
            subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run",
                            "--disable-extensions", "--force-device-scale-factor=2", "--hide-scrollbars",
                            f"--user-data-dir={prof}", f"--window-size={w},{h}", f"--screenshot={png}", svg],
                           capture_output=True, timeout=90)
        except subprocess.TimeoutExpired:
            pass
        if os.path.exists(png) and os.path.getsize(png) > 5000:
            break
        time.sleep(2)
    Image.open(png).convert("RGB").save(jpg, "JPEG", quality=93, optimize=True)
    os.remove(png)
    shutil.rmtree(prof, ignore_errors=True)
    print("rendered", os.path.basename(jpg))


if __name__ == "__main__":
    names = [d01(), d02(), d03(), d04()]
    only = sys.argv[1:]
    for n in names:
        if not only or any(o in n for o in only):
            render(n)

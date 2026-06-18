"""
pdf_generator.py — v2: PaddleOCR-optimized layout
  - Tighter grid: 9 cols × 12 rows = 108 chars/page (+71%)
  - Smaller registration marks (10pt, AI-assisted detection)
  - Lighter sample char color (#CCCCCC → barely visible, won't confuse PaddleOCR)
  - Page border retained for fallback alignment
  - Writing square: 42pt (still comfortable for handwriting)
"""

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import os, math

# ── Page layout ──────────────────────────────────────────────────
PAGE_W, PAGE_H = A4                                  # 595.28 × 841.89

# Grid — v2: higher density
COLS             = 9                                 # 7→9
ROWS             = 12                                # 9→12
CHARS_PER_PAGE   = COLS * ROWS                       # 63→108

# Margins — tightened
MARGIN_X         = 28                                # 40→28
MARGIN_TOP       = 36                                # 48→36
MARGIN_BOT       = 24                                # 32→24

# Cell dimensions — compact
WRITE_SQ_SIZE    = 42                                # 54→42 (~14.8mm, still comfortable)
SAMPLE_H         = 12                                # 16→12
CELL_SPACING     = 3                                 # vertical gap between sample label and square
CELL_W           = WRITE_SQ_SIZE + 10                # 52pt
CELL_H           = WRITE_SQ_SIZE + SAMPLE_H + CELL_SPACING  # 57pt

# Calculated gaps
GAP_X = (PAGE_W - 2 * MARGIN_X - COLS * CELL_W) / max(1, COLS - 1)
GAP_Y = (PAGE_H - MARGIN_TOP - MARGIN_BOT - ROWS * CELL_H) / max(1, ROWS - 1)

# Visual
SAMPLE_FONT_SIZE = 10                                # 12→10
GUIDE_COLOR      = colors.HexColor("#C8C8C8")        # lighter grid
SAMPLE_COLOR     = colors.HexColor("#CCCCCC")        # very light — PaddleOCR will ignore

# ── Registration marks (reduced: AI handles layout) ──────────────
MARK_SIZE      = 10                                  # 22→10 (only as fallback)
MARK_INSET     = 8                                   # 10→8
CROSS_SIZE     = 8                                   # 14→8
CROSS_WIDTH    = 1.5

# Page border
BORDER_WIDTH   = 0.5
BORDER_INSET   = 5


def draw_writing_square(c, cx, cy):
    x0 = cx - WRITE_SQ_SIZE / 2
    y0 = cy - WRITE_SQ_SIZE / 2
    s  = WRITE_SQ_SIZE

    # plain square — no guides inside
    c.setStrokeColor(GUIDE_COLOR)
    c.setLineWidth(0.6)
    c.rect(x0, y0, s, s, fill=0, stroke=1)


def draw_sample_label(c, x, y_top, char, font_name):
    """Draw very faint sample character. PaddleOCR won't detect this."""
    c.setFillColor(SAMPLE_COLOR)
    c.setFont(font_name, SAMPLE_FONT_SIZE)
    c.drawString(x, y_top + 1, char)


def draw_reg_mark(c, cx, cy):
    """Small registration mark with white cross."""
    half = MARK_SIZE / 2
    c.setFillColor(colors.black)
    c.rect(cx - half, cy - half, MARK_SIZE, MARK_SIZE, fill=1, stroke=0)
    c.setStrokeColor(colors.white)
    c.setLineWidth(CROSS_WIDTH)
    ch = CROSS_SIZE / 2
    c.line(cx - ch, cy, cx + ch, cy)
    c.line(cx, cy - ch, cx, cy + ch)


def draw_page_border(c):
    c.setStrokeColor(colors.black)
    c.setLineWidth(BORDER_WIDTH)
    c.rect(BORDER_INSET, BORDER_INSET,
           PAGE_W - 2 * BORDER_INSET, PAGE_H - 2 * BORDER_INSET,
           fill=0, stroke=1)


def draw_all_reg_marks(c):
    h = MARK_SIZE / 2 + MARK_INSET
    draw_reg_mark(c, h, PAGE_H - h)               # TL
    draw_reg_mark(c, PAGE_W - h, PAGE_H - h)      # TR
    draw_reg_mark(c, h, h)                        # BL
    draw_reg_mark(c, PAGE_W - h, h)               # BR


def draw_page_id(c, page_num, total_pages):
    c.setFont("Helvetica", 6)
    c.setFillColor(colors.HexColor("#CCCCCC"))
    c.drawCentredString(PAGE_W / 2, MARGIN_BOT - 10,
                        f"Handwriting Font Sheet  {page_num}/{total_pages}  (108 chars/page)")


# ── CJK font detection ───────────────────────────────────────────
_WIN_FONT_DIR = r"C:\Windows\Fonts"
_CJK_CANDIDATES = [
    ("msyh.ttc",   "MSYaHei"),
    ("simkai.ttf", "SimKai"),
    ("simhei.ttf", "SimHei"),
    ("simsun.ttc", "SimSun"),
]
_FALLBACK_FONT = "Helvetica"
_SYSTEM_FONT = None


def _detect_system_font():
    if not os.path.isdir(_WIN_FONT_DIR):
        return _FALLBACK_FONT
    for filename, reg_name in _CJK_CANDIDATES:
        full = os.path.join(_WIN_FONT_DIR, filename)
        if os.path.isfile(full):
            try:
                pdfmetrics.registerFont(TTFont(reg_name, full))
                return reg_name
            except Exception:
                continue
    return _FALLBACK_FONT


def get_sample_font(sample_font_path=None, font_name_for_sample=None):
    global _SYSTEM_FONT
    if sample_font_path and os.path.isfile(sample_font_path) and font_name_for_sample:
        try:
            pdfmetrics.registerFont(TTFont(font_name_for_sample, sample_font_path))
            return font_name_for_sample
        except Exception:
            pass
    if _SYSTEM_FONT is None:
        _SYSTEM_FONT = _detect_system_font()
    return _SYSTEM_FONT


def generate_pdf(chars, output_path, sample_font_path=None, font_name_for_sample=None):
    c = canvas.Canvas(output_path, pagesize=A4)
    s_font = get_sample_font(sample_font_path, font_name_for_sample)

    total = len(chars)
    total_pages = math.ceil(total / CHARS_PER_PAGE) if total > 0 else 1

    char_idx = 0
    for page_num in range(1, total_pages + 1):
        draw_page_border(c)
        draw_all_reg_marks(c)
        draw_page_id(c, page_num, total_pages)

        for row in range(ROWS):
            if char_idx >= total:
                break
            row_top_y   = PAGE_H - MARGIN_TOP - row * (CELL_H + GAP_Y)
            sq_center_y = row_top_y - SAMPLE_H - CELL_SPACING - WRITE_SQ_SIZE / 2

            for col in range(COLS):
                if char_idx >= total:
                    break
                ch = chars[char_idx]
                char_idx += 1

                cell_left_x  = MARGIN_X + col * (CELL_W + GAP_X)
                sq_center_x  = cell_left_x + CELL_W / 2

                draw_sample_label(c, sq_center_x - WRITE_SQ_SIZE / 2,
                                  row_top_y - SAMPLE_H, ch, s_font)
                draw_writing_square(c, sq_center_x, sq_center_y)

        c.showPage()

    c.save()
    pages_used = math.ceil(total / CHARS_PER_PAGE)
    print(f"PDF saved: {output_path}  ({total} chars, {pages_used} pages, {CHARS_PER_PAGE} per page)")


if __name__ == "__main__":
    test_chars = list("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789")
    generate_pdf(test_chars, "test_output_v2.pdf")

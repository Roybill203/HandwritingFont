"""
image_processor_v2.py — PaddleOCR-enhanced handwriting glyph extraction

Architecture:
  Photo → OpenCV (detect marks + warp) → PaddleOCR TextDetection (per-cell handwriting) → Clean glyph PNG

Key insight:
  AI handles "what is handwriting vs print" — no more color filters, no more binary threshold tuning.
  OpenCV still handles the geometric alignment (perspective correction) because it's deterministic and fast.
"""

import os, json, math
import cv2
import numpy as np
from PIL import Image

# ── Grid parameters (v2: must match new pdf_generator.py) ─────────
COLS             = 9                              # 7→9
ROWS             = 12                             # 9→12
CHARS_PER_PAGE   = COLS * ROWS                    # 108

# Registration marks (reduced: 10pt)
MARK_SIZE_PT     = 10
MARK_INSET_PT    = 8
CROSS_SIZE_PT    = 8

# Writing square
WRITE_SQ_SIZE_PT = 42                             # 54→42
CELL_W_PT        = 52                             # WRITE_SQ + 10
CELL_H_PT        = 57                             # 42 + 12 + 3
SAMPLE_H_PT      = 12                             # 16→12
CELL_SPACING_PT  = 3

# Margins
MARGIN_X_PT      = 28                             # 40→28
MARGIN_TOP_PT    = 36                             # 48→36

# Output
GLYPH_OUTPUT_SIZE = 200
PREVIEW_THUMB_SIZE = 48

# A4 reference
PAGE_W_PT = 595.28
PAGE_H_PT = 841.89
MARGIN_BOT_PT = 24                               # 32→24

# ── PaddleOCR lazy init ───────────────────────────────────────────
_paddleocr_text_detection = None

def get_text_detector():
    """Lazy-load PaddleOCR TextDetection model."""
    global _paddleocr_text_detection
    if _paddleocr_text_detection is None:
        from paddleocr import TextDetection
        _paddleocr_text_detection = TextDetection(enable_mkldnn=False, cpu_threads=4)
    return _paddleocr_text_detection


# ── Geometry (OpenCV, same as before) ────────────────────────────

def detect_reg_marks(gray):
    """Detect 4 corner registration marks. Returns [BL, BR, TL, TR] or None."""
    h, w = gray.shape
    _, bw = cv2.threshold(gray, 70, 255, cv2.THRESH_BINARY_INV)
    contours, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    corner_margin = int(min(w, h) * 0.12)
    min_area = 30                                 # smaller marks → smaller min area
    max_area = w * h * 0.02

    candidates = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        area = cv2.contourArea(cnt)
        cx, cy = x + cw // 2, y + ch // 2
        if area < min_area or area > max_area:
            continue
        aspect = cw / max(1, ch)
        if not (0.4 < aspect < 2.5):
            continue
        near_tl = cx < corner_margin and cy < corner_margin
        near_tr = cx > w - corner_margin and cy < corner_margin
        near_bl = cx < corner_margin and cy > h - corner_margin
        near_br = cx > w - corner_margin and cy > h - corner_margin
        if not (near_bl or near_br or near_tl or near_tr):
            continue
        cn = "BL" if near_bl else ("BR" if near_br else ("TL" if near_tl else "TR"))
        candidates.append((cx, cy, area, cn))

    reg_marks = {}
    for cx, cy, area, cn in candidates:
        if cn not in reg_marks or area > reg_marks[cn][2]:
            reg_marks[cn] = (cx, cy, area)

    if len(reg_marks) < 4:
        corner_margin2 = corner_margin * 1.8
        for cnt in contours:
            x, y, cw, ch = cv2.boundingRect(cnt)
            area = cv2.contourArea(cnt)
            cx, cy = x + cw // 2, y + ch // 2
            if area < min_area * 0.2 or area > max_area * 3:
                continue
            aspect = cw / max(1, ch)
            if not (0.2 < aspect < 5.0):
                continue
            near_tl = cx < corner_margin2 and cy < corner_margin2
            near_tr = cx > w - corner_margin2 and cy < corner_margin2
            near_bl = cx < corner_margin2 and cy > h - corner_margin2
            near_br = cx > w - corner_margin2 and cy > h - corner_margin2
            if not (near_bl or near_br or near_tl or near_tr):
                continue
            cn = "BL" if near_bl else ("BR" if near_br else ("TL" if near_tl else "TR"))
            if cn not in reg_marks:
                reg_marks[cn] = (cx, cy, area)

    return ([reg_marks["BL"][:2], reg_marks["BR"][:2],
             reg_marks["TL"][:2], reg_marks["TR"][:2]]
            if len(reg_marks) == 4 else None)


def warp_page(img, gray, reg_marks):
    """Perspective warp. Returns (warped, warped_gray, dst_w, dst_h)."""
    dst_w = 1200
    dst_h = int(dst_w * PAGE_H_PT / PAGE_W_PT)

    mark_offset_pt = MARK_INSET_PT + MARK_SIZE_PT / 2
    scale = dst_w / PAGE_W_PT
    mark_px = mark_offset_pt * scale
    mark_y_top    = mark_px
    mark_y_bottom = dst_h - mark_px

    if reg_marks and len(reg_marks) == 4:
        src_pts = np.float32([
            reg_marks[0], reg_marks[1], reg_marks[2], reg_marks[3]])
        dst_pts = np.float32([
            [mark_px,         mark_y_bottom],
            [dst_w - mark_px, mark_y_bottom],
            [mark_px,         mark_y_top],
            [dst_w - mark_px, mark_y_top]])
        M = cv2.getPerspectiveTransform(src_pts, dst_pts)
        warped = cv2.warpPerspective(img, M, (dst_w, dst_h))
        warped_gray = cv2.warpPerspective(gray, M, (dst_w, dst_h))
        return warped, warped_gray, dst_w, dst_h
    else:
        warped = cv2.resize(img, (dst_w, dst_h))
        warped_gray = cv2.resize(gray, (dst_w, dst_h))
        return warped, warped_gray, dst_w, dst_h


def compute_cell_positions(img_w, img_h):
    """Compute (x0, y0, w, h) of each writing square in the corrected image."""
    scale_x = img_w / PAGE_W_PT
    scale_y = img_h / PAGE_H_PT

    mx, mt      = MARGIN_X_PT * scale_x, MARGIN_TOP_PT * scale_y
    cell_w      = CELL_W_PT  * scale_x
    cell_h      = CELL_H_PT  * scale_y
    sq_w        = WRITE_SQ_SIZE_PT * scale_x
    sq_h        = WRITE_SQ_SIZE_PT * scale_y
    sample_h    = SAMPLE_H_PT * scale_y
    gap_x       = (img_w - 2 * mx - COLS * cell_w) / max(1, COLS - 1)
    gap_y       = (img_h - mt - MARGIN_BOT_PT * scale_y - ROWS * cell_h) / max(1, ROWS - 1)

    cells = []
    for row in range(ROWS):
        for col in range(COLS):
            cell_x0 = mx + col * (cell_w + gap_x)
            cell_y0 = mt + row * (cell_h + gap_y)
            sq_x0 = cell_x0 + (cell_w - sq_w) / 2
            sq_y0 = cell_y0 + sample_h + CELL_SPACING_PT * scale_y
            cells.append((int(sq_x0), int(sq_y0), int(sq_w), int(sq_h)))
    return cells


# ── Glyph extraction (PaddleOCR-powered, full-page) ──────────────

def detect_all_text_on_page(warped_img, detector):
    """
    Run PaddleOCR TextDetection once on the FULL warped page.
    Returns list of (polygon_points, score) tuples.
    """
    try:
        result = detector.predict(warped_img)
    except Exception:
        return []

    if not result or len(result) == 0:
        return []

    page = result[0]
    dt_polys = page.get("dt_polys")
    if dt_polys is None:
        dt_polys = []
    elif hasattr(dt_polys, 'tolist'):
        dt_polys = dt_polys.tolist()
    dt_scores = page.get("dt_scores")
    if dt_scores is None:
        dt_scores = [0.0] * len(dt_polys)
    elif hasattr(dt_scores, 'tolist'):
        dt_scores = dt_scores.tolist()

    return [(poly, score) for poly, score in zip(dt_polys, dt_scores)]


def _resize_keep_aspect(bw, out_size):
    """Resize binary image to fit out_size while keeping aspect ratio.
    bw: 255=ink, 0=background (from THRESH_BINARY_INV).
    Output: 0=ink, 255=background (white canvas, black strokes)."""
    h, w = bw.shape
    scale = out_size / max(w, h)
    new_w = max(1, int(w * scale))
    new_h = max(1, int(h * scale))
    scaled = cv2.resize(bw, (new_w, new_h), interpolation=cv2.INTER_AREA)
    out = np.full((out_size, out_size), 255, dtype=np.uint8)
    ox = (out_size - new_w) // 2
    oy = (out_size - new_h) // 2
    out[oy:oy+new_h, ox:ox+new_w] = np.where(scaled > 50, 0, 255)
    return out


def _extract_per_cell(warped_img, x0, y0, w, h, out_size=GLYPH_OUTPUT_SIZE):
    """Per-cell extraction with dynamic edge expansion.
    Starts from cell inner region, grows outward if ink touches crop edge.
    Stops when ink is fully contained or max expansion reached."""
    x0, y0, w, h = int(x0), int(y0), int(w), int(h)
    if w <= 0 or h <= 0:
        return None
    img_h, img_w = warped_img.shape[:2]

    max_grow = int(min(w, h) * 0.6)              # max expansion per side
    crop_x0, crop_y0 = x0, y0
    crop_x1, crop_y1 = x0 + w, y0 + h

    for iteration in range(5):
        crop_x0, crop_y0 = max(0, crop_x0), max(0, crop_y0)
        crop_x1, crop_y1 = min(img_w, crop_x1), min(img_h, crop_y1)
        if crop_x0 >= crop_x1 or crop_y0 >= crop_y1:
            return None

        region = warped_img[crop_y0:crop_y1, crop_x0:crop_x1]
        gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                    cv2.THRESH_BINARY_INV, 15, 8)

        # Find ink bounding box
        pts = cv2.findNonZero(bw)
        if pts is None:
            return None

        rx, ry, rw, rh = cv2.boundingRect(pts)
        rx_abs = crop_x0 + rx
        ry_abs = crop_y0 + ry

        # Check if ink touches any crop edge
        touches_left   = rx <= 4 and crop_x0 > (x0 - max_grow)
        touches_top    = ry <= 4 and crop_y0 > (y0 - max_grow)
        touches_right  = rx + rw >= bw.shape[1] - 4 and crop_x1 < (x0 + w + max_grow)
        touches_bottom = ry + rh >= bw.shape[0] - 4 and crop_y1 < (y0 + h + max_grow)

        if not (touches_left or touches_top or touches_right or touches_bottom):
            # Ink fully contained — crop to it with margin
            margin = int(max(rw, rh) * 0.08)
            fx0 = max(0, rx_abs - margin)
            fy0 = max(0, ry_abs - margin)
            fx1 = min(img_w, rx_abs + rw + margin)
            fy1 = min(img_h, ry_abs + rh + margin)

            final = warped_img[fy0:fy1, fx0:fx1]
            fgray = cv2.cvtColor(final, cv2.COLOR_BGR2GRAY)
            fbw = cv2.adaptiveThreshold(fgray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                         cv2.THRESH_BINARY_INV, 15, 8)
            # Strip thin edge artifacts (grid lines) from border
            edge_m = int(min(fbw.shape) * 0.03)
            if edge_m > 0:
                fbw[:edge_m, :] = 0; fbw[-edge_m:, :] = 0
                fbw[:, :edge_m] = 0; fbw[:, -edge_m:] = 0
            ink = float(np.sum(fbw > 0)) / max(1, fbw.size)
            if ink < 0.002:
                return None

            out = _resize_keep_aspect(fbw, out_size)
            return Image.fromarray(out, mode='L').convert('RGB')

        # Expand in directions that touched and have room
        grow = int(min(w, h) * 0.06)              # smaller step for precision
        if touches_left:   crop_x0 -= grow
        if touches_top:    crop_y0 -= grow
        if touches_right:  crop_x1 += grow
        if touches_bottom: crop_y1 += grow

    return None




def extract_glyph_from_cell(warped_img, x, y, w, h, all_detections, out_size=GLYPH_OUTPUT_SIZE):
    """PaddleOCR-guided extraction with per-cell fallback for Chinese."""
    if w <= 0 or h <= 0:
        return None

    img_h, img_w = warped_img.shape[:2]
    if x + w > img_w or y + h > img_h:
        return None

    inner_px = int(min(w, h) * 0.10)
    inner_x0, inner_y0 = x + inner_px, y + inner_px
    inner_x1, inner_y1 = x + w - inner_px, y + h - inner_px
    inner_w = inner_x1 - inner_x0
    inner_h = inner_y1 - inner_y0
    if inner_w <= 0 or inner_h <= 0:
        return None

    # Check if full-page detection shows merged lines (Chinese mode)
    use_per_cell = False
    if all_detections:
        for poly, _ in all_detections:
            pts = np.array(poly, dtype=np.float32).reshape((-1, 2))
            pw = pts[:, 0].max() - pts[:, 0].min()
            if pw > inner_w * 2.5:
                use_per_cell = True
                break

    if use_per_cell:
        return _extract_per_cell(warped_img, inner_x0, inner_y0,
                                 inner_w, inner_h, out_size)

    # Find PaddleOCR polygons whose centroid falls in this cell
    cell_polys = []
    for poly, _score in all_detections:
        pts = np.array(poly, dtype=np.float32).reshape((-1, 2))
        cx_pt, cy_pt = pts.mean(axis=0)
        if inner_x0 <= cx_pt <= inner_x1 and inner_y0 <= cy_pt <= inner_y1:
            cell_polys.append(pts)

    if not cell_polys:
        return None

    all_pts = np.vstack(cell_polys)
    px_min, py_min = all_pts.min(axis=0)
    px_max, py_max = all_pts.max(axis=0)

    # If PaddleOCR polygon is way larger than the cell, switch to
    # per-cell detection (better for Chinese where chars merge into lines)
    poly_w = px_max - px_min
    if poly_w > inner_w * 1.5:
        return _extract_per_cell(warped_img, inner_x0, inner_y0,
                                 inner_w, inner_h, out_size)

    # Find all PaddleOCR polygons whose centroid falls in this cell
    cell_polys = []
    for poly, _score in all_detections:
        pts = np.array(poly, dtype=np.float32).reshape((-1, 2))
        cx_pt, cy_pt = pts.mean(axis=0)
        if inner_x0 <= cx_pt <= inner_x1 and inner_y0 <= cy_pt <= inner_y1:
            cell_polys.append(pts)

    if not cell_polys:
        return None

    # Merge all polygons into one bounding rectangle (in full-page coords)
    all_pts = np.vstack(cell_polys)
    px_min, py_min = all_pts.min(axis=0)
    px_max, py_max = all_pts.max(axis=0)

    # If PaddleOCR polygon is way larger than the cell, it probably merged
    # multiple chars (common for Chinese). Fall back to cell-based extraction.
    poly_w = px_max - px_min
    poly_h = py_max - py_min
    inner_w = inner_x1 - inner_x0
    inner_h = inner_y1 - inner_y0

    if poly_w > inner_w * 1.5 or poly_h > inner_h * 1.5:
        # Giant polygon — use traditional extraction within this cell
        return _extract_fallback(warped_img, x + inset_px, y + inset_px,
                                 inner_w, inner_h, out_size)

    # Compute bbox metrics
    bbox_w = px_max - px_min
    bbox_h = py_max - py_min
    bbox_cx = (px_min + px_max) / 2
    bbox_cy = (py_min + py_max) / 2

    # Square canvas: center on polygon bbox, side = max(w, h) + 5%
    square_side = max(bbox_w, bbox_h) * 1.05
    canvas_half = square_side / 2

    # ── Step A: crop RED box (PaddleOCR bbox) and binarize ──
    red_x0 = max(0, int(px_min))
    red_y0 = max(0, int(py_min))
    red_x1 = min(img_w, int(px_max) + 1)
    red_y1 = min(img_h, int(py_max) + 1)
    if red_x0 >= red_x1 or red_y0 >= red_y1:
        return None

    red_crop = warped_img[red_y0:red_y1, red_x0:red_x1]
    red_gray = cv2.cvtColor(red_crop, cv2.COLOR_BGR2GRAY)
    red_bw = cv2.adaptiveThreshold(
        red_gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV, blockSize=15, C=8)
    red_bw = 255 - red_bw                         # invert: ink=0 (black), bg=255 (white)

    # ── Step B: create CYAN square canvas, paste red_bw into it ──
    cyan_x0 = int(bbox_cx - canvas_half)
    cyan_y0 = int(bbox_cy - canvas_half)
    cyan_x1 = int(bbox_cx + canvas_half)
    cyan_y1 = int(bbox_cy + canvas_half)
    cyan_w = cyan_x1 - cyan_x0
    cyan_h = cyan_y1 - cyan_y0

    canvas = np.full((cyan_h, cyan_w), 255, dtype=np.uint8)

    paste_x = red_x0 - cyan_x0
    paste_y = red_y0 - cyan_y0
    red_h, red_w = red_bw.shape
    paste_w = min(red_w, cyan_w - paste_x)
    paste_h = min(red_h, cyan_h - paste_y)
    if paste_w > 0 and paste_h > 0:
        canvas[paste_y:paste_y+paste_h, paste_x:paste_x+paste_w] = \
            red_bw[0:paste_h, 0:paste_w]

    # ── Step C: validate and scale ──
    ink_ratio = float(np.sum(canvas == 0)) / max(1, canvas.size)
    if ink_ratio < 0.001:
        return None

    out = _resize_keep_aspect(canvas, out_size)

    return Image.fromarray(out, mode='L').convert('RGB')


# ── Public API ────────────────────────────────────────────────────

def process_page(img_path, char_list, output_dir):
    """Process a page image with PaddleOCR extraction.
    Runs text detection ONCE on the full page, then assigns per-cell.
    Returns [{codepoint, image_path}, ...]."""
    os.makedirs(output_dir, exist_ok=True)

    img = cv2.imread(img_path)
    if img is None:
        raise FileNotFoundError(f"Cannot open: {img_path}")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    reg_marks = detect_reg_marks(gray)
    warped, warped_gray, ww, wh = warp_page(img, gray, reg_marks)
    cells = compute_cell_positions(ww, wh)

    detector = get_text_detector()

    # Run detection ONCE on the full warped page
    all_detections = detect_all_text_on_page(warped, detector)

    results = []
    for idx, (x, y, cw, ch_val) in enumerate(cells):
        if idx >= len(char_list):
            break
        character = char_list[idx]
        if not character or not character.strip():
            continue

        glyph_img = extract_glyph_from_cell(warped, x, y, cw, ch_val, all_detections)
        if glyph_img is None:
            continue

        cp = ord(character)
        fname = f"U{cp:04X}.png"
        out_path = os.path.join(output_dir, fname)
        glyph_img.save(out_path)
        results.append({"codepoint": cp, "image_path": out_path})

    return results


def process_page_with_status(img_path, char_list, output_dir):
    """Process with per-cell status for preview.
    Runs text detection ONCE on the full page."""
    os.makedirs(output_dir, exist_ok=True)

    img = cv2.imread(img_path)
    if img is None:
        raise FileNotFoundError(f"Cannot open: {img_path}")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    reg_marks = detect_reg_marks(gray)
    warped, warped_gray, ww, wh = warp_page(img, gray, reg_marks)
    cells = compute_cell_positions(ww, wh)

    detector = get_text_detector()

    # Run detection ONCE on the full warped page
    all_detections = detect_all_text_on_page(warped, detector)

    glyphs = []
    status = []

    for idx, (x, y, cw, ch_val) in enumerate(cells):
        if idx >= len(char_list):
            break
        character = char_list[idx]
        if not character or not character.strip():
            status.append({"idx": idx, "character": character or "",
                          "detected": False, "thumbnail_path": None})
            continue

        glyph_img = extract_glyph_from_cell(warped, x, y, cw, ch_val, all_detections)

        if glyph_img is None:
            status.append({"idx": idx, "character": character,
                          "detected": False, "thumbnail_path": None})
        else:
            cp = ord(character)
            fname = f"U{cp:04X}.png"
            out_path = os.path.join(output_dir, fname)
            glyph_img.save(out_path)

            thumb_name = f"U{cp:04X}_thumb.png"
            thumb_path = os.path.join(output_dir, thumb_name)
            thumb = glyph_img.resize((PREVIEW_THUMB_SIZE, PREVIEW_THUMB_SIZE))
            thumb.save(thumb_path)

            glyphs.append({"codepoint": cp, "image_path": out_path})
            status.append({"idx": idx, "character": character,
                          "detected": True, "thumbnail_path": thumb_path})

    return glyphs, status


def generate_preview_image(status_list, output_path, cols=COLS, thumb_size=PREVIEW_THUMB_SIZE):
    """Generate a preview image showing recognition status."""
    if not status_list:
        return None

    total = len(status_list)
    rows = math.ceil(total / cols)
    pad, label_h = 4, 20
    cell_w = thumb_size + pad * 2
    cell_h = thumb_size + label_h + pad * 2

    img_w = cols * cell_w + pad
    img_h = rows * cell_h + pad
    canvas = Image.new("RGB", (img_w, img_h), (40, 40, 55))
    draw = None

    try:
        from PIL import ImageDraw, ImageFont
        draw = ImageDraw.Draw(canvas)
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 10)
        except Exception:
            try:
                font = ImageFont.truetype("arial.ttf", 11)
            except Exception:
                font = ImageFont.load_default()
    except ImportError:
        pass

    for i, st in enumerate(status_list):
        row, col = divmod(i, cols)
        cx = pad + col * cell_w
        cy = pad + row * cell_h

        bg_color = (50, 65, 50) if st["detected"] else (55, 40, 40)
        border_color = (76, 175, 80) if st["detected"] else (200, 80, 80)
        if draw:
            draw.rectangle([cx, cy, cx + cell_w - 1, cy + cell_h - 1],
                          fill=bg_color, outline=border_color, width=2)
            ch = st["character"]
            draw.text((cx + pad, cy + pad), ch if ch else "?",
                     fill=(200, 200, 220), font=font)

        thumb_y = cy + label_h + pad
        if st["detected"] and st["thumbnail_path"] and os.path.isfile(st["thumbnail_path"]):
            try:
                thumb = Image.open(st["thumbnail_path"])
                canvas.paste(thumb, (cx + pad, thumb_y))
            except Exception:
                pass
        else:
            if draw:
                tx, ty = cx + pad, thumb_y
                draw.rectangle([tx, ty, tx + thumb_size - 1, ty + thumb_size - 1],
                              fill=(30, 30, 40), outline=(60, 60, 70))
                draw.text((tx + 6, ty + thumb_size // 3), "empty",
                         fill=(120, 120, 130), font=font)

    canvas.save(output_path)
    return output_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2:
        res = process_page(sys.argv[1], list("ABCDEFGHIJ"), "test_glyphs_v2")
        print(f"Extracted {len(res)} glyphs")

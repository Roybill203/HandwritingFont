"""
glyph_to_svg.py — Convert glyph PNG to SVG outline using OpenCV contour tracing.

FontForge imports SVG outlines. The SVG viewBox is mapped to the em-square.
Coordinates must be within the em-square (0..em_size) for proper import.
"""
import cv2
import numpy as np
import os


def png_to_svg(png_path, svg_path, em_size=1000):
    """Read a glyph PNG, trace contours, write SVG positioned in em-square."""
    img = cv2.imread(png_path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        # Unicode path fallback: use PIL for files with CJK names
        try:
            from PIL import Image
            pil_img = Image.open(png_path).convert('L')
            img = np.array(pil_img)
        except Exception:
            return False
    if img is None:
        return False
    h, w = img.shape
    if h <= 0 or w <= 0:
        return False

    # NO flip — keep image in native Y-down orientation.
    # FontForge handles SVG→font Y-axis conversion during importOutlines().

    # Binary: black pixels = foreground
    _, bw = cv2.threshold(img, 128, 255, cv2.THRESH_BINARY_INV)
    # No morphological close — preserves thin stroke tips

    contours, _ = cv2.findContours(
        bw, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)

    # Collect all valid contour points to find glyph bounding box
    valid_pts = []
    valid_contours = []
    for i, cnt in enumerate(contours):
        pts = cnt.reshape(-1, 2)
        if len(pts) < 3:
            continue
        if cv2.contourArea(cnt) < 3:
            continue
        # Simplify gently: epsilon = 0.25% of perimeter, preserve stroke tips
        perimeter = cv2.arcLength(cnt, True)
        epsilon = max(1.0, perimeter * 0.0025)
        cnt_simple = cv2.approxPolyDP(cnt, epsilon, True)
        pts = cnt_simple.reshape(-1, 2)
        # Cap at 500 points — still safe for FontForge/libxml2
        if len(pts) > 500:
            epsilon2 = max(1.0, perimeter * 0.005)
            cnt_simple = cv2.approxPolyDP(cnt, epsilon2, True)
            pts = cnt_simple.reshape(-1, 2)
        if len(pts) < 3:
            continue
        valid_contours.append(pts)
        valid_pts.append(pts)

    if not valid_pts:
        return False

    all_pts = np.vstack(valid_pts)
    x_min, y_min = all_pts[:, 0].min(), all_pts[:, 1].min()
    x_max, y_max = all_pts[:, 0].max(), all_pts[:, 1].max()
    glyph_w = x_max - x_min
    glyph_h = y_max - y_min

    if glyph_w <= 0 or glyph_h <= 0:
        return False

    # Scale to fit within em-square, preserving aspect ratio
    # Center horizontally, place bottom at ~20% of em (above baseline)
    margin_ratio = 0.05
    usable = em_size * (1 - 2 * margin_ratio)
    scale = usable / max(glyph_w, glyph_h)

    offset_x = em_size * margin_ratio + (usable - glyph_w * scale) / 2
    offset_y = em_size * margin_ratio + (usable - glyph_h * scale) / 2

    svg_lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {em_size} {em_size}">',
    ]

    for pts in valid_contours:
        d_parts = []
        x0 = (pts[0][0] - x_min) * scale + offset_x
        y0 = (pts[0][1] - y_min) * scale + offset_y
        d_parts.append(f"M {x0:.1f} {y0:.1f}")
        for pt in pts[1:]:
            x = (pt[0] - x_min) * scale + offset_x
            y = (pt[1] - y_min) * scale + offset_y
            d_parts.append(f"L {x:.1f} {y:.1f}")
        d_parts.append("Z")
        svg_lines.append(f'  <path d="{" ".join(d_parts)}" fill-rule="evenodd"/>')

    svg_lines.append('</svg>')

    with open(svg_path, "w", encoding="utf-8") as f:
        f.write("\n".join(svg_lines))
    return True


def convert_all_glyphs(glyphs_dir, out_dir=None):
    """Convert all glyph PNGs to SVG (skip thumbnails and preview images)."""
    if out_dir is None:
        out_dir = glyphs_dir
    os.makedirs(out_dir, exist_ok=True)
    results = []
    for fname in os.listdir(glyphs_dir):
        if not fname.lower().endswith(".png"):
            continue
        if "_thumb" in fname or fname == "preview.png":
            continue
        png_path = os.path.join(glyphs_dir, fname)
        svg_path = os.path.join(out_dir, fname.replace(".png", ".svg"))
        ok = png_to_svg(png_path, svg_path)
        results.append((png_path, svg_path, ok))
    return results

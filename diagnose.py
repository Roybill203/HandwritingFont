"""
diagnose.py — Quick diagnostic for PaddleOCR glyph extraction
Now uses full-page detection (one PaddleOCR call) + per-cell assignment.
Usage: python diagnose.py <image_path>
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2, numpy as np
from PIL import Image

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "diagnose_output")
os.makedirs(OUT, exist_ok=True)

img_path = sys.argv[1] if len(sys.argv) > 1 else "test_images/blank_grid.jpg"
print(f"[1] Loading: {img_path}")
img = cv2.imread(img_path)
gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
print(f"    Size: {img.shape}")

from image_processor import (
    detect_reg_marks, warp_page, compute_cell_positions,
    get_text_detector, detect_all_text_on_page, extract_glyph_from_cell
)

# Step 1: Warp
reg_marks = detect_reg_marks(gray)
print(f"[2] Registration marks: {'found' if reg_marks else 'NOT found (using border fallback)'}")
warped, warped_gray, ww, wh = warp_page(img, gray, reg_marks)
print(f"    Warped: {warped.shape}")
cv2.imwrite(os.path.join(OUT, "d01_warped.jpg"), warped)

# Step 2: Compute cells
cells = compute_cell_positions(ww, wh)
print(f"[3] Cells: {len(cells)} total")

# Draw cell grid
grid_img = warped.copy()
for idx, (x, y, cw, ch) in enumerate(cells):
    color = (0, 255, 0) if idx < 5 else (0, 150, 200)
    cv2.rectangle(grid_img, (x, y), (x+cw, y+ch), color, 1)
    if idx < 10:
        cv2.putText(grid_img, str(idx), (x+2, y+12), cv2.FONT_HERSHEY_SIMPLEX, 0.3, color, 1)
cv2.imwrite(os.path.join(OUT, "d02_cells.jpg"), grid_img)

# Step 3: Run PaddleOCR ONCE on full page
detector = get_text_detector()
print("[4] Running PaddleOCR on full page (one call)...")
all_detections = detect_all_text_on_page(warped, detector)
print(f"    Total text regions detected: {len(all_detections)}")
if all_detections:
    # Show first few polygon bounds to check coordinate space
    for i, (poly, score) in enumerate(all_detections[:5]):
        pts = np.array(poly, dtype=np.float32).reshape((-1, 2))
        pmin, pmax = pts.min(axis=0), pts.max(axis=0)
        print(f"    det[{i}]: score={score:.3f}, bounds=({pmin[0]:.0f},{pmin[1]:.0f})-({pmax[0]:.0f},{pmax[1]:.0f}), size={pmax[0]-pmin[0]:.0f}x{pmax[1]-pmin[1]:.0f}")

# Draw all detections on page
det_page = warped.copy()
for poly, score in all_detections:
    pts = np.array(poly, dtype=np.int32).reshape((-1, 1, 2))
    cv2.drawContours(det_page, [pts], -1, (0, 0, 255), 1)
cv2.imwrite(os.path.join(OUT, "d03_all_detections.jpg"), det_page)

# Step 4: Test per-cell extraction
print(f"[5] Extracting cells (stops after 5 consecutive blanks)...")
consecutive_empty = 0
for idx in range(len(cells)):
    x, y, cw, ch = cells[idx]
    prefix = f"d04_cell{idx:03d}"

    glyph_img = extract_glyph_from_cell(warped, x, y, cw, ch, all_detections)

    # Full cell crop for visualization
    crop = warped[y:y+ch, x:x+cw]
    cv2.imwrite(os.path.join(OUT, f"{prefix}_crop.jpg"), crop)

    # Visualize PaddleOCR assignment + square crop region
    inset_px = int(min(cw, ch) * 0.10)
    inner_x0, inner_y0 = x + inset_px, y + inset_px
    inner_x1, inner_y1 = x + cw - inset_px, y + ch - inset_px

    cell_det_img = crop.copy()
    # Green = inner assignment zone
    cv2.rectangle(cell_det_img, (inset_px, inset_px),
                  (cw - inset_px, ch - inset_px), (0, 255, 0), 1)

    cell_polys = []
    for poly, _score in all_detections:
        pts = np.array(poly, dtype=np.float32).reshape((-1, 2))
        cx_pt, cy_pt = pts.mean(axis=0)
        if inner_x0 <= cx_pt <= inner_x1 and inner_y0 <= cy_pt <= inner_y1:
            cell_polys.append(pts)
            # Red = PaddleOCR polygon (shifted to cell-local)
            pts_local = pts.copy()
            pts_local[:, 0] -= x
            pts_local[:, 1] -= y
            cv2.polylines(cell_det_img, [pts_local.astype(np.int32)], True, (0, 0, 255), 1)

    # Cyan = padded square crop region (actual extraction area)
    if cell_polys:
        all_pts = np.vstack(cell_polys)
        px_min, py_min = all_pts.min(axis=0)
        px_max, py_max = all_pts.max(axis=0)
        bbox_w, bbox_h = px_max - px_min, py_max - py_min
        bbox_cx, bbox_cy = (px_min + px_max) / 2, (py_min + py_max) / 2
        margin = max(bbox_w, bbox_h) * 0.05
        half = max(bbox_w, bbox_h) / 2 + margin
        print(f"    Cell {idx}: bbox_w={bbox_w:.0f} bbox_h={bbox_h:.0f} "
              f"center=({bbox_cx:.0f},{bbox_cy:.0f}) half={half:.0f} "
              f"cell=({x},{y}) {cw}x{ch}")
        cx0 = max(0, int(bbox_cx - half)) - x
        cy0 = max(0, int(bbox_cy - half)) - y
        cx1 = min(ww, int(bbox_cx + half)) - x
        cy1 = min(wh, int(bbox_cy + half)) - y
        cv2.rectangle(cell_det_img, (cx0, cy0), (cx1, cy1), (255, 255, 0), 1)

    cv2.imwrite(os.path.join(OUT, f"{prefix}_detection.jpg"), cell_det_img)

    if glyph_img is not None:
        glyph_img.save(os.path.join(OUT, f"{prefix}_glyph.png"))
        print(f"    Cell {idx}: {len(cell_polys)} polygons assigned, glyph saved")
        consecutive_empty = 0
    else:
        print(f"    Cell {idx}: {len(cell_polys)} polygons assigned, NO glyph")
        consecutive_empty += 1
        if consecutive_empty >= 5:
            print(f"    ── {consecutive_empty} consecutive empty cells, stopping. (processed {idx+1}/{len(cells)} cells)")
            break

print(f"\n[6] Done. Check {OUT}/")
print("    Green = cell inner zone (polygon assignment gate)")
print("    Red   = PaddleOCR text polygon")
print("    Cyan  = square crop region (actual extraction area)")

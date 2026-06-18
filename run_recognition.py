"""
run_recognition.py — Standalone recognition worker (runs in paddleocr venv)

Usage:
  python run_recognition.py <image_path> <charset> <output_dir> [--engine paddleocr|opencv]

Called by recognize.bat or main.py as a subprocess.
Outputs JSON to stdout: {"glyphs": [...], "status": [...], "preview": "..."}
"""
import sys, os, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    if len(sys.argv) < 4:
        print(json.dumps({"error": "Usage: run_recognition.py <image> <charset> <out_dir> [--engine paddleocr|opencv]"}))
        sys.exit(1)

    img_path   = sys.argv[1]
    charset    = sys.argv[2]
    out_dir    = sys.argv[3]
    engine     = "paddleocr"

    for i, a in enumerate(sys.argv):
        if a == "--engine" and i + 1 < len(sys.argv):
            engine = sys.argv[i + 1]

    if not os.path.isfile(img_path):
        print(json.dumps({"error": f"Image not found: {img_path}"}))
        sys.exit(1)

    chars = [c for c in charset if c.strip() and c != "\n"]
    if not chars:
        print(json.dumps({"error": "Charset is empty"}))
        sys.exit(1)

    os.makedirs(out_dir, exist_ok=True)

    from image_processor import (
        process_page_with_status, CHARS_PER_PAGE,
        generate_preview_image, COLS, ROWS)

    glyphs, status = process_page_with_status(img_path, chars, out_dir)

    preview_path = os.path.join(out_dir, "preview.png")
    generate_preview_image(status, preview_path, cols=COLS)

    detected = sum(1 for s in status if s["detected"])
    missed = [(s["idx"], s["character"]) for s in status if not s.get("detected")]

    # Log to stderr for debug visibility
    print(f"  detected={detected}/{len(status)}", file=sys.stderr)
    if missed:
        missed_str = " ".join(f"{c}(#{i})" for i, c in missed[:20])
        extra = f" ...+{len(missed)-20}" if len(missed) > 20 else ""
        print(f"  missed: {missed_str}{extra}", file=sys.stderr)

    result = {
        "total_cells": len(status),
        "detected": detected,
        "glyphs": glyphs,
        "preview": preview_path,
        "status": status,
    }

    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()

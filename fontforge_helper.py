"""
fontforge_helper.py
由主程序通过 ffpython.exe 调用，负责将字形图像合并为 TTF 字体

用法: ffpython.exe fontforge_helper.py <config_json_path>

config.json 中每个 glyph 应有: codepoint(int), image_path(str)
优先使用同目录下的 .svg 文件；没有 SVG 则尝试导入 PNG。
"""
import sys, json, os, tempfile, shutil

def main():
    if len(sys.argv) < 2:
        print("Usage: fontforge_helper.py <config.json>", file=sys.stderr)
        sys.exit(1)

    config_path = sys.argv[1]
    with open(config_path, "r", encoding="utf-8-sig") as f:
        config = json.load(f)

    try:
        import fontforge
    except ImportError:
        print("ERROR: fontforge module not available", file=sys.stderr)
        sys.exit(2)

    font_name   = config.get("font_name", "HandwritingFont")
    output_ttf  = config.get("output_ttf", "output.ttf")
    glyphs      = config.get("glyphs", [])
    em_size     = config.get("em_size", 1000)
    ascent      = config.get("ascent", 800)
    descent     = config.get("descent", 200)

    font = fontforge.font()
    font.fontname   = font_name
    font.familyname = font_name
    font.fullname   = font_name
    font.encoding   = "UnicodeFull"
    font.em         = em_size
    font.ascent     = ascent
    font.descent    = descent

    success_count = 0
    skip_count    = 0
    for glyph_info in glyphs:
        codepoint  = glyph_info["codepoint"]
        png_path   = glyph_info.get("image_path", "")

        # Prefer SVG
        svg_path = png_path.replace(".png", ".svg") if png_path.endswith(".png") else ""

        import_path = None
        if svg_path and os.path.isfile(svg_path):
            import_path = svg_path
        elif os.path.isfile(png_path):
            import_path = png_path
        else:
            print(f"SKIP U+{codepoint:04X}: no file found ({png_path})", file=sys.stderr)
            skip_count += 1
            continue

        try:
            char = chr(codepoint)
            glyph = font.createChar(codepoint, char)
            # Work around FontForge/libxml2 CJK path bug: copy to ASCII temp path
            if any(ord(c) > 127 for c in import_path):
                tmp = os.path.join(tempfile.gettempdir(), f"_ff_{codepoint:04X}.svg")
                shutil.copy2(import_path, tmp)
                glyph.importOutlines(tmp)
                os.unlink(tmp)
            else:
                glyph.importOutlines(import_path)
            glyph.correctDirection()
            glyph.width = em_size
            success_count += 1
        except Exception as e:
            print(f"FAIL U+{codepoint:04X} ({char}): {e}", file=sys.stderr)
            skip_count += 1

    font.generate(output_ttf)
    print(f"TTF: {output_ttf}  glyphs={success_count}  skipped={skip_count}", flush=True)


if __name__ == "__main__":
    main()

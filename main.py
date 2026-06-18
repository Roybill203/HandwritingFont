r"""
main.py - Handwriting Font Tool
Main UI: Project -> Charset -> PDF -> Upload -> Export TTF
Run: C:\Python314\python.exe main.py
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext
import os, json, threading, subprocess, sys, shutil, datetime, traceback

# 预加载字符集模块（延迟导入避免启动慢）
_charsets_loaded = False
def _ensure_charsets():
    global _charsets_loaded
    if not _charsets_loaded:
        sys.path.insert(0, APP_DIR)
        _charsets_loaded = True

# Python 解释器: 优先 PaddleOCR venv (含 PaddlePaddle), 回退系统 Python
PYTHON_EXE = sys.executable
for _cand in [
    os.environ.get("PADDLEOCR_PYTHON", ""),
    os.path.join(os.path.expanduser("~"),
                 ".workbuddy/binaries/python/envs/paddleocr/Scripts/python.exe"),
]:
    if _cand and os.path.isfile(_cand):
        PYTHON_EXE = _cand
        break

# ── 路径常量 ─────────────────────────────────────────────────────────
APP_DIR         = os.path.dirname(os.path.abspath(__file__))
PROJECTS_ROOT   = os.path.join(APP_DIR, "projects")
HELPER_SCRIPT   = os.path.join(APP_DIR, "fontforge_helper.py")

# FontForge: try env var, then PATH search, then common install locations
def _find_ffpython():
    fg = os.environ.get("FFPYTHON_PATH", "")
    if fg and os.path.isfile(fg):
        return fg
    for candidate in [
        r"D:\FontForgeBuilds\bin\ffpython.exe",
        r"C:\Program Files (x86)\FontForgeBuilds\bin\ffpython.exe",
        r"/usr/bin/ffpython",
        r"/usr/local/bin/ffpython",
    ]:
        if os.path.isfile(candidate):
            return candidate
    # Fallback: search PATH
    import shutil as _shutil
    found = _shutil.which("ffpython") or _shutil.which("ffpython.exe")
    if found:
        return found
    return None

FFPYTHON = _find_ffpython()

# ── 颜色主题 ─────────────────────────────────────────────────────────
BG_DARK         = "#1E1E2E"
BG_MID          = "#2A2A3C"
BG_CARD         = "#313147"
ACCENT          = "#7C6AF7"
ACCENT_HOVER    = "#9580FF"
TEXT_MAIN       = "#E2E2F0"
TEXT_DIM        = "#888AAA"
TEXT_SUCCESS    = "#4CAF50"
TEXT_WARN       = "#FF9800"
TEXT_ERROR      = "#F44336"
BORDER          = "#3D3D55"

FONT_TITLE      = ("Microsoft YaHei UI", 16, "bold")
FONT_BODY       = ("Microsoft YaHei UI", 10)
FONT_SMALL      = ("Microsoft YaHei UI", 9)
FONT_MONO       = ("Consolas", 9)


# ════════════════════════════════════════════════════════════════════
#  项目管理
# ════════════════════════════════════════════════════════════════════
class Project:
    def __init__(self, name):
        self.name       = name
        self.path       = os.path.join(PROJECTS_ROOT, name)
        self.config_f   = os.path.join(self.path, "project.json")
        self.glyphs_dir = os.path.join(self.path, "glyphs")
        self.pdf_dir    = os.path.join(self.path, "pdfs")
        self.output_dir = os.path.join(self.path, "output")
        self._ensure_dirs()

    def _ensure_dirs(self):
        for d in [self.path, self.glyphs_dir, self.pdf_dir, self.output_dir]:
            os.makedirs(d, exist_ok=True)

    def load_config(self):
        if os.path.isfile(self.config_f):
            with open(self.config_f, "r", encoding="utf-8") as f:
                return json.load(f)
        return {
            "font_name": self.name,
            "encoding": "unicode",
            "charset": "",
            "sample_font": "",
            "em_size": 2048,
            "created": datetime.datetime.now().isoformat()
        }

    def save_config(self, cfg):
        with open(self.config_f, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)

    @staticmethod
    def list_all():
        if not os.path.isdir(PROJECTS_ROOT):
            return []
        return sorted([d for d in os.listdir(PROJECTS_ROOT)
                       if os.path.isdir(os.path.join(PROJECTS_ROOT, d))])


# ════════════════════════════════════════════════════════════════════
#  自定义控件
# ════════════════════════════════════════════════════════════════════
class StyledButton(tk.Frame):
    """Styled button with hover effect (Frame + Label, no Canvas issues)"""
    def __init__(self, master, text, command=None, color=ACCENT,
                 hover_color=ACCENT_HOVER, fg=TEXT_MAIN,
                 width=120, height=34, **kw):
        super().__init__(master, bg=BG_DARK, bd=0, padx=1, pady=1)
        self._cmd = command
        self._lbl = tk.Label(self, text=text, bg=color, fg=fg,
                             font=FONT_BODY, width=max(1, width // 8),
                             height=max(1, height // 18), cursor="hand2",
                             padx=8, pady=2)
        self._lbl.pack(fill="both", expand=True)
        self._lbl.bind("<Enter>",    lambda e: self._lbl.config(bg=hover_color))
        self._lbl.bind("<Leave>",    lambda e: self._lbl.config(bg=color))
        self._lbl.bind("<Button-1>", lambda e: self._click())

    def _click(self):
        if self._cmd:
            self._cmd()

    def config_text(self, text):
        self._lbl.config(text=text)


class SectionLabel(tk.Label):
    def __init__(self, master, text, **kw):
        super().__init__(master, text=text, bg=BG_DARK, fg=TEXT_DIM,
                         font=FONT_SMALL, **kw)


class Card(tk.Frame):
    def __init__(self, master, **kw):
        super().__init__(master, bg=BG_CARD, bd=0,
                         highlightbackground=BORDER, highlightthickness=1, **kw)


class LogBox(scrolledtext.ScrolledText):
    def __init__(self, master, **kw):
        super().__init__(master, bg=BG_MID, fg=TEXT_MAIN,
                         font=FONT_MONO, wrap=tk.WORD,
                         state="disabled", relief="flat",
                         insertbackground=TEXT_MAIN, **kw)
        self.tag_configure("info",    foreground=TEXT_MAIN)
        self.tag_configure("success", foreground=TEXT_SUCCESS)
        self.tag_configure("warn",    foreground=TEXT_WARN)
        self.tag_configure("error",   foreground=TEXT_ERROR)

    def log(self, msg, level="info"):
        self.configure(state="normal")
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.insert("end", f"[{ts}] {msg}\n", level)
        self.see("end")
        self.configure(state="disabled")


# ════════════════════════════════════════════════════════════════════
#  主应用
# ════════════════════════════════════════════════════════════════════
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("✍ 手写字体制作工具")
        self.configure(bg=BG_DARK)
        self.geometry("1000x700")
        self.minsize(900, 600)
        self.resizable(True, True)

        os.makedirs(PROJECTS_ROOT, exist_ok=True)

        self.current_project = None   # type: Project | None
        self.current_cfg = {}
        self._missed_chars = []          # for re-print missed chars PDF
        self._flagged_cells = set()      # manually flagged cells (indices)
        self._preview_meta = None        # (status_list, cols, thumb_size) for click calc
        self._all_status = []            # last recognition status

        self._build_layout()
        self._refresh_project_list()

        # 检查依赖
        self.after(200, self._check_deps)

    # ── 布局 ─────────────────────────────────────────────────────────
    def _build_layout(self):
        # 左侧面板：项目列表
        left = tk.Frame(self, bg=BG_MID, width=220)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        tk.Label(left, text="✍ 手写字体工具", bg=BG_MID, fg=TEXT_MAIN,
                 font=FONT_TITLE).pack(pady=(16, 4), padx=12, anchor="w")
        tk.Label(left, text="项目列表", bg=BG_MID, fg=TEXT_DIM,
                 font=FONT_SMALL).pack(padx=12, anchor="w")

        self.proj_listbox = tk.Listbox(left, bg=BG_MID, fg=TEXT_MAIN,
                                       selectbackground=ACCENT,
                                       selectforeground="white",
                                       font=FONT_BODY, relief="flat",
                                       borderwidth=0, activestyle="none")
        self.proj_listbox.pack(fill="both", expand=True, padx=8, pady=4)
        self.proj_listbox.bind("<<ListboxSelect>>", self._on_proj_select)

        btn_frame = tk.Frame(left, bg=BG_MID)
        btn_frame.pack(fill="x", padx=8, pady=(0, 10))
        StyledButton(btn_frame, "＋ 新建项目", command=self._new_project,
                     width=96, height=30).pack(side="left", padx=2)
        StyledButton(btn_frame, "🗑 删除",  command=self._delete_project,
                     color="#5A2D2D", hover_color="#7A3D3D",
                     width=70, height=30).pack(side="left", padx=2)

        # 右侧主内容区
        right = tk.Frame(self, bg=BG_DARK)
        right.pack(side="right", fill="both", expand=True)

        # 选项卡
        self.nb = ttk.Notebook(right)
        self._style_notebook()
        self.nb.pack(fill="both", expand=True, padx=8, pady=8)

        self._build_tab_config()
        self._build_tab_pdf()
        self._build_tab_upload()
        self._build_tab_export()

        # 日志区
        log_frame = tk.Frame(right, bg=BG_DARK)
        log_frame.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(log_frame, text="📋 运行日志", bg=BG_DARK, fg=TEXT_DIM,
                 font=FONT_SMALL).pack(anchor="w")
        self.log_box = LogBox(log_frame, height=7)
        self.log_box.pack(fill="x")

    def _style_notebook(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook",           background=BG_DARK,   borderwidth=0)
        style.configure("TNotebook.Tab",       background=BG_MID,    foreground=TEXT_DIM,
                         padding=[14, 6],      font=FONT_BODY)
        style.map("TNotebook.Tab",
                  background=[("selected", BG_CARD)],
                  foreground=[("selected", TEXT_MAIN)])

    # ── 配置选项卡 ────────────────────────────────────────────────────
    def _build_tab_config(self):
        tab = tk.Frame(self.nb, bg=BG_DARK)
        self.nb.add(tab, text="⚙ 项目配置")

        card = Card(tab)
        card.pack(fill="both", expand=True, padx=10, pady=10)

        grid = tk.Frame(card, bg=BG_CARD)
        grid.pack(fill="both", expand=True, padx=16, pady=16)
        grid.columnconfigure(1, weight=1)

        def row(r, label, widget_factory):
            tk.Label(grid, text=label, bg=BG_CARD, fg=TEXT_DIM, font=FONT_BODY,
                     anchor="w").grid(row=r, column=0, sticky="w", pady=6, padx=(0,12))
            w = widget_factory()
            w.grid(row=r, column=1, sticky="ew", pady=6)
            return w

        self.cfg_font_name = row(0, "字体名称：", lambda: tk.Entry(
            grid, bg=BG_MID, fg=TEXT_MAIN, insertbackground=TEXT_MAIN,
            font=FONT_BODY, relief="flat", bd=4))

        # 编码选择
        enc_frame = tk.Frame(grid, bg=BG_CARD)
        self.cfg_encoding = ttk.Combobox(enc_frame, values=["unicode", "Big5", "GB2312", "ASCII"],
                                          font=FONT_BODY, state="readonly", width=18)
        self.cfg_encoding.set("unicode")
        self.cfg_encoding.pack(side="left")
        tk.Label(enc_frame, text="（影响导出编码映射）", bg=BG_CARD,
                 fg=TEXT_DIM, font=FONT_SMALL).pack(side="left", padx=8)
        enc_frame.grid(row=1, column=1, sticky="w", pady=6)
        tk.Label(grid, text="字符编码：", bg=BG_CARD, fg=TEXT_DIM, font=FONT_BODY,
                 anchor="w").grid(row=1, column=0, sticky="w", pady=6, padx=(0,12))

        # 字符集输入（大文本框）
        tk.Label(grid, text="字符集：", bg=BG_CARD, fg=TEXT_DIM, font=FONT_BODY,
                 anchor="nw").grid(row=2, column=0, sticky="nw", pady=6, padx=(0,12))
        cs_frame = tk.Frame(grid, bg=BG_CARD)
        cs_frame.grid(row=2, column=1, sticky="ew", pady=6)
        cs_frame.columnconfigure(0, weight=1)
        self.cfg_charset = tk.Text(cs_frame, bg=BG_MID, fg=TEXT_MAIN,
                                    insertbackground=TEXT_MAIN,
                                    font=FONT_BODY, height=5, relief="flat", bd=4,
                                    wrap="char")
        self.cfg_charset.grid(row=0, column=0, sticky="ew")
        # 快捷字符集按钮
        btn_row = tk.Frame(cs_frame, bg=BG_CARD)
        btn_row.grid(row=1, column=0, sticky="w", pady=4)
        _ensure_charsets()
        from charsets import get_charset
        presets = [
            ("ASCII 可打印",  get_charset("ascii")),
            ("大写字母",      get_charset("uppercase")),
            ("小写字母",      get_charset("lowercase")),
            ("数字",          get_charset("digits")),
            ("常用标点",      get_charset("punctuation_zh")),
            ("常用汉字3500",  get_charset("3500")),
        ]
        for label, chars in presets:
            StyledButton(btn_row, label, width=90, height=26,
                         command=lambda c=chars: self._set_charset(c)
                         ).pack(side="left", padx=2)
        StyledButton(btn_row, "📁 导入TXT", width=86, height=26,
                     color=BG_MID, hover_color=ACCENT,
                     command=self._import_txt_charset
                     ).pack(side="left", padx=2)

        # 示例字体路径（可选）
        tk.Label(grid, text="示例字体(可选)：", bg=BG_CARD, fg=TEXT_DIM, font=FONT_BODY,
                 anchor="w").grid(row=3, column=0, sticky="w", pady=6, padx=(0,12))
        sf_frame = tk.Frame(grid, bg=BG_CARD)
        sf_frame.grid(row=3, column=1, sticky="ew", pady=6)
        sf_frame.columnconfigure(0, weight=1)
        self.cfg_sample_font = tk.Entry(sf_frame, bg=BG_MID, fg=TEXT_MAIN,
                                         insertbackground=TEXT_MAIN,
                                         font=FONT_BODY, relief="flat", bd=4)
        self.cfg_sample_font.grid(row=0, column=0, sticky="ew")
        StyledButton(sf_frame, "浏览…", width=60, height=26,
                     command=self._browse_sample_font).grid(row=0, column=1, padx=(4,0))

        # 保存按钮
        StyledButton(grid, "💾 保存配置", command=self._save_config,
                     width=120, height=32).grid(row=4, column=1, sticky="e", pady=12)

    # ── PDF 生成选项卡 ─────────────────────────────────────────────────
    def _build_tab_pdf(self):
        tab = tk.Frame(self.nb, bg=BG_DARK)
        self.nb.add(tab, text="📄 生成PDF")

        card = Card(tab)
        card.pack(fill="both", expand=True, padx=10, pady=10)
        inner = tk.Frame(card, bg=BG_CARD)
        inner.pack(fill="both", expand=True, padx=16, pady=16)

        tk.Label(inner, text="生成可打印的手写练习 PDF", bg=BG_CARD,
                 fg=TEXT_MAIN, font=("Microsoft YaHei UI", 12, "bold")).pack(anchor="w", pady=(0,8))

        info = tk.Frame(inner, bg=BG_CARD)
        info.pack(fill="x", pady=4)
        self.pdf_info_label = tk.Label(info, text="请先选择并配置项目",
                                        bg=BG_CARD, fg=TEXT_DIM, font=FONT_BODY)
        self.pdf_info_label.pack(anchor="w")

        # Layout info (grid is fixed: 7 cols x adjustable rows, 1:1 mapping)
        param_frame = Card(inner)
        param_frame.pack(fill="x", pady=8)
        pf = tk.Frame(param_frame, bg=BG_CARD)
        pf.pack(fill="x", padx=12, pady=10)

        self.pdf_rows_var = tk.IntVar(value=12)

        tk.Label(pf, text="每页行数 (9 x 12 = 108 字/页)：", bg=BG_CARD, fg=TEXT_DIM,
                 font=FONT_SMALL, width=30, anchor="w").grid(row=0, column=0, sticky="w", pady=3)
        sp = tk.Spinbox(pf, from_=8, to=14, textvariable=self.pdf_rows_var,
                        width=4, bg=BG_MID, fg=TEXT_MAIN, font=FONT_BODY,
                        relief="flat", bd=2, buttonbackground=BG_MID)
        sp.grid(row=0, column=1, sticky="w", pady=3)
        tk.Label(pf, text="(固定9列，1示例:1方格，v2高密度版)", bg=BG_CARD,
                 fg=TEXT_DIM, font=FONT_SMALL).grid(row=0, column=2, sticky="w", pady=3, padx=(8,0))

        # 输出选项
        out_frame = tk.Frame(inner, bg=BG_CARD)
        out_frame.pack(fill="x", pady=4)
        tk.Label(out_frame, text="输出目录：", bg=BG_CARD, fg=TEXT_DIM, font=FONT_BODY).pack(side="left")
        self.pdf_out_label = tk.Label(out_frame, text="（自动保存至项目 pdfs 目录）",
                                       bg=BG_CARD, fg=TEXT_DIM, font=FONT_SMALL)
        self.pdf_out_label.pack(side="left", padx=6)

        btn_row = tk.Frame(inner, bg=BG_CARD)
        btn_row.pack(fill="x", pady=8)
        StyledButton(btn_row, "🖨 生成 PDF", command=self._generate_pdf,
                     width=120, height=36).pack(side="left", padx=(0, 8))
        StyledButton(btn_row, "📂 打开目录", command=self._open_pdf_dir,
                     color=BG_MID, hover_color=BG_CARD,
                     width=100, height=36).pack(side="left")

    # ── 上传识别选项卡 ─────────────────────────────────────────────────
    def _build_tab_upload(self):
        tab = tk.Frame(self.nb, bg=BG_DARK)
        self.nb.add(tab, text="📷 上传识别")

        card = Card(tab)
        card.pack(fill="both", expand=True, padx=10, pady=10)
        inner = tk.Frame(card, bg=BG_CARD)
        inner.pack(fill="both", expand=True, padx=16, pady=16)

        tk.Label(inner, text="上传手写页面照片，自动识别字形", bg=BG_CARD,
                 fg=TEXT_MAIN, font=("Microsoft YaHei UI", 12, "bold")).pack(anchor="w", pady=(0,4))
        tk.Label(inner, text="提示：请在光线充足的环境下拍摄，保持页面平整，避免阴影",
                 bg=BG_CARD, fg=TEXT_DIM, font=FONT_SMALL).pack(anchor="w", pady=(0,4))

        # Engine: always PaddleOCR (hidden)
        self.recog_engine_var = tk.StringVar(value="paddleocr")

        # 文件列表
        list_frame = tk.Frame(inner, bg=BG_CARD)
        list_frame.pack(fill="both", expand=True)
        list_frame.columnconfigure(0, weight=1)

        self.upload_listbox = tk.Listbox(list_frame, bg=BG_MID, fg=TEXT_MAIN,
                                          selectbackground=ACCENT, font=FONT_BODY,
                                          relief="flat", borderwidth=0)
        self.upload_listbox.pack(fill="both", expand=True, pady=(0,8))

        btn_row = tk.Frame(inner, bg=BG_CARD)
        btn_row.pack(fill="x")
        StyledButton(btn_row, "➕ 添加图片", command=self._add_upload_images,
                     width=110, height=32).pack(side="left", padx=(0, 6))
        StyledButton(btn_row, "✕ 移除选中", command=self._remove_upload_image,
                     color="#5A2D2D", hover_color="#7A3D3D",
                     width=100, height=32).pack(side="left", padx=(0, 6))
        StyledButton(btn_row, "🔍 开始识别", command=self._run_recognition,
                     width=110, height=32).pack(side="left", padx=(0, 6))
        StyledButton(btn_row, "📝 追加重写", command=self._run_rewrite,
                     color="#2D5A3D", hover_color="#3D7A4D",
                     width=100, height=32).pack(side="left", padx=(0, 6))

        # 识别结果预览
        result_card = Card(inner)
        result_card.pack(fill="x", pady=(10, 0))
        self.recog_result_label = tk.Label(result_card, text="等待识别...",
                                            bg=BG_CARD, fg=TEXT_DIM, font=FONT_BODY,
                                            padx=12, pady=8, anchor="w")
        self.recog_result_label.pack(fill="x")

        # Buttons under result
        action_row = tk.Frame(result_card, bg=BG_CARD)
        action_row.pack(fill="x", padx=8, pady=(0, 8))
        self._missed_pdf_btn = tk.Button(action_row, text="生成遗漏字重写PDF",
                                          command=self._generate_missed_pdf,
                                          font=FONT_SMALL, state="disabled")
        self._missed_pdf_btn.pack(side="left")

        # Preview page navigation
        nav_row = tk.Frame(result_card, bg=BG_CARD)
        nav_row.pack(fill="x", padx=8, pady=(0, 4))
        self._preview_page_label = tk.Label(nav_row, text="", bg=BG_CARD, fg=TEXT_DIM, font=FONT_SMALL)
        self._preview_page_label.pack(side="left", padx=(0, 8))
        self._prev_page_btn = tk.Button(nav_row, text="◀ 上一页", command=self._prev_preview_page,
                                         font=FONT_SMALL, state="disabled")
        self._prev_page_btn.pack(side="left", padx=(0, 4))
        self._next_page_btn = tk.Button(nav_row, text="下一页 ▶", command=self._next_preview_page,
                                         font=FONT_SMALL, state="disabled")
        self._next_page_btn.pack(side="left")
        self._preview_page = 0
        self._preview_total_pages = 0
        self._preview_page_size = 144  # 12 cols × 12 rows

        # Preview image area (scrollable canvas)
        preview_card = Card(inner)
        preview_card.pack(fill="both", expand=True, pady=(6, 0))
        preview_card.columnconfigure(0, weight=1)
        preview_card.rowconfigure(0, weight=1)

        self.preview_canvas = tk.Canvas(preview_card, bg=BG_MID, highlightthickness=0)
        self.preview_scroll_y = tk.Scrollbar(preview_card, orient="vertical",
                                              command=self.preview_canvas.yview)
        self.preview_scroll_x = tk.Scrollbar(preview_card, orient="horizontal",
                                              command=self.preview_canvas.xview)
        self.preview_canvas.configure(yscrollcommand=self.preview_scroll_y.set,
                                       xscrollcommand=self.preview_scroll_x.set)

        self.preview_canvas.grid(row=0, column=0, sticky="nsew")
        self.preview_scroll_y.grid(row=0, column=1, sticky="ns")
        self.preview_scroll_x.grid(row=1, column=0, sticky="ew")
        self.preview_canvas.bind("<MouseWheel>",
            lambda e: self.preview_canvas.yview_scroll(int(-e.delta / 120), "units"))

        self.preview_photo = None   # keep reference to prevent GC

    # ── 导出 TTF 选项卡 ────────────────────────────────────────────────
    def _build_tab_export(self):
        tab = tk.Frame(self.nb, bg=BG_DARK)
        self.nb.add(tab, text="🔤 导出 TTF")

        card = Card(tab)
        card.pack(fill="both", expand=True, padx=10, pady=10)
        inner = tk.Frame(card, bg=BG_CARD)
        inner.pack(fill="both", expand=True, padx=16, pady=16)

        tk.Label(inner, text="将识别的字形合并为 TTF 字体文件", bg=BG_CARD,
                 fg=TEXT_MAIN, font=("Microsoft YaHei UI", 12, "bold")).pack(anchor="w", pady=(0,8))

        # 字形统计
        stat_card = Card(inner)
        stat_card.pack(fill="x", pady=(0, 10))
        self.export_stat_label = tk.Label(stat_card, text="请先完成识别步骤",
                                           bg=BG_CARD, fg=TEXT_DIM, font=FONT_BODY,
                                           padx=12, pady=10, anchor="w")
        self.export_stat_label.pack(fill="x")
        StyledButton(stat_card, "🔄 刷新统计", command=self._refresh_glyph_stats,
                     width=100, height=28, color=BG_MID, hover_color=BG_CARD
                     ).pack(anchor="e", padx=12, pady=(0, 8))

        # 字体参数
        param_card = Card(inner)
        param_card.pack(fill="x", pady=(0, 10))
        pf = tk.Frame(param_card, bg=BG_CARD)
        pf.pack(fill="x", padx=12, pady=10)

        tk.Label(pf, text="EM 大小（默认2048）：", bg=BG_CARD, fg=TEXT_DIM,
                 font=FONT_SMALL, width=22, anchor="w").grid(row=0, column=0, sticky="w", pady=3)
        self.export_em = tk.Entry(pf, bg=BG_MID, fg=TEXT_MAIN, font=FONT_BODY,
                                   relief="flat", bd=4, width=8)
        self.export_em.insert(0, "2048")
        self.export_em.grid(row=0, column=1, sticky="w", pady=3)

        # 输出路径
        out_frame = tk.Frame(inner, bg=BG_CARD)
        out_frame.pack(fill="x", pady=4)
        out_frame.columnconfigure(1, weight=1)
        tk.Label(out_frame, text="输出路径：", bg=BG_CARD, fg=TEXT_DIM,
                 font=FONT_BODY).grid(row=0, column=0, sticky="w")
        self.export_out_entry = tk.Entry(out_frame, bg=BG_MID, fg=TEXT_MAIN,
                                          insertbackground=TEXT_MAIN,
                                          font=FONT_BODY, relief="flat", bd=4)
        self.export_out_entry.grid(row=0, column=1, sticky="ew", padx=(4, 4))
        StyledButton(out_frame, "浏览…", width=60, height=26,
                     command=self._browse_export_path).grid(row=0, column=2)

        # 导出按钮
        btn_row = tk.Frame(inner, bg=BG_CARD)
        btn_row.pack(fill="x", pady=10)
        StyledButton(btn_row, "🚀 导出 TTF", command=self._export_ttf,
                     width=120, height=38).pack(side="left", padx=(0, 8))
        StyledButton(btn_row, "📂 打开输出目录", command=self._open_output_dir,
                     color=BG_MID, hover_color=BG_CARD,
                     width=130, height=38).pack(side="left")

    # ════════════════════════════════════════════════════════════════
    #  项目操作
    # ════════════════════════════════════════════════════════════════
    def _refresh_project_list(self):
        self.proj_listbox.delete(0, "end")
        for p in Project.list_all():
            self.proj_listbox.insert("end", f"  {p}")

    def _on_proj_select(self, event=None):
        sel = self.proj_listbox.curselection()
        if not sel:
            return
        name = self.proj_listbox.get(sel[0]).strip()
        self.current_project = Project(name)
        self.current_cfg = self.current_project.load_config()
        self._load_config_to_ui()
        self.log_box.log(f"已加载项目：{name}", "info")
        self._refresh_glyph_stats()
        self._update_pdf_info()

    def _new_project(self):
        dlg = tk.Toplevel(self)
        dlg.title("新建项目")
        dlg.configure(bg=BG_DARK)
        dlg.geometry("320x140")
        dlg.resizable(False, False)
        dlg.transient(self)
        dlg.grab_set()

        tk.Label(dlg, text="项目名称：", bg=BG_DARK, fg=TEXT_MAIN,
                 font=FONT_BODY).pack(padx=20, pady=(20, 4), anchor="w")
        entry = tk.Entry(dlg, bg=BG_MID, fg=TEXT_MAIN, font=FONT_BODY,
                          insertbackground=TEXT_MAIN, relief="flat", bd=4)
        entry.pack(fill="x", padx=20)
        entry.focus()

        def do_create():
            name = entry.get().strip()
            if not name:
                return
            if name in Project.list_all():
                messagebox.showwarning("重复", f"项目 '{name}' 已存在", parent=dlg)
                return
            p = Project(name)
            cfg = p.load_config()
            cfg["font_name"] = name
            p.save_config(cfg)
            self._refresh_project_list()
            dlg.destroy()
            self.log_box.log(f"创建项目：{name}", "success")

        entry.bind("<Return>", lambda e: do_create())
        StyledButton(dlg, "创建", command=do_create, width=80, height=28
                     ).pack(anchor="e", padx=20, pady=12)

    def _delete_project(self):
        sel = self.proj_listbox.curselection()
        if not sel:
            return
        name = self.proj_listbox.get(sel[0]).strip()
        if not messagebox.askyesno("确认删除", f"删除项目 '{name}'？此操作不可恢复。"):
            return
        import shutil as sh
        sh.rmtree(os.path.join(PROJECTS_ROOT, name), ignore_errors=True)
        self._refresh_project_list()
        self.current_project = None
        self.log_box.log(f"已删除项目：{name}", "warn")

    # ── 配置 UI 互动 ──────────────────────────────────────────────────
    def _load_config_to_ui(self):
        cfg = self.current_cfg
        self.cfg_font_name.delete(0, "end")
        self.cfg_font_name.insert(0, cfg.get("font_name", ""))
        self.cfg_encoding.set(cfg.get("encoding", "unicode"))
        self.cfg_charset.delete("1.0", "end")
        self.cfg_charset.insert("1.0", cfg.get("charset", ""))
        self.cfg_sample_font.delete(0, "end")
        self.cfg_sample_font.insert(0, cfg.get("sample_font", ""))
        # 更新导出路径占位符
        if self.current_project:
            default_out = os.path.join(self.current_project.output_dir,
                                        cfg.get("font_name", "output") + ".ttf")
            self.export_out_entry.delete(0, "end")
            self.export_out_entry.insert(0, default_out)

    def _save_config(self):
        if not self.current_project:
            messagebox.showwarning("提示", "请先选择或新建项目")
            return
        self.current_cfg["font_name"]    = self.cfg_font_name.get().strip() or self.current_project.name
        self.current_cfg["encoding"]     = self.cfg_encoding.get()
        self.current_cfg["charset"]      = self.cfg_charset.get("1.0", "end").strip()
        self.current_cfg["sample_font"]  = self.cfg_sample_font.get().strip()
        self.current_project.save_config(self.current_cfg)
        self.log_box.log("配置已保存", "success")
        self._update_pdf_info()

    def _set_charset(self, chars):
        self.cfg_charset.delete("1.0", "end")
        self.cfg_charset.insert("1.0", chars)

    def _import_txt_charset(self):
        path = filedialog.askopenfilename(
            title="导入字符集 TXT",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
            # Strip BOM and whitespace-only lines
            content = content.lstrip("\ufeff").strip()
            if not content:
                messagebox.showwarning("提示", "TXT 文件内容为空")
                return
            self._set_charset(content)
            self.log_box.log(f"已导入字符集：{os.path.basename(path)} ({len(content)} 字符)", "success")
        except Exception as e:
            messagebox.showerror("错误", f"读取文件失败：{e}")

    def _browse_sample_font(self):
        path = filedialog.askopenfilename(
            title="选择示例字体",
            filetypes=[("字体文件", "*.ttf *.otf *.ttc"), ("所有文件", "*.*")])
        if path:
            self.cfg_sample_font.delete(0, "end")
            self.cfg_sample_font.insert(0, path)

    # ── PDF 生成 ──────────────────────────────────────────────────────
    def _update_pdf_info(self):
        if not self.current_project:
            return
        charset = self.current_cfg.get("charset", "")
        chars = [c for c in charset if c.strip()]
        rows_per  = self.pdf_rows_var.get()
        import math
        from pdf_generator import COLS
        per_page = rows_per * COLS
        pages = math.ceil(len(chars) / per_page) if chars else 0
        self.pdf_info_label.config(
            text=f"字符集：{len(chars)} 个字  |  {rows_per}行 x {COLS}列 = {per_page}字/页  |  共约 {pages} 页",
            fg=TEXT_MAIN)

    def _generate_pdf(self):
        if not self.current_project:
            messagebox.showwarning("提示", "请先选择并配置项目")
            return
        self._save_config()
        charset = self.current_cfg.get("charset", "")
        chars = [c for c in charset if c.strip() and not c == "\n"]
        if not chars:
            messagebox.showwarning("提示", "字符集为空，请先配置字符集")
            return

        import math
        rows_per_page = self.pdf_rows_var.get()
        sample_font   = self.current_cfg.get("sample_font", "") or None

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(self.current_project.pdf_dir, f"template_{ts}.pdf")

        def do_gen():
            try:
                self.log_box.log("正在生成 PDF...", "info")
                sys.path.insert(0, APP_DIR)
                from pdf_generator import generate_pdf, ROWS, COLS

                # Patch row count
                import pdf_generator as pg
                pg.ROWS = rows_per_page
                pg.CHARS_PER_PAGE = rows_per_page * COLS
                # Recalc gap
                pg.GAP_Y = (pg.PAGE_H - pg.MARGIN_TOP - pg.MARGIN_BOT
                            - rows_per_page * pg.CELL_H) / max(1, rows_per_page - 1)

                sf_path = sample_font if (sample_font and os.path.isfile(sample_font)) else None
                generate_pdf(chars, out_path,
                              sample_font_path=sf_path,
                              font_name_for_sample="SampleFont" if sf_path else None)
                self.log_box.log(f"PDF 生成成功：{out_path}", "success")
                self.pdf_out_label.config(text=out_path, fg=TEXT_SUCCESS)
                os.startfile(out_path)
            except Exception as e:
                self.log_box.log(f"PDF 生成失败：{e}", "error")

        threading.Thread(target=do_gen, daemon=True).start()

    def _open_pdf_dir(self):
        if self.current_project:
            os.startfile(self.current_project.pdf_dir)

    def _run_rewrite(self):
        """Process a re-write photo: only detect missed+flagged chars, merge into existing set."""
        if not self.current_project:
            messagebox.showwarning("提示", "请先选择项目")
            return

        # Collect chars to rewrite
        seen = set()
        rewrite_chars = []
        for c in self._missed_chars:
            if c and c.strip() and c not in seen:
                seen.add(c); rewrite_chars.append(c)
        for idx in sorted(self._flagged_cells):
            s = self._all_status[idx] if idx < len(self._all_status) else None
            if s:
                c = s.get("character", "")
                if c and c.strip() and c not in seen:
                    seen.add(c); rewrite_chars.append(c)

        if not rewrite_chars:
            messagebox.showinfo("提示", "没有需要重写的字\n（请先在预览图上点击标记，或确认有识别缺失的字）")
            return

        paths = filedialog.askopenfilenames(
            title="选择重写后的照片",
            filetypes=[("图片文件", "*.jpg *.jpeg *.png *.bmp"), ("所有文件", "*.*")])
        if not paths:
            return

        engine = self.recog_engine_var.get()
        worker_script = os.path.join(APP_DIR, "run_recognition.py")
        python_exe = PYTHON_EXE if engine == "paddleocr" else sys.executable

        rewrite_str = "".join(rewrite_chars)

        def do_rewrite():
            try:
                self.log_box.log(f"追加重写：{len(rewrite_chars)} 个字 ({rewrite_str[:30]}{'...' if len(rewrite_str)>30 else ''})", "info")
                all_glyphs = []
                all_status = []

                for img_path in paths:
                    result = subprocess.run(
                        [python_exe, worker_script,
                         img_path, rewrite_str,
                         self.current_project.glyphs_dir,
                         "--engine", engine],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", timeout=300,
                        env={**os.environ, "PYTHONIOENCODING": "utf-8"})

                    if result.returncode != 0 or not result.stdout:
                        self.log_box.log(f"重写识别失败：{img_path}", "error")
                        continue

                    try:
                        data = json.loads(result.stdout.strip())
                    except json.JSONDecodeError:
                        continue
                    if "error" in data:
                        continue

                    glyphs = data.get("glyphs", [])
                    status = data.get("status", [])
                    all_glyphs.extend(glyphs)
                    all_status.extend(status)

                if not all_glyphs:
                    self.log_box.log("重写未识别到新字形", "warn")
                    return

                # Merge into glyph index
                glyph_index_path = os.path.join(self.current_project.path, "glyphs_index.json")
                existing = {}
                if os.path.isfile(glyph_index_path):
                    with open(glyph_index_path, "r", encoding="utf-8") as f:
                        existing = {g["codepoint"]: g for g in json.load(f)}
                for g in all_glyphs:
                    existing[g["codepoint"]] = g
                with open(glyph_index_path, "w", encoding="utf-8") as f:
                    json.dump(list(existing.values()), f, ensure_ascii=False, indent=2)

                # Reset flags
                self._flagged_cells = set()
                self._missed_chars = []

                # Regenerate full preview from glyph_index
                self._regenerate_full_preview(existing)

                self.log_box.log(f"重写完成：{len(all_glyphs)} 个字形已更新", "success")
            except Exception as e:
                self.log_box.log(f"重写失败：{e}", "error")

        threading.Thread(target=do_rewrite, daemon=True).start()

    def _regenerate_full_preview(self, glyphs_dict):
        """Generate a complete preview from glyphs_index showing all chars.
        Uses pagination to avoid massive images."""
        charset = self.current_cfg.get("charset", "")
        all_chars = [c for c in charset if c.strip() and c != "\n"]
        if not all_chars:
            return

        from image_processor import COLS, PREVIEW_THUMB_SIZE

        thumb_size = PREVIEW_THUMB_SIZE
        cols = COLS

        # Build status list (no PIL image - avoids memory blowup)
        status_list = []
        for i, ch in enumerate(all_chars):
            cp = ord(ch)
            has = cp in glyphs_dict
            tn = None
            if has:
                ip = glyphs_dict[cp].get("image_path", "")
                tp = ip.replace(".png", "_thumb.png")
                if os.path.isfile(tp):
                    tn = tp
            status_list.append({
                "idx": i, "character": ch,
                "detected": has,
                "thumbnail_path": tn
            })

        # Store for display
        self._all_status = status_list
        self._missed_chars = [c for c in all_chars if ord(c) not in glyphs_dict]

        # Generate and show first page only
        from image_processor import generate_preview_image as gen_prev
        page_size = self._preview_page_size
        first_page = status_list[:page_size]
        preview_path = os.path.join(self.current_project.path, "recognition_preview.png")
        gen_prev(first_page, preview_path, cols=cols, thumb_size=thumb_size)

        def update_ui():
            self._show_preview(preview_path, first_page, cols, thumb_size)
            self._preview_meta = (status_list, cols, thumb_size)
            self._preview_total_pages = max(1, (len(status_list) + page_size - 1) // page_size)
            self._update_page_buttons()
            ok = sum(1 for s in status_list if s["detected"])
            total = len(status_list)
            miss = total - ok
            msg = f"识别完成：{ok}/{total} 已识别"
            if miss > 0:
                missing = [s["character"] for s in status_list if not s["detected"]]
                missed_str = " ".join(missing[:30])
                more = f" ...等{miss}个" if miss > 30 else ""
                msg += f"  |  缺失：{missed_str}{more}"
            self.recog_result_label.config(text=msg, fg=TEXT_SUCCESS if ok > 0 else TEXT_WARN)
            self._missed_pdf_btn.config(state="normal")
            self._refresh_glyph_stats()

        self.after(0, update_ui)

    def _generate_missed_pdf(self):
        """Generate PDF with missed + manually flagged characters for re-writing."""
        # Combine auto-missed + manually flagged (de-duplicate, preserve order)
        seen = set()
        missed_ordered = []
        # First: auto-missed from recognition
        for c in self._missed_chars:
            if c and c.strip() and c not in seen:
                seen.add(c)
                missed_ordered.append(c)
        # Then: manually flagged from preview clicks
        for idx in sorted(self._flagged_cells):
            s = self._all_status[idx] if idx < len(self._all_status) else None
            if s:
                c = s.get("character", "")
                if c and c.strip() and c not in seen:
                    seen.add(c)
                    missed_ordered.append(c)

        if not missed_ordered:
            self.log_box.log("没有需要重写的字", "info")
            return
        if not self.current_project:
            return
        try:
            rows_per_page = self.pdf_rows_var.get()
            import pdf_generator as pg
            pg.ROWS = rows_per_page
            pg.CHARS_PER_PAGE = rows_per_page * pg.COLS
            pg.GAP_Y = (pg.PAGE_H - pg.MARGIN_TOP - pg.MARGIN_BOT
                        - rows_per_page * pg.CELL_H) / max(1, rows_per_page - 1)

            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            out_path = os.path.join(
                self.current_project.pdf_dir,
                f"missed_{ts}.pdf")

            pg.generate_pdf(missed_ordered, out_path)
            self.log_box.log(f"遗漏字 PDF 已生成：{out_path} ({len(missed_ordered)} 字)", "success")
            os.startfile(out_path)
        except Exception as e:
            self.log_box.log(f"生成遗漏字 PDF 失败：{e}", "error")

    # ── 图片识别 ──────────────────────────────────────────────────────
    def _add_upload_images(self):
        paths = filedialog.askopenfilenames(
            title="选择手写页面照片",
            filetypes=[("图片文件", "*.jpg *.jpeg *.png *.bmp *.tiff"), ("所有文件", "*.*")])
        for p in paths:
            self.upload_listbox.insert("end", p)

    def _remove_upload_image(self):
        sel = self.upload_listbox.curselection()
        for idx in reversed(sel):
            self.upload_listbox.delete(idx)

    def _run_recognition(self):
        if not self.current_project:
            messagebox.showwarning("提示", "请先选择项目")
            return
        imgs = list(self.upload_listbox.get(0, "end"))
        if not imgs:
            messagebox.showwarning("提示", "请先添加图片")
            return

        charset = self.current_cfg.get("charset", "")
        engine = self.recog_engine_var.get()
        worker_script = os.path.join(APP_DIR, "run_recognition.py")
        python_exe = PYTHON_EXE if engine == "paddleocr" else sys.executable

        # Split charset across pages
        from image_processor import CHARS_PER_PAGE, ROWS, COLS, PREVIEW_THUMB_SIZE
        per_page = ROWS * COLS
        all_chars = [c for c in charset if c.strip() and c != "\n"]

        def do_recognize():
            try:
                self.log_box.log(f"开始识别 {len(imgs)} 张图片 (引擎: {engine})...", "info")
                all_glyphs = []
                all_status = []

                for i, img_path in enumerate(imgs):
                    page_chars = "".join(all_chars[i * per_page:(i + 1) * per_page])
                    if not page_chars:
                        self.log_box.log(f"第{i+1}页：无字符，跳过", "warn")
                        continue

                    result = subprocess.run(
                        [python_exe, worker_script,
                         img_path, page_chars,
                         self.current_project.glyphs_dir,
                         "--engine", engine],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace",
                        timeout=300,
                        env={**os.environ, "PYTHONIOENCODING": "utf-8"})

                    stderr_str = (result.stderr or "")
                    stdout_str = (result.stdout or "")

                    if result.returncode != 0:
                        self.log_box.log(f"子进程退出码 {result.returncode}: {stderr_str[:300]}", "error")
                        if stdout_str:
                            self.log_box.log(f"stdout: {stdout_str[:300]}", "warn")
                        continue

                    if not stdout_str:
                        self.log_box.log(f"子进程无输出，stderr: {stderr_str[:300]}", "error")
                        continue

                    try:
                        data = json.loads(stdout_str.strip())
                    except json.JSONDecodeError:
                        self.log_box.log(f"解析识别结果失败：{stdout_str[:200]}", "error")
                        continue

                    if "error" in data:
                        self.log_box.log(f"识别失败：{data['error']}", "error")
                        continue

                    glyphs = data.get("glyphs", [])
                    status = data.get("status", [])
                    detected = data.get("detected", 0)
                    total = data.get("total_cells", 0)

                    all_glyphs.extend(glyphs)
                    all_status.extend(status)
                    self.log_box.log(f"第{i+1}页：{detected}/{total} 个字形已识别", "info")

                # Generate preview image
                preview_path = None
                if all_status:
                    try:
                        from image_processor import generate_preview_image as gen_prev
                        preview_path = os.path.join(self.current_project.path, "recognition_preview.png")
                        gen_prev(all_status, preview_path)
                    except Exception as e2:
                        self.log_box.log(f"预览图生成异常：{e2}", "error")

                # Build preview text
                detected_list = [s for s in all_status if s.get("detected")]
                missed_list   = [s for s in all_status if not s.get("detected")]
                self._missed_chars = [s["character"] for s in missed_list]
                self._all_status = all_status

                def update_ui():
                    total = len(all_status)
                    ok = len(detected_list)
                    miss = len(missed_list)

                    msg = f"识别完成：{ok}/{total} 已识别"
                    if miss > 0:
                        missed_str = " ".join(s["character"] for s in missed_list[:30])
                        more = f" ...等{miss}个" if miss > 30 else ""
                        msg += f"  |  缺失：{missed_str}{more}"

                    ok = len(detected_list)
                    miss = len(missed_list)
                    self._missed_pdf_btn.config(state="normal")
                    self.recog_result_label.config(text=msg, fg=TEXT_SUCCESS if ok > 0 else TEXT_WARN)

                    # Show preview image (first page for large sets)
                    self._flagged_cells = set()
                    self._preview_meta = (all_status, COLS, PREVIEW_THUMB_SIZE)
                    self._preview_total_pages = max(1, (len(all_status) + self._preview_page_size - 1) // self._preview_page_size)
                    self._update_page_buttons()
                    if preview_path and os.path.isfile(preview_path):
                        if len(all_status) <= self._preview_page_size:
                            self._show_preview(preview_path, all_status, COLS, PREVIEW_THUMB_SIZE)
                        else:
                            from image_processor import generate_preview_image as gen_prev
                            import tempfile
                            first_page = all_status[:self._preview_page_size]
                            tmp = os.path.join(tempfile.gettempdir(), "_preview_p0.png")
                            gen_prev(first_page, tmp, cols=COLS, thumb_size=PREVIEW_THUMB_SIZE)
                            self._show_preview(tmp, first_page, COLS, PREVIEW_THUMB_SIZE)
                        self.log_box.log(f"预览图已生成：{preview_path}", "info")

                    self._refresh_glyph_stats()

                self.after(0, update_ui)

                # Save glyph index
                glyph_index_path = os.path.join(self.current_project.path, "glyphs_index.json")
                existing = {}
                if os.path.isfile(glyph_index_path):
                    with open(glyph_index_path, "r", encoding="utf-8") as f:
                        existing = {g["codepoint"]: g for g in json.load(f)}
                for g in all_glyphs:
                    existing[g["codepoint"]] = g
                with open(glyph_index_path, "w", encoding="utf-8") as f:
                    json.dump(list(existing.values()), f, ensure_ascii=False, indent=2)

            except Exception as e:
                tb = traceback.format_exc()
                self.log_box.log(f"识别失败：{e}", "error")
                self.log_box.log(tb, "error")
                self.recog_result_label.config(text=f"识别失败：{e}", fg=TEXT_ERROR)

        threading.Thread(target=do_recognize, daemon=True).start()

    def _show_preview(self, img_path, status_list=None, cols=None, thumb_size=None):
        """Display an image in the preview canvas. Enables click if status provided."""
        try:
            from PIL import Image, ImageTk
            img = Image.open(img_path)
            self.preview_photo = ImageTk.PhotoImage(img)
            self.preview_canvas.delete("all")
            self.preview_canvas.create_image(0, 0, anchor="nw", image=self.preview_photo)
            self.preview_canvas.configure(scrollregion=(0, 0, img.width, img.height))

            if status_list is not None:
                self.preview_canvas.bind("<Button-1>", self._on_preview_click)
            else:
                self.preview_canvas.unbind("<Button-1>")
        except Exception as e:
            self.log_box.log(f"预览加载失败：{e}", "warn")

    def _update_page_buttons(self):
        if self._preview_total_pages <= 1:
            self._prev_page_btn.config(state="disabled")
            self._next_page_btn.config(state="disabled")
            self._preview_page_label.config(text="")
        else:
            self._preview_page_label.config(
                text=f"第 {self._preview_page + 1} / {self._preview_total_pages} 页")
            self._prev_page_btn.config(
                state="normal" if self._preview_page > 0 else "disabled")
            self._next_page_btn.config(
                state="normal" if self._preview_page < self._preview_total_pages - 1 else "disabled")

    def _switch_preview_page(self, page):
        self._preview_page = page
        meta = self._preview_meta
        if not meta:
            return
        status_list, cols, thumb_size = meta
        start = page * self._preview_page_size
        page_status = status_list[start:start + self._preview_page_size]

        # Ensure total pages from full list
        self._preview_total_pages = max(1, (len(status_list) + self._preview_page_size - 1) // self._preview_page_size)

        from image_processor import generate_preview_image as gen_prev
        import tempfile
        tmp = os.path.join(tempfile.gettempdir(), f"_preview_p{page}.png")
        gen_prev(page_status, tmp, cols=cols, thumb_size=thumb_size)
        self._show_preview(tmp, page_status, cols, thumb_size)
        self._update_page_buttons()

    def _prev_preview_page(self):
        if self._preview_page > 0:
            self._switch_preview_page(self._preview_page - 1)

    def _next_preview_page(self):
        if self._preview_page < self._preview_total_pages - 1:
            self._switch_preview_page(self._preview_page + 1)

    def _on_preview_click(self, event):
        """Handle click on preview image — toggle cell flag for rewrite."""
        meta = self._preview_meta
        if not meta:
            return
        status_list, cols, thumb_size = meta
        pad = 4
        label_h = 20
        cell_w = thumb_size + pad * 2
        cell_h = thumb_size + label_h + pad * 2

        # Account for canvas scroll offset
        scroll_x = int(self.preview_canvas.canvasx(0))
        scroll_y = int(self.preview_canvas.canvasy(0))
        abs_x = event.x + scroll_x
        abs_y = event.y + scroll_y

        col = (abs_x - pad) // cell_w
        row = (abs_y - pad) // cell_h
        # Offset by current page
        idx = self._preview_page * self._preview_page_size + row * cols + col

        # Clamp to valid cells
        if col < 0 or col >= cols or row < 0 or idx >= len(status_list):
            return

        # Toggle flag
        if idx in self._flagged_cells:
            self._flagged_cells.discard(idx)
            color = (40, 40, 55)  # restore bg
        else:
            self._flagged_cells.add(idx)
            color = (180, 30, 30)  # red border

        # Redraw the cell border
        x0 = pad + col * cell_w
        y0 = pad + row * cell_h
        self.preview_canvas.create_rectangle(
            x0, y0, x0 + cell_w - 1, y0 + cell_h - 1,
            outline="#%02x%02x%02x" % color, width=2, tag="flag")

        tagged = len(self._flagged_cells)
        self.log_box.log(f"已标记 {tagged} 个字待重写  |  点击预览图可切换选中", "info")

    # ── 导出 TTF ──────────────────────────────────────────────────────
    def _refresh_glyph_stats(self):
        if not self.current_project:
            return
        glyph_index = os.path.join(self.current_project.path, "glyphs_index.json")
        if os.path.isfile(glyph_index):
            with open(glyph_index, "r", encoding="utf-8") as f:
                glyphs = json.load(f)
            charset = self.current_cfg.get("charset", "")
            total = len([c for c in charset if c.strip() and c != "\n"])
            self.export_stat_label.config(
                text=f"已识别字形：{len(glyphs)} 个  |  字符集总计：{total} 个  |  缺失：{max(0, total - len(glyphs))} 个",
                fg=TEXT_MAIN)
        else:
            self.export_stat_label.config(text="暂无字形数据，请先进行识别", fg=TEXT_DIM)

    def _browse_export_path(self):
        name = self.current_cfg.get("font_name", "output") if self.current_cfg else "output"
        path = filedialog.asksaveasfilename(
            title="保存 TTF 字体",
            defaultextension=".ttf",
            initialfile=name + ".ttf",
            filetypes=[("TrueType 字体", "*.ttf"), ("所有文件", "*.*")])
        if path:
            self.export_out_entry.delete(0, "end")
            self.export_out_entry.insert(0, path)

    def _open_output_dir(self):
        if self.current_project:
            os.startfile(self.current_project.output_dir)

    def _export_ttf(self):
        if not self.current_project:
            messagebox.showwarning("提示", "请先选择项目")
            return

        glyph_index_path = os.path.join(self.current_project.path, "glyphs_index.json")
        if not os.path.isfile(glyph_index_path):
            messagebox.showwarning("提示", "没有识别数据，请先上传并识别手写图片")
            return

        with open(glyph_index_path, "r", encoding="utf-8") as f:
            glyphs = json.load(f)

        if not glyphs:
            messagebox.showwarning("提示", "字形列表为空")
            return

        output_ttf = self.export_out_entry.get().strip()
        if not output_ttf:
            messagebox.showwarning("提示", "请指定输出路径")
            return

        try:
            em_size = int(self.export_em.get())
        except ValueError:
            em_size = 2048

        cfg = {
            "font_name":  self.current_cfg.get("font_name", "HandwritingFont"),
            "output_ttf": output_ttf,
            "glyphs":     glyphs,
            "em_size":    em_size,
            "ascent":     int(em_size * 0.8),
            "descent":    int(em_size * 0.2),
        }

        def do_export():
            try:
                # Step 1: Convert PNG glyphs to SVG for FontForge
                self.log_box.log("正在转换字形 PNG → SVG...", "info")
                sys.path.insert(0, APP_DIR)
                from glyph_to_svg import convert_all_glyphs
                results = convert_all_glyphs(self.current_project.glyphs_dir)
                svg_ok = sum(1 for _, _, ok in results if ok)
                self.log_box.log(f"SVG 转换完成：{svg_ok}/{len(results)} 个", "info")

                # Step 2: Write config
                config_path = os.path.join(self.current_project.path, "ff_config.json")
                # Update glyph paths: prefer SVG if exists
                svg_glyphs = []
                for g in glyphs:
                    png_path = g["image_path"]
                    svg_path = png_path.replace(".png", ".svg")
                    svg_glyphs.append({
                        "codepoint": g["codepoint"],
                        "image_path": svg_path if os.path.isfile(svg_path) else png_path,
                    })
                export_cfg = {**cfg, "glyphs": svg_glyphs}
                with open(config_path, "w", encoding="utf-8") as f:
                    json.dump(export_cfg, f, ensure_ascii=False, indent=2)

                # Step 3: Call FontForge
                self.log_box.log("正在调用 FontForge 导出 TTF...", "info")
                result = subprocess.run(
                    [FFPYTHON, HELPER_SCRIPT, config_path],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120)
                if result.returncode == 0:
                    stdout_str = (result.stdout or "").strip()
                    if stdout_str:
                        self.log_box.log(stdout_str, "success")

                    # Fix TTF for Windows CJK compatibility
                    try:
                        from fontTools.ttLib import TTFont
                        from fontTools.ttLib.tables._n_a_m_e import NameRecord
                        ft = TTFont(output_ttf)
                        cmap = ft.getBestCmap()
                        cps = set(cmap.keys())

                        # 1. Rename CJK glyphs to uniXXXX (avoids post-table CJK issues)
                        name_map = {}
                        for cp, old in cmap.items():
                            new = f"uni{cp:04X}"
                            name_map[old] = new; cmap[cp] = new
                        if name_map:
                            old_order = ft.getGlyphOrder()
                            new_order = [name_map.get(n, n) for n in old_order]
                            ft.setGlyphOrder(new_order)
                            glyf = ft['glyf']
                            new_g = {}
                            for on, gl in glyf.glyphs.items():
                                new_g[name_map.get(on, on)] = gl
                            glyf.glyphs = new_g; glyf.glyphOrder = new_order
                            hmtx = ft['hmtx']
                            new_m = {}
                            for on, v in hmtx.metrics.items():
                                new_m[name_map.get(on, on)] = v
                            hmtx.metrics = new_m

                        # 2. Post table: format 3 (no glyph name strings)
                        ft['post'].formatType = 3.0

                        # 3. NameID 16/17 (Typographic Family/Subfamily)
                        name = ft['name']
                        name.names = [n for n in name.names if n.nameID not in (16, 17)]
                        fn = self.current_cfg.get('font_name', 'HandwritingFont')
                        for nid, s in [(16, fn), (17, 'Regular')]:
                            rec = NameRecord()
                            rec.nameID = nid; rec.platformID = 3
                            rec.platEncID = 1; rec.langID = 0x409
                            rec.string = s; name.names.append(rec)

                        # 4. OS/2 CodePage & Unicode range flags (WPS hard requirement)
                        os2 = ft['OS/2']
                        # CodePage: Simplified Chinese (GB2312/GBK/GB18030)
                        os2.ulCodePageRange1 = 0x00000001 | 0x00100000  # Latin 1 + Chinese Simplified
                        os2.ulCodePageRange2 = 0
                        ur1, ur2, ur3, ur4 = 0, 0, 0, 0
                        for cp in cps:
                            if cp <= 0x007F: ur1 |= 1
                            elif cp <= 0x00FF: ur1 |= 2
                            elif cp <= 0x024F: ur1 |= 4
                            elif 0x3400 <= cp <= 0x9FFF: ur2 |= 0x08000000
                        os2.ulUnicodeRange1 = ur1
                        os2.ulUnicodeRange2 = ur2
                        os2.ulUnicodeRange3 = ur3
                        os2.ulUnicodeRange4 = ur4

                        # 5. Add GBK cmap subtable (platformID=3, encoding=4)
                        # WPS/WPS Office checks for this
                        has_gbk = any(t.platformID == 3 and t.platEncID == 4
                                      for t in ft['cmap'].tables)
                        if not has_gbk:
                            from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
                            gbk = CmapSubtable.newSubtable(4)
                            gbk.platformID = 3; gbk.platEncID = 4
                            gbk.format = 4; gbk.language = 2052
                            gbk.cmap = {cp: name_map.get(old, old)
                                        for cp, old in cmap.items()}
                            ft['cmap'].tables.append(gbk)

                        # 6. Remove FontForge metadata
                        for tag in ('FFTM',):
                            if tag in ft: del ft[tag]

                        ft.save(output_ttf)
                        self.log_box.log("已修复 TTF 兼容性标记", "info")
                    except Exception as e:
                        self.log_box.log(f"TTF 修复跳过：{e}", "warn")

                    self.log_box.log(f"TTF 已保存至：{output_ttf}", "success")
                    if messagebox.askyesno("导出成功", f"TTF 已保存至：\n{output_ttf}\n\n是否安装字体？"):
                        os.startfile(output_ttf)
                else:
                    self.log_box.log(f"FontForge 错误：{result.stderr}", "error")
            except subprocess.TimeoutExpired:
                self.log_box.log("FontForge 超时（字形过多？）", "error")
            except Exception as e:
                self.log_box.log(f"导出失败：{e}", "error")

        threading.Thread(target=do_export, daemon=True).start()

    # ── 工具方法 ──────────────────────────────────────────────────────
    def _check_deps(self):
        missing = []
        try:
            import reportlab
        except ImportError:
            missing.append("reportlab")
        try:
            import cv2
        except ImportError:
            missing.append("opencv-python")
        try:
            import PIL
        except ImportError:
            missing.append("Pillow")

        if missing:
            self.log_box.log(f"缺少依赖：{', '.join(missing)}，正在自动安装...", "warn")
            self._install_deps(missing)
        else:
            self.log_box.log("所有依赖已就绪 ✓", "success")
            if not os.path.isfile(FFPYTHON):
                self.log_box.log(f"警告：未找到 ffpython.exe（{FFPYTHON}），TTF 导出将不可用", "warn")
            else:
                self.log_box.log(f"FontForge 就绪：{FFPYTHON} ✓", "success")

            # Check PaddleOCR
            paddle_ok = False
            if os.path.isfile(PYTHON_EXE):
                try:
                    r = subprocess.run(
                        [PYTHON_EXE, "-c", "from paddleocr import TextDetection; print('OK')"],
                        capture_output=True, text=True, timeout=30)
                    paddle_ok = "OK" in r.stdout
                except Exception:
                    pass
            if paddle_ok:
                self.log_box.log("PaddleOCR AI 引擎就绪 ✓", "success")
            else:
                self.log_box.log("提示：PaddleOCR 未安装或不可用，AI 识别引擎暂不可用", "warn")

    def _install_deps(self, packages):
        def do_install():
            for pkg in packages:
                self.log_box.log(f"安装 {pkg}...", "info")
                result = subprocess.run(
                    [sys.executable, "-m", "pip", "install", pkg],
                    capture_output=True, text=True)
                if result.returncode == 0:
                    self.log_box.log(f"{pkg} 安装成功", "success")
                else:
                    self.log_box.log(f"{pkg} 安装失败：{result.stderr[:200]}", "error")
        threading.Thread(target=do_install, daemon=True).start()

    @staticmethod
    def _get_3500_chars():
        """返回常用汉字3500字（来自语文课程标准）"""
        # 这里提供前200个作为示例，完整版可从文件加载
        chars = (
            "的一了是我不在人们有来他这上着个地到大里说就去子得也和那要下看天时过出小么起"
            "你都把好还多没为又可家学只以主会样年想生同老中十从自面前头道它后然走很像见两"
            "用她国动进成回什边气五于都高间由问很给等现作岁其取成若最部已其间若名字各部长"
            "心重三结同此能别海三子得手也公己对使又山长开下看到知起手公己一来此次两别天生"
            "使过出小么起你都把好还多没为又可家学只以主会样年想生同老中十从自面前头道它后"
            "然走很像见两用她国动进成回什边气五于都高间由问很给等现作岁其取成若最部已其间"
        )
        # 去重并保留顺序
        seen = set()
        result = []
        for c in chars:
            if c not in seen and c.strip():
                seen.add(c)
                result.append(c)
        return "".join(result)


# ════════════════════════════════════════════════════════════════════
#  入口
# ════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = App()
    app.mainloop()

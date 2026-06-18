# ✍️ Handwriting Font Tool

将手写汉字转换为 TrueType 字体（.ttf）的桌面工具。
该程序会根据你所需的字符集输出专用的扫描PDF。
打印该PDF后，你只需要在PDF的方格里写好你的手写体，拍照后通过对图片识别即可得到你的手写体字体文件。

## 特性

- **AI 精准提取** —— PaddleOCR 文本检测定位手写区域，自适应二值化提取笔画
- **中文** —— 更适合中国宝宝体质，英文手写体建议采用其他成熟项目
- **矢量保真** —— 等比例缩放 + 轮廓简化，保持笔画尖端不磨损
- **重写工作流** —— 预览图中点击标记不满意/缺失的字 → 一键生成重写PDF → 追加上传覆盖
- **WPS / Word 可用** —— 内置 OS/2 码页标记 + GBK cmap，办公软件正常识别
- **大字符集支持** —— 预览图自动分页，7000+ 字不崩溃

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 安装 FontForge（用于生成 TTF）

- **Windows**：下载 [FontForge 官方构建](https://fontforge.org/)，或设置环境变量 `FFPYTHON_PATH=路径\to\ffpython.exe`
- **Linux**：`sudo apt install fontforge python3-fontforge`
- **macOS**：`brew install fontforge`

### 3. 启动

```bash
python main.py
```

### 4. 使用流程

```
新建项目 → 输入/选择字符集 → 生成手写模板PDF → 打印手写
    → 拍照上传 → 开始识别 → 预览标记/重写 → 导出TTF → 安装字体
```

## 项目结构

```
├── main.py              # GUI 主程序 (tkinter)
├── image_processor.py   # PaddleOCR 识别管线 + 格线矫正
├── glyph_to_svg.py      # PNG 字形 → SVG 矢量转换
├── fontforge_helper.py  # FontForge TTF 合并脚本
├── pdf_generator.py     # 手写模板 PDF 生成
├── charsets.py          # 内置字符集（笔画练习/常用字/高频字）
├── run_recognition.py   # 识别子进程入口
├── diagnose.py          # 诊断工具（逐格输出）
├── requirements.txt     # Python 依赖
├── LICENSE              # MIT
└── projects/            # 用户项目数据（自动创建）
```

## 可选配置

| 环境变量 | 说明 | 示例 |
|---------|------|------|
| `FFPYTHON_PATH` | FontForge Python 路径 | `D:\FontForgeBuilds\bin\ffpython.exe` |
| `PADDLEOCR_PYTHON` | PaddleOCR venv 的 Python | `~/paddle-env/bin/python` |

## 已知限制

- 手写字必须写在生成的方格模板上，定位标记不可裁切
- EM 大小默认 2048，可在导出界面调整
- 预览图每页最多 144 个字形（12 列 × 12 行），超出自动分页
- 暂不支持彩色墨迹，建议使用黑色/深色笔书写
- 拍照时建议闪光灯常亮，局部阴影可能导致识别偏差，可用诊断工具 diagnose.bat 来查审查识别中可能存在的问题。

## License

MIT

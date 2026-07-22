# 📸 Photo Gallery Generator / 旅行照片画廊生成器

**v2.0**

---

## 中文说明

将电脑上的旅行照片目录一键转换为精美的网页画廊。自动从照片 EXIF 数据中提取拍摄时间、GPS 位置、相机参数，生成带交互地图的详情页，并支持丰富的用户交互功能。

### ✨ 功能亮点

- **自动提取 EXIF** — 拍摄时间、GPS 坐标、相机型号、镜头、光圈、快门、ISO、焦距
- **GPS 地图定位** — 在 Leaflet 交互地图上标记每张照片的拍摄位置
- **逆向地理编码** — 通过 Nominatim API 将 GPS 坐标转换为地名（需联网）
- **RAW 文件支持** — 支持 CR2/NEF/ARW/DNG 等主流 RAW 格式
- **EXIF 自动旋转** — 使用 `ImageOps.exif_transpose()` 自动修正照片方向
- **响应式设计** — 桌面端多列网格，移动端自动适配
- **键盘导航** — ← → 切换照片，Esc 返回画廊
- **交互式标题修改** — 点击标题即可编辑，自动保存
- **拍摄地点编辑** — 详情页可手动修改/补充地点（支持无 GPS 照片）
- **照片备注** — 详情页可添加文字备注，首页卡片同步显示
- **手动旋转** — 详情页向左/向右旋转按钮，状态持久保存
- **照片删除** — 软删除（仅隐藏），可一键恢复全部
- **每行列数可调** — 首页可选 2/3/4/5/6 列，偏好持久保存
- **数据持久化** — 运行 `server.py` 后数据保存到 `user-data.json`，清除浏览器数据后仍然保留

### 🚀 快速开始

```bash
# 安装依赖
pip install Pillow rawpy

# 生成画廊
python generate_gallery.py <照片目录> -o <输出目录> -t "画廊标题"

# 启动本地服务器（推荐，数据持久化）
cd <输出目录>
python server.py
# 浏览器打开 http://localhost:8000
```

### 📋 参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `input` | 照片所在目录路径 | 必填 |
| `-o, --output` | 输出目录 | `./photo-gallery-output` |
| `-t, --title` | 画廊标题 | `旅行记忆` |

### 📁 输出结构

```
输出目录/
├── index.html          # 画廊首页（响应式卡片网格）
├── photo.html          # 照片详情页（大图 + EXIF + 地图）
├── server.py           # 本地服务器（数据持久化，推荐使用）
├── css/style.css       # 样式表
├── js/
│   ├── photo-detail.js # 详情页交互脚本
│   └── storage.js      # 共享存储模块（服务器 + localStorage 双模式）
├── thumbs/             # 缩略图 (480×360)
├── photos/             # 全尺寸图 (最长边 ≤ 1920px)
└── user-data.json      # 用户数据文件（运行 server.py 后自动生成）
```

### 🖼️ 支持的格式

**标准图片：** JPG, JPEG, PNG, GIF, BMP, WebP, TIFF, HEIC

**RAW 格式：** CR2, CR3, NEF, NRW, ARW, SRF, DNG, ORF, RW2, RAF, PEF, SRW 等

### 🔧 依赖

- Python 3.8+
- [Pillow](https://python-pillow.org/) — 图像处理和 EXIF 读取
- [rawpy](https://github.com/letmaik/rawpy) — RAW 文件支持（可选）

### 📄 许可证

MIT

---

## English Documentation

Convert your travel photo directories into beautiful web galleries. Automatically extracts EXIF data (shooting time, GPS location, camera parameters) and generates detail pages with interactive maps, plus rich user interaction features.

### ✨ Features

- **Automatic EXIF Extraction** — Shooting date/time, GPS coordinates, camera model, lens, aperture, shutter speed, ISO, focal length
- **GPS Map Localization** — Marks each photo's location on a Leaflet interactive map
- **Reverse Geocoding** — Converts GPS coordinates to place names via Nominatim API (requires internet)
- **RAW File Support** — Supports CR2/NEF/ARW/DNG and other popular RAW formats
- **EXIF Auto-Rotation** — Uses `ImageOps.exif_transpose()` to automatically correct photo orientation
- **Responsive Design** — Multi-column grid on desktop, auto-adapts on mobile
- **Keyboard Navigation** — ← → to switch photos, Esc to return to gallery
- **Interactive Title Editing** — Click the title to edit, auto-saved
- **Location Editing** — Manually edit/add shooting locations in the detail page (supports photos without GPS)
- **Photo Notes** — Add text notes in the detail page, synced to gallery cards
- **Manual Rotation** — Rotate left/right buttons in the detail page, state persisted
- **Photo Deletion** — Soft delete (hide only), with one-click restore for all
- **Adjustable Columns** — Choose 2/3/4/5/6 columns per row, preference persisted
- **Data Persistence** — Run `server.py` to save data to `user-data.json`, survives browser data clearing

### 🚀 Quick Start

```bash
# Install dependencies
pip install Pillow rawpy

# Generate gallery
python generate_gallery.py <photo_directory> -o <output_directory> -t "Gallery Title"

# Start local server (recommended for data persistence)
cd <output_directory>
python server.py
# Open http://localhost:8000 in your browser
```

### 📋 Parameters

| Parameter | Description | Default |
|-----------|-------------|---------|
| `input` | Path to the photo directory | Required |
| `-o, --output` | Output directory | `./photo-gallery-output` |
| `-t, --title` | Gallery title | `旅行记忆` |

### 📁 Output Structure

```
output_directory/
├── index.html          # Gallery home page (responsive card grid)
├── photo.html          # Photo detail page (large image + EXIF + map)
├── server.py           # Local server (data persistence, recommended)
├── css/style.css       # Stylesheet
├── js/
│   ├── photo-detail.js # Detail page interaction script
│   └── storage.js      # Shared storage module (server + localStorage dual-mode)
├── thumbs/             # Thumbnails (480×360)
├── photos/             # Full-size images (max edge ≤ 1920px)
└── user-data.json      # User data file (auto-generated when server.py runs)
```

### 🖼️ Supported Formats

**Standard Images:** JPG, JPEG, PNG, GIF, BMP, WebP, TIFF, HEIC

**RAW Formats:** CR2, CR3, NEF, NRW, ARW, SRF, DNG, ORF, RW2, RAF, PEF, SRW, etc.

### 🔧 Dependencies

- Python 3.8+
- [Pillow](https://python-pillow.org/) — Image processing and EXIF reading
- [rawpy](https://github.com/letmaik/rawpy) — RAW file support (optional)

### 📄 License

MIT

---

## 📌 Changelog / 更新日志

### v2.0

- ✨ Interactive title editing (click to edit, auto-save) / 交互式标题修改
- ✨ Location editing & photo notes (detail page, synced to gallery) / 拍摄地点编辑与备注
- ✨ Manual rotation (left/right, persisted) / 手动旋转
- ✨ Photo soft-delete with one-click restore / 照片软删除与恢复
- ✨ Adjustable columns per row (2/3/4/5/6) / 每行列数可调
- ✨ Data persistence via `server.py` + `user-data.json` / 数据持久化到文件
- ✨ EXIF auto-rotation correction / EXIF 自动旋转修正
- ✨ Shared storage module (server + localStorage dual-mode) / 共享存储模块

### v1.0

- Initial release: EXIF extraction, GPS map, responsive gallery, keyboard navigation / 初始版本

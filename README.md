# 📸 Photo Gallery Generator

将电脑上的旅行照片目录一键转换为精美的网页画廊。自动从照片 EXIF 数据中提取拍摄时间、GPS 位置、相机参数，生成带交互地图的详情页。

## ✨ 功能亮点

- **自动提取 EXIF** — 拍摄时间、GPS 坐标、相机型号、镜头、光圈、快门、ISO、焦距
- **GPS 地图定位** — 在 Leaflet 交互地图上标记每张照片的拍摄位置
- **逆向地理编码** — 通过 Nominatim API 将 GPS 坐标转换为地名（需联网）
- **RAW 文件支持** — 支持 CR2/NEF/ARW/DNG 等主流 RAW 格式
- **响应式设计** — 桌面端多列网格，移动端自动适配单列
- **键盘导航** — ← → 切换照片，Esc 返回画廊
- **纯静态输出** — 无需 Web 服务器，浏览器直接打开即可

## 🚀 快速开始

```bash
# 安装依赖
pip install Pillow rawpy

# 生成画廊
python generate_gallery.py <照片目录> -o <输出目录> -t "画廊标题"
```

### 示例

```bash
python generate_gallery.py ~/Pictures/Japan2024 -o ./my-travel-gallery -t "日本之旅 2024"
```

## 📋 参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `input` | 照片所在目录路径 | 必填 |
| `-o, --output` | 输出目录 | `./photo-gallery-output` |
| `-t, --title` | 画廊标题 | `旅行记忆` |

## 📁 输出结构

```
输出目录/
├── index.html          # 画廊首页（响应式卡片网格）
├── photo.html          # 照片详情页（大图 + EXIF + 地图）
├── css/style.css       # 样式表
├── js/photo-detail.js  # 详情页交互脚本
├── thumbs/             # 缩略图 (480×360)
└── photos/             # 全尺寸图 (最长边 ≤ 1920px)
```

## 🖼️ 支持的格式

**标准图片：** JPG, JPEG, PNG, GIF, BMP, WebP, TIFF, HEIC

**RAW 格式：** CR2, CR3, NEF, NRW, ARW, SRF, DNG, ORF, RW2, RAF, PEF, SRW 等

## 📷 详情页展示

每张照片的详情页包含：

- 📅 拍摄日期和时间
- 📷 相机型号和镜头
- ⚙️ 曝光参数（快门、光圈、ISO、焦距）
- 📍 GPS 坐标 + OpenStreetMap 交互地图
- 🌐 地名（逆地理编码，需联网）
- 📐 图片分辨率
- ⬇ 原图下载

## 🔧 依赖

- Python 3.8+
- [Pillow](https://python-pillow.org/) — 图像处理和 EXIF 读取
- [rawpy](https://github.com/letmaik/rawpy) — RAW 文件支持（可选）

## 📄 License

MIT

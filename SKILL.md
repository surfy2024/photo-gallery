---
name: photo-gallery
description: 旅行照片画廊生成器 — 扫描照片目录，提取 EXIF（拍摄时间、GPS位置、相机参数），生成精美网页画廊和详情页
trigger:
  - 制作照片画廊
  - 生成旅行照片网页
  - 照片制作成网页
  - 照片转网页画廊
  - photo gallery
  - 照片 EXIF 网页
  - 旅行照片展示
  - 照片做成网站
---

# 旅行照片画廊生成器

将电脑上的旅行照片目录一键转换为精美的网页画廊，支持从 EXIF 数据中自动提取拍摄时间、GPS 地点、相机参数等信息。

## 功能

- 📸 扫描目录中所有照片（JPG/PNG/HEIC 及 RAW 格式）
- 📅 自动提取 EXIF 拍摄时间
- 📍 提取 GPS 坐标并在地图上显示
- 🌐 尝试逆地理编码获取地名（需网络）
- 📷 显示相机型号、镜头、曝光参数
- 🖼️ 自动生成缩略图和响应式网页
- ⌨️ 键盘导航（← → 切换照片，Esc 返回）

## 使用方式

```bash
python generate_gallery.py <照片目录> [-o 输出目录] [-t 画廊标题]
```

### 参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `input` | 照片所在目录路径 | 必填 |
| `-o, --output` | 输出目录 | `./photo-gallery-output` |
| `-t, --title` | 画廊标题 | `旅行记忆` |

### 示例

```bash
# 基本用法
python generate_gallery.py ~/Pictures/Japan2024

# 指定输出目录和标题
python generate_gallery.py D:\照片\西藏之旅 -o D:\gallery\tibet -t "西藏之行 2024"

# 处理 RAW 文件
python generate_gallery.py ~/Photos/RAW -o ./my-gallery -t "RAW作品集"
```

## 支持的照片格式

**标准图片格式（Pillow）：** JPG, JPEG, PNG, GIF, BMP, WebP, TIFF, HEIC

**RAW 格式（rawpy）：** CR2, CR3, NEF, NRW, ARW, DNG, ORF, RW2, RAF, PEF, SRW 等

## 输出结构

```
输出目录/
├── index.html          # 画廊首页（照片网格）
├── photo.html          # 照片详情页模板
├── css/
│   └── style.css       # 样式文件
├── js/
│   └── photo-detail.js # 详情页交互逻辑
├── thumbs/             # 缩略图 (480×360)
└── photos/             # 全尺寸图 (最长边 ≤ 1920px)
```

## 依赖

```bash
pip install Pillow rawpy
```

## 注意事项

1. **逆地理编码**需要能访问 `nominatim.openstreetmap.org`，如果网络不通照片详情页会显示 GPS 坐标而不是地名
2. RAW 文件需要安装 `rawpy`（依赖 libraw），Windows 上通常可以直接 pip 安装
3. 详情页使用 Leaflet + OpenStreetMap 显示地图，同样需要网络加载地图瓦片
4. 生成的是纯静态网站，用任何浏览器直接打开 `index.html` 即可，不需要 Web 服务器

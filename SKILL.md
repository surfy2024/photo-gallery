---
name: photo-gallery
version: "2.0"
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
- 🔄 自动修正 EXIF 方向标签（ImageOps.exif_transpose），确保照片正向显示
- 🖼️ 自动生成缩略图和响应式网页
- ⌨️ 键盘导航（← → 切换照片，Esc 返回）
- ✏️ 交互式标题修改（点击标题即可编辑，自动保存）
- 📍 拍摄地点可编辑（详情页输入框，手动修改或补充无 GPS 照片的地点）
- 📝 照片备注功能（详情页可添加文字备注，首页卡片同步显示）
- 🔄 手动旋转（详情页向左/向右旋转按钮，状态持久保存）
- 🗑 照片删除功能（首页卡片悬浮删除按钮 + 详情页删除按钮，可一键恢复）
- 🖥️ 本地服务器模式（python server.py），数据持久化到 user-data.json 文件，清除浏览器数据后仍然保留
- 🔄 首页卡片同步显示用户编辑的地点和备注
- 📐 每行列数可调（2/3/4/5/6 列），通过 CSS 变量控制，偏好持久保存，窄屏自动限制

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
├── server.py           # 本地服务器（数据持久化，推荐使用）
├── css/
│   └── style.css       # 样式文件
├── js/
│   ├── photo-detail.js # 详情页交互逻辑
│   └── storage.js      # 共享存储模块（服务器+localStorage 双模式）
├── thumbs/             # 缩略图 (480×360)
├── photos/             # 全尺寸图 (最长边 ≤ 1920px)
└── user-data.json      # 用户数据文件（运行 server.py 后自动生成）
```

## 依赖

```bash
pip install Pillow rawpy
```

## 注意事项

1. **逆地理编码**需要能访问 `nominatim.openstreetmap.org`，如果网络不通照片详情页会显示 GPS 坐标而不是地名
2. RAW 文件需要安装 `rawpy`（依赖 libraw），Windows 上通常可以直接 pip 安装
3. 详情页使用 Leaflet + OpenStreetMap 显示地图，同样需要网络加载地图瓦片
4. **两种访问方式**：
   - **直接打开** `index.html`（file:// 协议）：数据保存在浏览器 localStorage，清除浏览器数据会丢失
   - **推荐：运行 `python server.py`** 后通过 `http://localhost:8000` 访问：数据持久化到 `user-data.json` 文件，**清除浏览器数据后仍然保留**
5. **用户交互数据**（标题修改、地点编辑、备注、旋转、删除标记）：
   - 服务器模式下保存在 `user-data.json` 文件中，按照片 ID 关联
   - 本地模式下保存在浏览器 localStorage 中（作为缓存）
   - 页面右下角显示当前存储模式（绿色=服务器持久化，黄色=本地模式）
6. **首页同步显示**：在详情页编辑的地点和备注会自动在首页卡片上更新显示
7. **删除功能**是软删除（仅从画廊隐藏），可在首页底部的"已删除"栏一键恢复全部
8. **每行列数**：首页可选择每行显示 2/3/4/5/6 列照片，通过 CSS 变量控制网格布局；偏好持久保存，窄屏（768px 以下）自动限制最多 2 列

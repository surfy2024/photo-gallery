#!/usr/bin/env python3
"""
旅行照片画廊生成器
扫描指定目录中的照片，提取 EXIF 信息（时间、GPS 位置、相机参数），
生成精美的静态网页画廊和单张照片详情页。

用法:
    python generate_gallery.py <照片目录> [-o 输出目录] [-t 标题]

依赖:
    pip install Pillow rawpy
"""

import os
import sys
import json
import argparse
import time
import shutil
import hashlib
import urllib.request
import urllib.parse
import traceback
from pathlib import Path
from datetime import datetime
from html import escape
from collections import OrderedDict

from PIL import Image
from PIL.ExifTags import TAGS, GPSTAGS
from PIL.ExifTags import Base as BaseTags

try:
    import rawpy
    HAS_RAWPY = True
except ImportError:
    HAS_RAWPY = False

# ============================================================
# 配置
# ============================================================

# 支持的图片格式（通过 Pillow 处理）
IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tiff', '.tif', '.heic', '.heif'}

# RAW 格式（通过 rawpy 处理）
RAW_EXTENSIONS = {'.cr2', '.cr3', '.nef', '.nrw', '.arw', '.srf', '.sr2',
                  '.dng', '.orf', '.rw2', '.raf', '.pef', '.srw', '.raw',
                  '.3fr', '.ari', '.bay', '.cap', '.dcs', '.dcr', '.drf',
                  '.eip', '.erf', '.fff', '.iiq', '.k25', '.kdc', '.mdc',
                  '.mef', '.mos', '.mrw', '.obm', '.orf', '.pef', '.ptx',
                  '.pxn', '.r3d', '.raw', '.rwl', '.rwz', '.sr2', '.srf',
                  '.srw', '.x3f'}

# 缩略图尺寸
THUMBNAIL_SIZE = (480, 360)

# 全尺寸图最大尺寸（长边）
FULL_MAX_DIM = 1920

# JPEG 质量
JPEG_QUALITY = 85

# Nominatim 请求间隔（秒）
NOMINATIM_DELAY = 1.2

# ============================================================
# EXIF 提取
# ============================================================

def _convert_gps_value(value):
    """将 EXIF GPS 值转换为浮点数。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if hasattr(value, 'numerator') and hasattr(value, 'denominator'):
        return float(value.numerator) / float(value.denominator)
    if isinstance(value, tuple) and len(value) == 2:
        return float(value[0]) / float(value[1])
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def extract_exif_pillow(image_path):
    """使用 Pillow 提取 EXIF 数据。"""
    try:
        img = Image.open(image_path)
        raw = img._getexif()
        if not raw:
            return {}

        result = {}
        for tag_id, value in raw.items():
            tag_name = TAGS.get(tag_id, str(tag_id))

            if tag_name == 'GPSInfo':
                gps = {}
                for gps_tag_id, gps_value in value.items():
                    gps_tag_name = GPSTAGS.get(gps_tag_id, str(gps_tag_id))

                    # 转换 GPS 坐标值为浮点数
                    if gps_tag_name in ('GPSLatitude', 'GPSLongitude', 'GPSDestLatitude', 'GPSDestLongitude'):
                        if isinstance(gps_value, tuple):
                            gps[gps_tag_name] = [_convert_gps_value(v) for v in gps_value]
                        else:
                            gps[gps_tag_name] = gps_value
                    elif gps_tag_name == 'GPSAltitude':
                        gps[gps_tag_name] = _convert_gps_value(gps_value)
                    else:
                        gps[gps_tag_name] = str(gps_value) if not isinstance(gps_value, (str, int, float)) else gps_value
                result['GPSInfo'] = gps
            elif tag_name in ('MakerNote', 'PrintImageMatching'):
                continue  # 跳过二进制块
            elif isinstance(value, bytes):
                try:
                    result[tag_name] = value.decode('utf-8', errors='replace').rstrip('\x00')
                except Exception:
                    result[tag_name] = f"<binary data, {len(value)} bytes>"
            else:
                # 处理 IFDRational
                if hasattr(value, 'numerator') and hasattr(value, 'denominator'):
                    result[tag_name] = float(value.numerator) / float(value.denominator)
                elif isinstance(value, tuple) and all(hasattr(v, 'numerator') for v in value):
                    result[tag_name] = [float(v.numerator) / float(v.denominator) if hasattr(v, 'denominator') else float(v) for v in value]
                else:
                    result[tag_name] = value

        return result
    except Exception as e:
        print(f"  [警告] Pillow EXIF 提取失败 {image_path}: {e}")
        return {}


def extract_exif_rawpy(image_path):
    """使用 rawpy 提取 RAW 文件的 EXIF 数据。"""
    try:
        with rawpy.imread(str(image_path)) as raw:
            result = {}
            # 基本相机信息
            for attr in ('camera_whitebalance', 'black_level_per_channel', 'color_desc'):
                try:
                    val = getattr(raw, attr, None)
                    if val is not None:
                        result[f'rawpy_{attr}'] = str(val)
                except Exception:
                    pass

            # 尝试获取缩略图 EXIF
            try:
                thumb = raw.extract_thumb()
                if thumb and thumb.format != thumb.Format.RAW:
                    # 将缩略图保存到内存，再用 Pillow 读 EXIF
                    import io
                    if thumb.format == thumb.Format.JPEG:
                        buf = io.BytesIO(thumb.data)
                        thumb_img = Image.open(buf)
                        thumb_exif = thumb_img._getexif()
                        if thumb_exif:
                            for tag_id, value in thumb_exif.items():
                                tag_name = TAGS.get(tag_id, str(tag_id))
                                if tag_name == 'MakerNote':
                                    continue
                                if isinstance(value, bytes):
                                    try:
                                        result[tag_name] = value.decode('utf-8', errors='replace').rstrip('\x00')
                                    except Exception:
                                        pass
                                elif not isinstance(value, (str, int, float, list, tuple)):
                                    result[tag_name] = str(value)
                                else:
                                    result[tag_name] = value
            except Exception:
                pass

            return result
    except Exception as e:
        print(f"  [警告] rawpy EXIF 提取失败 {image_path}: {e}")
        return {}


def extract_exif(image_path):
    """提取图片 EXIF 数据（自动选择 Pillow 或 rawpy）。"""
    ext = Path(image_path).suffix.lower()

    if ext in IMAGE_EXTENSIONS:
        return extract_exif_pillow(image_path)
    elif ext in RAW_EXTENSIONS and HAS_RAWPY:
        return extract_exif_rawpy(image_path)
    else:
        return {}


# ============================================================
# GPS 处理
# ============================================================

def extract_gps_coordinates(exif_data):
    """从 EXIF 数据中提取 GPS 经纬度（十进制度数）。"""
    gps = exif_data.get('GPSInfo', {})
    if not gps:
        return None, None

    try:
        lat_values = gps.get('GPSLatitude')
        lat_ref = gps.get('GPSLatitudeRef', 'N')
        lon_values = gps.get('GPSLongitude')
        lon_ref = gps.get('GPSLongitudeRef', 'E')

        if not lat_values or not lon_values:
            return None, None

        # 转换为十进制度数
        def to_decimal(values, ref):
            if not values or len(values) < 3:
                return None
            d, m, s = values[0], values[1], values[2]
            decimal = float(d) + float(m) / 60.0 + float(s) / 3600.0
            if isinstance(ref, str) and ref.upper() in ('S', 'W'):
                decimal = -decimal
            return round(decimal, 6)

        lat = to_decimal(lat_values, lat_ref)
        lon = to_decimal(lon_values, lon_ref)

        return lat, lon
    except Exception as e:
        print(f"  [警告] GPS 坐标解析失败: {e}")
        return None, None


def reverse_geocode(lat, lon):
    """使用 Nominatim 逆向地理编码，获取地名。"""
    try:
        url = (
            f"https://nominatim.openstreetmap.org/reverse"
            f"?lat={lat}&lon={lon}&format=json&zoom=12&accept-language=zh"
        )
        req = urllib.request.Request(url, headers={
            'User-Agent': 'PhotoGalleryGenerator/1.0'
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))

        if data and 'display_name' in data:
            # 提取简短地址
            address = data.get('address', {})
            name = data.get('name', '')
            display = data.get('display_name', '')

            # 构建中文友好的地址
            parts = []
            if address.get('city'):
                parts.append(address['city'])
            elif address.get('town'):
                parts.append(address['town'])
            elif address.get('county'):
                parts.append(address['county'])

            if address.get('state'):
                parts.append(address['state'])

            if address.get('country'):
                parts.append(address['country'])

            location_name = ' / '.join(parts) if parts else display

            return {
                'display_name': display,
                'location_name': location_name,
                'address': address
            }
    except Exception as e:
        print(f"  [警告] 逆地理编码失败: {e}")

    return None


# ============================================================
# 图片处理
# ============================================================

def generate_thumbnail(src_path, thumb_path):
    """生成缩略图。"""
    try:
        ext = Path(src_path).suffix.lower()

        if ext in RAW_EXTENSIONS and HAS_RAWPY:
            # RAW 文件：通过 rawpy 提取嵌入的预览图
            try:
                with rawpy.imread(str(src_path)) as raw:
                    thumb = raw.extract_thumb()
                    if thumb and thumb.format == thumb.Format.JPEG:
                        img = Image.open(io.BytesIO(thumb.data))
                    else:
                        # 如果没有 JPEG 预览，简单处理后保存
                        rgb = raw.postprocess(use_camera_wb=True, half_size=True)
                        img = Image.fromarray(rgb)
            except Exception:
                print(f"  [警告] RAW 缩略图处理失败，跳过: {src_path}")
                return False
        else:
            img = Image.open(src_path)

        # 保持宽高比缩放
        img = img.convert('RGB')
        img.thumbnail(THUMBNAIL_SIZE, Image.LANCZOS)

        # 保存
        thumb_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(thumb_path), 'JPEG', quality=JPEG_QUALITY, optimize=True)
        return True

    except Exception as e:
        print(f"  [错误] 缩略图生成失败 {src_path}: {e}")
        return False


def resize_full_image(src_path, dst_path):
    """缩放全尺寸图片（限制最大尺寸）。"""
    try:
        ext = Path(src_path).suffix.lower()

        if ext in RAW_EXTENSIONS and HAS_RAWPY:
            try:
                with rawpy.imread(str(src_path)) as raw:
                    rgb = raw.postprocess(use_camera_wb=True, half_size=True)
                    img = Image.fromarray(rgb)
            except Exception:
                print(f"  [警告] RAW 处理失败，跳过: {src_path}")
                return False
        else:
            img = Image.open(src_path)

        img = img.convert('RGB')

        # 按比例缩放到最大尺寸
        w, h = img.size
        max_dim = max(w, h)
        if max_dim > FULL_MAX_DIM:
            ratio = FULL_MAX_DIM / max_dim
            new_size = (int(w * ratio), int(h * ratio))
            img = img.resize(new_size, Image.LANCZOS)

        dst_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(dst_path), 'JPEG', quality=JPEG_QUALITY, optimize=True)
        return True

    except Exception as e:
        print(f"  [错误] 全尺寸图处理失败 {src_path}: {e}")
        return False


# ============================================================
# 照片元数据提取
# ============================================================

def extract_photo_metadata(file_path, output_dir, photo_id, reverse_geocode_enabled=True):
    """提取单张照片的完整元数据。"""
    exif = extract_exif(file_path)
    lat, lon = extract_gps_coordinates(exif)

    # 拍摄时间
    date_taken = None
    date_keys = ['DateTimeOriginal', 'DateTimeDigitized', 'DateTime']
    for key in date_keys:
        if key in exif and exif[key]:
            date_str = str(exif[key])
            for fmt in ['%Y:%m:%d %H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y:%m:%d %H:%M:%S.%f']:
                try:
                    date_taken = datetime.strptime(date_str.strip(), fmt)
                    break
                except ValueError:
                    continue
            if date_taken:
                break

    # 如果 EXIF 没有拍摄时间，使用文件修改时间
    if not date_taken:
        mtime = os.path.getmtime(file_path)
        date_taken = datetime.fromtimestamp(mtime)

    # 相机信息
    camera_make = str(exif.get('Make', '')).strip() if exif.get('Make') else ''
    camera_model = str(exif.get('Model', '')).strip() if exif.get('Model') else ''
    if camera_make and camera_model:
        if camera_model.startswith(camera_make):
            camera_full = camera_model
        else:
            camera_full = f"{camera_make} {camera_model}"
    else:
        camera_full = camera_model or camera_make or '未知相机'

    # 镜头信息
    lens = str(exif.get('LensModel', '')).strip() if exif.get('LensModel') else ''

    # 曝光参数
    exposure_time = exif.get('ExposureTime')
    f_number = exif.get('FNumber')
    iso = exif.get('ISOSpeedRatings') or exif.get('ISO')
    focal_length = exif.get('FocalLength')

    # 图片尺寸
    try:
        with Image.open(file_path) as img:
            resolution = f"{img.width} × {img.height}"
    except Exception:
        resolution = ''

    # 逆地理编码
    location = None
    if lat and lon and reverse_geocode_enabled:
        location = reverse_geocode(lat, lon)
        time.sleep(NOMINATIM_DELAY)

    # 格式化日期
    date_display = date_taken.strftime('%Y年%m月%d日') if date_taken else '未知日期'
    time_display = date_taken.strftime('%H:%M:%S') if date_taken else ''
    date_iso = date_taken.strftime('%Y-%m-%d') if date_taken else ''

    # 格式化曝光参数
    def fmt_exposure(val):
        """格式化快门速度。"""
        if val is None:
            return ''
        if isinstance(val, float):
            if val >= 1:
                return f"{val:.0f}s"
            else:
                return f"1/{int(1/val)}s"
        return str(val)

    # 位置摘要（用于画廊卡片）
    location_summary = ''
    if location and location.get('location_name'):
        location_summary = location['location_name']
    elif lat and lon:
        location_summary = f"{lat:.4f}, {lon:.4f}"

    metadata = {
        'id': photo_id,
        'filename': Path(file_path).name,
        'date_taken': date_taken.strftime('%Y-%m-%d %H:%M:%S') if date_taken else '',
        'date_display': date_display,
        'time_display': time_display,
        'date_iso': date_iso,
        'camera': camera_full,
        'lens': lens,
        'exposure': fmt_exposure(exposure_time),
        'aperture': f'f/{f_number:.1f}' if isinstance(f_number, (int, float)) else str(f_number) if f_number else '',
        'iso': str(int(iso)) if isinstance(iso, (int, float)) else str(iso) if iso else '',
        'focal_length': f'{focal_length:.0f}mm' if isinstance(focal_length, (int, float)) else str(focal_length) if focal_length else '',
        'resolution': resolution,
        'latitude': lat,
        'longitude': lon,
        'location': location,
        'location_summary': location_summary,
        'file_size': os.path.getsize(file_path),
    }

    return metadata


# ============================================================
# HTML / CSS / JS 生成
# ============================================================

def generate_css():
    """生成 CSS 样式。"""
    return '''
/* ============================================================
   旅行照片画廊 - 样式表
   ============================================================ */

:root {
    --bg: #f5f0eb;
    --card-bg: #ffffff;
    --text: #2c2416;
    --text-secondary: #6b5e4f;
    --text-muted: #9a8c7e;
    --accent: #d4783b;
    --accent-hover: #b8622e;
    --border: #e8e0d5;
    --shadow: 0 2px 12px rgba(44, 36, 22, 0.08);
    --shadow-hover: 0 8px 30px rgba(44, 36, 22, 0.15);
    --radius: 12px;
    --radius-sm: 8px;
    --font: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    --transition: 0.25s cubic-bezier(0.4, 0, 0.2, 1);
}

* {
    margin: 0;
    padding: 0;
    box-sizing: border-box;
}

html {
    font-size: 16px;
    scroll-behavior: smooth;
}

body {
    font-family: var(--font);
    background: var(--bg);
    color: var(--text);
    line-height: 1.6;
    -webkit-font-smoothing: antialiased;
    min-height: 100vh;
}

a {
    color: inherit;
    text-decoration: none;
}

img {
    max-width: 100%;
    height: auto;
    display: block;
}

/* ---- 画廊布局 ---- */

.gallery-container {
    max-width: 1400px;
    margin: 0 auto;
    padding: 40px 24px 80px;
}

.gallery-header {
    text-align: center;
    padding: 60px 20px 48px;
}

.gallery-header h1 {
    font-size: 2.4rem;
    font-weight: 700;
    color: var(--text);
    letter-spacing: -0.02em;
    margin-bottom: 8px;
}

.gallery-header .subtitle {
    font-size: 1.1rem;
    color: var(--text-secondary);
    font-weight: 400;
}

.gallery-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
    gap: 24px;
}

/* ---- 照片卡片 ---- */

.photo-card {
    background: var(--card-bg);
    border-radius: var(--radius);
    overflow: hidden;
    box-shadow: var(--shadow);
    transition: transform var(--transition), box-shadow var(--transition);
    cursor: pointer;
    display: flex;
    flex-direction: column;
}

.photo-card:hover {
    transform: translateY(-4px);
    box-shadow: var(--shadow-hover);
}

.photo-card .thumb-wrapper {
    position: relative;
    padding-top: 75%; /* 4:3 */
    background: #e8e0d5;
    overflow: hidden;
}

.photo-card .thumb-wrapper img {
    position: absolute;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    transition: transform 0.4s ease;
}

.photo-card:hover .thumb-wrapper img {
    transform: scale(1.05);
}

.photo-card .card-info {
    padding: 16px 18px 18px;
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 6px;
}

.photo-card .card-date {
    font-size: 0.85rem;
    color: var(--accent);
    font-weight: 600;
    display: flex;
    align-items: center;
    gap: 4px;
}

.photo-card .card-location {
    font-size: 0.9rem;
    color: var(--text-secondary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.photo-card .card-camera {
    font-size: 0.78rem;
    color: var(--text-muted);
    margin-top: auto;
}

/* ---- 照片详情页 ---- */

.detail-container {
    max-width: 1200px;
    margin: 0 auto;
    padding: 24px;
}

.detail-nav {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 16px 24px;
    background: var(--card-bg);
    border-radius: var(--radius);
    margin-bottom: 24px;
    box-shadow: var(--shadow);
    flex-wrap: wrap;
    gap: 12px;
}

.detail-nav .back-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--accent);
    font-weight: 600;
    font-size: 0.95rem;
    padding: 8px 16px;
    border-radius: var(--radius-sm);
    transition: background var(--transition);
    border: 1px solid var(--accent);
}

.detail-nav .back-btn:hover {
    background: var(--accent);
    color: #fff;
}

.detail-nav .nav-arrows {
    display: flex;
    gap: 8px;
}

.detail-nav .nav-btn {
    padding: 8px 16px;
    border: 1px solid var(--border);
    background: var(--card-bg);
    border-radius: var(--radius-sm);
    cursor: pointer;
    font-size: 0.9rem;
    color: var(--text);
    transition: all var(--transition);
    font-family: var(--font);
}

.detail-nav .nav-btn:hover {
    border-color: var(--accent);
    color: var(--accent);
}

.detail-nav .nav-btn:disabled {
    opacity: 0.4;
    cursor: not-allowed;
}

.detail-nav .photo-counter {
    font-size: 0.9rem;
    color: var(--text-muted);
}

/* 主图片 */
.photo-main {
    text-align: center;
    background: var(--card-bg);
    border-radius: var(--radius);
    padding: 20px;
    box-shadow: var(--shadow);
    margin-bottom: 24px;
}

.photo-main img {
    max-height: 70vh;
    width: auto;
    max-width: 100%;
    border-radius: var(--radius-sm);
    display: inline-block;
    box-shadow: 0 4px 20px rgba(0,0,0,0.08);
}

/* 元数据面板 */
.metadata-panel {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 24px;
}

.metadata-section {
    background: var(--card-bg);
    border-radius: var(--radius);
    padding: 24px;
    box-shadow: var(--shadow);
}

.metadata-section h3 {
    font-size: 1rem;
    color: var(--accent);
    font-weight: 700;
    margin-bottom: 16px;
    padding-bottom: 10px;
    border-bottom: 2px solid var(--border);
}

.metadata-row {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    padding: 8px 0;
    border-bottom: 1px solid var(--border);
    gap: 12px;
}

.metadata-row:last-child {
    border-bottom: none;
}

.metadata-row .label {
    color: var(--text-muted);
    font-size: 0.88rem;
    flex-shrink: 0;
}

.metadata-row .value {
    color: var(--text);
    font-size: 0.92rem;
    font-weight: 500;
    text-align: right;
    word-break: break-all;
}

/* 地图 */
#map {
    height: 300px;
    border-radius: var(--radius-sm);
    margin-top: 12px;
    background: var(--border);
}

.no-map {
    color: var(--text-muted);
    font-size: 0.9rem;
    text-align: center;
    padding: 40px 0;
}

/* 下载按钮 */
.download-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 10px 20px;
    background: var(--accent);
    color: #fff;
    border: none;
    border-radius: var(--radius-sm);
    cursor: pointer;
    font-size: 0.9rem;
    font-weight: 600;
    font-family: var(--font);
    transition: background var(--transition);
    margin-top: 12px;
}

.download-btn:hover {
    background: var(--accent-hover);
}

/* 响应式 */
@media (max-width: 768px) {
    .gallery-grid {
        grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
        gap: 16px;
    }

    .gallery-header h1 {
        font-size: 1.8rem;
    }

    .detail-nav {
        flex-direction: column;
        align-items: stretch;
        text-align: center;
    }

    .metadata-panel {
        grid-template-columns: 1fr;
    }

    .photo-main img {
        max-height: 50vh;
    }
}

@media (max-width: 480px) {
    .gallery-grid {
        grid-template-columns: 1fr;
    }

    .gallery-container {
        padding: 20px 12px 40px;
    }
}
'''


def generate_index_html(photos, title):
    """生成画廊首页 HTML。"""
    photos_sorted = sorted(photos, key=lambda p: p['date_taken'], reverse=True)

    cards_html = []
    for p in photos_sorted:
        loc = p.get('location_summary', '') or '未知地点'
        camera = p.get('camera', '') or ''
        date = p.get('date_display', '') or ''
        pid = p['id']

        cards_html.append(f'''
            <a class="photo-card" href="photo.html?id={pid}">
                <div class="thumb-wrapper">
                    <img src="thumbs/{pid}.jpg" alt="{escape(p.get('filename', ''))}" loading="lazy">
                </div>
                <div class="card-info">
                    <div class="card-date">📷 {escape(date)}</div>
                    <div class="card-location">📍 {escape(loc)}</div>
                    <div class="card-camera">{escape(camera)}</div>
                </div>
            </a>
        ''')

    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{escape(title)} - 旅行照片画廊</title>
    <link rel="stylesheet" href="css/style.css">
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
</head>
<body>
    <div class="gallery-container">
        <header class="gallery-header">
            <h1>🌍 {escape(title)}</h1>
            <p class="subtitle">共 {len(photos_sorted)} 张照片 · {photos_sorted[-1]['date_display'] if photos_sorted else ''} ~ {photos_sorted[0]['date_display'] if photos_sorted else ''}</p>
        </header>
        <div class="gallery-grid">
            {''.join(cards_html)}
        </div>
    </div>
</body>
</html>
'''


def generate_photo_html(photos, total):
    """生成单张照片详情页 HTML（通过 JS 动态加载）。"""
    photos_sorted = sorted(photos, key=lambda p: p['date_taken'] or '')
    photos_json = json.dumps(photos_sorted, ensure_ascii=False, default=str)

    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>照片详情 - 旅行照片画廊</title>
    <link rel="stylesheet" href="css/style.css">
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
</head>
<body>
    <script>
        // 所有照片数据
        window.ALL_PHOTOS = {photos_json};
    </script>

    <div class="detail-container" id="app">
        <div id="loading" style="text-align:center;padding:100px 20px;color:var(--text-muted);font-size:1.2rem;">
            加载中...
        </div>
    </div>

    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script src="js/photo-detail.js"></script>
</body>
</html>
'''


def generate_photo_detail_js():
    """生成照片详情页的 JavaScript。"""
    return r'''
(function() {
    'use strict';

    var params = new URLSearchParams(window.location.search);
    var photoId = params.get('id');
    var photos = window.ALL_PHOTOS || [];

    if (!photoId || photos.length === 0) {
        document.getElementById('loading').innerHTML = '<p>未找到照片</p><p><a href="index.html" style="color:var(--accent)">返回画廊</a></p>';
        return;
    }

    // 查找当前照片
    var currentIndex = -1;
    var photo = null;
    for (var i = 0; i < photos.length; i++) {
        if (photos[i].id === photoId) {
            photo = photos[i];
            currentIndex = i;
            break;
        }
    }

    if (!photo) {
        document.getElementById('loading').innerHTML = '<p>未找到照片: ' + escapeHtml(photoId) + '</p><p><a href="index.html" style="color:var(--accent)">返回画廊</a></p>';
        return;
    }

    var prevPhoto = currentIndex > 0 ? photos[currentIndex - 1] : null;
    var nextPhoto = currentIndex < photos.length - 1 ? photos[currentIndex + 1] : null;

    // 转义 HTML
    function escapeHtml(str) {
        if (!str) return '';
        return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
    }

    // 构建页面
    function buildPage() {
        var prevBtn = prevPhoto
            ? '<a class="nav-btn" href="photo.html?id=' + prevPhoto.id + '">← 上一张</a>'
            : '<button class="nav-btn" disabled>← 上一张</button>';
        var nextBtn = nextPhoto
            ? '<a class="nav-btn" href="photo.html?id=' + nextPhoto.id + '">下一张 →</a>'
            : '<button class="nav-btn" disabled>下一张 →</button>';

        var metaRows = [];
        if (photo.date_display) metaRows.push({label: '拍摄日期', value: photo.date_display});
        if (photo.time_display) metaRows.push({label: '拍摄时间', value: photo.time_display});
        if (photo.camera) metaRows.push({label: '相机', value: photo.camera});
        if (photo.lens) metaRows.push({label: '镜头', value: photo.lens});
        if (photo.exposure) metaRows.push({label: '快门速度', value: photo.exposure});
        if (photo.aperture) metaRows.push({label: '光圈', value: photo.aperture});
        if (photo.iso) metaRows.push({label: 'ISO', value: photo.iso});
        if (photo.focal_length) metaRows.push({label: '焦距', value: photo.focal_length});
        if (photo.resolution) metaRows.push({label: '分辨率', value: photo.resolution});
        if (photo.filename) metaRows.push({label: '文件名', value: photo.filename});
        if (photo.file_size) {
            var size = photo.file_size;
            var sizeStr = size < 1048576 ? (size / 1024).toFixed(1) + ' KB' : (size / 1048576).toFixed(1) + ' MB';
            metaRows.push({label: '文件大小', value: sizeStr});
        }

        var metaRowsHtml = metaRows.map(function(r) {
            return '<div class="metadata-row"><span class="label">' + escapeHtml(r.label) + '</span><span class="value">' + escapeHtml(r.value) + '</span></div>';
        }).join('');

        var locationName = '';
        var locationAddress = '';
        if (photo.location) {
            locationName = escapeHtml(photo.location.location_name || '');
            locationAddress = escapeHtml(photo.location.display_name || '');
        } else if (photo.location_summary) {
            locationName = escapeHtml(photo.location_summary);
        }

        var mapHtml = '';
        if (photo.latitude && photo.longitude) {
            mapHtml = '<div id="map"></div>';
        } else {
            mapHtml = '<div class="no-map">📭 此照片未包含 GPS 位置信息</div>';
        }

        var html = ''
            + '<nav class="detail-nav">'
            + '  <a class="back-btn" href="index.html">← 返回画廊</a>'
            + '  <span class="photo-counter">' + (currentIndex + 1) + ' / ' + photos.length + '</span>'
            + '  <div class="nav-arrows">' + prevBtn + nextBtn + '</div>'
            + '</nav>'
            + '<div class="photo-main">'
            + '  <img src="photos/' + photoId + '.jpg" alt="' + escapeHtml(photo.filename || '') + '">'
            + '</div>'
            + '<div class="metadata-panel">'
            + '  <div class="metadata-section">'
            + '    <h3>📷 拍摄信息</h3>'
            + metaRowsHtml
            + '  </div>'
            + '  <div class="metadata-section">'
            + '    <h3>📍 拍摄地点</h3>'
            + (locationName ? '<p style="margin-bottom:4px;font-weight:600;">' + locationName + '</p>' : '')
            + (locationAddress ? '<p style="font-size:0.85rem;color:var(--text-muted);margin-bottom:8px;">' + locationAddress + '</p>' : '')
            + (photo.latitude && photo.longitude ? '<p style="font-size:0.82rem;color:var(--text-muted);">坐标: ' + photo.latitude.toFixed(6) + ', ' + photo.longitude.toFixed(6) + '</p>' : '')
            + mapHtml
            + '    <a class="download-btn" href="photos/' + photoId + '.jpg" download>⬇ 下载原图</a>'
            + '  </div>'
            + '</div>';

        document.getElementById('app').innerHTML = html;

        // 初始化地图
        if (photo.latitude && photo.longitude) {
            initMap(photo.latitude, photo.longitude, locationName);
        }

        // 键盘导航
        document.addEventListener('keydown', function(e) {
            if (e.key === 'ArrowLeft' && prevPhoto) {
                window.location.href = 'photo.html?id=' + prevPhoto.id;
            } else if (e.key === 'ArrowRight' && nextPhoto) {
                window.location.href = 'photo.html?id=' + nextPhoto.id;
            } else if (e.key === 'Escape') {
                window.location.href = 'index.html';
            }
        });
    }

    function initMap(lat, lon, title) {
        // Leaflet 可能还在加载
        var checkLeaflet = setInterval(function() {
            if (typeof L !== 'undefined') {
                clearInterval(checkLeaflet);
                renderMap(lat, lon, title);
            }
        }, 100);

        // 超时处理
        setTimeout(function() {
            clearInterval(checkLeaflet);
            if (typeof L === 'undefined') {
                var mapEl = document.getElementById('map');
                if (mapEl) {
                    mapEl.innerHTML = '<div class="no-map">地图加载失败，坐标: ' + lat.toFixed(6) + ', ' + lon.toFixed(6) + '</div>';
                }
            }
        }, 10000);
    }

    function renderMap(lat, lon, title) {
        var mapEl = document.getElementById('map');
        if (!mapEl) return;

        var map = L.map('map').setView([lat, lon], 13);

        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
            maxZoom: 19
        }).addTo(map);

        var marker = L.marker([lat, lon]).addTo(map);
        if (title) {
            marker.bindPopup(title).openPopup();
        }

        // 添加圆表示大致范围
        L.circle([lat, lon], {
            color: 'var(--accent)',
            fillColor: '#d4783b',
            fillOpacity: 0.15,
            radius: 500
        }).addTo(map);
    }

    // 更新页面标题
    document.title = (photo.date_display || '照片') + ' - 旅行照片画廊';

    buildPage();
})();
'''


# ============================================================
# 主逻辑
# ============================================================

def scan_photos(input_dir):
    """扫描目录中的照片文件。"""
    input_path = Path(input_dir)
    if not input_path.is_dir():
        print(f"错误: 目录不存在: {input_dir}")
        sys.exit(1)

    photos = []
    all_extensions = IMAGE_EXTENSIONS | RAW_EXTENSIONS

    for f in sorted(input_path.iterdir()):
        if f.is_file() and f.suffix.lower() in all_extensions:
            photos.append(f)

    if not photos:
        print(f"在 {input_dir} 中未找到照片文件")
        sys.exit(1)

    return photos


def generate_gallery(input_dir, output_dir, title="旅行记忆"):
    """生成完整的照片画廊网站。"""
    input_path = Path(input_dir)
    output_path = Path(output_dir)

    print(f"\n📸 旅行照片画廊生成器")
    print(f"   输入目录: {input_dir}")
    print(f"   输出目录: {output_dir}")
    print(f"   画廊标题: {title}")
    print()

    # 扫描照片
    print("🔍 正在扫描照片...")
    photo_files = scan_photos(input_dir)
    jpg_count = sum(1 for f in photo_files if f.suffix.lower() in IMAGE_EXTENSIONS)
    raw_count = sum(1 for f in photo_files if f.suffix.lower() in RAW_EXTENSIONS)
    print(f"   找到 {len(photo_files)} 张照片 (JPG/PNG等: {jpg_count}, RAW: {raw_count})")
    print()

    # 创建输出目录结构
    for subdir in ['thumbs', 'photos', 'css', 'js']:
        (output_path / subdir).mkdir(parents=True, exist_ok=True)

    # 处理每张照片
    print("📋 正在提取照片信息...")
    all_photos = []
    success_count = 0
    skip_count = 0

    for i, photo_file in enumerate(photo_files, 1):
        ext = photo_file.suffix.lower()
        photo_id = f"photo_{i:04d}"
        print(f"  [{i}/{len(photo_files)}] {photo_file.name}")

        # 提取元数据
        metadata = extract_photo_metadata(photo_file, output_path, photo_id)

        # 生成缩略图
        thumb_path = output_path / 'thumbs' / f'{photo_id}.jpg'
        if not generate_thumbnail(photo_file, thumb_path):
            skip_count += 1
            continue

        # 生成全尺寸图
        full_path = output_path / 'photos' / f'{photo_id}.jpg'
        if not resize_full_image(photo_file, full_path):
            skip_count += 1
            continue

        all_photos.append(metadata)
        success_count += 1

    print(f"\n✅ 成功处理: {success_count} 张, 跳过: {skip_count} 张")

    if not all_photos:
        print("没有成功处理的照片，退出。")
        sys.exit(1)

    # 生成 CSS
    print("\n🎨 正在生成样式文件...")
    css_path = output_path / 'css' / 'style.css'
    css_path.write_text(generate_css(), encoding='utf-8')

    # 生成 JS
    print("📜 正在生成脚本文件...")
    js_path = output_path / 'js' / 'photo-detail.js'
    js_path.write_text(generate_photo_detail_js(), encoding='utf-8')

    # 生成首页
    print("🏠 正在生成画廊首页...")
    index_path = output_path / 'index.html'
    index_path.write_text(generate_index_html(all_photos, title), encoding='utf-8')

    # 生成照片详情页（共享模板）
    print("🖼️  正在生成照片详情页...")
    photo_html_path = output_path / 'photo.html'
    photo_html_path.write_text(generate_photo_html(all_photos, len(all_photos)), encoding='utf-8')

    # 输出总结
    print(f"\n{'='*50}")
    print(f"✨ 画廊生成完成!")
    print(f"   输出目录: {output_path.absolute()}")
    print(f"   照片数量: {len(all_photos)}")
    print(f"   打开方式: 用浏览器打开 {output_path.absolute() / 'index.html'}")
    print(f"{'='*50}\n")


# ============================================================
# CLI 入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description='旅行照片画廊生成器 - 从照片目录生成精美的网页画廊',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例:
  python generate_gallery.py ~/Pictures/travel
  python generate_gallery.py ~/Pictures/japan -o ./my-gallery -t "日本之旅 2024"
  python generate_gallery.py D:\\照片\\西藏 -o D:\\gallery\\tibet --title "西藏之行"
        '''
    )

    parser.add_argument('input', help='照片所在目录')
    parser.add_argument('-o', '--output', default='./photo-gallery-output', help='输出目录 (默认: ./photo-gallery-output)')
    parser.add_argument('-t', '--title', default='旅行记忆', help='画廊标题 (默认: 旅行记忆)')

    args = parser.parse_args()
    generate_gallery(args.input, args.output, args.title)


if __name__ == '__main__':
    main()

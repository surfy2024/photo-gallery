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
from PIL import ImageOps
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

        # 自动应用 EXIF 方向标签，确保照片正向显示
        img = ImageOps.exif_transpose(img)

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

        # 自动应用 EXIF 方向标签，确保照片正向显示
        img = ImageOps.exif_transpose(img)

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
    grid-template-columns: repeat(var(--grid-cols, 3), 1fr);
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
        grid-template-columns: repeat(var(--grid-cols-768, 2), 1fr);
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

/* ============================================================
   交互功能样式
   ============================================================ */

/* ---- 标题编辑 ---- */

.gallery-header {
    position: relative;
}

.title-wrapper {
    display: inline-flex;
    align-items: center;
    gap: 10px;
}

.title-text {
    outline: none;
    border-radius: 4px;
    padding: 2px 8px;
    transition: background var(--transition);
}

.title-text:hover {
    background: rgba(212, 120, 59, 0.1);
}

.title-text:focus {
    background: rgba(212, 120, 59, 0.15);
    box-shadow: 0 0 0 2px var(--accent);
}

.edit-icon-btn {
    background: none;
    border: none;
    cursor: pointer;
    font-size: 1.1rem;
    color: var(--text-muted);
    padding: 4px 8px;
    border-radius: 4px;
    transition: all var(--transition);
    font-family: var(--font);
}

.edit-icon-btn:hover {
    color: var(--accent);
    background: rgba(212, 120, 59, 0.1);
}

/* ---- 照片卡片删除按钮 ---- */

.photo-card {
    position: relative;
}

.card-delete-btn {
    position: absolute;
    top: 8px;
    right: 8px;
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: rgba(0, 0, 0, 0.5);
    color: #fff;
    border: none;
    cursor: pointer;
    font-size: 0.85rem;
    display: flex;
    align-items: center;
    justify-content: center;
    opacity: 0;
    transition: opacity var(--transition), background var(--transition);
    z-index: 2;
}

.photo-card:hover .card-delete-btn {
    opacity: 1;
}

.card-delete-btn:hover {
    background: rgba(220, 53, 69, 0.85);
}

/* ---- 已删除照片计数栏 ---- */

.deleted-bar {
    text-align: center;
    padding: 12px 20px;
    margin-bottom: 24px;
    background: rgba(220, 53, 69, 0.08);
    border: 1px solid rgba(220, 53, 69, 0.2);
    border-radius: var(--radius-sm);
    font-size: 0.9rem;
    color: var(--text-secondary);
    display: none;
}

.deleted-bar.visible {
    display: block;
}

.deleted-bar .restore-btn {
    color: var(--accent);
    font-weight: 600;
    cursor: pointer;
    margin-left: 8px;
    text-decoration: underline;
}

/* ---- 详情页：旋转控制 ---- */

.rotate-controls {
    display: flex;
    gap: 8px;
    justify-content: center;
    margin-top: 16px;
}

.rotate-btn {
    padding: 8px 16px;
    border: 1px solid var(--border);
    background: var(--card-bg);
    border-radius: var(--radius-sm);
    cursor: pointer;
    font-size: 0.88rem;
    color: var(--text);
    transition: all var(--transition);
    font-family: var(--font);
    display: inline-flex;
    align-items: center;
    gap: 6px;
}

.rotate-btn:hover {
    border-color: var(--accent);
    color: var(--accent);
    background: rgba(212, 120, 59, 0.05);
}

.photo-main img.rotatable {
    transition: transform 0.3s ease;
}

/* ---- 详情页：编辑地点和备注 ---- */

.editable-field {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    margin-bottom: 12px;
}

.editable-field .field-label {
    color: var(--text-muted);
    font-size: 0.88rem;
    flex-shrink: 0;
    min-width: 60px;
    padding-top: 6px;
}

.editable-field .field-input {
    flex: 1;
    padding: 6px 10px;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    font-size: 0.92rem;
    font-family: var(--font);
    color: var(--text);
    background: var(--card-bg);
    transition: border-color var(--transition);
    width: 100%;
}

.editable-field .field-input:focus {
    outline: none;
    border-color: var(--accent);
    box-shadow: 0 0 0 2px rgba(212, 120, 59, 0.15);
}

.editable-field .field-input[readonly] {
    background: transparent;
    border-color: transparent;
    cursor: pointer;
}

.editable-field .field-input[readonly]:hover {
    background: rgba(212, 120, 59, 0.05);
    border-color: var(--border);
}

.notes-section {
    margin-top: 16px;
}

.notes-section h4 {
    font-size: 0.88rem;
    color: var(--text-muted);
    margin-bottom: 8px;
    font-weight: 500;
}

.notes-textarea {
    width: 100%;
    min-height: 80px;
    padding: 10px 12px;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    font-size: 0.92rem;
    font-family: var(--font);
    color: var(--text);
    background: var(--card-bg);
    resize: vertical;
    transition: border-color var(--transition);
    line-height: 1.5;
}

.notes-textarea:focus {
    outline: none;
    border-color: var(--accent);
    box-shadow: 0 0 0 2px rgba(212, 120, 59, 0.15);
}

.notes-textarea::placeholder {
    color: var(--text-muted);
}

/* ---- 详情页：删除按钮 ---- */

.delete-photo-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 10px 20px;
    background: #fff;
    color: #dc3545;
    border: 1px solid #dc3545;
    border-radius: var(--radius-sm);
    cursor: pointer;
    font-size: 0.9rem;
    font-weight: 600;
    font-family: var(--font);
    transition: all var(--transition);
    margin-top: 16px;
}

.delete-photo-btn:hover {
    background: #dc3545;
    color: #fff;
}

/* ---- 保存提示 ---- */

.save-toast {
    position: fixed;
    bottom: 24px;
    left: 50%;
    transform: translateX(-50%) translateY(100px);
    background: var(--text);
    color: #fff;
    padding: 10px 24px;
    border-radius: var(--radius-sm);
    font-size: 0.9rem;
    box-shadow: 0 4px 20px rgba(0, 0, 0, 0.2);
    transition: transform 0.3s ease;
    z-index: 9999;
    pointer-events: none;
}

.save-toast.visible {
    transform: translateX(-50%) translateY(0);
}

/* ---- 卡片备注 ---- */

.card-notes {
    font-size: 0.8rem;
    color: var(--text-secondary);
    background: rgba(212, 120, 59, 0.06);
    border-radius: 4px;
    padding: 4px 8px;
    margin-top: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    display: none;
}

.card-notes.visible {
    display: block;
}

/* ---- 存储模式指示器 ---- */

.storage-indicator {
    position: fixed;
    bottom: 12px;
    right: 12px;
    font-size: 0.72rem;
    color: var(--text-muted);
    background: var(--card-bg);
    padding: 4px 10px;
    border-radius: 20px;
    box-shadow: var(--shadow);
    z-index: 1000;
    display: flex;
    align-items: center;
    gap: 4px;
}

.storage-indicator .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #28a745;
}

.storage-indicator.local .dot {
    background: #ffc107;
}

/* ---- 分页 / 每页数量选择 ---- */

.photo-card.deleted-hidden {
    display: none !important;
}

.page-size-bar {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    margin-top: 8px;
    font-size: 0.88rem;
    color: var(--text-muted);
}

.page-size-bar label {
    font-weight: 500;
    white-space: nowrap;
}

.page-size-select {
    padding: 4px 10px;
    border: 1px solid var(--border);
    border-radius: var(--radius-sm);
    font-size: 0.85rem;
    font-family: var(--font);
    color: var(--text);
    background: var(--card-bg);
    cursor: pointer;
    transition: border-color var(--transition);
}

.page-size-select:hover,
.page-size-select:focus {
    border-color: var(--accent);
    outline: none;
}

.load-more-bar {
    text-align: center;
    padding: 24px 0 16px;
}

.load-more-btn {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 10px 28px;
    background: var(--card-bg);
    color: var(--accent);
    border: 1px solid var(--accent);
    border-radius: var(--radius-sm);
    cursor: pointer;
    font-size: 0.92rem;
    font-weight: 600;
    font-family: var(--font);
    transition: all var(--transition);
}

.load-more-btn:hover {
    background: var(--accent);
    color: #fff;
}

.load-more-info {
    margin-top: 8px;
    font-size: 0.8rem;
    color: var(--text-muted);
}

/* ---- 存储加载遮罩 ---- */

.storage-loading {
    position: fixed;
    inset: 0;
    background: var(--bg);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 9998;
    transition: opacity 0.3s ease;
}

.storage-loading.hidden {
    opacity: 0;
    pointer-events: none;
}

.storage-loading .spinner {
    width: 40px;
    height: 40px;
    border: 3px solid var(--border);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
}

@keyframes spin {
    to { transform: rotate(360deg); }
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
            <div class="photo-card" data-photo-id="{pid}">
                <button class="card-delete-btn" onclick="deletePhoto('{pid}', event)" title="删除照片">✕</button>
                <a href="photo.html?id={pid}">
                    <div class="thumb-wrapper">
                        <img src="thumbs/{pid}.jpg" alt="{escape(p.get('filename', ''))}" loading="lazy">
                    </div>
                    <div class="card-info">
                        <div class="card-date">📷 {escape(date)}</div>
                        <div class="card-location" data-original="{escape(loc)}">📍 {escape(loc)}</div>
                        <div class="card-notes" data-photo-id="{pid}"></div>
                        <div class="card-camera">{escape(camera)}</div>
                    </div>
                </a>
            </div>
        ''')

    photos_json = json.dumps(photos_sorted, ensure_ascii=False, default=str)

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
    <div class="storage-loading" id="storage-loading">
        <div class="spinner"></div>
    </div>
    <div class="gallery-container">
        <header class="gallery-header">
            <div class="title-wrapper">
                <h1>🌍 <span class="title-text" id="gallery-title" contenteditable="true" spellcheck="false">{escape(title)}</span></h1>
                <button class="edit-icon-btn" onclick="saveTitle()" title="保存标题">💾</button>
            </div>
            <p class="subtitle" id="gallery-subtitle">共 {len(photos_sorted)} 张照片 · {photos_sorted[-1]['date_display'] if photos_sorted else ''} ~ {photos_sorted[0]['date_display'] if photos_sorted else ''}</p>
            <div class="page-size-bar">
                <label>每行显示</label>
                <select class="page-size-select" id="grid-cols-select" onchange="changeGridCols(this.value)">
                    <option value="2">2 列</option>
                    <option value="3">3 列</option>
                    <option value="4">4 列</option>
                    <option value="5">5 列</option>
                    <option value="6">6 列</option>
                </select>
            </div>
        </header>
        <div class="deleted-bar" id="deleted-bar">
            🗑 已删除 <span id="deleted-count">0</span> 张照片
            <span class="restore-btn" onclick="restoreAllDeleted()">恢复全部</span>
        </div>
        <div class="gallery-grid" id="gallery-grid">
            {''.join(cards_html)}
        </div>
    </div>
    <div class="save-toast" id="save-toast">已保存</div>
    <div class="storage-indicator" id="storage-indicator" style="display:none;">
        <span class="dot"></span>
        <span id="storage-mode-text">加载中</span>
    </div>
    <script>
        var ALL_PHOTOS = {photos_json};
    </script>
    <script src="js/storage.js"></script>
    <script>
        // ---- 页面初始化 ----
        GalleryStorage.init().then(function() {{
            // 隐藏加载遮罩
            var loading = document.getElementById('storage-loading');
            if (loading) loading.classList.add('hidden');
            setTimeout(function() {{ if (loading) loading.style.display = 'none'; }}, 300);

            // 显示存储模式指示器
            var indicator = document.getElementById('storage-indicator');
            var modeText = document.getElementById('storage-mode-text');
            indicator.style.display = 'flex';
            if (GalleryStorage.isServerMode()) {{
                modeText.textContent = '数据已持久化';
                indicator.classList.remove('local');
            }} else {{
                modeText.textContent = '本地模式';
                indicator.classList.add('local');
            }}

            // 应用标题
            var savedTitle = GalleryStorage.getTitle();
            if (savedTitle) {{
                document.getElementById('gallery-title').textContent = savedTitle;
                document.title = savedTitle + ' - 旅行照片画廊';
            }}

            // 应用每张照片的用户数据
            applyUserDataToCards();

            // 更新删除计数
            updateDeletedBar();

            // 应用每行列数
            var savedCols = GalleryStorage.getColumns();
            var colsSelect = document.getElementById('grid-cols-select');
            if (colsSelect) colsSelect.value = String(savedCols);
            applyGridCols();
        }});

        // ---- 每行列数控制 ----
        function applyGridCols() {{
            var cols = GalleryStorage.getColumns();
            var grid = document.getElementById('gallery-grid');
            if (grid) {{
                grid.style.setProperty('--grid-cols', cols);
                // 在窄屏上自动限制列数
                var w = window.innerWidth;
                if (w <= 768) {{
                    grid.style.setProperty('--grid-cols-768', Math.min(cols, 2));
                }} else {{
                    grid.style.setProperty('--grid-cols-768', Math.min(cols, 2));
                }}
            }}
        }}

        function changeGridCols(value) {{
            var cols = parseInt(value);
            GalleryStorage.setColumns(cols);
            applyGridCols();
            showToast('每行 ' + cols + ' 列');
        }}

        // 窗口大小变化时重新应用（处理响应式）
        window.addEventListener('resize', function() {{
            applyGridCols();
        }});

        // ---- 将用户数据应用到卡片 ----
        function applyUserDataToCards() {{
            for (var i = 0; i < ALL_PHOTOS.length; i++) {{
                var pid = ALL_PHOTOS[i].id;
                var data = GalleryStorage.getPhotoData(pid);
                var card = document.querySelector('.photo-card[data-photo-id="' + pid + '"]');
                if (!card) continue;

                // 用户编辑的地点覆盖 EXIF 地点
                if (data.location) {{
                    var locEl = card.querySelector('.card-location');
                    if (locEl) locEl.textContent = '📍 ' + data.location;
                }}

                // 显示备注
                if (data.notes) {{
                    var notesEl = card.querySelector('.card-notes');
                    if (notesEl) {{
                        notesEl.textContent = '📝 ' + data.notes;
                        notesEl.classList.add('visible');
                    }}
                }}

                // 隐藏已删除的照片
                if (data.deleted) {{
                    card.classList.add('deleted-hidden');
                }}
            }}
        }}

        // ---- 标题编辑 ----
        function saveTitle() {{
            var titleEl = document.getElementById('gallery-title');
            var newTitle = titleEl.textContent.trim();
            if (newTitle) {{
                GalleryStorage.setTitle(newTitle);
                document.title = newTitle + ' - 旅行照片画廊';
                showToast('标题已保存');
            }}
        }}

        // 标题失焦时自动保存
        document.getElementById('gallery-title').addEventListener('blur', function() {{
            var newTitle = this.textContent.trim();
            var saved = GalleryStorage.getTitle();
            if (newTitle && newTitle !== saved) {{
                GalleryStorage.setTitle(newTitle);
                document.title = newTitle + ' - 旅行照片画廊';
                showToast('标题已保存');
            }}
        }});

        // 回车保存标题
        document.getElementById('gallery-title').addEventListener('keydown', function(e) {{
            if (e.key === 'Enter') {{
                e.preventDefault();
                this.blur();
            }}
        }});

        // ---- 删除功能 ----
        function deletePhoto(photoId, event) {{
            if (event) event.preventDefault();
            if (!confirm('确定要删除这张照片吗？可以在下方恢复。')) return;
            var data = GalleryStorage.getPhotoData(photoId);
            data.deleted = true;
            GalleryStorage.setPhotoData(photoId, data);
            // 隐藏卡片
            var card = document.querySelector('.photo-card[data-photo-id="' + photoId + '"]');
            if (card) card.classList.add('deleted-hidden');
            updateDeletedBar();
            showToast('已删除');
        }}

        function restoreAllDeleted() {{
            if (!confirm('确定要恢复所有已删除的照片吗？')) return;
            for (var i = 0; i < ALL_PHOTOS.length; i++) {{
                var pid = ALL_PHOTOS[i].id;
                var data = GalleryStorage.getPhotoData(pid);
                if (data.deleted) {{
                    data.deleted = false;
                    GalleryStorage.setPhotoData(pid, data);
                    var card = document.querySelector('.photo-card[data-photo-id="' + pid + '"]');
                    if (card) card.classList.remove('deleted-hidden');
                }}
            }}
            updateDeletedBar();
            showToast('已恢复全部');
        }}

        function updateDeletedBar() {{
            var count = 0;
            for (var i = 0; i < ALL_PHOTOS.length; i++) {{
                var data = GalleryStorage.getPhotoData(ALL_PHOTOS[i].id);
                if (data.deleted) count++;
            }}
            var bar = document.getElementById('deleted-bar');
            var countEl = document.getElementById('deleted-count');
            if (count > 0) {{
                bar.classList.add('visible');
                countEl.textContent = count;
            }} else {{
                bar.classList.remove('visible');
            }}
            // 更新副标题
            var visible = ALL_PHOTOS.length - count;
            var subtitle = document.getElementById('gallery-subtitle');
            var firstDate = ALL_PHOTOS[ALL_PHOTOS.length - 1] ? ALL_PHOTOS[ALL_PHOTOS.length - 1].date_display : '';
            var lastDate = ALL_PHOTOS[0] ? ALL_PHOTOS[0].date_display : '';
            subtitle.textContent = '共 ' + visible + ' 张照片' + (count > 0 ? ' (已删除 ' + count + ' 张)' : '') + ' · ' + firstDate + ' ~ ' + lastDate;
        }}

        // ---- Toast 提示 ----
        var toastTimer = null;
        function showToast(msg) {{
            var toast = document.getElementById('save-toast');
            toast.textContent = msg;
            toast.classList.add('visible');
            if (toastTimer) clearTimeout(toastTimer);
            toastTimer = setTimeout(function() {{
                toast.classList.remove('visible');
            }}, 2000);
        }}

        // ---- 从详情页返回时刷新数据 ----
        window.addEventListener('pageshow', function(event) {{
            GalleryStorage.reload().then(function() {{
                applyUserDataToCards();
                updateDeletedBar();
                var savedCols = GalleryStorage.getColumns();
                var colsSelect = document.getElementById('grid-cols-select');
                if (colsSelect) colsSelect.value = String(savedCols);
                applyGridCols();
            }});
        }});
    </script>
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
    <div class="save-toast" id="save-toast">已保存</div>
    <div class="storage-indicator" id="storage-indicator" style="display:none;">
        <span class="dot"></span>
        <span id="storage-mode-text">加载中</span>
    </div>

    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script src="js/storage.js"></script>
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

    // ---- Toast 提示 ----
    var toastTimer = null;
    function showToast(msg) {
        var toast = document.getElementById('save-toast');
        if (!toast) {
            toast = document.createElement('div');
            toast.className = 'save-toast';
            toast.id = 'save-toast';
            document.body.appendChild(toast);
        }
        toast.textContent = msg;
        toast.classList.add('visible');
        if (toastTimer) clearTimeout(toastTimer);
        toastTimer = setTimeout(function() {
            toast.classList.remove('visible');
        }, 2000);
    }

    // ---- 旋转功能 ----
    var userRotation = 0;

    function applyRotation() {
        var img = document.getElementById('main-photo');
        if (img) {
            img.style.transform = 'rotate(' + userRotation + 'deg)';
        }
        var rotLabel = document.getElementById('rotation-label');
        if (rotLabel) rotLabel.textContent = '旋转: ' + userRotation + '°';
    }

    function rotatePhoto(direction) {
        userRotation = (userRotation + direction + 360) % 360;
        var data = GalleryStorage.getPhotoData(photoId);
        data.rotation = userRotation;
        GalleryStorage.setPhotoData(photoId, data);
        applyRotation();
        showToast('已旋转 ' + userRotation + '°');
    }

    // ---- 地点编辑 ----
    function saveLocation() {
        var input = document.getElementById('location-input');
        if (input) {
            var data = GalleryStorage.getPhotoData(photoId);
            data.location = input.value.trim();
            GalleryStorage.setPhotoData(photoId, data);
            showToast('地点已保存');
        }
    }

    // ---- 备注编辑 ----
    function saveNotes() {
        var textarea = document.getElementById('notes-input');
        if (textarea) {
            var data = GalleryStorage.getPhotoData(photoId);
            data.notes = textarea.value.trim();
            GalleryStorage.setPhotoData(photoId, data);
            showToast('备注已保存');
        }
    }

    // ---- 删除功能 ----
    function deletePhoto() {
        if (!confirm('确定要删除这张照片吗？可以在画廊首页恢复。')) return;
        var data = GalleryStorage.getPhotoData(photoId);
        data.deleted = true;
        GalleryStorage.setPhotoData(photoId, data);
        window.location.href = 'index.html';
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

        // 原始 GPS 地点信息
        var gpsLocationName = '';
        var gpsLocationAddress = '';
        if (photo.location) {
            gpsLocationName = photo.location.location_name || '';
            gpsLocationAddress = photo.location.display_name || '';
        } else if (photo.location_summary) {
            gpsLocationName = photo.location_summary;
        }

        // 用户自定义地点（优先显示）
        var userData = GalleryStorage.getPhotoData(photoId);
        var userLocation = userData.location || '';
        var userNotes = userData.notes || '';
        userRotation = userData.rotation || 0;
        var displayLocation = userLocation || gpsLocationName;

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
            // 主图片 + 旋转控制
            + '<div class="photo-main">'
            + '  <img id="main-photo" class="rotatable" src="photos/' + photoId + '.jpg" alt="' + escapeHtml(photo.filename || '') + '">'
            + '  <div class="rotate-controls">'
            + '    <button class="rotate-btn" onclick="rotatePhoto(-90)">↺ 向左旋转</button>'
            + '    <button class="rotate-btn" onclick="rotatePhoto(90)">↻ 向右旋转</button>'
            + '    <span id="rotation-label" style="font-size:0.82rem;color:var(--text-muted);align-self:center;">旋转: ' + userRotation + '°</span>'
            + '  </div>'
            + '</div>'
            + '<div class="metadata-panel">'
            // 拍摄信息
            + '  <div class="metadata-section">'
            + '    <h3>📷 拍摄信息</h3>'
            + metaRowsHtml
            + '  </div>'
            // 拍摄地点（可编辑）
            + '  <div class="metadata-section">'
            + '    <h3>📍 拍摄地点</h3>'
            // 可编辑的地点输入框
            + '    <div class="editable-field">'
            + '      <span class="field-label">地点</span>'
            + '      <input type="text" class="field-input" id="location-input" value="' + escapeHtml(displayLocation) + '" placeholder="点击输入拍摄地点..." onblur="saveLocation()">'
            + '    </div>'
            // GPS 原始信息（如果有）
            + (gpsLocationAddress ? '<p style="font-size:0.82rem;color:var(--text-muted);margin-bottom:8px;">GPS 地址: ' + escapeHtml(gpsLocationAddress) + '</p>' : '')
            + (photo.latitude && photo.longitude ? '<p style="font-size:0.82rem;color:var(--text-muted);">坐标: ' + photo.latitude.toFixed(6) + ', ' + photo.longitude.toFixed(6) + '</p>' : '')
            + mapHtml
            // 下载按钮
            + '    <a class="download-btn" href="photos/' + photoId + '.jpg" download>⬇ 下载原图</a>'
            // 备注
            + '    <div class="notes-section">'
            + '      <h4>📝 备注</h4>'
            + '      <textarea class="notes-textarea" id="notes-input" placeholder="点击添加备注..." onblur="saveNotes()">' + escapeHtml(userNotes) + '</textarea>'
            + '    </div>'
            // 删除按钮
            + '    <button class="delete-photo-btn" onclick="deletePhoto()">🗑 删除此照片</button>'
            + '  </div>'
            + '</div>';

        document.getElementById('app').innerHTML = html;

        // 应用旋转
        applyRotation();

        // 初始化地图
        if (photo.latitude && photo.longitude) {
            initMap(photo.latitude, photo.longitude, displayLocation);
        }

        // 键盘导航
        document.addEventListener('keydown', function(e) {
            // 如果焦点在输入框中，不触发导航
            var activeTag = document.activeElement ? document.activeElement.tagName : '';
            if (activeTag === 'INPUT' || activeTag === 'TEXTAREA') return;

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

    // 暴露函数供 onclick 调用
    window.rotatePhoto = rotatePhoto;
    window.saveLocation = saveLocation;
    window.saveNotes = saveNotes;
    window.deletePhoto = deletePhoto;

    // 更新页面标题
    document.title = (photo.date_display || '照片') + ' - 旅行照片画廊';

    // ---- 等待存储初始化后渲染页面 ----
    GalleryStorage.init().then(function() {
        // 显示存储模式指示器
        var indicator = document.getElementById('storage-indicator');
        var modeText = document.getElementById('storage-mode-text');
        if (indicator) {
            indicator.style.display = 'flex';
            if (GalleryStorage.isServerMode()) {
                modeText.textContent = '数据已持久化';
                indicator.classList.remove('local');
            } else {
                modeText.textContent = '本地模式';
                indicator.classList.add('local');
            }
        }
        buildPage();
    });
})();
'''

def generate_storage_js():
    """生成共享存储模块 JavaScript。

    双模式存储：优先使用服务器 API（HTTP 模式下）持久化到磁盘文件，
    回退到 localStorage（file:// 模式下）。
    """
    return r'''
/**
 * GalleryStorage - 照片画廊共享存储模块
 *
 * 双模式存储：
 * - HTTP 模式（通过 server.py 访问）：数据持久化到 user-data.json 文件
 * - file:// 模式（直接打开 HTML）：数据存储在 localStorage
 *
 * 即使清除浏览器数据，只要通过 server.py 访问，数据仍然保留在磁盘上。
 * 首次从 file:// 切换到 server 模式时，localStorage 中的数据会自动迁移到服务器。
 */
var GalleryStorage = (function() {
    var data = {};          // 内存中的所有用户数据
    var useServer = false;  // 是否使用服务器模式
    var initPromise = null; // 初始化 Promise（防止重复初始化）

    // 检测是否通过 HTTP 访问（即 server.py 在运行）
    function isHttpMode() {
        return window.location.protocol === 'http:' || window.location.protocol === 'https:';
    }

    // 从 localStorage 读取所有数据（不修改 localStorage）
    function readFromLocalStorage() {
        var result = {};
        for (var i = 0; i < localStorage.length; i++) {
            var key = localStorage.key(i);
            if (key === 'gallery_title') {
                result._title = localStorage.getItem(key);
            } else if (key === 'gallery_grid_cols') {
                result._gridCols = parseInt(localStorage.getItem(key)) || 3;
            } else if (key && key.indexOf('photo_') === 0) {
                try {
                    result[key.substring(6)] = JSON.parse(localStorage.getItem(key));
                } catch(e) {}
            }
        }
        return result;
    }

    // 从服务器加载数据
    function loadFromServer() {
        return fetch('/api/data', { cache: 'no-store' })
            .then(function(resp) {
                if (!resp.ok) throw new Error('Server error: ' + resp.status);
                return resp.json();
            })
            .then(function(serverData) {
                serverData = serverData || {};
                var serverEmpty = Object.keys(serverData).length === 0;

                // 读取 localStorage 数据（用于迁移）
                var localData = readFromLocalStorage();
                var hasLocalData = Object.keys(localData).length > 0;

                if (serverEmpty && hasLocalData) {
                    // 迁移场景：服务器无数据但 localStorage 有数据
                    // 将 localStorage 数据迁移到服务器
                    data = localData;
                    saveToServer();
                } else {
                    // 正常场景：使用服务器数据
                    data = serverData;
                }

                useServer = true;
                // 同步到 localStorage 作为缓存
                syncToLocalStorage();
            });
    }

    // 从 localStorage 加载数据
    function loadFromLocalStorage() {
        data = readFromLocalStorage();
        useServer = false;
    }

    // 将内存数据同步到 localStorage（作为缓存）
    function syncToLocalStorage() {
        // 清除旧的 photo_ 开头的 key 和 gallery_title
        var keysToRemove = [];
        for (var i = 0; i < localStorage.length; i++) {
            var key = localStorage.key(i);
            if (key && (key.indexOf('photo_') === 0 || key === 'gallery_title' || key === 'gallery_grid_cols')) {
                keysToRemove.push(key);
            }
        }
        for (var j = 0; j < keysToRemove.length; j++) {
            localStorage.removeItem(keysToRemove[j]);
        }

        // 写入新数据
        for (var pid in data) {
            if (pid === '_title') {
                localStorage.setItem('gallery_title', data[pid]);
            } else if (pid === '_gridCols') {
                localStorage.setItem('gallery_grid_cols', String(data[pid]));
            } else {
                localStorage.setItem('photo_' + pid, JSON.stringify(data[pid]));
            }
        }
    }

    // 保存数据到服务器
    function saveToServer() {
        if (!useServer) return;
        var body = JSON.stringify(data);
        fetch('/api/data', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: body
        }).catch(function(e) {
            console.warn('服务器保存失败，数据已保存在本地缓存中:', e);
        });
    }

    // 保存数据（localStorage 立即保存 + 服务器异步保存）
    function persist() {
        // 立即同步到 localStorage
        syncToLocalStorage();
        // 立即保存到服务器（本地服务器响应快，不需要防抖）
        saveToServer();
    }

    // 页面卸载时确保数据保存到服务器
    window.addEventListener('beforeunload', function() {
        if (useServer && data) {
            try {
                navigator.sendBeacon('/api/data',
                    new Blob([JSON.stringify(data)], { type: 'application/json' }));
            } catch(e) {}
        }
    });

    return {
        /**
         * 初始化存储。返回 Promise，完成后可安全读取数据。
         * 在 HTTP 模式下会从服务器加载数据；在 file:// 模式下从 localStorage 加载。
         * 首次从 file:// 切换到 server 模式时，自动迁移 localStorage 数据。
         */
        init: function() {
            if (initPromise) return initPromise;
            initPromise = new Promise(function(resolve) {
                if (isHttpMode()) {
                    loadFromServer().then(resolve).catch(function() {
                        // 服务器不可用，回退到 localStorage
                        loadFromLocalStorage();
                        resolve();
                    });
                } else {
                    loadFromLocalStorage();
                    resolve();
                }
            });
            return initPromise;
        },

        /**
         * 重新加载数据（从详情页返回时调用）。
         */
        reload: function() {
            initPromise = null;
            return this.init();
        },

        /**
         * 获取单张照片的用户数据。
         */
        getPhotoData: function(pid) {
            return data[pid] || {};
        },

        /**
         * 设置单张照片的用户数据并持久化。
         */
        setPhotoData: function(pid, photoData) {
            data[pid] = photoData;
            persist();
        },

        /**
         * 获取画廊标题。
         */
        getTitle: function() {
            return data._title || null;
        },

        /**
         * 设置画廊标题并持久化。
         */
        setTitle: function(title) {
            data._title = title;
            persist();
        },

        /**
         * 获取每行显示的列数。默认 3。
         */
        getColumns: function() {
            return data._gridCols !== undefined ? data._gridCols : 3;
        },

        /**
         * 设置每行显示的列数并持久化。
         */
        setColumns: function(cols) {
            data._gridCols = cols;
            persist();
        },

        /**
         * 是否使用服务器模式（数据持久化到磁盘）。
         */
        isServerMode: function() {
            return useServer;
        },

        /**
         * 获取所有用户数据（用于调试）。
         */
        getAllData: function() {
            return data;
        }
    };
})();
'''

def generate_server_py():
    """生成本地服务器脚本。

    使用 Python 标准库提供：
    - 静态文件服务（画廊网页）
    - GET /api/data：读取 user-data.json
    - POST /api/data：写入 user-data.json

    用户运行 `python server.py` 后通过 http://localhost:8000 访问画廊，
    所有编辑数据将持久化到 user-data.json 文件，清除浏览器数据后仍然保留。
    """
    return r'''#!/usr/bin/env python3
"""
照片画廊本地服务器

提供静态文件服务和用户数据持久化 API。
用户数据保存在 user-data.json 文件中，清除浏览器数据后仍然保留。

用法:
    python server.py [端口号]

然后用浏览器打开 http://localhost:8000
"""

import os
import sys
import json
import subprocess
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse

# 数据文件路径（与本脚本同目录）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(SCRIPT_DIR, 'user-data.json')


class GalleryHandler(SimpleHTTPRequestHandler):
    """处理静态文件和用户数据 API 的请求处理器。"""

    def __init__(self, *args, **kwargs):
        # 设置静态文件根目录为脚本所在目录
        super().__init__(*args, directory=SCRIPT_DIR, **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == '/api/data':
            self._handle_get_data()
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == '/api/data':
            self._handle_post_data()
        else:
            self.send_error(404, 'Not Found')

    def do_OPTIONS(self):
        """处理 CORS 预检请求。"""
        self.send_response(200)
        self._send_cors_headers()
        self.end_headers()

    def _send_cors_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def _handle_get_data(self):
        """读取 user-data.json 并返回。"""
        try:
            if os.path.exists(DATA_FILE):
                with open(DATA_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            else:
                data = {}
        except Exception as e:
            data = {}

        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def _handle_post_data(self):
        """接收用户数据并保存到 user-data.json。"""
        try:
            content_length = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(content_length)
            data = json.loads(body.decode('utf-8'))

            with open(DATA_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            response = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(response)))
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(response)
        except Exception as e:
            error = json.dumps({'error': str(e)}).encode('utf-8')
            self.send_response(500)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(error)))
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(error)

    def log_message(self, format, *args):
        # 简化日志输出
        msg = format % args
        if '/api/' in msg:
            sys.stderr.write("%s - %s\n" % (self.log_date_time_string(), msg))
        # 静态文件请求不打印日志（减少噪音）


def find_free_port(default_port=8000):
    """查找可用端口。"""
    import socket
    for port in range(default_port, default_port + 10):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(('0.0.0.0', port))
                return port
        except OSError:
            continue
    return default_port


def open_browser(url):
    """跨平台打开浏览器。"""
    try:
        if sys.platform == 'win32':
            os.startfile(url)
        elif sys.platform == 'darwin':
            subprocess.Popen(['open', url])
        else:
            subprocess.Popen(['xdg-open', url])
    except Exception:
        pass


def main():
    port = 8000
    if len(sys.argv) > 1:
        try:
            port = int(sys.argv[1])
        except ValueError:
            pass

    port = find_free_port(port)

    server = HTTPServer(('0.0.0.0', port), GalleryHandler)

    print()
    print('=' * 50)
    print('  照片画廊服务器')
    print('=' * 50)
    print()
    print('  访问地址: http://localhost:%d' % port)
    print('  数据文件: %s' % DATA_FILE)
    print()
    print('  所有编辑（标题、地点、备注、旋转、删除）')
    print('  将保存在 user-data.json 文件中，')
    print('  清除浏览器数据后仍然保留。')
    print()
    print('  按 Ctrl+C 停止服务器')
    print('=' * 50)
    print()

    # 自动打开浏览器
    open_browser('http://localhost:%d' % port)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n服务器已停止')
        server.server_close()
        sys.exit(0)


if __name__ == '__main__':
    main()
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

    # 生成共享存储模块
    storage_js_path = output_path / 'js' / 'storage.js'
    storage_js_path.write_text(generate_storage_js(), encoding='utf-8')

    # 生成首页
    print("🏠 正在生成画廊首页...")
    index_path = output_path / 'index.html'
    index_path.write_text(generate_index_html(all_photos, title), encoding='utf-8')

    # 生成照片详情页（共享模板）
    print("🖼️  正在生成照片详情页...")
    photo_html_path = output_path / 'photo.html'
    photo_html_path.write_text(generate_photo_html(all_photos, len(all_photos)), encoding='utf-8')

    # 生成本地服务器脚本
    print("🖥️  正在生成本地服务器脚本...")
    server_path = output_path / 'server.py'
    server_path.write_text(generate_server_py(), encoding='utf-8')

    # 输出总结
    print(f"\n{'='*50}")
    print(f"✨ 画廊生成完成!")
    print(f"   输出目录: {output_path.absolute()}")
    print(f"   照片数量: {len(all_photos)}")
    print(f"")
    print(f"   📂 直接浏览（数据保存在浏览器）:")
    print(f"      用浏览器打开 {output_path.absolute() / 'index.html'}")
    print(f"")
    print(f"   🖥️  推荐方式（数据持久化到文件，清除浏览器数据不丢失）:")
    print(f"      python {output_path.absolute() / 'server.py'}")
    print(f"      然后浏览器打开 http://localhost:8000")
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

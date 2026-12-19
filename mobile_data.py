"""Bingkai sementara, arsip per perangkat, dan laporan Walkable AI Mobile."""
import base64
import hashlib
import io
import json
import math
import secrets
import tempfile
from datetime import datetime

import cv2
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from analisis_langsung import analyze
from media import OUT, atomic, save_json
from tampilan_langsung import box_color, font

ARCHIVE = OUT / "mobile" / "pemeriksaan"


def decode(data, live):
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "HEIF"]) as im:
            if im.width * im.height > 32_000_000 or min(im.size) < 32:
                raise ValueError("Ukuran foto di luar batas. Gunakan foto hingga 32 MP.")
            im.draft("RGB", (1280, 960))
            image = ImageOps.exif_transpose(im).convert("RGB")
    except (KeyError, OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("Foto tidak terbaca. Coba JPG, PNG, WebP, atau HEIC.") from exc
    if live:
        image.thumbnail((720, 720))
    return image


def location(raw):
    if not raw:
        return None
    try:
        lat, lon, acc = map(float, raw.split(","))
        if abs(lat) <= 90 and abs(lon) <= 180 and 0 <= acc and math.isfinite(acc):
            return dict(lat=round(lat, 6), lon=round(lon, 6), accuracy=round(acc, 1))
    except ValueError:
        pass
    raise ValueError("Koordinat lokasi tidak valid.")


def summary(result):
    return dict(condition=result.condition, summary=result.summary_text,
                obstacles=result.obstacles, damage=result.damage_count if result.obstacles is not None else None,
                puddles=result.puddle_count if result.obstacles is not None else None,
                hazards=result.hazard_names)


def annotation(result):
    w, h = result.image.size
    mask = Image.fromarray(result.sidewalk.astype("uint8") * 85)
    layer = Image.new("RGBA", (w, h), "#14b8a6")
    layer.putalpha(mask)
    boxes = [dict(name=item["kategori"], rect=item["kotak"], color=box_color(item),
                  hazard=bool(item.get("berpotensi_hambatan")),
                  note=item.get("keterangan", ""))
             for item in result.objects]
    return layer, boxes


def preview(result):
    layer, boxes = annotation(result)
    layer.thumbnail((360, 360), Image.Resampling.NEAREST)
    buf = io.BytesIO()
    layer.save(buf, "PNG")
    return dict(**summary(result), size=result.image.size, boxes=boxes,
                mask=base64.b64encode(buf.getvalue()).decode("ascii"))


def marked(result):
    layer, boxes = annotation(result)
    image = result.image.copy()
    image.paste(layer, mask=layer)
    draw = ImageDraw.Draw(image)
    size = max(11, round(min(image.size) * .024))
    face = font(size, True)
    for box in boxes:
        x, y, right, bottom = box["rect"]
        if right <= x or bottom <= y:
            continue
        draw.rectangle((x, y, right, bottom), outline=box["color"], width=max(2, size//6))
        width = int(draw.textlength(box["name"], font=face)) + 12
        left = max(0, min(x, image.width-width))
        top = max(0, y-size-9)
        draw.rounded_rectangle((left, top, left+width, top+size+9), radius=4, fill=box["color"])
        draw.text((left+6, top+3), box["name"], font=face,
                  fill="white" if box["color"] == "#2563EB" else "#10191C")
    return image


def folder(device):
    return ARCHIVE / hashlib.sha256(device.encode()).hexdigest()


def inspect_photo(device, data, mode, coordinates):
    live = mode == "live"
    gps = None if live else location(coordinates)
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    result = analyze(decode(data, live), live=live)
    if live:
        return preview(result)
    key = secrets.token_hex(12)
    record = dict(**summary(result), id=key, time=stamp, gps=gps, source=mode,
                  objects=[o["kategori"] for o in result.objects],
                  items=[dict(name=o["kategori"], hazard=bool(o.get("berpotensi_hambatan")),
                              note=o.get("keterangan", "")) for o in result.objects])
    dest = folder(device)
    with atomic(dest / (key+".jpg"), binary=True) as out:
        marked(result).save(out, format="JPEG", quality=90)
    save_json(dest / (key+".json"), record)
    return record


def inspect_video(device, source_data, mode, coordinates, mime=""):
    import os
    from pathlib import Path
    gps = location(coordinates)
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    own_temp = not isinstance(source_data, Path)
    if own_temp:
        suffix = ".webm" if "webm" in mime.lower() else ".mov" if "quicktime" in mime.lower() else ".mp4"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(source_data)
            tmp_path = tmp.name
    else:
        tmp_path = str(source_data)
    try:
        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            raise ValueError("Video tidak terbaca. Coba format MP4 atau WebM.")
        try:
            fps = cap.get(cv2.CAP_PROP_FPS)
            if not 0 < fps <= 240:
                fps = 30.0
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if total > 1:
                step = max(1, total // 6)
                indices = list(range(0, total, step))[:6]
                duration = round(total / fps, 1)
            else:
                indices = []
                duration = None
            samples = []
            if indices:
                for idx in indices:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                    ok, frame = cap.read()
                    if ok:
                        samples.append(frame)
            else:
                # Fallback jika header WebM/MP4 tidak melaporkan jumlah frame.
                raw_frames = []
                while len(raw_frames) < 180:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    raw_frames.append(frame)
                if raw_frames:
                    step = max(1, len(raw_frames) // 6)
                    samples = raw_frames[::step][:6]
                    duration = round(len(raw_frames) / fps, 1)
        finally:
            cap.release()
    finally:
        if own_temp:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    if not samples:
        raise ValueError("Video kosong atau tidak dapat dianalisis.")
    results = []
    for frame in samples:
        h, w = frame.shape[:2]
        scale = min(1.0, 960 / w, 720 / h)
        if scale < 1.0:
            frame = cv2.resize(frame, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
        rgb = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        results.append(analyze(rgb, live=True))
    best = max(results, key=lambda r: (r.obstacles is not None, r.hazard_count or 0, len(r.objects)))
    sidewalk_frames = sum(r.obstacles is not None for r in results)
    items_map = {}
    for r in results:
        for obj in r.objects:
            name = obj["kategori"]
            hazard = bool(obj.get("berpotensi_hambatan"))
            note = obj.get("keterangan", "")
            prev = items_map.get(name)
            if prev is None or (hazard and not prev["hazard"]):
                items_map[name] = dict(name=name, hazard=hazard, note=note)
    items = sorted(items_map.values(), key=lambda x: not x["hazard"])
    hazards = [i["name"] for i in items if i["hazard"]]
    condition = "Deteksi berhasil" if sidewalk_frames else "Trotoar tidak terdeteksi"
    if not sidewalk_frames:
        summary_text = "Arahkan kamera ke trotoar"
    elif hazards:
        summary_text = "Ditemukan: " + ", ".join(hazards)
    else:
        summary_text = "Tidak ada hambatan terdeteksi"
    key = secrets.token_hex(12)
    record = dict(
        id=key, time=stamp, gps=gps, source=mode, media_type="video",
        frames=len(results), duration=duration,
        condition=condition, summary=summary_text,
        obstacles=sum(1 for i in items if i["hazard"]),
        damage=max((r.damage_count for r in results), default=0) if sidewalk_frames else None,
        puddles=max((r.puddle_count for r in results), default=0) if sidewalk_frames else None,
        hazards=hazards,
        objects=[i["name"] for i in items],
        items=items,
    )
    dest = folder(device)
    with atomic(dest / (key + ".jpg"), binary=True) as out:
        marked(best).save(out, format="JPEG", quality=90)
    save_json(dest / (key + ".json"), record)
    return record


def history(device):
    records = [json.loads(path.read_text(encoding="utf-8")) for path in folder(device).glob("*.json")]
    return sorted(records, key=lambda row: row["time"], reverse=True)


def show(n, suffix=""):
    return "-" if n is None else str(n)+suffix


def report(device, records):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle("Walkable AI | Pemeriksaan trotoar")
    for number, row in enumerate(records, 1):
        def label(x, y, text, size=11, bold=False, ink="#123432"):
            pdf.setFillColor(ink)
            pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
            pdf.drawString(x, y, text)
        label(42, 788, "Walkable AI", 17, True, "#087b70")
        label(440, 788, "LAPORAN TROTOAR", 10, True)
        stamp = datetime.fromisoformat(row["time"])
        origins = {"camera": "Kamera", "gallery": "Galeri",
                   "video-record": "Rekam video", "video-gallery": "Upload video"}
        origin = origins.get(row["source"], "Galeri")
        if row.get("media_type") == "video" and row.get("frames"):
            origin += f" ({row['frames']} sampel)"
        label(42, 744, row["condition"], 25, True)
        label(42, 720, stamp.strftime("%d/%m/%Y    %H:%M:%S   UTC%z") + "    /    " + origin)
        photo = folder(device) / (row["id"]+".jpg")
        pdf.drawImage(ImageReader(str(photo)), 42, 316, 511, 385, preserveAspectRatio=True)
        label(42, 282, "Objek & kondisi terdeteksi", 11, True)
        items = row.get("items") or [dict(name=name, hazard=False, note="") for name in dict.fromkeys(row.get("objects", []))]
        if items:
            y = 262
            for item in items[:8]:
                tag = item.get("note") or ("Berpotensi menghambat" if item.get("hazard") else "")
                text = f"- {item['name']}: {tag}" if tag else f"- {item['name']}"
                label(42, y, text[:95], 10, bold=bool(item.get("hazard")))
                y -= 15
            if len(items) > 8:
                label(42, y, f"+ {len(items) - 8} objek lainnya", 9)
        else:
            label(42, 262, "Tidak ada objek terdeteksi.", 10)
        gps = row["gps"]
        place = (f'{gps["lat"]:.6f}, {gps["lon"]:.6f}    (+/- {gps["accuracy"]} m)'
                 if gps else "Tidak disertakan")
        label(42, 114, "Lokasi saat pemeriksaan", 11, True)
        label(42, 98, place, 10)
        label(42, 72, "Toska menandai area trotoar. Hasil berupa deteksi visual untuk pemeriksaan awal.", 9)
        label(42, 40, row["id"], 9)
        label(493, 40, f'{number} / {len(records)}', 10)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()

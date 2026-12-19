"""Inventaris dan koordinat asli sesudah orientasi tampilan diterapkan."""
import csv
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

import cv2
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()
ROOT = Path(__file__).resolve().parent
RAW = ROOT / "dataset/raw"
INVENTORY = ROOT / "dataset/inventaris.csv"
OUT = ROOT / "hasil"
PHOTOS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}
VIDEOS = {".mp4", ".mov", ".avi", ".mkv", ".m4v"}
FIELDS = "id path jenis lebar tinggi durasi_detik fps total_frame ruas sesi catatan_baca".split()


@contextmanager
def atomic(path, binary=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    options = {} if binary else {"encoding": "utf-8", "newline": ""}
    temp = tempfile.NamedTemporaryFile(mode="wb" if binary else "w", dir=path.parent,
                                       delete=False, suffix=".tmp", **options)
    try:
        with temp:
            yield temp
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, data):
    with atomic(path) as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)


def write_csv(path, rows, fields):
    with atomic(path) as f:
        f.write("\ufeff")
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def inventory():
    if not INVENTORY.exists():
        return []
    with INVENTORY.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


@contextmanager
def capture(path):
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError(f"Video gagal dibuka: {path.name}")
        yield cap
    finally:
        cap.release()


def scan():
    old = {r["path"]: r for r in inventory()}
    rows = []
    for path in sorted(RAW.rglob("*")):
        ext = path.suffix.lower()
        if ext not in PHOTOS | VIDEOS or not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        row = dict.fromkeys(FIELDS, "")
        row.update(id=hashlib.sha256(rel.encode()).hexdigest()[:16], path=rel,
                   jenis="foto" if ext in PHOTOS else "video")
        for field in ("ruas", "sesi"):
            row[field] = old.get(rel, {}).get(field, "")
        try:
            if ext in PHOTOS:
                with Image.open(path) as im:
                    w, h = im.size
                    if im.getexif().get(274) in (5, 6, 7, 8):
                        w, h = h, w
            else:
                with capture(path) as cap:
                    w, h = (int(cap.get(p)) for p in (cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT))
                    fps = cap.get(cv2.CAP_PROP_FPS)
                    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                    if fps <= 0 or count <= 0:
                        raise ValueError("FPS atau jumlah frame tidak tersedia")
                    row.update(fps=fps, total_frame=count, durasi_detik=round(count/fps, 3))
            row.update(lebar=w, tinggi=h)
        except Exception as exc:
            row["catatan_baca"] = str(exc)
        rows.append(row)
    write_csv(INVENTORY, rows, FIELDS)
    return inventory()


def source_image(row, frame=None):
    path = ROOT / row["path"]
    if row["jenis"] == "foto":
        with Image.open(path) as im:
            return ImageOps.exif_transpose(im).convert("RGB")
    with capture(path) as cap:
        if frame and not cap.set(cv2.CAP_PROP_POS_FRAMES, frame):
            raise ValueError(f"Frame {frame} tidak dapat dicari")
        ok, pixels = cap.read()
        if not ok:
            raise ValueError(f"Frame {frame} tidak terbaca")
        return Image.fromarray(cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB))


def sample_frames(row, seconds):
    if not 0.1 <= seconds <= 3600:
        raise ValueError("Interval harus antara 0,1 dan 3600 detik")
    count, fps = int(row["total_frame"]), float(row["fps"])
    step = max(1, round(seconds * fps))
    return list(range(0, count, step))


def key(row, frame=None):
    return row["id"] if frame is None else f"{row['id']}_f{frame:08d}"


def identity(row, frame, size):
    return dict(versi=1, id=row["id"], path=row["path"], frame=frame,
                detik=None if frame is None else round(frame/float(row["fps"]), 4),
                ukuran=list(size), koordinat="piksel_asli_berorientasi")


if __name__ == "__main__":
    rows = scan()
    print(f"{len(rows)} media di {INVENTORY}; {sum(bool(r['catatan_baca']) for r in rows)} bermasalah")

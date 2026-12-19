"""YOLOv4-tiny COCO, OpenCV DNN di CPU. Unduhan hanya saat diminta."""
import hashlib
import shutil
from functools import lru_cache
from urllib.request import urlopen

import cv2
import numpy as np
from media import ROOT, OUT, atomic, identity, inventory, key, save_json, source_image

MODEL = "YOLOv4-tiny COCO"
FILES = {
    "yolov4-tiny.cfg": ("https://raw.githubusercontent.com/AlexeyAB/darknet/master/cfg/yolov4-tiny.cfg",
                        "f858e3724962eedf3ac44e3b6cb3f0c3d9ed067c306bb831f539c578b924c90e"),
    "yolov4-tiny.weights": ("https://github.com/AlexeyAB/darknet/releases/download/yolov4/yolov4-tiny.weights",
                            "cf9fbfd0f6d4869b35762f56100f50ed05268084078805f0e7989efe5bb8ca87"),
}


def model_file(name, url, digest):
    path = ROOT / "models" / name
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        with atomic(path, binary=True) as f, urlopen(url, timeout=90) as remote:
            shutil.copyfileobj(remote, f)
            f.flush()
            with open(f.name, "rb") as data:
                if hashlib.file_digest(data, "sha256").hexdigest() != digest:
                    raise ValueError(f"Checksum {name} tidak cocok")
    return path


@lru_cache(maxsize=1)
def network():
    folder = ROOT / "models"
    for name, (url, digest) in FILES.items():
        model_file(name,url,digest)
    net = cv2.dnn.readNetFromDarknet(str(folder / "yolov4-tiny.cfg"), str(folder / "yolov4-tiny.weights"))
    net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
    model = cv2.dnn_DetectionModel(net)
    model.setInputParams(scale=1/255, size=(416, 416), swapRB=True)
    return model


def predict(image, meta, classes=None):
    if classes is None:
        classes = {0: "Orang", 3: "Motor"}
    # Letterbox mempertahankan proporsi; balikkan padding dan skala keluaran.
    w, h = image.size
    scale = min(416/w, 416/h)
    nw, nh = max(1, round(w*scale)), max(1, round(h*scale))
    ox, oy = (416-nw)//2, (416-nh)//2
    pixels = np.full((416, 416, 3), 114, dtype=np.uint8)
    small = cv2.resize(np.asarray(image), (nw, nh), interpolation=cv2.INTER_AREA)
    pixels[oy:oy+nh, ox:ox+nw] = cv2.cvtColor(small, cv2.COLOR_RGB2BGR)
    ids, scores, boxes = network().detect(pixels, confThreshold=0.25, nmsThreshold=0.45)
    detections = []
    for category, score, (x, y, bw, bh) in zip(ids, scores, boxes):
        if int(category) not in classes:
            continue
        rect = [round(max(0, (x-ox)*w/nw)), round(max(0, (y-oy)*h/nh)),
                round(min(w-1, (x+bw-ox)*w/nw)), round(min(h-1, (y+bh-oy)*h/nh))]
        if rect[0] < rect[2] and rect[1] < rect[3]:
            detections.append(dict(kategori=classes[int(category)],
                                   kotak=rect, skor=round(float(score), 5), sumber="Model"))
    return dict(**meta, model=MODEL, ambang_skor=0.25, nms=0.45, objek=detections)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Deteksi CPU pada foto dalam inventaris.")
    parser.add_argument("--semua-foto", action="store_true", required=True,
                        help="Proses semua foto yang belum memiliki prediksi.")
    parser.parse_args()
    rows = [r for r in inventory() if r["jenis"] == "foto"]
    if not rows:
        parser.exit(1, "Inventaris foto kosong. Jalankan python media.py dahulu.\n")
    failed = 0
    for index, row in enumerate(rows, 1):
        path = OUT / "prediksi" / (key(row) + ".json")
        if path.exists():
            continue
        try:
            image = source_image(row)
            save_json(path, predict(image, identity(row, None, image.size)))
            print(f"{index}/{len(rows)} · {row['path']}", flush=True)
        except Exception as exc:
            print(f"Gagal membaca atau mendeteksi {row['path']}: {exc}", flush=True)
            failed += 1
            if not network.cache_info().currsize:
                break
    raise SystemExit(1 if failed else 0)

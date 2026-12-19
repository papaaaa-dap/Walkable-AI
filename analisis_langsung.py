"""Inferensi satu gambar untuk foto, video, dan kamera. Semua posisi dihitung ulang per frame."""
from dataclasses import dataclass
from functools import lru_cache
import os

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from detektor import model_file, predict

MODEL_URL = ("https://huggingface.co/Xenova/segformer-b2-finetuned-ade-512-512/"
             "resolve/df795789e70f4089c8658907679c6fd2367c89a5/onnx/model_quantized.onnx")
MODEL_SHA = "ba81fb2f5cbaa68bced6a4de889f2d9ae7bf12dfac72a2145d5f54e932774218"
DAMAGE_URL = ("https://huggingface.co/vinothvikas1987/pothole-detection-yolov8/"
              "resolve/b001687443175e43442f63bef4691c3546629def/best.onnx")
DAMAGE_SHA = "590a20e8c4a7bcbdb32e8a3b7b3a3c1d57d1fa8a7dde5c83fcec8928a4aa753f"
CLASSES = {0:"Orang", 1:"Sepeda", 2:"Mobil", 3:"Motor", 5:"Bus", 7:"Truk",
           13:"Bangku", 25:"Payung", 56:"Kursi", 58:"Tanaman pot", 60:"Meja"}
CONTEXT = {"Orang", "Dugaan retak", "Dugaan lubang", "Dugaan genangan air"}
REGIONS = ((43,"Papan",.0015), (93,"Tiang",.0015), (41,"Kotak",.003),
           (88,"Dugaan lapak",.004), (138,"Tempat sampah",.002))
WATER_CLASS = 21


@lru_cache(maxsize=2)
def session(name, url, digest):
    path = model_file(name, url, digest)
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(4, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning","0")
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def segment(image, input_size=384):
    model = session("segformer-ade-b2-int8.onnx", MODEL_URL, MODEL_SHA)
    rgb = np.asarray(image.resize((input_size,input_size), Image.Resampling.BILINEAR), dtype=np.float32)/255
    rgb -= np.array([.485,.456,.406], dtype=np.float32)
    rgb /= np.array([.229,.224,.225], dtype=np.float32)
    pixels = np.ascontiguousarray(rgb.transpose(2,0,1)[None])
    logits = model.run(None, {model.get_inputs()[0].name: pixels})[0][0]
    best = np.argmax(logits, axis=0)
    confidence = 1 / np.exp(logits-logits.max(axis=0)).sum(axis=0)
    labels = np.where(confidence >= .50, best, 255).astype(np.uint8)
    return cv2.resize(labels, image.size, interpolation=cv2.INTER_NEAREST)


def surface_detections(image, sidewalk):
    if not sidewalk.any():
        return []
    model = session("kerusakan-rdd.onnx", DAMAGE_URL, DAMAGE_SHA)
    w,h = image.size
    scale = min(640/w, 640/h)
    nw,nh = max(1,round(w*scale)),max(1,round(h*scale))
    ox,oy = (640-nw)//2,(640-nh)//2
    padded = np.full((640,640,3),114,dtype=np.uint8)
    padded[oy:oy+nh,ox:ox+nw] = image.resize((nw,nh),Image.Resampling.BILINEAR)
    tensor = np.ascontiguousarray(padded.transpose(2,0,1)[None],dtype=np.float32)/255
    output = model.run(None,{model.get_inputs()[0].name:tensor})[0][0].T
    categories = output[:,4:].argmax(axis=1)
    scores = output[:,4:].max(axis=1)
    candidates = []
    boxes = []
    for i in np.flatnonzero((scores>=.60) & (categories!=4)):
        x,y,bw,bh = output[i,:4]
        x1=max(0,round((x-bw/2-ox)*w/nw))
        y1=max(0,round((y-bh/2-oy)*h/nh))
        x2=min(w-1,round((x+bw/2-ox)*w/nw))
        y2=min(h-1,round((y+bh/2-oy)*h/nh))
        if x2<=x1 or y2<=y1 or sidewalk[y1:y2+1,x1:x2+1].mean()<.5:
            continue
        boxes.append([x1,y1,x2-x1+1,y2-y1+1])
        candidates.append(dict(kategori="Dugaan lubang" if categories[i]==3 else "Dugaan retak",
                               kotak=[x1,y1,x2,y2],skor=round(float(scores[i]),4),permukaan=True))
    if not candidates:
        return []
    keep=cv2.dnn.NMSBoxes(boxes,[o["skor"] for o in candidates],.59,.45)
    return [candidates[int(i)] for i in np.asarray(keep).flatten()]


def regions(mask, min_area):
    _, ids, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    keep = np.flatnonzero(stats[1:,cv2.CC_STAT_AREA] >= min_area) + 1
    return np.isin(ids, keep), stats[keep]


def puddle_detections(labels, sidewalk):
    """Deteksi kandidat genangan air dari kelas air yang bersentuhan dengan trotoar."""
    if not sidewalk.any():
        return []
    h, w = sidewalk.shape
    margin = max(5, round(min(h, w) * 0.02))
    kernel = np.ones((margin * 2 + 1, margin * 2 + 1), dtype=np.uint8)
    near_sidewalk = cv2.dilate(sidewalk.astype(np.uint8), kernel).astype(bool)
    _, stats = regions((labels == WATER_CLASS) & near_sidewalk, max(24, int(w * h * 0.002)))
    found = []
    for x, y, bw, bh, _ in stats:
        x1, y1, x2, y2 = int(x), int(y), int(x + bw - 1), int(y + bh - 1)
        if x2 <= x1 or y2 <= y1:
            continue
        if near_sidewalk[y1:y2 + 1, x1:x2 + 1].mean() < 0.30:
            continue
        found.append(dict(kategori="Dugaan genangan air", kotak=[x1, y1, x2, y2], genangan=True))
    return found


@dataclass
class Result:
    image: Image.Image
    sidewalk: np.ndarray
    objects: list
    people: int
    obstacles: int | None

    @property
    def damage_count(self):
        return sum(bool(obj.get("permukaan")) for obj in self.objects)

    @property
    def puddle_count(self):
        return sum(bool(obj.get("genangan")) for obj in self.objects)

    @property
    def hazard_count(self):
        if self.obstacles is None:
            return None
        return sum(bool(obj.get("berpotensi_hambatan")) for obj in self.objects)

    @property
    def condition(self):
        return "Deteksi berhasil" if self.obstacles is not None else "Trotoar tidak terdeteksi"

    @property
    def hazard_names(self):
        return list(dict.fromkeys(
            obj["kategori"] for obj in self.objects if obj.get("berpotensi_hambatan")
        ))

    @property
    def summary_text(self):
        if self.obstacles is None:
            return "Arahkan kamera ke trotoar"
        names = self.hazard_names
        if names:
            return "Ditemukan: " + ", ".join(names)
        return "Tidak ada hambatan terdeteksi"


def assess(image, labels, objects):
    """Deteksi hanya objek dan kondisi yang berada di area trotoar."""
    w, h = image.size
    sidewalk, components = regions(labels == 11, max(20, int(w*h*.001)))
    usable = bool(len(components) and components[:,4].max() >= w*h*.02
                  and sidewalk[h//2:].sum() >= .01*w*h)
    if not usable:
        return Result(image, sidewalk, [], 0, None)
    items = [dict(o) for o in objects]
    for code, name, fraction in REGIONS:
        _, stats = regions(labels == code, max(24, int(w*h*fraction)))
        for x,y,bw,bh,area in stats:
            if name == "Tiang" and (bh < h*.10 or bw > bh*.7):
                continue
            items.append(dict(kategori=name, kotak=[int(x),int(y),int(x+bw-1),int(y+bh-1)]))
    items.extend(puddle_detections(labels, sidewalk))
    kept = []
    obstacle_count = 0
    for item in items:
        item["mengambil_ruang"] = False
        item["berpotensi_hambatan"] = False
        if item.get("permukaan"):
            item["berpotensi_hambatan"] = True
            item["keterangan"] = "Berpotensi menghambat (kerusakan trotoar)"
            kept.append(item)
            continue
        if item.get("genangan"):
            item["berpotensi_hambatan"] = True
            item["keterangan"] = "Berpotensi menghambat (genangan air)"
            kept.append(item)
            continue
        x1,y1,x2,y2 = item["kotak"]
        bw = x2-x1+1
        trim = int(.15*bw)
        left, right = max(0, x1+trim), min(w, x2-trim+1)
        margin = max(3, round(h*.015))
        band = sidewalk[max(0,y2-margin):min(h,y2+margin+1),left:right]
        if not band.size:
            continue
        overlap = float(band.mean())
        clipped_side = x1 <= 2 or x2 >= w - 3
        threshold = .75 if (clipped_side and item["kategori"] in {"Mobil","Bus","Truk","Motor"}) else .32
        if overlap < threshold:
            continue
        # Pastikan tidak ada dominasi piksel jalan (ADE20K=6) di bawah alas objek.
        road_band = (labels[max(0,y2-margin):min(h,y2+margin+1),left:right] == 6)
        if road_band.size and float(road_band.mean()) > .20:
            continue
        if item["kategori"] == "Orang":
            item["keterangan"] = "Pejalan kaki (bukan hambatan)"
            kept.append(item)
            continue
        item["mengambil_ruang"] = True
        item["berpotensi_hambatan"] = True
        item["keterangan"] = "Berpotensi menghambat pejalan kaki"
        obstacle_count += 1
        kept.append(item)
    return Result(image, sidewalk, kept, sum(o["kategori"]=="Orang" for o in kept), obstacle_count)


def analyze(source, *, live=False):
    image = source.convert("RGB")
    image.thumbnail((1280,960), Image.Resampling.LANCZOS)
    labels = segment(image,320 if live else 384)
    objects = predict(image, {}, CLASSES)["objek"]
    objects.extend(surface_detections(image,labels == 11))
    return assess(image, labels, objects)

"""Aturan objek, penyimpanan lembar kerja, visual, dan ringkasan."""
from collections import Counter

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from media import OUT, atomic, identity, key, read_json, save_json, write_csv

UNKNOWN, FREE, NARROW, CLOSED = STATUSES = (
    "Belum dapat dinilai", "Jalur bebas", "Jalur menyempit", "Jalur tertutup")
STATUS_COLOR = dict(zip(STATUSES, ("#596778", "#14764A", "#906600", "#BA3437")))
ON, OFF, CHECK = RELATIONS = ("Mengambil ruang jalur", "Di luar jalur", "Perlu ditinjau")
DAMAGE, OBJECT, PERSON, MOTOR = "Kerusakan permukaan", "Benda penghalang", "Orang", "Motor"
COLORS = {DAMAGE: "#F97316", OBJECT: "#FACC15", PERSON: "#A9B0B9", MOTOR: "#2563EB"}
SUBS = {OBJECT: ["Gerobak", "Lapak", "Papan reklame", "Material proyek", "Kursi", "Pot",
                 "Kardus", "Pohon", "Tiang", "Penghalang lain"],
        DAMAGE: ["Ubin pecah", "Paving terangkat", "Lubang", "Kerusakan lain"],
        MOTOR: ["Motor"], PERSON: ["Orang"]}
MOVING, STILL = "Kamera bergerak", "Kamera diam"


def sheet_key(row, frame, mode):
    suffix = "_diam" if frame is not None and mode == STILL else ""
    return key(row, frame) + suffix


def json_path(folder, name):
    return OUT / folder / (name + ".json")


def blank_sheet(row, frame, size, mode):
    return dict(**identity(row, frame, size), mode=mode if frame is not None else "Foto",
                   poligon=[], tinjau_area=False, objek=[], koreksi={}, selesai_benda=False, selesai_permukaan=False,
                   status=UNKNOWN, alasan="")


def load_sheet(row, frame, size, mode=MOVING):
    name = sheet_key(row, frame, mode)
    sheet = read_json(json_path("penilaian", name), blank_sheet(row,frame,size,mode))
    if sheet["ukuran"] != list(size):
        raise ValueError("Dimensi media berbeda dari lembar tersimpan. Periksa file sumber.")
    return sheet


def position(obj, poly):
    if obj["kategori"] == PERSON:
        return "Seluruh frame"
    if obj["kategori"] == MOTOR and not poly and obj.get("sumber") != "Acuan":
        return CHECK
    if obj.get("relasi") in RELATIONS:
        return obj["relasi"]
    if not poly:
        return CHECK
    x1, _, x2, y2 = obj["kotak"]
    inside = cv2.pointPolygonTest(np.asarray(poly, np.int32), ((x1+x2)/2, float(y2)), False)
    return ON if inside >= 0 else OFF


def objects(sheet, pred):
    result = []
    for i, raw in enumerate((pred or {}).get("objek", [])):
        item = sheet["koreksi"].get(str(i), raw)
        if item is not None:
            result.append((f"p{i}", item))
    result.extend((f"m{i}", item) for i, item in enumerate(sheet["objek"]))
    return result


def caption(obj, poly):
    if obj["kategori"] == MOTOR:
        return {ON: "Motor di trotoar", OFF: "Motor di luar jalur", CHECK: "Motor · perlu ditinjau"}[position(obj, poly)]
    return obj.get("sublabel") or obj["kategori"]


def findings(sheet, pred):
    poly = [] if sheet.get("tinjau_area") else sheet["poligon"]
    items = [o for _, o in objects(sheet, pred)]
    others = [caption(o, poly) for o in items if o["kategori"] == OBJECT and position(o, poly) == ON]
    damages = sum(o["kategori"] == DAMAGE and position(o, poly) == ON for o in items)
    reviewed_damage = sheet["selesai_permukaan"] and not any(
        o["kategori"] == DAMAGE and position(o, poly) == CHECK for o in items)
    people = sum(o["kategori"] == PERSON for o in items)
    motors = sum(o["kategori"] == MOTOR and position(o, poly) == ON for o in items)
    return dict(orang=people if pred is not None or people else "Belum dideteksi",
                motor=motors if poly and (pred is not None or motors) else "Belum dapat dinilai",
                penghalang=len(others) if others or sheet["selesai_benda"] else "Belum diperiksa",
                rincian=", ".join(f"{s.lower()} ×{n}" if n>1 else s.lower() for s,n in Counter(others).items()),
                kerusakan=damages if damages or reviewed_damage else "Belum diperiksa",
                permukaan="Terdapat kerusakan" if damages else
                ("Tidak tampak kerusakan" if reviewed_damage else "Belum diperiksa"),
                perlu_ditinjau=sum(position(o, poly)==CHECK for o in items))


def render(image, sheet, entries, size, show_people=True):
    w, h = size
    sx, sy = w/image.width, h/image.height
    canvas = image.resize(size, Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(canvas, "RGBA")
    poly = sheet.get("poligon", [])
    if len(poly) >= 3:
        pts = [(round(x*sx),round(y*sy)) for x,y in poly]
        draw.polygon(pts, fill=(20,184,166,64))
        draw.line(pts+[pts[0]], fill="#14B8A6", width=max(2, w//650))
    fs = max(12, min(52, round(max(w,h)/55)))
    try:
        font = ImageFont.truetype("segoeui.ttf", fs)
    except OSError:
        font = ImageFont.load_default(size=fs)
    labels = []
    for _, obj in entries:
        cat = obj["kategori"]
        if cat == PERSON and not show_people:
            continue
        x1,y1,x2,y2 = [round(v*(sx if i%2==0 else sy)) for i,v in enumerate(obj["kotak"])]
        usable = [] if sheet.get("tinjau_area") else poly
        color = "#97A6B9" if cat == MOTOR and position(obj,usable)!=ON else COLORS[cat]
        draw.rectangle((x1,y1,x2,y2), outline=color, width=max(1, fs//(10 if cat==PERSON else 5)))
        labels.append((x1,y1,caption(obj, usable)))
    # Beri label objek berdekatan baris terpisah selama tersedia ruang.
    occupied = []
    for x1,y1,label in labels:
        tw = int(draw.textlength(label, font=font))+8
        th = fs+6
        lx = max(0,min(x1,w-tw))
        ly = max(0,min(y1-th,h-th))
        options = dict.fromkeys(max(0,min(ly+dy*th,h-th)) for dy in (0,-1,1,-2,2,-3,3,-4,4))
        def overlap(y):
            return sum(max(0,min(lx+tw,b[2])-max(lx,b[0])) *
                       max(0,min(y+th,b[3])-max(y,b[1])) for b in occupied)
        ly = min(options,key=overlap)
        bounds = (lx,ly,lx+tw,ly+th-1)
        occupied.append(bounds)
        draw.rectangle(bounds, fill=(20,29,39,235))
        draw.text((lx+4,ly+1), label, font=font, fill="#FFFFFF")
    return canvas


def save_sheet(row, frame, mode, sheet):
    save_json(json_path("penilaian", sheet_key(row, frame, mode)), sheet)


def visual(row, frame, mode, image, sheet, pred, show_people=True):
    name = sheet_key(row, frame, mode)
    path = OUT / "visual" / (name+".jpg")
    result = render(image, sheet, objects(sheet, pred), image.size, show_people)
    with atomic(path, True) as f:
        result.save(f, "JPEG", quality=92)
    if frame is not None:
        with atomic(OUT / "cuplikan" / (key(row, frame)+".png"), True) as f:
            image.save(f, "PNG")
    return path


def export_csv():
    rows = []
    for path in sorted((OUT/"penilaian").glob("*.json")):
        s = read_json(path, {})
        p = read_json(json_path("prediksi", key(s, s["frame"])), None)
        rows.append({"tinjau_area":s.get("tinjau_area",False), **{k:s[k] for k in ("id","path","frame","detik","mode","status","alasan",
                                           "selesai_benda","selesai_permukaan")}, **findings(s,p)})
    path = OUT/"ringkasan.csv"
    fields = ("id path frame detik mode status alasan tinjau_area selesai_benda selesai_permukaan orang motor "
              "penghalang rincian kerusakan permukaan perlu_ditinjau").split()
    write_csv(path, rows, fields)
    return path


def video_summary(row, frames, mode):
    counts = Counter()
    for frame in frames:
        path = json_path("penilaian", sheet_key(row, frame, mode))
        counts[read_json(path, {}).get("status", UNKNOWN)] += 1
    rated = len(frames)-counts[UNKNOWN]
    percent = (f"{counts[FREE]/rated:.0%} cuplikan yang dinilai menunjukkan jalur bebas "
               f"({counts[FREE]}/{rated})") if rated else "Belum tersedia"
    return "\n".join(f"{s}: {counts[s]}" for s in STATUSES) + f"\n\n{percent}\n{counts[UNKNOWN]} cuplikan belum dapat dinilai."

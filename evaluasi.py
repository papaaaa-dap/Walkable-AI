"""Evaluasi motor di trotoar pada kelompok uji, dengan poligon manual."""
from collections import Counter, defaultdict
from hashlib import sha256

from media import OUT, inventory, key, read_json, write_csv
from penilaian import CHECK, MOTOR, MOVING, ON, json_path, position, sheet_key


def split_groups(rows):
    # Komponen terhubung: ruas yang sama ATAU sesi yang sama selalu bersama.
    parent = {}
    def root(value):
        parent.setdefault(value, value)
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value
    for r in rows:
        for col in ("ruas", "sesi"):
            value = r[col].strip().casefold()
            if value:
                parent[root(col+"="+value)] = root(r["id"])
    groups = defaultdict(list)
    for r in rows:
        groups[root(r["id"])].append(r)
    ready = [g for g, members in groups.items() if all(r["ruas"].strip() and r["sesi"].strip() for r in members)]
    ready.sort(key=lambda g: sha256(min(r["id"] for r in groups[g]).encode()).digest())
    test = set(ready[:max(1, round(len(ready)*.2))]) if len(ready)>=2 else set()
    return {r["id"]: ("uji" if g in test else "pengembangan" if g in ready else "menunggu metadata")
            for g,members in groups.items() for r in members}


def iou(a,b):
    area = max(0,min(a[2],b[2])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[1],b[1]))
    union = (a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-area
    return area/union if union else 0


def match(predicted, reference):
    left = list(reference)
    tp = 0
    for obj in sorted(predicted, key=lambda o:o["skor"], reverse=True):
        scores = [iou(obj["kotak"], b) for b in left]
        if scores and max(scores)>=0.50:
            left.pop(scores.index(max(scores)))
            tp += 1
    return tp, len(predicted)-tp, len(left)


def evaluate():
    rows = inventory()
    split = split_groups(rows)
    write_csv(OUT/"pembagian.csv", [{k:r[k] for k in ("id","path","ruas","sesi")} |
              {"bagian":split[r["id"]]} for r in rows], ["id","path","ruas","sesi","bagian"])
    tp=fp=fn=used=0
    skipped = Counter()
    for file in (OUT/"acuan").glob("*.json"):
        gt = read_json(file, {})
        if split.get(gt["id"]) != "uji":
            skipped["Di luar bagian uji"] += 1
            continue
        if not gt["selesai"] or any(o["relasi"] == CHECK for o in gt["objek"]):
            skipped["Acuan belum tuntas"] += 1
            continue
        k = key(gt, gt["frame"])
        pred = read_json(json_path("prediksi",k), None)
        review = read_json(json_path("penilaian",sheet_key(gt,gt["frame"],gt.get("mode",MOVING))), {})
        poly = review.get("poligon")
        if pred is None or not poly or review.get("tinjau_area"):
            skipped["Prediksi atau poligon belum tersedia"] += 1
            continue
        actual = [o["kotak"] for o in gt["objek"] if o["relasi"]==ON]
        predictions = [o for o in pred["objek"] if o["kategori"]==MOTOR and position(o,poly)==ON]
        a,b,c = match(predictions, actual)
        tp+=a
        fp+=b
        fn+=c
        used+=1
    unavailable = "Belum dapat dihitung"
    return dict(pasangan_media=used, benar=tp if used else unavailable,
                keliru=fp if used else unavailable, terlewat=fn if used else unavailable,
                precision=round(tp/(tp+fp),4) if tp+fp else unavailable,
                recall=round(tp/(tp+fn),4) if tp+fn else unavailable, dilewati=dict(skipped))


if __name__ == "__main__":
    for field, value in evaluate().items():
        print(f"{field}: {value}")

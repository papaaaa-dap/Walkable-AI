"""Uji inferensi otomatis pada media lapangan. Tidak membaca anotasi atau prediksi tersimpan."""
from pathlib import Path
from time import perf_counter

from analisis_langsung import analyze
from media import OUT, ROOT, save_json, source_image
from tampilan_langsung import compose


def run():
    folder=OUT/"langsung"
    folder.mkdir(parents=True,exist_ok=True)
    samples=[("foto","IMG_1131.HEIC",None),("foto","IMG_1105.HEIC",None),
             ("foto","IMG_20261201_131902_707.jpg",None)]
    samples.extend(("video","VID_20261201_134428.mp4",f) for f in (0,60,120,180))
    records=[]
    for kind,name,frame in samples:
        path=Path("dataset/raw")/kind/name
        source=source_image({"jenis":kind,"path":path.as_posix()},frame)
        start=perf_counter()
        result=analyze(source)
        elapsed=perf_counter()-start
        stem=name if frame is None else f"{name}-f{frame}"
        visual=folder/(stem+".jpg")
        compose((1120,720),result.image,result).save(visual,quality=92)
        records.append(dict(sumber=path.as_posix(),frame=frame,visual=visual.relative_to(ROOT).as_posix(),
                            dimensi_asli=source.size,dimensi_koordinat=result.image.size,
                            status=result.condition,ringkasan=result.summary_text,
                            hambatan=result.obstacles,
                            kerusakan=result.damage_count if result.obstacles is not None else None,
                            genangan=result.puddle_count if result.obstacles is not None else None,
                            detik_inferensi=round(elapsed,3),objek=result.objects))
        print(stem,result.condition,result.summary_text,round(elapsed,2),flush=True)
    save_json(folder/"uji.json",records)
    return folder


if __name__=="__main__":
    print(run())

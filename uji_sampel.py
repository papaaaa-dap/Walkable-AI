"""Uji integrasi pada empat media lapangan. Keluaran baru tersimpan di hasil/uji-…/."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import mkdtemp
from types import SimpleNamespace
from unittest.mock import patch
import tkinter as tk

import app
import evaluasi
import media
import penilaian as p


def run():
    media.OUT.mkdir(exist_ok=True)
    folder = Path(mkdtemp(prefix="uji-", dir=media.OUT))
    root = tk.Tk()
    root.attributes("-alpha", 0.0)
    with ExitStack() as stack:
        stack.callback(root.destroy)
        for module in (p, app, evaluasi):
            stack.enter_context(patch.object(module,"OUT",folder))
        desk=app.Desk(root)
        root.update()
        # Dialog diisi terprogram, namun tombol, transformasi kanvas, YOLO dan I/O memakai kode aplikasi.
        def event(x,y,preview):
            return SimpleNamespace(x=desk.ox+x/preview[0]*desk.image.width*desk.sx,
                                   y=desk.oy+y/preview[1]*desk.image.height*desk.sy)
        def polygon(points,size):
            desk.arm("area")
            desk.press(event(*points[0],size))
            desk.undo()
            for pt in points:
                desk.press(event(*pt,size))
            desk.commit_poly()
        def box(rect,size,category,sub,note):
            def reply(parent,coords,*_):
                return dict(kotak=coords,kategori=category,sublabel=sub,catatan=note,relasi=p.ON,sumber="Pengguna")
            with patch.object(app,"box_dialog",reply):
                desk.arm("kotak")
                desk.press(event(*rect[:2],size))
                end=event(*rect[2:],size)
                desk.drag(end)
                desk.release(end)
            expected=[round(v*desk.image.size[j%2]/size[j%2]) for j,v in enumerate(rect)]
            assert desk.sheet["objek"][-1]["kotak"]==expected
        def detect():
            with patch.object(desk,"background",lambda title,work,finish:finish(work(lambda msg:None))):
                desk.detect()
            assert desk.pred and desk.pred["model"]
        photos=[
            ("IMG_1131.HEIC",(637,850),[(0,550),(210,444),(288,404),(346,402),(370,425),(636,602),(636,849),(0,849)],
             [(p.OBJECT,"Papan reklame",(238,348,295,446),"Papan soto berkaki menempati tepi kiri jalur.")],
             p.NARROW,"Papan di kiri dan deretan motor di kanan menyisakan lintasan di tengah."),
            ("IMG_1105.HEIC",(637,850),[(8,849),(84,542),(197,449),(246,359),(275,340),(304,340),(400,434),(636,562),(636,849)],
             [(p.OBJECT,"Material proyek",(119,572,516,709),"Papan dan lembaran melintang pada permukaan."),
              (p.DAMAGE,"Ubin pecah",(220,724,487,824),"Pecahan dan permukaan terkelupas di depan material.")],
             p.NARROW,"Material melintang di bagian tengah. Sisa ruang tampak di sisi tumpukan."),
            ("IMG_20261201_131902_707.jpg",(850,638),[(0,418),(224,283),(367,244),(439,192),(480,191),(540,279),(849,605),(849,637),(0,637)],
             [(p.DAMAGE,"Ubin pecah",(193,515,362,574),"Ubin pecah tepat di kiri penutup utilitas."),
              (p.DAMAGE,"Ubin pecah",(434,390,564,431),"Bagian ubin hilang lebih jauh di tengah jalur."),
              (p.DAMAGE,"Ubin pecah",(151,364,315,403),"Bagian permukaan pecah di sisi kiri."),
              (p.DAMAGE,"Ubin pecah",(649,448,729,487),"Ubin tepi kanan terkelupas.")],
             p.FREE,"Ruang berjalan tampak terbuka. Kerusakan ubin dicatat terpisah.")
        ]
        for name,size,points,boxes,status,reason in photos:
            row=next(r for r in desk.rows if Path(r["path"]).name==name)
            with patch.object(app,"pick_media",return_value=row):
                desk.choose()
            root.update()
            desk.paint()
            assert p.findings(desk.sheet,None)["penghalang"]=="Belum diperiksa"
            polygon(points,size)
            detect()
            for category,sub,rect,note in boxes:
                box(rect,size,category,sub,note)
            desk.status.set(status)
            desk.reason.set(reason)
            desk.done_damage.set(True)
            desk.done_objects.set(True)
            desk.changed()
            assert desk.save()
            before=desk.sheet.copy()
            root.geometry("970x650")
            root.update()
            desk.open(row)
            assert desk.sheet==before and desk.pred
            assert p.findings(desk.sheet,desk.pred)["penghalang"]==sum(b[0]==p.OBJECT for b in boxes)
            print(name, p.findings(desk.sheet,desk.pred))
        video=next(r for r in desk.rows if r["path"].endswith("VID_20261201_134428.mp4"))
        desk.open(video,0,p.MOVING,2)
        with patch.object(app.messagebox,"askyesno",return_value=True), patch.object(
                desk,"background",lambda title,work,finish:finish(work(lambda msg:None))):
            desk.batch()
        for frame,pts in [(0,[(78,479),(166,353),(194,296),(220,288),(269,269),(269,479)]),
                          (180,[(0,479),(0,308),(25,248),(41,177),(60,151),(72,151),(106,183),(269,304),(269,479)])]:
            desk.open(video,frame,p.MOVING,2)
            assert desk.sheet["poligon"]==[]
            polygon(pts,(270,480))
            desk.status.set(p.NARROW)
            desk.reason.set("Tiang dan pohon mengambil sebagian jalur yang terlihat." if not frame else
                            "Deretan motor mengambil sisi kanan jalur. Bagian tengah masih terlihat terbuka.")
            if frame==0:
                box((132,264,172,428),(270,480),p.OBJECT,"Tiang","Alas tiang berada pada jalur.")
            assert desk.save()
        for frame,reason in [(60,"Kamera berputar. Orang dan fasad menutupi batas jalur."),
                             (120,"Papan dan tiang memenuhi frame. Ruang berjalan tidak terlihat cukup jelas.")]:
            desk.open(video,frame,p.MOVING,2)
            desk.reason.set(reason)
            desk.check_area.set(True)
            desk.mark_area()
            assert desk.save()
        summary=p.video_summary(video,desk.frames,p.MOVING)
        assert "Jalur menyempit: 2" in summary and "Belum dapat dinilai: 2" in summary
        media.save_json(p.json_path("video",video["id"]),dict(interval=2.0,mode=p.MOVING))
        print(summary)
        print(p.export_csv())
        print(folder)
    return folder


if __name__=="__main__":
    run()

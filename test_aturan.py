"""Regresi dengan data buatan untuk aturan hitung dan evaluasi."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import evaluasi as ev
import penilaian as p
from media import identity, key, sample_frames, save_json


class Aturan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        for module in (p,ev):
            ctx=patch.object(module,"OUT",self.out)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.row=dict(id="a",path="dataset/raw/foto/a.jpg",jenis="foto",ruas="A",sesi="Pagi A")
        self.sheet=p.load_sheet(self.row,None,(100,100))
        self.sheet["poligon"]=[[0,0],[49,0],[49,99],[0,99]]

    def test_dua_orang_satu_gerobak(self):
        pred={"objek":[dict(kategori=p.PERSON,kotak=[0,0,10,10],sumber="Model") for _ in range(2)]}
        cart=dict(kategori=p.OBJECT,sublabel="Gerobak",kotak=[40,40,85,75],relasi=p.ON,sumber="Pengguna")
        self.sheet["objek"]=[cart,dict(cart,relasi=p.OFF)]
        f=p.findings(self.sheet,pred)
        self.assertEqual((f["orang"],f["penghalang"],f["rincian"]),(2,1,"gerobak"))
        from PIL import Image
        image=Image.new("RGB",(100,100))
        entries=p.objects(self.sheet,pred)
        for show in (False,True):
            p.render(image,self.sheet,entries,image.size,show)
            self.assertEqual(p.findings(self.sheet,pred),f)
        self.assertEqual(f["kerusakan"],"Belum diperiksa")
        self.sheet["selesai_permukaan"]=True
        self.assertEqual(p.findings(self.sheet,pred)["kerusakan"],0)

    def test_poligon_dan_koreksi(self):
        motor=dict(kategori=p.MOTOR,kotak=[20,10,40,40],sumber="Model",skor=.9)
        outside=dict(motor,kotak=[60,10,80,40])
        pred=dict(objek=[motor,outside])
        self.assertEqual(p.findings(self.sheet,pred)["motor"],1)
        self.sheet["koreksi"]={"0":None}
        self.assertEqual(p.findings(self.sheet,pred)["motor"],0)
        self.assertEqual(len(pred["objek"]),2)
        self.sheet["koreksi"]={}
        self.sheet["tinjau_area"]=True
        self.assertEqual(p.findings(self.sheet,pred)["motor"],p.UNKNOWN)
        self.sheet["poligon"]=[]
        self.assertEqual(p.position(dict(motor,relasi=p.ON),[]),p.CHECK)

    def test_penyebut_dan_kamera(self):
        r=dict(self.row,jenis="video",fps="30",total_frame="450")
        frames=sample_frames(r,1)
        self.assertIn("Belum tersedia",p.video_summary(r,frames,p.MOVING))
        for idx,frame in enumerate(frames[:12]):
            s=p.load_sheet(r,frame,(100,100))
            s["status"]=p.FREE if idx<9 else p.NARROW
            p.save_sheet(r,frame,p.MOVING,s)
        self.assertIn("75% cuplikan yang dinilai menunjukkan jalur bebas (9/12)",p.video_summary(r,frames,p.MOVING))
        self.assertIn("3 cuplikan belum dapat dinilai",p.video_summary(r,frames,p.MOVING))
        s=p.load_sheet(r,0,(100,100),p.STILL)
        s["poligon"]=self.sheet["poligon"]
        p.save_sheet(r,0,p.STILL,s)
        self.assertEqual(p.load_sheet(r,0,(100,100),p.MOVING)["poligon"],[])

    def test_evaluasi_satu_ke_satu(self):
        a=self.row
        b=dict(a,id="b",ruas="B",sesi="Siang B")
        c=dict(b,id="c",sesi="Sore B")
        d=dict(c,id="d",ruas="C")
        missing=dict(a,id="e",ruas="",sesi="")
        rows=[a,b,c,d,missing]
        split=ev.split_groups(rows)
        self.assertEqual(split["b"],split["c"])
        self.assertEqual(split["c"],split["d"])
        self.assertEqual(split["e"],"menunggu metadata")
        r=next(r for r in rows if split[r["id"]]=="uji")
        s=p.load_sheet(r,None,(100,100))
        s["poligon"]=self.sheet["poligon"]
        p.save_sheet(r,None,p.MOVING,s)
        raw=dict(kategori=p.MOTOR,kotak=[0,0,10,10],skor=.8,sumber="Model")
        save_json(p.json_path("prediksi",key(r)),dict(objek=[raw,raw]))
        with patch.object(ev,"inventory",return_value=rows):
            self.assertEqual(ev.evaluate()["precision"],"Belum dapat dihitung")
            gt=dict(**identity(r,None,(100,100)),selesai=True,objek=[
                    dict(kotak=[0,0,10,10],relasi=p.ON),dict(kotak=[20,20,30,30],relasi=p.ON)])
            save_json(p.json_path("acuan",key(r)),gt)
            result=ev.evaluate()
            self.assertEqual([result[k] for k in ("benar","keliru","terlewat","precision","recall")],[1,1,1,.5,.5])
            gt.update(objek=[])
            save_json(p.json_path("acuan",key(r)),gt)
            self.assertEqual(ev.evaluate()["keliru"],2)


if __name__=="__main__":
    unittest.main()

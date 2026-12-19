"""Alur editor Tk dengan media uji buatan dalam direktori sementara."""
import tempfile
import tkinter as tk
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

import app
import media
import penilaian as p


class Editor(unittest.TestCase):
    def setUp(self):
        stack=self.enterContext(ExitStack())
        folder=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.out=folder/"hasil"
        for module in (app,p,media):
            stack.enter_context(patch.object(module,"OUT",self.out))
        stack.enter_context(patch.object(media,"ROOT",folder))
        stack.enter_context(patch.object(app,"inventory",return_value=[{"id":"simulasi"}]))
        self.root=tk.Tk()
        self.root.attributes("-alpha",0)
        stack.callback(self.root.destroy)
        self.desk=app.Desk(self.root)
        self.root.update()
        self.photo=dict(id="simulasi",path="foto.jpg",jenis="foto")
        self.file=folder/"foto.jpg"
        Image.new("RGB",(120,180),"white").save(self.file)

    def test_acuan_koreksi_dan_visibilitas(self):
        d=self.desk
        d.switch_reference()
        d.open(self.photo)
        self.assertIsNone(d.pred)
        self.assertEqual(d.entries,[])
        acuan=dict(kategori=p.MOTOR,sublabel=p.MOTOR,kotak=[12,12,24,24],relasi=p.ON,sumber="Acuan")
        d.apply_box(None,acuan)
        d.done_gt.set(True)
        d.changed()
        self.assertTrue(d.save())
        d.switch_reference()
        self.assertEqual(d.entries,[])
        self.assertFalse(p.json_path("prediksi","simulasi").exists())
        person=dict(kategori=p.PERSON,kotak=[3,3,10,20],sumber="Model",skor=.75)
        raw={"objek":[person,dict(person,kotak=[60,40,80,60])]}
        media.save_json(p.json_path("prediksi","simulasi"),raw)
        d.open(self.photo)
        cart=dict(kategori=p.OBJECT,sublabel="Gerobak",kotak=[0,30,70,80],relasi=p.ON,sumber="Pengguna")
        d.apply_box(None,cart)
        for visible in (True,False):
            d.show_people.set(visible)
            d.paint()
            label=d.numbers.cget("text")
            self.assertIn("Orang terlihat: 2",label)
            self.assertIn("Penghalang lain: 1 — gerobak",label)
        d.apply_box("p1",None)
        d.apply_box("m0",dict(cart,kotak=[30,30,89,89],relasi=p.OFF))
        d.done_objects.set(True)
        d.changed()
        self.assertTrue(d.save())
        d.open(self.photo)
        self.assertEqual(d.pred,raw)
        self.assertEqual(d.sheet["objek"][0]["kotak"],[30,30,89,89])
        self.assertIn("Orang terlihat: 1",d.numbers.cget("text"))
        self.assertIn("Penghalang lain: 0",d.numbers.cget("text"))
        d.switch_reference()
        self.assertEqual(d.entries,[("g0",acuan)])
        self.assertTrue(d.done_gt.get())

    def test_kamera_diam(self):
        path=self.file.with_name("diam.avi")
        writer=cv2.VideoWriter(str(path),cv2.VideoWriter_fourcc(*"MJPG"),2,(120,80))
        self.assertTrue(writer.isOpened())
        try:
            for _ in range(4):
                writer.write(np.zeros((80,120,3),np.uint8))
        finally:
            writer.release()
        r=dict(id="diam",path=path.name,jenis="video",fps="2",total_frame="4")
        d=self.desk
        d.open(r,0,p.STILL,1)
        d.points=[[10,10],[60,10],[60,70]]
        d.commit_poly()
        poly=d.sheet["poligon"]
        with patch.object(app.messagebox,"askyesno",return_value=True), patch.object(
                d,"background",lambda title,work,finish:finish(work(lambda msg:None))), patch.object(
                app,"predict",side_effect=lambda im,meta:{**meta,"objek":[]}):
            d.batch()
        d.step(1)
        self.assertEqual(d.frame,2)
        self.assertEqual(d.sheet["poligon"],poly)
        d.open(r,2,p.MOVING,1)
        self.assertEqual(d.sheet["poligon"],[])


if __name__=="__main__":
    unittest.main()

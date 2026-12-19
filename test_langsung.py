import threading
import unittest
from unittest.mock import patch

import cv2
from cv2_enumerate_cameras import CameraInfo
import numpy as np
from PIL import Image

from analisis_langsung import WATER_CLASS, assess
from kamera import ANDROID_USB, camera_sources, launch, open_camera, stream
from gerak import Overlay
from tampilan_langsung import compose


class DeteksiLangsung(unittest.TestCase):
    def test_droidcam_memakai_gateway_usb(self):
        with patch("kamera.subprocess.run") as run, patch("kamera.cv2.VideoCapture") as capture:
            run.return_value.stdout = "fe80::1\n192.168.42.129\n"
            open_camera(ANDROID_USB)
            url, backend, params = capture.call_args.args
            self.assertEqual(url, "http://192.168.42.129:4747/video")
            self.assertEqual(backend, cv2.CAP_FFMPEG)
            self.assertIn(cv2.CAP_PROP_READ_TIMEOUT_MSEC, params)

    def test_droidcam_tanpa_tethering_tidak_membuka_webcam(self):
        with patch("kamera.subprocess.run") as run, patch("kamera.cv2.VideoCapture") as capture:
            run.return_value.stdout = ""
            with self.assertRaisesRegex(OSError, "tethering USB"):
                open_camera(ANDROID_USB)
            capture.assert_not_called()

    def test_sumber_android_dan_kamera_virtual(self):
        android = CameraInfo(1, "Android Webcam", "usb1", None, None, cv2.CAP_DSHOW)
        camo = CameraInfo(2, "Camo", "", None, None, cv2.CAP_DSHOW)
        devices = {
            cv2.CAP_DSHOW: [android, camo],
            cv2.CAP_MSMF: [CameraInfo(0, android.name, "usb1", None, None, cv2.CAP_MSMF)],
        }
        with patch("kamera.supported_backends", tuple(devices)), \
             patch("kamera.enumerate_cameras", side_effect=devices.get), \
             patch("kamera.cv2.VideoCapture") as capture:
            self.assertEqual(camera_sources(), [android, camo])
            capture.assert_not_called()
            open_camera(camo)
            capture.assert_called_once_with(2, cv2.CAP_DSHOW)
            devices[cv2.CAP_DSHOW] = [CameraInfo(3, android.name, "usb1", None, None, cv2.CAP_DSHOW)]
            open_camera(android)
            capture.assert_called_with(3, cv2.CAP_DSHOW)

    def test_kabel_lepas_tidak_beralih_ke_kamera_lain(self):
        phone = CameraInfo(0, "Webcam", "usb1", None, None, cv2.CAP_DSHOW)
        other = CameraInfo(0, "Webcam", "usb2", None, None, cv2.CAP_DSHOW)
        with patch("kamera.enumerate_cameras", return_value=[other]), \
             patch("kamera.cv2.VideoCapture") as capture:
            with self.assertRaisesRegex(OSError, "terputus"):
                stream(None, threading.Event(), lambda *_: None, phone)
            capture.assert_not_called()

    def test_aplikasi_memulai_kamera(self):
        with patch("kamera.LiveView") as create:
            view=launch(object())
            self.assertIs(view,create.return_value)
            view.start.assert_called_once_with(None)

    def test_warna_di_layar_lanskap_tanpa_panel(self):
        im=Image.new("RGB",(180,240),"white")
        labels=np.zeros((240,180),np.uint8)
        labels[:,20:160]=11
        objects=[dict(kategori=name,kotak=[x,55,x+16,90],permukaan=name=="Dugaan retak")
                 for x,name in [(30,"Motor"),(60,"Kursi"),(90,"Orang"),(120,"Dugaan retak")]]
        result=assess(im,labels,objects)
        rendered=compose((400,240),im,result)
        # Margin kiri 110 piksel ketika gambar potret ditampilkan utuh.
        self.assertEqual(rendered.getpixel((115,220)),(255,255,255))
        self.assertEqual(rendered.getpixel((180,220)),(196,237,233))
        for x,color in [(30,(37,99,235)),(60,(250,204,21)),(90,(193,200,206)),(120,(249,115,22))]:
            outline=rendered.crop((110+x,55,110+x+17,91))
            self.assertTrue(np.any(np.all(np.asarray(outline)==color,axis=2)))
        self.assertNotEqual(rendered.tobytes(),compose((400,240),im,result,detail=True).tobytes())

    def test_status_deteksi_genangan_dan_hambatan(self):
        im=Image.new("RGB",(200,200))
        labels=np.zeros((200,200),np.uint8)
        labels[:,40:140]=11
        labels[100:130,60:90]=WATER_CLASS
        objects=[dict(kategori="Motor",kotak=[38,70,60,120]),dict(kategori="Orang",kotak=[50,20,60,100]),
                 dict(kategori="Mobil",kotak=[160,75,195,120]),
                 dict(kategori="Dugaan retak",kotak=[70,140,100,165],permukaan=True)]
        found=assess(im,labels,objects)
        self.assertEqual(found.condition,"Deteksi berhasil")
        self.assertEqual((found.people,found.obstacles,found.damage_count,found.puddle_count),(1,1,1,1))
        self.assertIn("Motor",found.hazard_names)
        self.assertIn("Dugaan retak",found.hazard_names)
        self.assertIn("Dugaan genangan air",found.hazard_names)
        self.assertNotIn("Orang",found.hazard_names)
        by_name={o["kategori"]:o for o in found.objects}
        self.assertTrue(by_name["Motor"]["berpotensi_hambatan"])
        self.assertIn("Berpotensi menghambat",by_name["Motor"]["keterangan"])
        self.assertNotIn("Mobil",by_name)
        self.assertTrue(by_name["Dugaan genangan air"]["berpotensi_hambatan"])
        # Mobil setengah terpotong di tepi kiri jalan yang hanya sedikit menyentuh tepi trotoar.
        road_labels=np.full((200,200),6,np.uint8)
        road_labels[:,38:170]=11
        edge_car=assess(im,road_labels,[dict(kategori="Mobil",kotak=[0,60,55,120])])
        self.assertEqual(edge_car.objects,[])
        missing=assess(im,labels*0,objects)
        self.assertIsNone(missing.obstacles)
        self.assertEqual(missing.objects,[])
        self.assertEqual(missing.condition,"Trotoar tidak terdeteksi")

    def test_kamera_mengirim_frame_dan_dilepas(self):
        stop=threading.Event()
        release=threading.Event()
        received=[]
        def slow_detector(image,**kwargs):
            release.wait(3)
            return assess(image,np.zeros((image.height,image.width),np.uint8),[])
        with patch("kamera.cv2.VideoCapture") as factory, patch("kamera.analyze",side_effect=slow_detector) as detector:
            cap=factory.return_value
            cap.isOpened.return_value=True
            cap.get.return_value=30
            cap.read.return_value=(True,np.zeros((32,64,3),np.uint8))
            def send(kind,value):
                received.append(kind)
                if len(received)==4:
                    stop.set()
                    release.set()
            stream(None,stop,send)
            factory.assert_called_once_with(0)
            detector.assert_called_once()
            cap.release.assert_called_once()
        self.assertEqual(received,["live"]*4)

    def test_overlay_mengikuti_gerak_dan_menolak_adegan_baru(self):
        rng=np.random.default_rng(7)
        pixels=rng.integers(0,256,(100,160,3),dtype=np.uint8)
        im=Image.fromarray(pixels)
        labels=np.zeros((100,160),np.uint8)
        labels[:,30:120]=11
        analysis=assess(im,labels,[dict(kategori="Orang",kotak=[45,35,65,60])])
        overlay=Overlay(analysis,1)
        shifted=overlay.project(Image.fromarray(np.roll(pixels,4,axis=1)),1.2)
        self.assertIsNotNone(shifted)
        self.assertAlmostEqual(shifted.objects[0]["kotak"][0],49,delta=1)
        self.assertFalse(shifted.sidewalk[50,31])
        self.assertIsNone(overlay.project(Image.new("RGB",im.size,"white"),1.3))
        self.assertIsNone(overlay.project(im,4))

    def test_kamera_gagal_dilepas(self):
        with patch("kamera.cv2.VideoCapture") as factory:
            cap=factory.return_value
            cap.isOpened.return_value=False
            with self.assertRaisesRegex(OSError,"Kamera belum tersedia"):
                stream(None,threading.Event(),lambda *_:None)
            cap.release.assert_called_once()


if __name__=="__main__":
    unittest.main()

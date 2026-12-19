"""Proyeksi singkat anotasi model ke frame pratinjau berdasarkan gerak piksel."""
from dataclasses import replace

import cv2
import numpy as np


def thumbnail_gray(image):
    scale=min(1,192/max(image.size))
    size=(max(1,round(image.width*scale)),max(1,round(image.height*scale)))
    small=cv2.resize(np.asarray(image),size,interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small,cv2.COLOR_RGB2GRAY)


class Overlay:
    def __init__(self,result,stamp):
        self.result=result
        self.stamp=stamp
        self.gray=thumbnail_gray(result.image)
        self.grid_y,self.grid_x=np.indices(self.gray.shape,dtype=np.float32)
        self.previous=self.gray
        self.map_x=self.grid_x
        self.map_y=self.grid_y
        self.mask=cv2.resize(result.sidewalk.astype(np.uint8),self.gray.shape[::-1],
                             interpolation=cv2.INTER_AREA)

    def project(self,image,stamp):
        # Jangan membawa hitungan melalui perubahan adegan atau jeda yang panjang.
        if stamp-self.stamp>2 or image.size!=self.result.image.size:
            return None
        if stamp==self.stamp:
            return self.result
        gray=thumbnail_gray(image)
        flow=cv2.calcOpticalFlowFarneback(gray,self.previous,None,.5,3,15,3,5,1.2,0)
        mx,my=self.grid_x+flow[:,:,0],self.grid_y+flow[:,:,1]
        reference=cv2.remap(self.previous,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        residual=cv2.absdiff(gray,reference)
        if residual.mean()>15 or (residual>36).mean()>.13:
            return None
        # Susun perpindahan antarframe. Mask asli hanya diambil sampelnya sekali.
        self.map_x=cv2.remap(self.map_x,mx,my,cv2.INTER_LINEAR,borderValue=-1000)
        self.map_y=cv2.remap(self.map_y,mx,my,cv2.INTER_LINEAR,borderValue=-1000)
        self.previous=gray
        mx,my=self.map_x,self.map_y
        anchor=cv2.remap(self.gray,mx,my,cv2.INTER_LINEAR)
        aligned=(cv2.absdiff(gray,anchor)<45)&(mx>=0)&(my>=0)
        if aligned.mean()<.50:
            return None
        sx,sy=image.width/gray.shape[1],image.height/gray.shape[0]
        objects=[]
        uncertain=False
        for obj in self.result.objects:
            x1,y1,x2,y2=obj["kotak"]
            # Piksel frame baru yang berasal dari kotak lama.
            inside=(mx>=x1/sx)&(mx<=x2/sx)&(my>=y1/sy)&(my<=y2/sy)
            yy,xx=np.nonzero(inside)
            if not len(xx) or aligned[inside].mean()<.6:
                uncertain=True
                continue
            dx=np.median(mx[inside]-xx)
            dy=np.median(my[inside]-yy)
            left=max(0,round(x1-dx*sx))
            right=min(image.width-1,round(x2-dx*sx))
            top=max(0,round(y1-dy*sy))
            bottom=min(image.height-1,round(y2-dy*sy))
            if right<=left or bottom<=top:
                uncertain=True
                continue
            objects.append(dict(obj,kotak=[left,top,right,bottom]))
        mask=cv2.remap(self.mask,mx,my,cv2.INTER_NEAREST)
        return replace(self.result,image=image,objects=objects,sidewalk=mask.astype(bool)&aligned,
                       people=sum(o["kategori"]=="Orang" for o in objects),
                       obstacles=None if uncertain else self.result.obstacles)

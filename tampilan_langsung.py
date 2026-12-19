"""Komposisi foto/video dan ringkasan deteksi objek trotoar pada satu layar."""
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont


@lru_cache(maxsize=32)
def font(size, bold=False):
    try:
        return ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def box_color(obj):
    if obj.get("permukaan"):
        return "#F97316"
    if obj.get("genangan"):
        return "#0EA5E9"
    if obj.get("mengambil_ruang"):
        return "#2563EB" if obj["kategori"] == "Motor" else "#FACC15"
    return "#C1C8CE"


def compose(size, image, result=None, message=None, *, detail=False):
    w,h = size
    background = Image.new("RGB", size, "#10191C")
    draw = ImageDraw.Draw(background, "RGBA")
    if image is not None:
        scale = min(w/image.width, h/image.height)
        iw,ih = max(1, round(image.width*scale)),max(1, round(image.height*scale))
        ox,oy = (w-iw)//2,(h-ih)//2
        photo = image.resize((iw,ih), Image.Resampling.BILINEAR)
        if result is not None:
            mask = Image.fromarray(result.sidewalk.astype("uint8")*64).resize((iw,ih), Image.Resampling.NEAREST)
            photo.paste((20,184,166),(0,0,iw,ih),mask)
            painter = ImageDraw.Draw(photo,"RGBA")
            inset = max(4,round(iw*.012))
            size_px = max(10,min(22,round(iw*.026),round(ih*.034)))
            title_font = font(size_px,True)
            caption_font = font(max(9,round(size_px*.72)))
            subtitle = result.summary_text
            if len(subtitle) > 48:
                subtitle = subtitle[:45] + "…"
            tx = inset+12
            hud_width = max(painter.textlength(result.condition,font=title_font),
                            painter.textlength(subtitle,font=caption_font),
                            painter.textlength("Status deteksi",font=caption_font))+24
            hud_width = min(hud_width, iw - inset * 2)
            hud = (inset,inset,inset+hud_width,inset+size_px*3+14)
            occupied = [hud]
            label_size = max(11,min(20,round(ih*.029)))
            label_font = font(label_size,True)
            label_height = label_size+6
            labels = []
            for obj in result.objects:
                name = obj["kategori"]
                hazard = bool(obj.get("berpotensi_hambatan"))
                c = box_color(obj)
                x1,y1,x2,y2 = [round(v*(iw/image.width if i%2==0 else ih/image.height))
                                for i,v in enumerate(obj["kotak"])]
                painter.rectangle((x1,y1,x2,y2), outline=c, width=3 if hazard else 1)
                if not (detail or hazard):
                    continue
                text = name.lower()
                if hazard:
                    text += " · hambatan"
                elif detail and obj.get("posisi_ragu"):
                    text += " · posisi ragu"
                labels.append(((x1+x2)//2,y1,text))
            for center,y,text in labels:
                lw = int(painter.textlength(text,font=label_font))+6
                lx = max(0,min(center-lw//2,iw-lw))
                locations = [max(0,min(ih-label_height,y+3+label_height*n)) for n in (0,-1,1,2,-2,3,-3)]
                def collision(ly):
                    return sum(max(0,min(lx+lw,b[2])-max(lx,b[0])) * max(0,min(ly+label_height,b[3])-max(ly,b[1]))
                               for b in occupied)
                ly = min(locations,key=collision)
                occupied.append((lx,ly,lx+lw,ly+label_height))
                painter.rounded_rectangle((lx,ly,lx+lw,ly+label_height),radius=4,fill=(12,29,33,220))
                painter.text((lx+3,ly+3),text,font=label_font,anchor="lt",fill="white")
            accent = "#78E2BB" if result.obstacles is not None else "#C5D3D6"
            painter.rounded_rectangle(hud,radius=8,fill=(12,29,33,228))
            painter.text((tx,inset+6),"Status deteksi",font=caption_font,anchor="lt",fill="#C8D9D9")
            painter.text((tx,inset+size_px+6),result.condition,font=title_font,anchor="lt",fill=accent)
            painter.text((tx,inset+2*size_px+11),subtitle,font=caption_font,anchor="lt",fill="white")
        background.paste(photo,(ox,oy))
    if result is not None and detail:
        cw = min(w-32,560)
        lines = []
        for obj in result.objects:
            ket = obj.get("keterangan", "")
            lines.append((obj["kategori"], ket, bool(obj.get("berpotensi_hambatan")), box_color(obj)))
        shown = lines[:5]
        extra = len(lines) - len(shown)
        row_h = 22
        panel_h = 62 + max(1, len(shown)) * row_h + (20 if extra > 0 else 0)
        x, y = (w-cw)//2, max(12, h - panel_h - 14)
        draw.rounded_rectangle((x,y,x+cw,h-14),radius=16,fill=(12,27,32,238),outline=(107,140,139,210))
        header = f"{result.condition} · Objek & potensi hambatan"
        draw.text((x+18,y+12),header,font=font(14,True),fill="#75E1D1" if result.obstacles is not None else "white")
        draw.line((x+18,y+38,x+cw-18,y+38),fill=(115,144,148,140))
        if not shown:
            draw.text((x+18,y+46),"Tidak ada objek terdeteksi pada frame ini.",font=font(13),fill="#D5E2E3")
        for i,(name,ket,hazard,c) in enumerate(shown):
            ry = y + 46 + i * row_h
            draw.ellipse((x+18,ry+4,x+28,ry+14),fill=c)
            text = f"{name} — {ket}" if ket else name
            draw.text((x+36,ry),text,font=font(12,bold=hazard),fill="white" if hazard else "#C8D6D8")
        if extra > 0:
            draw.text((x+36,y+46+len(shown)*row_h),f"+ {extra} objek lainnya",font=font(12),fill="#A9BDC0")
    elif message and image is None:
        bbox=draw.textbbox((0,0),message,font=font(15))
        tw=bbox[2]-bbox[0]
        draw.rounded_rectangle(((w-tw)//2-15,h-77,(w+tw)//2+15,h-34),radius=12,fill=(14,35,41,230))
        draw.text((w//2,h-56),message,font=font(15),fill="white",anchor="mm")
    return background

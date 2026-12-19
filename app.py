"""Walkable AI — meja pemeriksaan lokal Kelompok 2."""
import copy
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from PIL import ImageTk
import cv2
import numpy as np

from detektor import predict
from dialogs import box_dialog, pick_media
from evaluasi import evaluate
from media import OUT, identity, inventory, key, read_json, sample_frames, save_json, scan, source_image
from penilaian import (CHECK, COLORS, DAMAGE, MOTOR, MOVING, OBJECT, PERSON, STATUSES,
                       STATUS_COLOR, STILL, UNKNOWN, blank_sheet, caption, export_csv, findings,
                       json_path, load_sheet, objects, position, render, save_sheet,
                       video_summary, visual)


class Desk:
    def __init__(self, root):
        self.root = root
        root.title("Walkable AI · Pemeriksaan trotoar")
        root.geometry(f"{min(1260,root.winfo_screenwidth()-50)}x{min(835,root.winfo_screenheight()-85)}")
        root.minsize(880,600)
        self.rows = inventory() or scan()
        self.row = self.image = self.frame = self.pred = None
        self.sheet, self.gt = {}, {}
        self.mode = MOVING
        self.interval = 1.0
        self.frames = []
        self.tool, self.points, self.start, self.target = "", [], None, None
        self.reference = self.dirty = False
        self.pending = None
        self.show_people = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value=UNKNOWN)
        self.reason = tk.StringVar()
        self.check_area = tk.BooleanVar()
        self.done_objects, self.done_damage, self.done_gt = (tk.BooleanVar() for _ in range(3))
        self.layout()
        self.reason.trace_add("write",self.changed)
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.bind("<Control-s>",lambda e:self.save())
        root.bind("<Escape>",lambda e:self.cancel_tool())
        root.report_callback_exception = lambda typ, exc, tb: messagebox.showerror("Walkable AI",str(exc),parent=root)
        self.refresh()

    def button(self, parent, text, action):
        b = ttk.Button(parent,text=text,command=action)
        b.pack(side="left",padx=(0,4),pady=2)
        return b

    def layout(self):
        style=ttk.Style()
        style.theme_use("clam")
        style.configure(".",font=("Segoe UI",9))
        style.configure("TNotebook.Tab",padding=(7,5))
        style.configure("TButton",padding=(7,4))
        header=tk.Frame(self.root,bg="#103839",padx=16,pady=10)
        header.pack(fill="x")
        tk.Label(header,text="Walkable AI",bg="#103839",fg="white",font=("Segoe UI Semibold",19)).pack(side="left")
        tk.Label(header,text="  /   Pemeriksaan trotoar",bg="#103839",fg="#A9DCD3",font=("Segoe UI",11)).pack(side="left")
        self.ref_button=ttk.Button(header,text="Mode acuan",command=self.switch_reference)
        self.ref_button.pack(side="right",padx=(6,0))
        ttk.Button(header,text="Buka media",command=self.choose).pack(side="right")
        self.filename=ttk.Label(self.root,padding=(14,7),font=("Segoe UI Semibold",11))
        self.filename.pack(fill="x")
        self.video=ttk.Frame(self.root,padding=(10,0))
        self.work=ttk.Frame(self.root,padding=(10,0))
        self.work.pack(fill="both",expand=True)
        for txt,cmd in [("‹",lambda:self.step(-1)),("›",lambda:self.step(1)),("Atur cuplikan",self.video_options),
                        ("Analisis cuplikan video",self.batch),("Ringkasan video",self.video_report)]:
            self.button(self.video,txt,cmd)
        self.video_pos=ttk.Label(self.video)
        self.video_pos.pack(side="left")
        left=ttk.Frame(self.work)
        left.pack(side="left",fill="both",expand=True)
        self.bar=ttk.Frame(left)
        self.bar.pack(fill="x",pady=(0,4))
        self.poly_buttons=[]
        for txt,cmd in [("Poligon",lambda:self.arm("area")),("Tutup",self.commit_poly),
                        ("Urungkan titik",self.undo),("Reset area",self.reset_poly)]:
            self.poly_buttons.append(self.button(self.bar,txt,cmd))
        self.button(self.bar,"Gambar kotak",lambda:self.arm("kotak"))
        self.canvas=tk.Canvas(left,bg="#182529",highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",self.resize)
        self.canvas.bind("<Destroy>",self.cancel_resize)
        self.canvas.bind("<Button-1>",self.press)
        self.canvas.bind("<B1-Motion>",self.drag)
        self.canvas.bind("<ButtonRelease-1>",self.release)
        self.guide=ttk.Label(left,wraplength=550,padding=(0,5))
        self.guide.pack(fill="x")
        legend=ttk.Frame(left)
        legend.pack(fill="x",pady=(0,6))
        for i,(label,color) in enumerate([("Area trotoar — manual","#14B8A6"),("Motor di trotoar",COLORS[MOTOR]),
                                          ("Kerusakan",COLORS[DAMAGE]),("Benda penghalang",COLORS[OBJECT]),
                                          ("Orang / motor di luar atau ragu","#A9B0B9")]):
            cell=ttk.Frame(legend)
            cell.grid(row=i//3,column=i%3,sticky="w",padx=(0,9))
            tk.Label(cell,bg=color,width=2).pack(side="left",padx=(0,4),pady=5)
            ttk.Label(cell,text=label).pack(side="left")
        right=ttk.Frame(self.work,width=345,padding=(10,0,0,0))
        right.pack_propagate(False)
        right.pack(side="right",fill="y")
        self.tabs=ttk.Notebook(right)
        self.tabs.pack(fill="both",expand=True)
        self.summary,self.listtab,self.review=(ttk.Frame(self.tabs,padding=9) for _ in range(3))
        for page,title in [(self.summary,"Ringkasan"),(self.listtab,"Temuan"),(self.review,"Penilaian")]:
            self.tabs.add(page,text=title)
        self.badge=tk.Label(self.summary,font=("Segoe UI Semibold",13),anchor="w",padx=9,pady=7,fg="white")
        self.badge.pack(fill="x")
        self.numbers=ttk.Label(self.summary,justify="left",wraplength=292)
        self.numbers.pack(anchor="w",pady=9)
        ttk.Checkbutton(self.summary,text="Tampilkan kotak orang",variable=self.show_people,command=self.paint).pack(anchor="w")
        self.detect_button=ttk.Button(self.summary,text="Jalankan deteksi YOLO",command=self.detect)
        self.detect_button.pack(fill="x",pady=(9,2))
        self.listbox=tk.Listbox(self.listtab,exportselection=False,height=10,activestyle="none")
        self.listbox.pack(fill="both",expand=True)
        for label,action in (("Ubah detail",self.edit),("Gambar ulang kotak",self.redraw_box),("Hapus kotak",self.remove)):
            ttk.Button(self.listtab,text=label,command=action).pack(fill="x",pady=(4,0))
        ttk.Label(self.review,text="Ruang berjalan · penilaian manual").pack(anchor="w")
        status=ttk.Combobox(self.review,textvariable=self.status,values=STATUSES,state="readonly")
        status.pack(fill="x",pady=(3,8))
        status.bind("<<ComboboxSelected>>",self.changed)
        ttk.Label(self.review,text="Alasan berdasarkan ruang lewat yang terlihat").pack(anchor="w")
        ttk.Entry(self.review,textvariable=self.reason).pack(fill="x",pady=(3,10))
        ttk.Checkbutton(self.review,text="Batas area perlu ditinjau",variable=self.check_area,
                        command=self.mark_area).pack(anchor="w",pady=(0,8))
        ttk.Label(self.review,text="Selesai diperiksa",font=("Segoe UI Semibold",10)).pack(anchor="w")
        for label,var in (("Benda penghalang",self.done_objects),("Kerusakan permukaan",self.done_damage)):
            ttk.Checkbutton(self.review,text=label,variable=var,command=self.changed).pack(anchor="w")
        self.gt_check=ttk.Checkbutton(self.listtab,text="Acuan motor selesai diperiksa",variable=self.done_gt,command=self.changed)
        foot=ttk.Frame(self.root,padding=(10,6))
        foot.pack(fill="x")
        self.feedback=ttk.Label(foot,text="Pilih foto atau video dari inventaris.")
        self.feedback.pack(side="left",fill="x",expand=True)
        self.button(foot,"Evaluasi motor",self.eval_report)
        self.button(foot,"Ekspor CSV",self.csv)
        self.button(foot,"Simpan",self.save)

    def changed(self,*args):
        if self.row:
            self.dirty=True
            self.feedback.configure(text="Perubahan belum disimpan")
            self.sync()
            self.stats()

    def sync(self):
        if self.reference:
            self.gt["selesai"]=self.done_gt.get()
        elif self.sheet:
            self.sheet.update(status=self.status.get(),alasan=self.reason.get().strip(),
                              tinjau_area=self.check_area.get(),selesai_benda=self.done_objects.get(),
                              selesai_permukaan=self.done_damage.get())

    def mark_area(self):
        self.changed()
        self.refresh()

    def usable_polygon(self):
        return [] if self.sheet.get("tinjau_area") else self.sheet.get("poligon",[])

    def leave(self):
        if self.points or self.start:
            if not messagebox.askyesno("Gambar belum selesai","Tinggalkan gambar yang sedang dibuat?"):
                return False
            self.cancel_tool()
        if not self.dirty:
            return True
        answer=messagebox.askyesnocancel("Perubahan", "Simpan perubahan sebelum berpindah?")
        if answer is None:
            return False
        return self.save() if answer else True

    def close(self):
        if self.leave():
            self.root.destroy()

    def choose(self):
        row=pick_media(self.root,self.rows)
        if row and self.leave():
            self.open(row)

    def open(self,row,frame=None,mode=None,interval=None):
        config=read_json(json_path("video",row["id"]),{}) if row["jenis"]=="video" else {}
        mode=mode or config.get("mode",MOVING)
        interval=interval or config.get("interval",1.0)
        frames=sample_frames(row,interval) if row["jenis"]=="video" else []
        if frames and frame is None:
            frame=frames[0]
        im=source_image(row,frame)
        sheet=(blank_sheet if self.reference else load_sheet)(row,frame,im.size,mode)
        gt=read_json(json_path("acuan",key(row,frame)),dict(**identity(row,frame,im.size),objek=[],selesai=False,mode=mode))
        pred=read_json(json_path("prediksi",key(row,frame)),None) if not self.reference else None
        self.image,self.row,self.frame,self.mode,self.interval,self.frames=im,row,frame,mode,interval,frames
        self.sheet,self.gt,self.pred=sheet,gt,pred
        self.tool,self.points,self.start,self.target="",[],None,None
        self.status.set(sheet["status"])
        self.done_objects.set(sheet["selesai_benda"])
        self.done_damage.set(sheet["selesai_permukaan"])
        self.done_gt.set(gt["selesai"])
        self.check_area.set(sheet.get("tinjau_area",False))
        self.reason.set(sheet["alasan"])
        self.dirty=False
        self.feedback.configure(text="Mode acuan independen" if self.reference else "Media siap diperiksa")
        if frames:
            self.video.pack(before=self.work,fill="x",pady=(0,5))
            self.video_pos.configure(text=f"{frames.index(frame)+1}/{len(frames)} · frame {frame} · {sheet['detik']:.2f} dtk · {mode}")
        else:
            self.video.pack_forget()
        self.refresh()

    def refresh(self):
        self.filename.configure(text=(Path(self.row["path"]).name+f"   ·   {self.image.width} × {self.image.height} px"
                                      if self.row else "Pilih media untuk mulai memeriksa"))
        self.guide.configure(text="Acuan independen · gambar setiap motor dan tentukan posisinya." if self.reference else
                             "Klik Poligon untuk menandai batas trotoar, atau Gambar kotak untuk menambah temuan.")
        self.ref_button.configure(text="Kembali ke pemeriksaan" if self.reference else "Mode acuan")
        for b in self.poly_buttons:
            b.configure(state="disabled" if self.reference else "normal")
        for tab in (self.summary,self.review):
            self.tabs.tab(tab,state="hidden" if self.reference else "normal")
        if self.reference:
            self.gt_check.pack(anchor="w",pady=6)
            self.tabs.select(self.listtab)
        else:
            self.gt_check.pack_forget()
        self.entries=([(f"g{i}",o) for i,o in enumerate(self.gt.get("objek",[]))] if self.reference else
                      objects(self.sheet,self.pred) if self.row else [])
        self.listbox.delete(0,"end")
        for _,o in self.entries:
            self.listbox.insert("end",f"{caption(o,self.usable_polygon())} · {o['sumber']}")
        self.listbox.bind("<<ListboxSelect>>",self.detail)
        self.stats()
        self.paint()

    def stats(self):
        if self.reference:
            return
        s=self.sheet
        status=s.get("status",UNKNOWN)
        self.badge.configure(text=status,bg=STATUS_COLOR[status])
        if not self.row:
            self.numbers.configure(text="Belum ada media terpilih.")
            return
        f=findings(s,self.pred)
        scope="hasil model dan koreksi" if s["koreksi"] or any(o["kategori"]==PERSON for o in s["objek"]) else "hasil deteksi"
        self.numbers.configure(text=f"Penilaian manual · {s['alasan'] or 'Alasan belum diisi'}\n\n"
              f"Orang terlihat: {f['orang']}\nSeluruh gambar/frame · {scope}\n\n"
              f"Motor di trotoar: {f['motor']}\nPenghalang lain: {f['penghalang']}"
              + (f" — {f['rincian']}" if f["rincian"] else "")+
              f"\nKerusakan: {f['kerusakan']}\nPerlu ditinjau: {f['perlu_ditinjau']}\n\nPermukaan: {f['permukaan']}"
              + ("\nBatas area perlu ditinjau." if s.get("tinjau_area") else "")
              + ("\nPemeriksaan benda belum selesai." if not s["selesai_benda"] else ""))

    def resize(self,event):
        self.cancel_resize()
        self.pending=self.root.after(85,self.paint)

    def cancel_resize(self,event=None):
        if self.pending:
            self.root.after_cancel(self.pending)
            self.pending=None

    def paint(self):
        self.cancel_resize()
        c=self.canvas
        c.delete("all")
        w,h=c.winfo_width(),c.winfo_height()
        if not self.image:
            c.create_text(w/2,h/2,text="Buka media",fill="#BDD4CF",font=("Segoe UI",16))
            return
        scale=min(w/self.image.width,h/self.image.height)
        dw,dh=max(1,round(self.image.width*scale)),max(1,round(self.image.height*scale))
        self.sx,self.sy=dw/self.image.width,dh/self.image.height
        self.ox,self.oy=(w-dw)//2,(h-dh)//2
        s={} if self.reference else self.sheet
        img=render(self.image,s,self.entries,(dw,dh),self.show_people.get() or self.reference)
        self.tk_image=ImageTk.PhotoImage(img)
        c.create_image(self.ox,self.oy,image=self.tk_image,anchor="nw")
        self.draw_points()

    def draw_points(self):
        self.canvas.delete("draft")
        coords=[]
        for x,y in self.points:
            x,y=self.ox+x*self.sx,self.oy+y*self.sy
            coords.extend((x,y))
            self.canvas.create_oval(x-3,y-3,x+3,y+3,fill="#14B8A6",outline="white",tags="draft")
        if len(coords)>=4:
            self.canvas.create_line(*coords,fill="#14B8A6",width=2,tags="draft")

    def point(self,event,clamp=False):
        x=(event.x-self.ox)/self.sx
        y=(event.y-self.oy)/self.sy
        if not clamp and not (0<=x<self.image.width and 0<=y<self.image.height):
            return None
        return [max(0,min(self.image.width-1,round(x))),max(0,min(self.image.height-1,round(y)))]

    def arm(self,tool):
        if not self.row:
            return
        self.cancel_tool()
        self.tool=tool
        self.guide.configure(text="Klik titik batas secara berurutan, lalu pilih Tutup." if tool=="area" else
                             "Seret dari satu sudut objek ke sudut seberangnya. Esc membatalkan.")

    def cancel_tool(self):
        self.tool,self.points,self.target,self.start="",[],None,None
        self.canvas.delete("draft","rubber")

    def press(self,e):
        if not self.image:
            return
        pt=self.point(e)
        if pt is None:
            return
        if self.tool=="area":
            self.points.append(pt)
            self.draw_points()
        elif self.tool=="kotak":
            self.start=pt

    def drag(self,e):
        if self.start:
            x,y=self.start
            self.canvas.delete("rubber")
            self.canvas.create_rectangle(self.ox+x*self.sx,self.oy+y*self.sy,e.x,e.y,
                                         outline="white",width=2,dash=(4,2),tags="rubber")

    def release(self,e):
        if not self.start:
            return
        x,y=self.start
        a,b=self.point(e,True)
        target=self.target
        self.cancel_tool()
        if abs(a-x)<2 or abs(b-y)<2:
            return
        rect=[min(a,x),min(b,y),max(a,x),max(b,y)]
        old=dict(self.entries).get(target)
        item=box_dialog(self.root,rect,old,self.reference,bool(self.usable_polygon()))
        if item:
            self.apply_box(target,item)

    def undo(self):
        if self.points:
            self.points.pop()
            self.draw_points()

    def commit_poly(self):
        if len(self.points)<3 or cv2.contourArea(np.array(self.points,np.int32))<1:
            messagebox.showinfo("Area trotoar","Tandai minimal tiga titik yang membentuk area.")
            return
        self.sheet["poligon"]=self.points.copy()
        self.cancel_tool()
        self.changed()
        self.refresh()

    def reset_poly(self):
        if self.row:
            self.cancel_tool()
            self.sheet["poligon"]=[]
            self.changed()
            self.refresh()

    def selected(self):
        idx=self.listbox.curselection()
        return self.entries[idx[0]] if idx else (None,None)

    def detail(self,event=None):
        _,o=self.selected()
        if o:
            self.guide.configure(text=f"{o['sumber']} · {position(o,self.usable_polygon())} · {o.get('catatan') or 'Tanpa catatan'}")

    def apply_box(self,target,item):
        if self.reference:
            self.done_gt.set(False)
        if target is None:
            (self.gt if self.reference else self.sheet)["objek"].append(item)
        elif target.startswith("p"):
            self.sheet["koreksi"][target[1:]]=item
        else:
            arr=(self.gt if self.reference else self.sheet)["objek"]
            idx=int(target[1:])
            if item is None:
                arr.pop(idx)
            else:
                arr[idx]=item
        self.changed()
        self.refresh()
        self.tabs.select(self.listtab)

    def edit(self):
        target,o=self.selected()
        if o:
            prior={**o,"relasi":position(o,self.usable_polygon())}
            item=box_dialog(self.root,o["kotak"],prior,self.reference,bool(self.usable_polygon()))
            if item:
                self.apply_box(target,item)

    def redraw_box(self):
        target,_=self.selected()
        if target:
            self.arm("kotak")
            self.target=target

    def remove(self):
        target,_=self.selected()
        if target:
            self.apply_box(target,None)

    def save(self):
        if not self.row:
            return False
        if self.points:
            messagebox.showinfo("Poligon belum ditutup","Tutup poligon atau batalkan dengan Esc sebelum menyimpan.")
            return False
        self.sync()
        if self.reference:
            self.gt["mode"]=self.mode
            save_json(json_path("acuan",key(self.row,self.frame)),self.gt)
        else:
            if self.sheet["status"]!=UNKNOWN and not self.sheet["alasan"]:
                self.tabs.select(self.review)
                messagebox.showinfo("Alasan penilaian","Tuliskan alasan singkat untuk status ruang berjalan.")
                return False
            save_sheet(self.row,self.frame,self.mode,self.sheet)
            visual(self.row,self.frame,self.mode,self.image,self.sheet,self.pred,self.show_people.get())
        self.dirty=False
        self.feedback.configure(text="Acuan tersimpan" if self.reference else "Penilaian dan visual tersimpan")
        return True

    def switch_reference(self):
        if not self.leave():
            return
        self.reference=not self.reference
        if self.row:
            self.open(self.row,self.frame,self.mode,self.interval)
        else:
            self.refresh()
            self.feedback.configure(text="Buka media untuk membuat acuan independen." if self.reference else "Pilih foto atau video dari inventaris.")
        if not self.reference:
            self.tabs.select(self.summary)

    def background(self,title,work,finish):
        # Pekerja hanya memproses media/disk. Semua operasi Tk tetap di thread utama.
        win=tk.Toplevel(self.root)
        win.title(title)
        win.transient(self.root)
        win.grab_set()
        win.protocol("WM_DELETE_WINDOW",lambda:None)
        label=ttk.Label(win,text=title,padding=20)
        label.pack()
        channel=queue.Queue()
        def run():
            try:
                channel.put(("done",work(lambda msg:channel.put(("info",msg)))))
            except Exception as exc:
                channel.put(("error",str(exc)))
        def poll():
            while not channel.empty():
                kind,value=channel.get()
                if kind=="info":
                    label.configure(text=value)
                else:
                    win.destroy()
                    if kind=="done":
                        finish(value)
                    else:
                        messagebox.showerror(title,value,parent=self.root)
                    return
            self.root.after(70,poll)
        threading.Thread(target=run,daemon=True).start()
        poll()

    def detect(self):
        if not self.row or self.reference:
            return
        def finish(result):
            # Prediksi mentah tersimpan hanya sekali per media/frame; hasil deterministik dipakai ulang.
            save_json(json_path("prediksi",key(self.row,self.frame)),result)
            self.pred=result
            self.changed()
            self.refresh()
            self.feedback.configure(text="Deteksi selesai · simpan untuk memperbarui visual")
        if self.pred is not None:
            self.feedback.configure(text="Prediksi YOLO untuk media ini sudah tersedia")
            return
        self.background("Deteksi YOLO · CPU",lambda notify:predict(self.image,identity(self.row,self.frame,self.image.size)),finish)

    def step(self,direction):
        idx=self.frames.index(self.frame)+direction
        if 0<=idx<len(self.frames) and self.leave():
            self.open(self.row,self.frames[idx],self.mode,self.interval)

    def video_options(self):
        interval=simpledialog.askfloat("Cuplikan berkala","Interval dalam detik",initialvalue=self.interval,minvalue=.1,maxvalue=3600)
        if interval is None:
            return
        same=messagebox.askyesnocancel("Sudut kamera","Apakah kamera diam dengan sudut tetap sepanjang rekaman?\nYa = kamera diam. Tidak = kamera bergerak.")
        if same is None or not self.leave():
            return
        mode=STILL if same else MOVING
        self.open(self.row,None,mode,interval)
        save_json(json_path("video",self.row["id"]),dict(mode=mode,interval=interval))

    def batch(self):
        if self.reference:
            messagebox.showinfo("Mode acuan","Kembali ke pemeriksaan untuk menjalankan model.")
            return
        if self.mode==STILL and not self.usable_polygon():
            messagebox.showinfo("Area trotoar","Tandai dahulu poligon untuk sudut kamera ini.")
            return
        note=("Poligon saat ini akan disalin hanya ke cuplikan kamera diam yang belum memiliki area."
              if self.mode==STILL else "Setiap cuplikan tetap memerlukan poligon sendiri.")
        if not messagebox.askyesno("Analisis video",f"Proses {len(self.frames)} cuplikan video yang dipilih?\n{note}") or not self.save():
            return
        def work(notify):
            for idx,frame in enumerate(self.frames,1):
                notify(f"Cuplikan {idx}/{len(self.frames)} · frame {frame}")
                img=source_image(self.row,frame)
                s=load_sheet(self.row,frame,img.size,self.mode)
                if self.mode==STILL and not s["poligon"]:
                    s["poligon"]=copy.deepcopy(self.sheet["poligon"])
                p=json_path("prediksi",key(self.row,frame))
                result=read_json(p,None)
                if result is None:
                    result=predict(img,identity(self.row,frame,img.size))
                    save_json(p,result)
                save_sheet(self.row,frame,self.mode,s)
                visual(self.row,frame,self.mode,img,s,result)
        self.background("Analisis cuplikan",work,lambda _:self.open(self.row,self.frame,self.mode,self.interval))

    def video_report(self):
        if self.reference:
            return
        if self.dirty and not self.save():
            return
        messagebox.showinfo("Kondisi cuplikan pada interval aktif",video_summary(self.row,self.frames,self.mode))

    def csv(self):
        if self.dirty and not self.save():
            return
        self.feedback.configure(text=f"CSV tersimpan · {export_csv().relative_to(OUT.parent)}")

    def eval_report(self):
        if self.dirty and not self.save():
            return
        data=evaluate()
        messagebox.showinfo("Evaluasi motor di trotoar","Bagian uji · IoU ≥ 0,50 · poligon manual\n\n"+
                            "\n".join(f"{k.replace('_',' ').capitalize()}: {v}" for k,v in data.items() if k!="dilewati")+
                            "\n"+"\n".join(f"{k}: {v}" for k,v in data["dilewati"].items()))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="Walkable AI · deteksi trotoar langsung")
    source=parser.add_mutually_exclusive_group()
    source.add_argument("file",nargs="?",type=Path,help="Foto atau video lokal")
    source.add_argument("--kamera",action="store_true",help="Langsung buka kamera laptop")
    source.add_argument("--editor",action="store_true",help="Buka meja anotasi dan evaluasi")
    args=parser.parse_args()
    root=tk.Tk()
    if args.editor:
        Desk(root)
    else:
        from kamera import launch
        launch(root,args.file)
    root.mainloop()

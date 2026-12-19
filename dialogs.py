"""Dialog pemilihan media dan anotasi kotak."""
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from penilaian import CHECK, COLORS, DAMAGE, MOTOR, OBJECT, ON, PERSON, RELATIONS, SUBS


def modal(parent, title):
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent)
    win.grab_set()
    win.bind("<Escape>", lambda e: win.destroy())
    win.geometry(f"+{max(0,parent.winfo_rootx()+50)}+{max(0,parent.winfo_rooty()+60)}")
    return win


def pick_media(parent, rows):
    win = modal(parent, "Buka media · Walkable AI")
    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)
    query, kind = tk.StringVar(), tk.StringVar(value="Semua")
    top = ttk.Frame(body)
    top.pack(fill="x", pady=(0,10))
    ttk.Label(top, text="Cari nama / ruas / sesi").pack(side="left")
    field = ttk.Entry(top, textvariable=query)
    field.pack(side="left", padx=8, fill="x", expand=True)
    ttk.Combobox(top, values=("Semua","foto","video"), textvariable=kind, width=7, state="readonly").pack(side="left")
    tree = ttk.Treeview(body, columns=("nama","jenis","ukuran"), show="headings", height=17)
    for col, title, width in (("nama","Berkas",330),("jenis","Jenis",60),("ukuran","Piksel",110)):
        tree.heading(col,text=title)
        tree.column(col,width=width)
    bar = ttk.Scrollbar(body,command=tree.yview)
    bar.pack(side="right",fill="y")
    tree.configure(yscrollcommand=bar.set)
    tree.pack(fill="both",expand=True)
    chosen = []
    def fill(*args):
        tree.delete(*tree.get_children())
        for i,r in enumerate(rows):
            if kind.get() in ("Semua",r["jenis"]) and query.get().casefold() in " ".join(
                    [r["path"],r["ruas"],r["sesi"]]).casefold():
                tree.insert("", "end", iid=str(i), values=(Path(r["path"]).name, r["jenis"], f"{r['lebar']} × {r['tinggi']}"))
    def select(*args):
        if tree.selection():
            chosen.append(rows[int(tree.selection()[0])])
            win.destroy()
    query.trace_add("write",fill)
    kind.trace_add("write",fill)
    tree.bind("<Double-1>",select)
    tree.bind("<Return>",select)
    ttk.Button(body,text="Buka media terpilih",command=select).pack(anchor="e",pady=(10,0))
    fill()
    field.focus_set()
    parent.wait_window(win)
    return chosen[0] if chosen else None


def box_dialog(parent, rect, prior=None, reference=False, has_polygon=True):
    prior = prior or {}
    win = modal(parent, "Acuan motor" if reference else "Detail temuan")
    box = ttk.Frame(win, padding=18)
    box.pack(fill="both",expand=True)
    cat = tk.StringVar(value=MOTOR if reference else prior.get("kategori",OBJECT))
    sub = tk.StringVar(value=prior.get("sublabel",SUBS[cat.get()][0]))
    rel = tk.StringVar(value=prior.get("relasi",CHECK))
    note = tk.StringVar(value=prior.get("catatan",""))
    def combo(label, var, vals):
        ttk.Label(box,text=label).pack(anchor="w",pady=(5,2))
        field = ttk.Combobox(box,textvariable=var,values=vals,state="readonly",width=38)
        field.pack(fill="x")
        return field
    c = combo("Kategori",cat,[MOTOR] if reference else list(COLORS))
    s = combo("Sublabel",sub,SUBS[cat.get()])
    relation = combo("Hubungan dengan jalur",rel,RELATIONS)
    def configure(*args):
        s.configure(values=SUBS[cat.get()])
        if sub.get() not in SUBS[cat.get()]:
            sub.set(SUBS[cat.get()][0])
        vals = RELATIONS if reference or has_polygon or cat.get()!=MOTOR else [CHECK]
        relation.configure(values=vals,state="disabled" if cat.get()==PERSON else "readonly")
        if rel.get() not in vals:
            rel.set(CHECK)
    c.bind("<<ComboboxSelected>>",configure)
    configure()
    ttk.Label(box,text="Catatan pengamatan").pack(anchor="w",pady=(8,2))
    ttk.Entry(box,textvariable=note).pack(fill="x")
    result = []
    def accept():
        if sub.get()=="Penghalang lain" and not note.get().strip():
            messagebox.showinfo("Catatan", "Tuliskan nama atau ciri benda yang terlihat.", parent=win)
            return
        result.append(dict(kategori=cat.get(), sublabel=sub.get(), relasi=rel.get(),
                           catatan=note.get().strip(), kotak=list(rect), sumber="Acuan" if reference else "Pengguna"))
        win.destroy()
    ttk.Button(box,text="Terapkan",command=accept).pack(anchor="e",pady=(14,0))
    parent.wait_window(win)
    return result[0] if result else None

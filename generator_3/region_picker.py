"""Local rectangle picker: preview only, no image generation or file writes."""
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
from region_edit import normalize_region


def choose_region(parent, source, current=None):
    with Image.open(source) as image:
        sw, sh = image.size
        preview = image.copy()
    capw=max(200,min(720,parent.winfo_screenwidth()-120))
    caph=max(200,min(680,parent.winfo_screenheight()-180))
    preview.thumbnail((capw,caph),Image.Resampling.LANCZOS)
    pw,ph=preview.size
    result={'value':current}
    win=tk.Toplevel(parent)
    win.title('Obszar edycji Qwen')
    win.transient(parent)
    win.grab_set()
    ttk.Label(win,text='Przeciagnij prostokat wokol elementu, ktory chcesz zmienic.').pack(padx=10,pady=8)
    canvas=tk.Canvas(win,width=pw,height=ph,highlightthickness=0,cursor='crosshair')
    canvas.pack(padx=10)
    img=ImageTk.PhotoImage(preview,master=win)
    canvas.create_image(0,0,image=img,anchor='nw')
    selected={'box':None,'start':None,'shape':None}
    feather=tk.IntVar(win,value=current.get('feather',24) if current else 24)
    status=tk.StringVar(win,value='Brak zaznaczenia')
    if current and current.get('source_width')==sw and current.get('source_height')==sh:
        x,y,w,h=(current[k] for k in ('x','y','width','height'))
        selected['box']=(x*pw/sw,y*ph/sh,(x+w)*pw/sw,(y+h)*ph/sh)
    def draw():
        if selected['shape'] is not None: canvas.delete(selected['shape'])
        box=selected['box']
        if box:
            selected['shape']=canvas.create_rectangle(*box,outline='#54e4ff',width=2)
            status.set(f'Obszar: {round(abs(box[2]-box[0])*sw/pw)} x {round(abs(box[3]-box[1])*sh/ph)} px')
        else: status.set('Brak zaznaczenia')
    def point(e): return min(pw,max(0,e.x)),min(ph,max(0,e.y))
    def down(e):
        selected['start']=point(e); selected['box']=(*selected['start'],*selected['start']); draw()
    def drag(e):
        if selected['start'] is not None: selected['box']=(*selected['start'],*point(e)); draw()
    canvas.bind('<Button-1>',down); canvas.bind('<B1-Motion>',drag); canvas.bind('<ButtonRelease-1>',drag)
    draw()
    bar=ttk.Frame(win); bar.pack(fill='x',padx=10,pady=8)
    ttk.Label(bar,textvariable=status).pack(side='left')
    ttk.Label(bar,text='Miekka krawedz:').pack(side='left',padx=(10,2))
    ttk.Spinbox(bar,from_=0,to=256,width=5,textvariable=feather).pack(side='left')
    def confirm():
        if selected['box'] is None: status.set('Najpierw zaznacz obszar.'); return
        x0,y0,x1,y1=selected['box']
        x=int(round(min(x0,x1)*sw/pw)); y=int(round(min(y0,y1)*sh/ph))
        xend=int(round(max(x0,x1)*sw/pw)); yend=int(round(max(y0,y1)*sh/ph))
        w,h=xend-x,yend-y
        try:
            result['value']=normalize_region(dict(x=x,y=y,width=w,height=h,source_width=sw,source_height=sh,feather=min(max(0,feather.get()),min(w,h)//2)))
        except (ValueError,tk.TclError): status.set('Obszar jest za maly lub ma niepoprawne parametry.'); return
        win.destroy()
    def clear(): result['value']=None; win.destroy()
    controls=ttk.Frame(win); controls.pack(fill='x',padx=10,pady=(0,10))
    ttk.Button(controls,text='Zastosuj obszar',command=confirm).pack(side='right')
    ttk.Button(controls,text='Usun maske',command=clear).pack(side='right',padx=5)
    ttk.Button(controls,text='Anuluj',command=win.destroy).pack(side='right',padx=5)
    parent.wait_window(win)
    return result['value']

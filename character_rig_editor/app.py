"""Generic import/rigging workspace; animation stages are intentionally deferred."""
import argparse
import copy
import json
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from PIL import Image,ImageDraw,ImageTk
import numpy as np
from .assets import Character
from .analysis import analyze
from .templates import TEMPLATES,build
from . import rig as model
from .deformation import RigPreview
from .native_drop import enable

ROOT=Path(__file__).resolve().parent
EXAMPLES=[ROOT.parent/'參考圖'/'黑色青蛙躍動剪影.png',ROOT.parent/'參考圖'/'幾何感黑色青蛙剪影.png']
COLORS=['#e05265','#4781e8','#10a080','#995bdb','#d18127','#147f96']

class Editor:
    def __init__(self,window):
        self.window=window; window.title('俚雨｜通用 2D 角色骨架編輯器・匯入與綁定')
        width=min(1380,max(1000,window.winfo_screenwidth()-80))
        height=min(850,max(640,window.winfo_screenheight()-100))
        window.geometry(f'{width}x{height}'); window.minsize(1000,640)
        window.columnconfigure(0,weight=1); window.rowconfigure(2,weight=1)
        self.character=None; self.analysis=None; self.rig=None; self.history=None; self.selected=None
        self.messages=queue.Queue(); self.import_version=0; self.revision=0; self.preview_busy=False
        self._preview_job=None; self._render_cache=None; self.dragging=None; self.polygon=[]; self.photos={}
        self.mode=tk.StringVar(value='edit'); self.background=tk.StringVar(value='checker')
        self.show_geometry=tk.BooleanVar(value=False); self.show_regions=tk.BooleanVar(value=True)
        self.angle=tk.DoubleVar(value=0); self.status=tk.StringVar(value='選擇圖片或將 PNG／WebP 拖入視窗。原始素材不會被修改。')
        self.info=tk.StringVar(value='第一、二階段｜自動候選＋人工校正')
        self.template=tk.StringVar(value=TEMPLATES['auto']); self.name=tk.StringVar()
        self.parent=tk.StringVar(value='無（根節點）'); self.radius=tk.StringVar(value='80'); self.weight=tk.StringVar(value='1')
        self.locked=tk.BooleanVar(); self.confirmed=tk.BooleanVar(); self.region_weight=tk.StringVar(value='1')
        toolbar=ttk.Frame(window,padding=10); toolbar.grid(row=0,column=0,sticky='ew')
        for text,command in [('選擇圖片',self.choose_image),('載入骨架',self.load_dialog),('儲存角色',self.save_dialog),('撤銷',self.undo),('重做',self.redo),('一鍵重置',self.reset)]:
            ttk.Button(toolbar,text=text,command=command).pack(side='left',padx=3)
        for i in range(2): ttk.Button(toolbar,text=f'青蛙範例 {chr(65+i)}',command=lambda i=i:self.import_image(EXAMPLES[i])).pack(side='right',padx=3)
        ttk.Label(window,textvariable=self.info,padding=(14,0)).grid(row=1,column=0,sticky='ew')
        panes=ttk.Panedwindow(window,orient='horizontal'); panes.grid(row=2,column=0,sticky='nsew',padx=10,pady=8)
        source_panel=ttk.Frame(panes); preview_panel=ttk.Frame(panes); right_panel=ttk.Frame(panes,width=325)
        panes.add(source_panel,weight=4); panes.add(preview_panel,weight=4); panes.add(right_panel,weight=3)
        settings_canvas=tk.Canvas(right_panel,width=305,height=100,highlightthickness=0,bg=window.cget('background'))
        settings_scroll=ttk.Scrollbar(right_panel,orient='vertical',command=settings_canvas.yview)
        settings_canvas.configure(yscrollcommand=settings_scroll.set)
        settings_scroll.pack(side='right',fill='y'); settings_canvas.pack(side='left',fill='both',expand=True)
        right=ttk.Frame(settings_canvas,padding=8)
        settings_item=settings_canvas.create_window(0,0,window=right,anchor='nw')
        right.bind('<Configure>',lambda e:settings_canvas.configure(scrollregion=settings_canvas.bbox('all')))
        settings_canvas.bind('<Configure>',lambda e:settings_canvas.itemconfigure(settings_item,width=e.width))
        ttk.Label(source_panel,text='原始圖片與骨架｜拖曳圓點；虛線＝尚未確認',padding=8).pack(anchor='w')
        ttk.Label(preview_panel,text='靜態綁定測試｜始終從原圖計算，保留原色',padding=8).pack(anchor='w')
        self.source=tk.Canvas(source_panel,bg='#e5eaf0',highlightthickness=0); self.source.pack(fill='both',expand=True)
        self.preview=tk.Canvas(preview_panel,bg='#e5eaf0',highlightthickness=0); self.preview.pack(fill='both',expand=True)
        modes=ttk.Frame(source_panel,padding=5); modes.pack(fill='x')
        for value,text in [('edit','移動'),('add','新增'),('place','定位'),('fixed','固定區'),('deform','權重區')]:
            ttk.Radiobutton(modes,text=text,variable=self.mode,value=value,command=self.change_mode).pack(side='left')
        ttk.Label(source_panel,text='區域：點選多個頂點，Enter／雙擊完成，Esc 取消。',padding=5).pack(anchor='w')
        ttk.Label(right,text='骨架模板').pack(anchor='w')
        ttk.Combobox(right,textvariable=self.template,values=list(TEMPLATES.values()),state='readonly').pack(fill='x')
        ttk.Button(right,text='依目前輪廓建立模板（可撤銷）',command=self.apply_template).pack(fill='x',pady=5)
        ttk.Checkbutton(right,text='顯示中心線／外輪廓候選',variable=self.show_geometry,command=self.draw_source).pack(anchor='w')
        ttk.Checkbutton(right,text='顯示區域與可拖曳頂點',variable=self.show_regions,command=self.draw_source).pack(anchor='w')
        self.nodes=ttk.Treeview(right,columns=('state',),show='tree headings',height=7,selectmode='browse')
        self.nodes.heading('#0',text='關節樹'); self.nodes.heading('state',text='狀態'); self.nodes.column('#0',width=175); self.nodes.column('state',width=65)
        self.nodes.pack(fill='both',expand=True,pady=6); self.nodes.bind('<<TreeviewSelect>>',self.select_tree)
        tree_scroll=ttk.Scrollbar(right,orient='horizontal',command=self.nodes.xview)
        tree_scroll.pack(fill='x'); self.nodes.configure(xscrollcommand=tree_scroll.set)
        props=ttk.Frame(right); props.pack(fill='x')
        for r,(title,var) in enumerate([('名稱',self.name),('父節點',self.parent),('影響半徑 px',self.radius),('影響權重 0–1',self.weight)]):
            ttk.Label(props,text=title).grid(row=r,column=0,sticky='w',pady=2)
            if var is self.parent:
                self.parent_combo=ttk.Combobox(props,textvariable=var,state='readonly',width=17); self.parent_combo.grid(row=r,column=1,sticky='ew')
            else: ttk.Entry(props,textvariable=var,width=20).grid(row=r,column=1,sticky='ew')
        props.columnconfigure(1,weight=1)
        ttk.Checkbutton(right,text='固定此骨段（影響區域不跟隨）',variable=self.locked).pack(anchor='w')
        ttk.Checkbutton(right,text='我已確認此控制點',variable=self.confirmed).pack(anchor='w')
        buttons=ttk.Frame(right); buttons.pack(fill='x',pady=4)
        ttk.Button(buttons,text='套用節點屬性',command=self.apply_node).pack(side='left',expand=True,fill='x')
        ttk.Button(buttons,text='刪除關節',command=self.delete_node).pack(side='left',expand=True,fill='x')
        ttk.Label(right,text='固定區／權重區（在左圖點選建立）').pack(anchor='w',pady=(8,0))
        self.regions=tk.Listbox(right,height=3,exportselection=False); self.regions.pack(fill='x')
        self.regions.bind('<<ListboxSelect>>',self.select_region)
        line=ttk.Frame(right); line.pack(fill='x',pady=4)
        ttk.Entry(line,textvariable=self.region_weight,width=5).pack(side='left')
        ttk.Button(line,text='套用區域權重',command=self.apply_region).pack(side='left')
        ttk.Button(line,text='刪除區域',command=self.delete_region).pack(side='left')
        ttk.Label(right,text='自動中心線不代表生物關節。\n四足模板不自動判定前／後或左右。\n重疊、分離、細小分支需人工確認。',foreground='#9b6118',wraplength=290).pack(anchor='w',pady=8)
        bottom=ttk.Frame(window,padding=10); bottom.grid(row=3,column=0,sticky='ew')
        ttk.Label(bottom,text='綁定測試角度').pack(side='left')
        ttk.Scale(bottom,from_=-10,to=10,variable=self.angle,command=lambda _:self.request_preview()).pack(side='left',fill='x',expand=True,padx=10)
        ttk.Button(bottom,text='回到原始姿勢',command=self.rest_pose).pack(side='left',padx=4)
        for value,text in [('checker','透明格線'),('white','白色')]:
            ttk.Radiobutton(bottom,text=text,variable=self.background,value=value,command=self.redraw).pack(side='left',padx=3)
        ttk.Label(window,text='目前完成匯入、候選骨架與人工綁定。六姿勢動畫、時間軸及正式匯出保留至後續階段。',foreground='#627388',padding=(12,0)).grid(row=4,column=0,sticky='w')
        status_label=ttk.Label(window,textvariable=self.status,wraplength=1100,padding=10)
        status_label.grid(row=5,column=0,sticky='ew')
        status_label.bind('<Configure>',lambda e:status_label.configure(wraplength=max(300,e.width-20)))
        self.source.bind('<Button-1>',self.press); self.source.bind('<B1-Motion>',self.drag)
        self.source.bind('<ButtonRelease-1>',self.release); self.source.bind('<Double-1>',lambda e:self.finish_polygon())
        self.source.bind('<Configure>',lambda e:self.draw_source()); self.preview.bind('<Configure>',lambda e:self.draw_preview())
        for key,callback in [('<Control-o>',self.choose_image),('<Control-s>',self.save_dialog),('<Control-z>',self.undo),('<Control-y>',self.redo)]:
            window.bind(key,lambda e,fn=callback:fn())
        window.bind('<Escape>',lambda e:self.cancel_polygon()); window.bind('<Return>',lambda e:self.finish_polygon())
        self.drop=None
        try: self.drop=enable(window,self.drop_files)
        except Exception as exc: self.status.set(f'拖曳註冊失敗：{exc}；仍可使用「選擇圖片」。')
        window.protocol('WM_DELETE_WINDOW',self.close)
        self.window.after(40,self.poll)

    def close(self):
        if self.drop:
            self.drop['cleanup'](); self.drop=None
        self.window.destroy()

    def choose_image(self):
        path=filedialog.askopenfilename(filetypes=[('透明角色圖片','*.png *.webp'),('全部檔案','*.*')])
        if path: self.import_image(path)

    def drop_files(self,paths):
        images=[p for p in paths if Path(p).suffix.lower() in ('.png','.webp')]
        if not images: self.status.set('請拖入 PNG 或 WebP 圖片。'); return
        self.import_image(images[0])

    def import_image(self,path):
        self.import_version+=1; version=self.import_version
        self.status.set('讀取 Alpha、輪廓與中心線中…（不使用生成式 AI）')
        def work():
            try:
                character=Character.load(path); analysis=analyze(character)
                rig=build('auto',analysis,character.image.size)
                self.messages.put(('import',version,(character,analysis,rig)))
            except Exception as exc: self.messages.put(('error',version,str(exc)))
        threading.Thread(target=work,daemon=True).start()

    def adopt(self,character,analysis,rig):
        self.revision+=1; self.character=character; self.analysis=analysis; self.rig=rig
        self.history=model.History(rig); self.selected=rig['nodes'][0]['id'] if rig['nodes'] else None
        self.angle.set(0); self.template.set(TEMPLATES.get(rig['template'],TEMPLATES['custom']))
        self._render_cache=None; self.rest_image=character.centered(512); self.preview_image=self.rest_image
        self.polygon=[]; self.refresh(); self.redraw()
        self.info.set(f'{character.path.name}  ·  {character.image.width} × {character.image.height}  ·  Alpha {character.report["alpha_range"]}  ·  {analysis["branch_count"]} 個分支候選')
        self.status.set('；'.join(analysis['warnings']))

    def refresh(self):
        if not self.rig: return
        self.nodes.delete(*self.nodes.get_children())
        remaining=list(self.rig['nodes'])
        while remaining:
            ready=[n for n in remaining if n['parent'] is None or self.nodes.exists(n['parent'])]
            if not ready: break
            for n in ready:
                state='未定位' if not n.get('placed',True) else '已確認' if n['confirmed'] else '待確認'
                self.nodes.insert(n['parent'] or '', 'end', iid=n['id'],text=n['name'],values=(state,),open=True)
                remaining.remove(n)
        if self.selected and self.nodes.exists(self.selected): self.nodes.selection_set(self.selected); self.nodes.see(self.selected)
        else: self.selected=None
        self.parent_combo['values']=['無（根節點）']+[n['id'] for n in self.rig['nodes'] if n['id']!=self.selected]
        self.regions.delete(0,'end')
        for i,r in enumerate(self.rig['regions']): self.regions.insert('end',f'{i+1}. '+('固定' if r['kind']=='fixed' else f'權重 → {r["node"]}')+f' ({r.get("weight",1):.2f})')
        self.fields()

    def fields(self):
        if not self.rig or self.selected is None: return
        n=model.node(self.rig,self.selected)
        self.name.set(n['name']); self.parent.set(n['parent'] or '無（根節點）')
        self.radius.set(f'{n["radius"]:.2f}'); self.weight.set(str(n['weight']))
        self.locked.set(n['locked']); self.confirmed.set(n['confirmed'])

    def select_tree(self,event=None):
        selection=self.nodes.selection()
        if selection and selection[0]!=self.selected:
            self.selected=selection[0]; self.fields(); self.parent_combo['values']=['無（根節點）']+[n['id'] for n in self.rig['nodes'] if n['id']!=self.selected]
            self.draw_source(); self.request_preview()

    def commit(self,candidate):
        model.validate(candidate,self.character.image.size)
        self.history.checkpoint(self.rig); self.rig=candidate
        self.refresh(); self.draw_source(); self.request_preview()

    def apply_template(self):
        if not self.character: return
        key=next(k for k,v in TEMPLATES.items() if v==self.template.get())
        candidate=build(key,self.analysis,self.character.image.size); self.selected=candidate['nodes'][0]['id'] if candidate['nodes'] else None
        self.angle.set(0); self.commit(candidate)
        missing=sum(not n.get('placed',True) for n in candidate['nodes'])
        self.status.set(f'已套用 {TEMPLATES[key]}。'+(f'{missing} 個節點未定位：選取節點後用「定位」點選原圖。' if missing else '請確認各關節位置；可撤銷。'))

    def apply_node(self):
        if not self.rig or not self.selected: return
        try:
            candidate=copy.deepcopy(self.rig); n=model.node(candidate,self.selected)
            n.update(name=self.name.get() or n['id'],radius=float(self.radius.get()),weight=float(self.weight.get()),locked=self.locked.get(),confirmed=self.confirmed.get())
            if n['confirmed'] and not n.get('placed',True): raise ValueError('未定位節點請先使用「定位」點選原圖。')
            model.reparent(candidate,self.selected,None if self.parent.get()=='無（根節點）' else self.parent.get())
            candidate['needs_review']=any(not n['confirmed'] for n in candidate['nodes'])
            self.commit(candidate)
        except (ValueError,StopIteration) as exc: messagebox.showerror('節點設定無效',str(exc))

    def delete_node(self):
        if not self.rig or not self.selected: return
        candidate=copy.deepcopy(self.rig); model.delete(candidate,self.selected); self.selected=None
        self.commit(candidate); self.status.set('已刪除關節，子節點接回上一層；可撤銷。')

    def undo(self):
        if self.history:
            self.rig=self.history.undo(self.rig); self.template.set(TEMPLATES[self.rig['template']]); self.refresh(); self.redraw(); self.request_preview()
    def redo(self):
        if self.history:
            self.rig=self.history.redo(self.rig); self.template.set(TEMPLATES[self.rig['template']]); self.refresh(); self.redraw(); self.request_preview()
    def reset(self):
        if self.history:
            self.angle.set(0); self.commit(copy.deepcopy(self.history.original)); self.template.set(TEMPLATES[self.rig['template']])
            self.status.set('已重置至本次匯入／載入時的骨架；可撤銷。')

    def canvas_base(self,canvas):
        w,h=max(20,canvas.winfo_width()),max(20,canvas.winfo_height()); size=max(16,min(w,h)-16)
        image=Image.new('RGBA',(w,h),'white' if self.background.get()=='white' else '#edf1f6')
        if self.background.get()=='checker':
            d=ImageDraw.Draw(image)
            for y in range(0,h,20):
                for x in range(0,w,20):
                    if (x//20+y//20)%2: d.rectangle((x,y,x+19,y+19),fill='#d9e1eb')
        return image,size,np.array([(w-size)/2,(h-size)/2])

    def draw_source(self):
        canvas=self.source; canvas.delete('all')
        bg,size,pad=self.canvas_base(canvas)
        if self.character:
            image=self.character.centered(size); bg.alpha_composite(image,tuple(pad.astype(int)))
            scale,offset=self.character.placement(size); offset+=pad; self.source_transform=(scale,offset)
        self.photos['source']=ImageTk.PhotoImage(bg); canvas.create_image(0,0,image=self.photos['source'],anchor='nw')
        self.hit_points=[]
        if not self.rig: canvas.create_text(bg.width/2,bg.height/2,text='拖入 PNG／WebP，或按「選擇圖片」',fill='#465970'); return
        def screen(p): return np.array(p)*scale+offset
        if self.show_geometry.get():
            for key,color in [('contour','#0891b2'),('skeleton','#f97316')]:
                points=self.analysis[key]; stride=max(1,len(points)//650)
                for p in points[::stride]:
                    x,y=screen(p); canvas.create_oval(x-1,y-1,x+1,y+1,fill=color,outline='')
        if self.show_regions.get():
            for i,r in enumerate(self.rig['regions']):
                color='#d19b18' if r['kind']=='fixed' else '#a855d7'
                canvas.create_polygon(*[v for p in r['polygon'] for v in screen(p)],fill='',outline=color,width=2,dash=(5,3))
                for j,p in enumerate(r['polygon']):
                    x,y=screen(p); canvas.create_rectangle(x-4,y-4,x+4,y+4,fill=color,outline='white')
                    self.hit_points.append((x,y,('region',i,j)))
        index={n['id']:n for n in self.rig['nodes']}
        for i,n in enumerate(self.rig['nodes']):
            if not n.get('placed',True): continue
            color=COLORS[i%len(COLORS)]; x,y=screen(n['position']); parent=index.get(n['parent'])
            if parent and parent.get('placed',True): canvas.create_line(*screen(parent['position']),x,y,fill=color,width=2)
            radius=8 if n['id']==self.selected else 5
            canvas.create_oval(x-radius,y-radius,x+radius,y+radius,fill=color,outline='#1b3246' if n['confirmed'] else '#fbbf24',width=2,dash=() if n['confirmed'] else (3,2))
            canvas.create_text(x+9,y-10,text=n['id']+(' 🔒' if n['locked'] else ''),fill=color,anchor='w')
            self.hit_points.append((x,y,('node',n['id'])))
        if self.polygon:
            coords=[v for p in self.polygon for v in screen(p)]
            if len(coords)>=4: canvas.create_line(*coords,fill='#d97706',width=2)
            for p in self.polygon:
                x,y=screen(p); canvas.create_oval(x-3,y-3,x+3,y+3,fill='#d97706')

    def draw_preview(self):
        canvas=self.preview; canvas.delete('all'); bg,size,pad=self.canvas_base(canvas)
        if self.character and hasattr(self,'preview_image'):
            image=self.preview_image.resize((size,size),Image.Resampling.LANCZOS)
            bg.alpha_composite(image,tuple(pad.astype(int)))
        self.photos['preview']=ImageTk.PhotoImage(bg); canvas.create_image(0,0,image=self.photos['preview'],anchor='nw')

    def redraw(self): self.draw_source(); self.draw_preview()
    def original_point(self,e):
        scale,offset=self.source_transform; p=(np.array([e.x,e.y])-offset)/scale
        return [float(np.clip(p[0],0,self.character.image.width-1)),float(np.clip(p[1],0,self.character.image.height-1))]

    def press(self,e):
        if not self.character: return
        p=self.original_point(e); mode=self.mode.get()
        if mode in ('fixed','deform'):
            if not self.polygon or np.linalg.norm(np.array(p)-self.polygon[-1])>1: self.polygon.append(p)
            self.draw_source(); return
        if mode=='add':
            candidate=copy.deepcopy(self.rig); self.selected=model.add(candidate,p,parent=self.selected)
            self.commit(candidate); self.status.set('已新增子節點；可在右側更改父節點。'); return
        if mode=='place':
            if not self.selected: self.status.set('請先在關節樹選擇要定位的節點。'); return
            candidate=copy.deepcopy(self.rig); n=model.node(candidate,self.selected); n.update(position=p,placed=True,confirmed=False)
            self.commit(candidate); return
        hits=[(np.hypot(x-e.x,y-e.y),target) for x,y,target in self.hit_points if np.hypot(x-e.x,y-e.y)<12]
        if hits:
            self.dragging=min(hits,key=lambda x:x[0])[1]; self.history.checkpoint(self.rig)
            if self.dragging[0]=='node': self.selected=self.dragging[1]; self.refresh(); self.draw_source()
    def drag(self,e):
        if not self.dragging or not self.character: return
        p=self.original_point(e)
        if self.dragging[0]=='node':
            n=model.node(self.rig,self.dragging[1]); n.update(position=p,confirmed=False)
        else:
            _,i,j=self.dragging; self.rig['regions'][i]['polygon'][j]=p
        self.rig['needs_review']=True; self.draw_source(); self.request_preview()
    def release(self,e):
        if self.dragging: self.dragging=None; self.refresh(); self.request_preview()
    def change_mode(self):
        self.polygon=[]; self.draw_source()
        self.status.set('區域模式：逐點點選，Enter／雙擊完成。' if self.mode.get() in ('fixed','deform') else '選擇節點後拖曳；未定位節點請用「定位」。')
    def cancel_polygon(self): self.polygon=[]; self.mode.set('edit'); self.draw_source()
    def finish_polygon(self):
        if not self.rig or self.mode.get() not in ('fixed','deform'): return
        if len(self.polygon)<3: self.status.set('區域至少需要三個不同頂點。'); return
        if self.mode.get()=='deform' and not self.selected: self.status.set('請先選擇權重區要綁定的節點。'); return
        candidate=copy.deepcopy(self.rig); candidate['regions'].append(dict(kind=self.mode.get(),polygon=self.polygon,
            node=self.selected if self.mode.get()=='deform' else None,weight=1.))
        self.polygon=[]; self.mode.set('edit'); self.commit(candidate)
    def select_region(self,e=None):
        if self.rig and self.regions.curselection(): self.region_weight.set(str(self.rig['regions'][self.regions.curselection()[0]].get('weight',1)))
    def apply_region(self):
        if not self.rig or not self.regions.curselection(): return
        try:
            candidate=copy.deepcopy(self.rig); candidate['regions'][self.regions.curselection()[0]]['weight']=float(self.region_weight.get()); self.commit(candidate)
        except ValueError as exc: messagebox.showerror('權重設定錯誤',str(exc))
    def delete_region(self):
        if not self.rig or not self.regions.curselection(): return
        candidate=copy.deepcopy(self.rig); candidate['regions'].pop(self.regions.curselection()[0]); self.commit(candidate)

    def request_preview(self):
        self.revision+=1
        if self._preview_job: self.window.after_cancel(self._preview_job)
        self._preview_job=self.window.after(80,self.start_preview)
    def rest_pose(self): self.angle.set(0); self.request_preview()
    def start_preview(self):
        self._preview_job=None
        if not self.character: return
        if abs(self.angle.get())<1e-8:
            self.preview_image=self.rest_image; self.draw_preview(); return
        if self.preview_busy: return
        character=self.character; rig=copy.deepcopy(self.rig); selected=self.selected; angle=self.angle.get(); version=self.revision
        self.preview_busy=True
        key=character.sha256+json.dumps(rig,sort_keys=True)
        def work():
            try:
                if self._render_cache is None or self._render_cache[0]!=key: self._render_cache=(key,RigPreview(character,rig))
                image=self._render_cache[1].render(selected,angle)
                self.messages.put(('preview',version,(image,None)))
            except Exception as exc: self.messages.put(('preview',version,(None,str(exc))))
        threading.Thread(target=work,daemon=True).start()

    def poll(self):
        try:
            while True:
                kind,version,payload=self.messages.get_nowait()
                if kind=='import' and version==self.import_version: self.adopt(*payload)
                elif kind=='error' and version==self.import_version: self.status.set(payload); messagebox.showerror('圖片匯入失敗',payload)
                elif kind=='preview':
                    self.preview_busy=False
                    if version==self.revision:
                        image,error=payload
                        if error: self.preview_image=self.rest_image; self.status.set('已阻止不安全的變形：'+error)
                        else: self.preview_image=image; self.status.set(f'靜態綁定測試 {self.angle.get():.1f}°；尚未輸出動畫，請確認外型。')
                        self.draw_preview()
                    else: self.start_preview()
        except queue.Empty: pass
        self.window.after(40,self.poll)

    def save_dialog(self):
        if not self.character: return
        directory=ROOT/'projects'; directory.mkdir(exist_ok=True)
        path=filedialog.asksaveasfilename(initialdir=directory,initialfile=self.character.path.stem+'.rig.json',defaultextension='.json',filetypes=[('角色骨架 JSON','*.json')])
        if path:
            try: model.save(path,self.character,self.rig,self.analysis); self.status.set('已儲存角色、骨架、區域與原圖雜湊：'+str(path))
            except (ValueError,OSError) as exc: messagebox.showerror('無法儲存',str(exc))
    def load_dialog(self):
        path=filedialog.askopenfilename(filetypes=[('角色骨架 JSON','*.json')])
        if path:
            try:
                character,rig,analysis=model.load(path); self.import_version+=1; self.adopt(character,analysis,rig)
            except (ValueError,OSError,KeyError,TypeError) as exc: messagebox.showerror('無法載入',str(exc))

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('image',nargs='?'); args=parser.parse_args()
    window=tk.Tk(); app=Editor(window)
    if args.image: app.import_image(args.image)
    window.mainloop()

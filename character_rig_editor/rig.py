"""Serializable forest, region weights and undo/redo independent of the UI."""
import copy
import json
from pathlib import Path
import numpy as np

def validate(rig,size=None):
    nodes=rig['nodes']; ids=[n['id'] for n in nodes]
    if len(set(ids))!=len(ids): raise ValueError('關節 ID 重複。')
    index={n['id']:n for n in nodes}
    for n in nodes:
        if n['parent'] is not None and n['parent'] not in index: raise ValueError('找不到父關節。')
        if not np.isfinite(n['position']).all() or len(n['position'])!=2: raise ValueError('關節座標無效。')
        if not 0<=n['weight']<=1 or not np.isfinite(n['radius']) or n['radius']<=0: raise ValueError('權重或半徑無效。')
        if size and n.get('placed',True):
            x,y=n['position']
            if not (0<=x<size[0] and 0<=y<size[1]): raise ValueError('關節超出原圖範圍。')
        seen={n['id']}; parent=n['parent']
        while parent is not None:
            if parent in seen: raise ValueError('父子關係不可形成循環。')
            seen.add(parent); parent=index[parent]['parent']
    for r in rig['regions']:
        if r['kind'] not in ('fixed','deform') or len(r['polygon'])<3: raise ValueError('區域必須至少有三個頂點。')
        if not np.isfinite(r['polygon']).all() or not 0<=r.get('weight',1)<=1: raise ValueError('區域座標或權重無效。')
        if r['kind']=='deform' and r['node'] not in index: raise ValueError('可變形區域必須綁定有效節點。')

def node(rig,identifier): return next(n for n in rig['nodes'] if n['id']==identifier)
def add(rig,position,parent=None,name=None,placed=True):
    used={n['id'] for n in rig['nodes']}; i=1
    while f'n{i}' in used: i+=1
    identifier=f'n{i}'
    rig['nodes'].append(dict(id=identifier,name=name or f'關節 {i}',position=list(position),parent=parent,
        locked=False,confirmed=False,placed=placed,radius=80.,weight=1.,uncertain_reason='人工節點，尚未確認'))
    return identifier
def delete(rig,identifier):
    parent=node(rig,identifier)['parent']
    for n in rig['nodes']:
        if n['parent']==identifier: n['parent']=parent
    rig['nodes']=[n for n in rig['nodes'] if n['id']!=identifier]
    rig['regions']=[r for r in rig['regions'] if r.get('node')!=identifier]
def reparent(rig,identifier,parent):
    previous=node(rig,identifier)['parent']; node(rig,identifier)['parent']=parent
    try: validate(rig)
    except Exception:
        node(rig,identifier)['parent']=previous; raise

class History:
    def __init__(self,rig): self.reset(rig)
    def reset(self,rig): self.original=copy.deepcopy(rig); self.undo_stack=[]; self.redo_stack=[]
    def checkpoint(self,rig):
        self.undo_stack.append(copy.deepcopy(rig)); self.undo_stack=self.undo_stack[-100:]; self.redo_stack=[]
    def undo(self,rig):
        if not self.undo_stack: return rig
        self.redo_stack.append(copy.deepcopy(rig)); return self.undo_stack.pop()
    def redo(self,rig):
        if not self.redo_stack: return rig
        self.undo_stack.append(copy.deepcopy(rig)); return self.redo_stack.pop()

def save(path,character,rig,analysis):
    validate(rig,character.image.size)
    path=Path(path).resolve()
    import os
    data=dict(schema='liyu.character-rig',version=1,source=dict(path=os.path.relpath(character.path,path.parent),
        sha256=character.sha256,size=list(character.image.size)),rig=rig,analysis=analysis,stage=2)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

def load(path):
    from .assets import Character
    path=Path(path).resolve(); data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema')!='liyu.character-rig' or data.get('version')!=1: raise ValueError('不支援的角色設定版本。')
    character=Character.load(path.parent/data['source']['path'])
    if character.sha256!=data['source']['sha256']: raise ValueError('原圖內容已改變；請重新匯入並確認骨架。')
    validate(data['rig'],character.image.size)
    return character,data['rig'],data['analysis']

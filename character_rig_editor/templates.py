"""Templates propose topology; unobserved joints remain explicitly unplaced."""
from .rig import add

TEMPLATES={'auto':'自動幾何候選','quadruped':'四足動物（貓／狗／青蛙／蜥蜴）','chain':'蛇形／繩子','rigid':'剛體（椅子／小刀）','custom':'自訂'}

def build(template,analysis,source_size):
    rig=dict(template=template,nodes=[],regions=[],coordinate_system='original image pixels',needs_review=True)
    center=analysis['center']
    root=add(rig,center,name='主體候選（需確認）'); rig['nodes'][0]['locked']=True
    radius=max(8,min(source_size)*.10)
    if template=='rigid': return rig
    if template=='custom': return rig
    if template=='chain':
        rig['nodes']=[]; parent=None
        for i,p in enumerate(analysis['chain']): parent=add(rig,p,parent,name=f'鏈節 {i+1}')
    elif template=='quadruped':
        paths=analysis['paths'][:4]
        for i in range(4):
            path=paths[i] if i<len(paths) else None
            parent=root
            for j,label in enumerate(('根部','關節','末端')):
                if path:
                    k=max(1,round((j+1)*(len(path)-1)/3)); position=path[min(k,len(path)-1)]
                else: position=center
                parent=add(rig,position,parent,name=f'分支 {i+1} {label}'+('【未定位】' if path is None else ''),placed=path is not None)
    else:
        # Build only observed paths; shared geometric junctions share a node.
        known={tuple(center):root}
        for i,path in enumerate(analysis['paths']):
            parent=root
            for j,p in enumerate(path[1:]):
                key=tuple(p)
                if key in known: parent=known[key]; continue
                parent=add(rig,p,parent,name=f'候選 {i+1}.{j+1}'); known[key]=parent
    for n in rig['nodes']:
        n['radius']=radius
        n['uncertain_reason']='幾何中心線不是生物關節；請拖曳校正並勾選已確認'
    return rig

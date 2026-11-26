"""Geometric candidates only; never infer biological anatomy from a silhouette."""
from collections import deque
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

def thin(mask):
    """Vectorized two-subiteration Zhang–Suen thinning on a padded binary mask."""
    a=np.pad(mask.astype(bool),1)
    for _ in range(max(mask.shape)*2):
        changed=False
        for phase in (0,1):
            p=[a[:-2,1:-1],a[:-2,2:],a[1:-1,2:],a[2:,2:],a[2:,1:-1],a[2:,:-2],a[1:-1,:-2],a[:-2,:-2]]
            neighbors=np.sum(np.stack(p),axis=0)
            transitions=np.sum(np.stack([~p[i]&p[(i+1)%8] for i in range(8)]),axis=0)
            condition=(~(p[0]&p[2]&p[4])&~(p[2]&p[4]&p[6])) if phase==0 else (~(p[0]&p[2]&p[6])&~(p[0]&p[4]&p[6]))
            remove=a[1:-1,1:-1]&(neighbors>=2)&(neighbors<=6)&(transitions==1)&condition
            if remove.any(): a[1:-1,1:-1][remove]=False; changed=True
        if not changed: break
    return a[1:-1,1:-1]

def walk(graph,start):
    parent={start:None}; distance={start:0.}; queue=deque([start])
    while queue:
        current=queue.popleft()
        for other in graph[current]:
            if other not in parent:
                parent[other]=current
                distance[other]=distance[current]+np.hypot(other[0]-current[0],other[1]-current[1])
                queue.append(other)
    return parent,distance

def trace(parent,end):
    points=[]
    while end is not None: points.append(end); end=parent[end]
    return points[::-1]

def simplify(path,epsilon=3.5):
    if len(path)<3: return path
    points=np.array(path,float); ab=points[-1]-points[0]
    u=np.clip((points-points[0])@ab/max(ab@ab,1e-12),0,1)
    distances=np.linalg.norm(points-(points[0]+u[:,None]*ab),axis=1)
    i=int(distances.argmax())
    if distances[i]>epsilon and i not in (0,len(path)-1):
        return simplify(path[:i+1],epsilon)[:-1]+simplify(path[i:],epsilon)
    return [path[0],path[-1]]

def analyze(character,max_side=256):
    alpha=character.image.getchannel('A')
    bbox=character.report['alpha_bbox']; x0,y0,x1,y1=bbox
    crop=alpha.crop(bbox); factor=min(1,max_side/max(crop.size))
    size=(max(1,round(crop.width*factor)),max(1,round(crop.height*factor)))
    small=np.asarray(crop.resize(size,Image.Resampling.LANCZOS))
    mask=small>=32
    if not mask.any(): mask=small>0
    labels,n=ndi.label(mask); counts=np.bincount(labels.ravel()); counts[0]=0
    mask=labels==int(counts.argmax())
    skeleton=thin(mask); distance=ndi.distance_transform_edt(mask)
    coords=[tuple(p) for p in np.argwhere(skeleton)]
    graph={p:[] for p in coords}
    for y,x in coords:
        for dy,dx in ((-1,-1),(-1,0),(-1,1),(0,-1),(0,1),(1,-1),(1,0),(1,1)):
            q=(y+dy,x+dx)
            if q in graph: graph[(y,x)].append(q)
    if not graph: raise ValueError('無法取得中心線，請使用自訂模板手動建立控制點。')
    # A broad interior point is a body candidate, not a biological center of mass.
    root=max(graph,key=lambda p:distance[p])
    parent,length=walk(graph,root)
    ends=[p for p in parent if len(graph[p])==1]
    if not ends: ends=[max(length,key=length.get)]
    candidates=[]
    threshold=max(10,np.hypot(*mask.shape)*.10)
    for end in sorted(ends,key=lambda p:length[p],reverse=True):
        path=trace(parent,end)
        if length[end]<threshold: continue
        duplicate=False
        for previous in candidates:
            shared=0
            for a,b in zip(path,previous):
                if a!=b: break
                shared+=1
            # Group finger-like spurs sharing the same proximal branch.
            if shared>.50*min(len(path),len(previous)) and shared>max(5,distance[root]):
                duplicate=True; break
        if not duplicate: candidates.append(path)
        if len(candidates)>=12: break
    if not candidates: candidates=[trace(parent,max(length,key=length.get))]
    def original(p):
        y,x=p
        return [round(x0+(x+.5)*crop.width/size[0]-.5,3),round(y0+(y+.5)*crop.height/size[1]-.5,3)]
    paths=[[original(p) for p in simplify(path)] for path in candidates]
    # Diameter-like graph chain for snake/rope template.
    endpoint=max(length,key=length.get); p2,d2=walk(graph,endpoint)
    chain=trace(p2,max(d2,key=d2.get))
    indices=np.linspace(0,len(chain)-1,min(9,len(chain))).round().astype(int)
    outline=mask&~ndi.binary_erosion(mask)
    cy,cx=np.nonzero(outline); stride=max(1,len(cx)//1600)
    warnings=list(character.report['warnings'])
    warnings.append('中心線僅為幾何候選；頭部、關節及前後肢未經語意辨識，所有自動節點需人工確認。')
    if len(paths)!=4: warnings.append(f'保留 {len(paths)} 個主要分支候選，未強制套用四肢。')
    return dict(method='Zhang-Suen thinning + distance transform + pruned graph paths',
        analysis_size=list(size),center=original(root),paths=paths,chain=[original(chain[i]) for i in indices],
        skeleton=[original(p) for p in coords[::max(1,len(coords)//2500)]],
        contour=[original((int(y),int(x))) for y,x in zip(cy[::stride],cx[::stride])],
        endpoint_count=len(ends),branch_count=len(paths),warnings=warnings,confidence='needs_manual_confirmation')

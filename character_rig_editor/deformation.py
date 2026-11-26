"""Static rig-test preview, not an animation preset or frame exporter."""
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import Delaunay
from scipy.ndimage import distance_transform_edt,label,binary_fill_holes
from frog_falling_variants.mesh_renderer import Animator
from .rig import validate

class RigPreview(Animator):
    def __init__(self,character,rig,size=384):
        validate(rig,character.image.size)
        self.character=character; self.rig_data=rig
        super().__init__({'body_center':[0,0]},size=size,source=character.path)
        # Reuse EXIF-corrected original RGBA, without converting colors to black.
        self.original=character.image; self.alpha=np.asarray(self.original.getchannel('A'),dtype=float)
        w,h=self.original.size
        x,y=np.meshgrid(np.linspace(0,w-1,27),np.linspace(0,h-1,27))
        self.vertices=np.column_stack((x.ravel(),y.ravel()))
        self.triangles=Delaunay(self.vertices).simplices
        self.scale,self.offset=character.placement(size)
        self.index={n['id']:n for n in rig['nodes']}
        weights=[]
        for n in rig['nodes']:
            p=np.array(n['position']); parent=self.index.get(n['parent'])
            start=np.array(parent['position']) if parent else p
            ab=p-start; t=np.clip((self.vertices-start)@ab/max(ab@ab,1e-9),0,1)
            distance=np.linalg.norm(self.vertices-(start+t[:,None]*ab),axis=1)
            weights.append(np.exp(-.5*(distance/max(1,n['radius']))**2)*n['weight']*int(n.get('placed',True)))
        self.weights=np.array(weights) if weights else np.zeros((0,len(self.vertices)))
        self.ids=[n['id'] for n in rig['nodes']]
        self.fixed=np.ones(len(self.vertices))
        xy=np.rint(self.vertices).astype(int)
        for r in rig['regions']:
            mask=Image.new('L',(w,h)); ImageDraw.Draw(mask).polygon([tuple(p) for p in r['polygon']],fill=255)
            array=np.asarray(mask)>0
            if r['kind']=='fixed':
                clearance=distance_transform_edt(~array)
                u=np.clip(clearance/max(2,min(w,h)*.04),0,1)
                self.fixed*= (u*u*(3-2*u))[xy[:,1],xy[:,0]]
            else:
                i=self.ids.index(r['node'])
                self.weights[i][array[xy[:,1],xy[:,0]]]=r.get('weight',1)

    def pose(self,t,params):
        selected=params.get('selected'); degrees=params.get('angle',0)
        src=self.vertices; dst=src.copy()
        if selected not in self.index: return src*self.scale+self.offset
        n=self.index[selected]
        a=np.deg2rad(degrees); rotation=np.array([[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]])
        if self.rig_data['template']=='rigid':
            center=np.array(n['position']); dst=(src-center)@rotation.T+center
        elif not n['locked'] and n.get('placed',True):
            affected={selected}; changed=True
            while changed:
                changed=False
                for other in self.rig_data['nodes']:
                    if other['parent'] in affected and other['id'] not in affected:
                        affected.add(other['id']); changed=True
            active=[i for i,key in enumerate(self.ids) if key in affected and not self.index[key]['locked']]
            influence=self.weights[active].sum(axis=0)/np.maximum(.02,self.weights.sum(axis=0))
            influence=np.clip(influence,0,1)*self.fixed
            pivot=np.array(self.index.get(n['parent'],n)['position'])
            dst+=influence[:,None]*((src-pivot)@rotation.T+pivot-src)
        result=dst*self.scale+self.offset
        # Report strain before showing an unsafe preview.
        before=src[self.triangles]; after=dst[self.triangles]
        for i,j in ((0,1),(1,2),(2,0)):
            ratio=np.linalg.norm(after[:,i]-after[:,j],axis=1)/np.maximum(1e-8,np.linalg.norm(before[:,i]-before[:,j],axis=1))
            if ratio.min()<.65 or ratio.max()>1.35: raise ValueError('局部伸縮超過保守範圍；請減少測試角度或增大影響半徑。')
        return result

    def render(self,selected=None,angle=0):
        if abs(angle)<1e-8: return self.character.centered(self.size)
        result=self.frame(0,dict(selected=selected,angle=angle),preserve_colors=True,supersample=1)
        reference=self.character.centered(self.size)
        def topology(image):
            mask=np.array(image.getchannel('A'))>127
            labels,_=label(mask); counts=np.bincount(labels.ravel())[1:]
            holes,_=label(binary_fill_holes(mask)&~mask); areas=np.bincount(holes.ravel())[1:]
            return (int((counts>=4).sum()),int((areas>=4).sum())),int(mask.sum())
        original_topology,area=topology(reference); new_topology,new_area=topology(result)
        if new_topology!=original_topology:
            raise ValueError('輪廓連通區或透明孔洞發生改變；請校正關節、權重或降低角度。')
        if area and not .8<=new_area/area<=1.2:
            raise ValueError('輪廓面積改變過大；已回復原始姿勢。')
        alpha=np.array(result.getchannel('A'))
        if (alpha[[0,-1],:]>16).any() or (alpha[:,[0,-1]]>16).any():
            raise ValueError('角色超出預覽畫布；請降低角度。')
        return result

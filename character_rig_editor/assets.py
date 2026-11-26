"""Immutable source-image loading and alpha analysis."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage as ndi

@dataclass
class Character:
    path: Path
    image: Image.Image
    sha256: str
    report: dict

    @classmethod
    def load(cls, path):
        path=Path(path).resolve()
        if path.suffix.lower() not in ('.png','.webp'):
            raise ValueError('請選擇 PNG 或 WebP 圖片。')
        with Image.open(path) as source:
            if getattr(source,'n_frames',1)!=1:
                raise ValueError('請先將動態圖片轉成單張 PNG／WebP。')
            original_mode=source.mode
            image=ImageOps.exif_transpose(source).convert('RGBA')
        alpha=np.asarray(image.getchannel('A'))
        bbox=image.getchannel('A').getbbox()
        if bbox is None: raise ValueError('圖片完全透明，沒有可分析的角色。')
        if image.width*image.height>24_000_000:
            raise ValueError('請先另存為 2400 萬像素以下的圖片。')
        labels,n=ndi.label(alpha>=32)
        counts=np.bincount(labels.ravel())[1:]
        components=int((counts>=max(4,alpha.size*.00002)).sum())
        warnings=[]
        if alpha.min()==255: warnings.append('圖片沒有透明像素；無法從 Alpha 分離角色，請去背或手動綁定。')
        if components>1: warnings.append(f'偵測到 {components} 個分離區域；自動骨架只分析最大區域，其餘需人工加點。')
        if n==0: warnings.append('Alpha 過低；將使用所有可見像素進行分析。')
        report=dict(size=list(image.size),original_mode=original_mode,alpha_range=[int(alpha.min()),int(alpha.max())],
            alpha_bbox=list(bbox),components=components,partial_alpha_pixels=int(((alpha>0)&(alpha<255)).sum()),warnings=warnings)
        return cls(path,image,hashlib.sha256(path.read_bytes()).hexdigest(),report)

    def placement(self, size=512, margin=.12):
        x0,y0,x1,y1=self.report['alpha_bbox']
        scale=size*(1-2*margin)/max(x1-x0,y1-y0)
        center=np.array([(x0+x1-1)/2,(y0+y1-1)/2])
        return scale,np.array([size/2,size/2])-center*scale

    def centered(self,size=512,background=None):
        scale,offset=self.placement(size)
        matrix=(1/scale,0,-offset[0]/scale,0,1/scale,-offset[1]/scale)
        # Premultiplied RGBA avoids dark/colored halos around transparent edges.
        result=self.image.convert('RGBa').transform((size,size),Image.Transform.AFFINE,matrix,Image.Resampling.BICUBIC).convert('RGBA')
        if background:
            bg=Image.new('RGBA',(size,size),background); bg.alpha_composite(result); return bg
        return result

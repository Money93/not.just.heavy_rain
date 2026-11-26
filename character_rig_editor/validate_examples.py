"""Reproducible alpha/skeleton reports for the two user-specified frogs."""
import json
from pathlib import Path
from PIL import Image,ImageDraw
from .assets import Character
from .analysis import analyze
from .templates import build
from .rig import save,validate
from .app import EXAMPLES,COLORS

def main():
    root=Path(__file__).resolve().parent/'examples'
    for i,path in enumerate(EXAMPLES):
        character=Character.load(path); analysis=analyze(character)
        rig=build('auto',analysis,character.image.size); validate(rig,character.image.size)
        folder=root/f'frog_{chr(65+i)}'; folder.mkdir(parents=True,exist_ok=True)
        save(folder/'character.rig.json',character,rig,analysis)
        report=dict(source=character.report,sha256=character.sha256,method=analysis['method'],
            branch_count=analysis['branch_count'],endpoint_count=analysis['endpoint_count'],node_count=len(rig['nodes']),
            confirmed_nodes=0,requires_manual_confirmation=True,warnings=analysis['warnings'])
        (folder/'analysis_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        image=character.centered(768,'#e6ebf1'); draw=ImageDraw.Draw(image)
        scale,offset=character.placement(768)
        def xy(p): return tuple(p[j]*scale+offset[j] for j in range(2))
        index={n['id']:n for n in rig['nodes']}
        for p in analysis['skeleton']: draw.point(xy(p),fill='#f59e0b')
        for j,n in enumerate(rig['nodes']):
            x,y=xy(n['position']); color=COLORS[j%len(COLORS)]
            if n['parent']: draw.line([xy(index[n['parent']]['position']),(x,y)],fill=color,width=3)
            draw.ellipse((x-5,y-5,x+5,y+5),fill=color,outline='#ffbe38',width=2)
            draw.text((x+7,y-11),n['id'],fill=color)
        image.save(folder/'candidate_overlay.png')
        print(f'{path.name}: {analysis["branch_count"]} branches, {analysis["endpoint_count"]} raw endpoints, {len(rig["nodes"])} nodes, all pending review.')

if __name__=='__main__': main()

"""Model, source/color preservation, templates and real Tk/drop integration checks."""
import copy
import ctypes
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import time
import tkinter as tk
import unittest
from types import SimpleNamespace
import numpy as np
from PIL import Image,ImageDraw
from .assets import Character
from .analysis import analyze,thin
from .templates import build,TEMPLATES
from . import rig as model
from .deformation import RigPreview
from .app import Editor,EXAMPLES

class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.directory=Path(cls.temp.name)
        image=Image.new('RGBA',(260,180),(255,0,255,0)); d=ImageDraw.Draw(image)
        d.rectangle((30,45,140,135),fill=(230,45,30,255)); d.rectangle((140,70,220,110),fill=(20,110,245,180))
        cls.path=cls.directory/'彩色角色.png'; image.save(cls.path)
        image.save(cls.directory/'角色.webp',lossless=True)
    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def test_color_and_alpha_import(self):
        character=Character.load(self.path)
        np.testing.assert_array_equal(np.array(character.image),np.array(Image.open(self.path)))
        self.assertEqual(character.report['alpha_bbox'],[30,45,221,136])
        rest=character.centered(512)
        self.assertEqual(rest.mode,'RGBA'); self.assertEqual(rest.getchannel('A').getextrema(),(0,255))
        a=np.array(rest); self.assertTrue(((a[:,:,2]>200)&(a[:,:,3]>30)).any())
        self.assertTrue(((a[:,:,0]>200)&(a[:,:,3]>200)).any())
        scale,offset=character.placement(); box=rest.getbbox()
        self.assertLess(abs((box[0]+box[2])/2-256),3)
        self.assertLess(abs((box[1]+box[3])/2-256),3)
        self.assertEqual(Character.load(self.directory/'角色.webp').image.mode,'RGBA')

    def test_transparent_and_opaque_fallback(self):
        path=self.directory/'empty.png'; Image.new('RGBA',(30,30)).save(path)
        with self.assertRaises(ValueError): Character.load(path)
        path=self.directory/'solid.png'; Image.new('RGB',(40,30),'blue').save(path)
        character=Character.load(path); self.assertTrue(character.report['warnings'])
        a=analyze(character); rig=build('custom',a,character.image.size)
        self.assertEqual(len(rig['nodes']),1); self.assertTrue(rig['needs_review'])

    def test_frogs_and_templates(self):
        for path in EXAMPLES:
            character=Character.load(path); digest=hashlib.sha256(path.read_bytes()).hexdigest()
            result=analyze(character)
            self.assertGreaterEqual(result['branch_count'],4)
            self.assertTrue(result['warnings'])
            for template in TEMPLATES:
                rig=build(template,result,character.image.size); model.validate(rig,character.image.size)
                self.assertTrue(all(not n['confirmed'] for n in rig['nodes']))
                if template=='quadruped': self.assertEqual(len(rig['nodes']),13)
                if template=='rigid': self.assertEqual(len(rig['nodes']),1)
            self.assertEqual(digest,hashlib.sha256(path.read_bytes()).hexdigest())

    def test_model_history_and_roundtrip(self):
        character=Character.load(self.path); a=analyze(character); rig=build('custom',a,character.image.size)
        root=rig['nodes'][0]['id']; history=model.History(rig)
        history.checkpoint(rig); child=model.add(rig,[180,90],root); second=model.add(rig,[210,90],child)
        with self.assertRaises(ValueError): model.reparent(rig,root,second)
        self.assertIsNone(model.node(rig,root)['parent'])
        old=history.undo(rig); self.assertEqual(len(old['nodes']),1)
        rig=history.redo(old); self.assertEqual(len(rig['nodes']),3)
        model.delete(rig,child); self.assertEqual(model.node(rig,second)['parent'],root)
        path=self.directory/'session.json'; model.save(path,character,rig,a)
        c,r,analysis=model.load(path); self.assertEqual(c.sha256,character.sha256); self.assertEqual(r,rig)
        data=json.loads(path.read_text(encoding='utf-8')); data['source']['sha256']='bad'
        path.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaises(ValueError): model.load(path)

    def test_missing_quadruped_points_are_explicit(self):
        character=Character.load(self.path); result=analyze(character)
        result['paths']=result['paths'][:1]
        rig=build('quadruped',result,character.image.size)
        self.assertEqual(sum(not n['placed'] for n in rig['nodes']),9)

    def test_deformation_preserves_colors_and_fixed_region(self):
        character=Character.load(self.path); analysis=analyze(character); rig=build('custom',analysis,character.image.size)
        root=rig['nodes'][0]['id']; child=model.add(rig,[205,90],root)
        model.node(rig,child)['radius']=55
        rig['regions'].append(dict(kind='fixed',node=None,polygon=[[32,47],[110,47],[110,130],[32,130]],weight=1.))
        preview=RigPreview(character,rig,size=256)
        frame=preview.render(child,3); a=np.array(frame)
        self.assertTrue(((a[:,:,2]>190)&(a[:,:,3]>30)).any())
        self.assertTrue(((a[:,:,0]>190)&(a[:,:,3]>190)).any())
        source=np.array(character.image); self.assertTrue((source[:,:,3]==0).any())
        vertices=preview.vertices; inside=(vertices[:,0]>45)&(vertices[:,0]<100)&(vertices[:,1]>55)&(vertices[:,1]<120)
        posed=preview.pose(0,dict(selected=child,angle=3))
        rest=vertices*preview.scale+preview.offset
        np.testing.assert_allclose(posed[inside],rest[inside])
        self.assertGreater(np.abs(posed-rest).max(),.1)
        self.assertEqual(character.sha256,hashlib.sha256(self.path.read_bytes()).hexdigest())

def wait_ui(window,predicate,timeout=15):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        window.update()
        if predicate(): return
        time.sleep(.01)
    raise AssertionError('Timed out waiting for Tk worker')

class UITests(unittest.TestCase):
    def test_editor_end_to_end_and_native_unicode_drop(self):
        window=tk.Tk(); window.withdraw(); app=Editor(window)
        errors=[]; window.report_callback_exception=lambda *args:errors.append(args)
        try:
            app.import_image(EXAMPLES[0]); wait_ui(window,lambda:app.character is not None)
            self.assertEqual(app.character.path,EXAMPLES[0].resolve())
            self.assertGreater(len(app.rig['nodes']),10)
            app.template.set(TEMPLATES['custom']); app.apply_template()
            self.assertEqual(len(app.rig['nodes']),1)
            window.update(); root=app.selected
            # Add and drag a node through actual canvas event handlers.
            app.mode.set('add'); app.press(SimpleNamespace(x=100,y=100)); window.update()
            child=app.selected; self.assertEqual(len(app.rig['nodes']),2)
            app.undo(); self.assertEqual(len(app.rig['nodes']),1)
            app.redo(); self.assertEqual(len(app.rig['nodes']),2)
            app.selected=child; app.name.set('人工關節'); app.parent.set(root); app.radius.set('100'); app.weight.set('.8'); app.confirmed.set(True); app.apply_node()
            self.assertTrue(model.node(app.rig,child)['confirmed'])
            app.mode.set('fixed'); app.polygon=[[400,400],[500,400],[500,500],[400,500]]; app.finish_polygon()
            self.assertEqual(len(app.rig['regions']),1); app.undo(); self.assertEqual(len(app.rig['regions']),0)
            app.reset(); self.assertGreater(len(app.rig['nodes']),10)
            # WM_DROPFILES message with a real Unicode file path, not just a callback stub.
            if app.drop:
                from ctypes import wintypes as w
                kernel=ctypes.WinDLL('kernel32'); user=ctypes.WinDLL('user32')
                kernel.GlobalAlloc.argtypes=[w.UINT,ctypes.c_size_t]; kernel.GlobalAlloc.restype=w.HGLOBAL
                kernel.GlobalLock.argtypes=[w.HGLOBAL]; kernel.GlobalLock.restype=ctypes.c_void_p
                kernel.GlobalUnlock.argtypes=[w.HGLOBAL]
                user.SendMessageW.argtypes=[w.HWND,w.UINT,ctypes.c_size_t,ctypes.c_ssize_t]; user.SendMessageW.restype=ctypes.c_ssize_t
                data=struct.pack('<IiiII',20,0,0,0,1)+str(EXAMPLES[1]).encode('utf-16le')+b'\0\0\0\0'
                handle=kernel.GlobalAlloc(0x42,len(data)); pointer=kernel.GlobalLock(handle)
                ctypes.memmove(pointer,data,len(data)); kernel.GlobalUnlock(handle)
                user.SendMessageW(app.drop['hwnd'],0x233,handle,0)
                wait_ui(window,lambda:app.character.path==EXAMPLES[1].resolve())
            else:
                app.drop_files([str(EXAMPLES[1])]); wait_ui(window,lambda:app.character.path==EXAMPLES[1].resolve())
            self.assertFalse(errors,errors)
            self.assertEqual(app.character.image.mode,'RGBA')
            app.selected=app.rig['nodes'][-1]['id']; app.angle.set(3); app.request_preview()
            wait_ui(window,lambda:app._render_cache is not None and not app.preview_busy and app._preview_job is None)
            self.assertFalse(errors,errors)
        finally: app.close()

if __name__=='__main__': unittest.main(verbosity=2)

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image, ImageDraw
from pydantic import ValidationError
from app.services.timeline_schema import Text, TitleDepth
from app.services.title_material import MATERIALS, material_face, sweep_at
from app.services.title3d_render import _drawer, frame_at, alpha_box
from app.services import title3d

class TitleMaterials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = cls.enterClassContext(tempfile.TemporaryDirectory())
        cls.enterClassContext(patch('app.core.config.settings.data_dir', Path(folder)))

    def picture(self):
        image=Image.new('RGBA',(160,90)); ImageDraw.Draw(image).rectangle((40,30,120,60),fill='white')
        return np.asarray(image,dtype=np.float32)/255

    def test_materials_change_real_pixels_and_keep_premultiplied_alpha(self):
        crop=self.picture()
        for material in MATERIALS:
            depth=TitleDepth(material=material,bevel=.8,shine=.7)
            got=material_face(crop,depth,(0,0),(36,26,125,65),-2)
            self.assertTrue(np.isfinite(got).all(),material)
            self.assertGreater(np.abs(got-crop).sum(),100,material)
            self.assertTrue((got[...,:3]<=got[...,3:4]+1e-6).all(),material)
            self.assertLessEqual(float(got.max()),1)
        glass=material_face(crop,TitleDepth(material='glass'),(0,0),(36,26,125,65),-2)
        self.assertAlmostEqual(float(glass[45,80,3]),.38,places=5)
        neon=material_face(crop,TitleDepth(material='neon'),(0,0),(36,26,125,65),-2)
        self.assertGreater(float(neon[29,80,3]),0)
        stone=material_face(crop,TitleDepth(material='stone'),(0,0),(36,26,125,65),-2)
        self.assertGreater(float(stone[61,80,3]),0)

    def test_legacy_face_is_identical_and_schema_bounds(self):
        crop=self.picture()
        np.testing.assert_array_equal(crop,material_face(crop,TitleDepth(),(0,0),(0,0,160,90),0))
        for raw in ({'material':'wood'},{'bevel':1.1},{'shine':-1}):
            with self.assertRaises(ValidationError):TitleDepth(**raw)

    def test_sweep_is_after_entrance_and_still_cache_waits_for_it(self):
        text=Text(id='x',start=0,length=4,text='HI',depth=TitleDepth(material='gold',sweep=True),enter={'preset':'fade','duration':1})
        self.assertEqual(sweep_at(text,.9),-2)
        self.assertAlmostEqual(sweep_at(text,1.45),.5)
        self.assertEqual(sweep_at(text,2),-2)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'title.png';Image.fromarray((self.picture()*255).astype('uint8')).save(path)
            draw=_drawer(text,path,(160,90),30,120,None,None)
            self.assertIsNone(draw(40)[0]); self.assertIsNone(draw(50)[0])
            self.assertEqual(draw(70)[0],draw(90)[0]); np.testing.assert_array_equal(draw(70)[1],draw(90)[1])

    def test_timed_sweep_reaches_centre_at_playhead(self):
        from app.services import gpu_render
        from app.services.timeline_schema import Timeline
        title = Text(id='timed', start=2, length=4, text='சென்னை',
                     depth=TitleDepth(material='gold', sweep=True, sweep_peak=3))
        self.assertAlmostEqual(sweep_at(title, 3), .5)
        self.assertEqual(sweep_at(title, 1), -2)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'title.png'
            Image.fromarray((self.picture() * 255).astype('uint8')).save(path)
            draw = _drawer(title, path, (160, 90), 30, 120, None, None)
            self.assertEqual(draw(30)[0], ('still', None))
            self.assertIsNone(draw(90)[0])
            self.assertEqual(draw(116)[0], ('still', None))
        timeline = Timeline.model_validate({'format': {'width': 640, 'height': 360, 'fps': 30},
                                            'layers': [{'id': 'titles', 'kind': 'text', 'items': [title]}]})
        self.assertEqual(gpu_render.unsupported(timeline, lambda _: None), [])

    def test_native_reveals_render_without_cpu_title_frames(self):
        import sys
        import cv2
        from app.services import gpu_render
        from app.services.timeline_schema import Timeline
        from app.services.timeline_service import render_timeline
        if sys.platform != 'darwin':
            self.skipTest('Mac GPU required')
        for kind in ('ink-reveal', 'smoke-reveal', 'ember-reveal'):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                folder = Path(directory)
                title = Text(id='t', start=0, length=1, text='சென்னை', style='plain', position='center',
                             depth=TitleDepth(material='gold', sweep=True, sweep_peak=.7),
                             enter={'preset': kind, 'duration': .6})
                tl = Timeline.model_validate({'format': {'width': 416, 'height': 240, 'fps': 24},
                                              'layers': [{'kind': 'text', 'id': 'titles', 'items': [title]}]})
                self.assertEqual(gpu_render.unsupported(tl, lambda _: None), [])
                def render(name, **options):
                    target = folder / (name + '.mp4')
                    render_timeline(tl, lambda _: None, lambda _: None, target, lambda _: None, **options)
                    video = cv2.VideoCapture(str(target))
                    frames = []
                    while True:
                        ok, frame = video.read()
                        if not ok:
                            break
                        frames.append(frame)
                    video.release()
                    self.assertTrue(frames)
                    return frames
                reference = render('reference', hardware=False)
                with patch('app.services.title3d_render.render_title_sequence', side_effect=AssertionError('CPU title')), patch.dict('os.environ', {'KANAA_GPU_RENDER': '1'}):
                    actual = render('gpu')
                    window = render('preview', draft=True, window=(.25, .5))
                self.assertEqual(len(actual), len(reference))
                self.assertEqual(len(window), 6)
                for n in (3, 7, 17, 21):
                    self.assertLess(np.abs(actual[n].astype(float)-reference[n]).mean(), 1.5)
                self.assertGreater(np.abs(actual[3].astype(float)-actual[17]).sum(), 10000)
                self.assertLess(np.abs(actual[7].astype(float)-window[1]).mean(), 1)

    def test_face_material_keeps_the_3d_path_at_zero_depth(self):
        text=Text(id='z',start=0,length=2,text='A',depth=TitleDepth(amount=0,material='gold'))
        self.assertTrue(title3d.is_3d(text))

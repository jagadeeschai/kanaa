import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app.core.config import settings
from app.services import lut_service


IDENTITY_2 = """TITLE \"Identity\"
LUT_3D_SIZE 2
DOMAIN_MIN 0 0 0
DOMAIN_MAX 1 1 1
0 0 0
1 0 0
0 1 0
1 1 0
0 0 1
1 0 1
0 1 1
1 1 1
"""


class Luts(unittest.TestCase):
    def test_library_parses_and_caches_a_preview_without_changing_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'pack'; source.mkdir()
            cube = source / 'My Film.CUBE'; cube.write_text(IDENTITY_2)
            with patch.object(lut_service, 'SOURCE', source), patch.object(settings, 'data_dir', root / 'data'):
                listed = lut_service.library()
                self.assertEqual([item['name'] for item in listed], ['My Film'])
                size, rows = lut_service.read(listed[0]['id'])
                self.assertEqual((size, rows.shape), (2, (8, 3)))
                preview = lut_service.atlas(listed[0]['id'])
                with Image.open(preview) as picture:
                    self.assertEqual(picture.size, (4, 2))
                self.assertEqual(cube.read_text(), IDENTITY_2)

    def test_wide_domain_matches_reference_input_scale(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            (source/'wide.cube').write_text(IDENTITY_2.replace('DOMAIN_MAX 1 1 1', 'DOMAIN_MAX 2 1 4'))
            with patch.object(lut_service, 'SOURCE', source):
                _, rows = lut_service.read(lut_service.library()[0]['id'])
                self.assertEqual(rows[-1].tolist(), [.5, 1., .25])

    def test_bad_or_missing_luts_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            (source / 'Bad.cube').write_text('LUT_3D_SIZE 2\n0 0 0\n')
            with patch.object(lut_service, 'SOURCE', source):
                item = lut_service.library()[0]
                with self.assertRaisesRegex(ValueError, 'supported 3D LUT'):
                    lut_service.read(item['id'])
                with self.assertRaisesRegex(ValueError, 'no longer'):
                    lut_service.resolve('missing')


if __name__ == '__main__':
    unittest.main()


class TimelineLut(unittest.TestCase):
    def test_gpu_colour_mix_and_window_match_reference(self):
        import sys
        if sys.platform != 'darwin':
            self.skipTest('Mac GPU required')
        import cv2
        import numpy as np
        from app.services import gpu_render
        from app.services.media_probe import MediaFacts
        from app.services.timeline_schema import Timeline
        from app.services.timeline_service import render_timeline
        from tests.test_visualizer_graphics import item as visualizer
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(lut_service, 'SOURCE', root), patch.object(settings, 'data_dir', root / 'data'):
                # Swap red and blue. Distinct channel gradients reveal a transposed cube or ignored intensity.
                rows = [f'{b} {g} {r}' for b in (0,1) for g in (0,1) for r in (0,1)]
                (root/'swap.cube').write_text('LUT_3D_SIZE 2\n'+'\n'.join(rows))
                lut = lut_service.library()[0]['id']
                yy, xx = np.mgrid[:240,:424]
                picture = root/'source.png'
                Image.fromarray(np.stack((xx*255//424, yy*180//240, 180-xx*155//424), axis=-1).astype('uint8')).save(picture)
                facts = lambda _: MediaFacts(path=picture, media_type='image', width=424, height=240)
                base = {'format': {'width':424,'height':240,'fps':24}, 'lut':lut, 'layers':[
                    {'kind':'video','id':'main','items':[{'id':'shot','media_id':1,'start':0,'in':0,'out':1}]},
                    {'kind':'text','id':'titles','items':[{'id':'written','text':'சென்னை','style':'plain','start':0,'length':1,
                                                           'enter':{'preset':'write-on','duration':.8}}]},
                    {'kind':'text','id':'bars','items':[visualizer(1, mode='mirror').model_dump(by_alias=True)]}]}
                def frame(path, n):
                    capture = cv2.VideoCapture(str(path))
                    capture.set(cv2.CAP_PROP_POS_FRAMES,n)
                    ok, pixels = capture.read()
                    capture.release()
                    self.assertTrue(ok)
                    return pixels.astype(float)
                for amount in (0, .35, 1):
                    tl = Timeline.model_validate({**base,'lut_amount':amount})
                    self.assertEqual(gpu_render.unsupported(tl,facts),[])
                    reference, native = [root/f'{name}-{amount}.mp4' for name in ('reference','native')]
                    render_timeline(tl,facts,lambda _:None,reference,lambda _:None,hardware=False)
                    with patch('app.services.explainer_graphics.frames',side_effect=AssertionError('CPU bar frames')), patch('app.services.particle_frames.listing',side_effect=AssertionError('CPU write-on')):
                        render_timeline(tl,facts,lambda _:None,native,lambda _:None,require_gpu=True)
                    for n in (4,11,21):
                        diff = np.abs(frame(reference,n)-frame(native,n))
                        self.assertLess(diff.mean(),4, (amount,n,diff.mean()))
                    if amount == .35:
                        window = root/'window.mp4'
                        render_timeline(tl,facts,lambda _:None,window,lambda _:None,window=(.25,.75),require_gpu=True)
                        self.assertLess(np.abs(frame(window,5)-frame(native,11)).mean(),1)

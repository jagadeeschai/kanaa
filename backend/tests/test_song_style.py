"""Same style as...: what is read from a finished lyric video, that it comes back in a new one, and the saved styles."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.db.database import get_connection
from app.main import app
from app.services import song_style_service as service
from app.services.media_service import index_media
from app.services.timeline_schema import Timeline
from kanaa_mcp import living_shots, song_style

GLOW = {'intensity': 0.45, 'softness': 0.5, 'warmth': 0.2}
FILES = {1: 'AI scene 1.png', 2: 'AI scene 2.png', 3: 'AI scene 2 watercolour ab.jpg', 9: 'Fireflies.mp4', 10: 'Bokeh lights.mp4', 11: 'AI scene 1 (living picture).mp4', 12: 'Kanaa intro.mp4'}
WORDS = ['வா வா வெண்ணிலவே', 'காற்றில் ஆடும் பூவே நீயும் வா', 'வா வா வெண்ணிலவே', 'வானம் பார்க்கும் பூமி போல நான்']


def line(n, **more):
    x, y = ((0.72, 0.32), (0.29, 0.58))[n % 2]
    return {'id': f'lyric-line-{n + 1}', 'start': 10.0 + 6 * n, 'length': 4.0, 'text': WORDS[n % 4].replace(' ', '\n', 1), 'style': 'shadow', 'position': 'bottom', 'color': '#fff7e8', 'size': 44, 'align': 'center',
            'font': 'Arima', 'tamil_font': 'Arima', 'enter': {'preset': 'particle-form', 'duration': 0.5 if n else 0.2}, 'exit': {'preset': 'fade', 'duration': 0.4},
            'transform': {'x': x, 'y': y, 'scale': 0.68, 'opacity': 1, 'rotation': 0, 'keyframes': {'x': [{'t': 0, 'v': 0.5, 'ease': 'linear'}, {'t': 0.5, 'v': x, 'ease': 'linear'}], 'y': [{'t': 0, 'v': 0.5, 'ease': 'linear'}, {'t': 0.5, 'v': y, 'ease': 'linear'}]}}, **more}


def clip(name, media, start, length, **more):
    return {'id': name, 'media_id': media, 'start': start, 'in': 0, 'out': length, **more}


def living(move, strength):
    return {'original_media_id': 1, 'move': move, 'strength': strength, 'dust': 0.2, 'mist': 0}


def video():
    lines = [line(n) for n in range(10)]
    lines[4]['transform'] = {'x': 0.6, 'y': 0.1, 'scale': 0.68, 'opacity': 1, 'rotation': 0, 'keyframes': {}}  # Moved by hand.
    blur, flash = {'transition_in': {'kind': 'cross-blur', 'duration': 0.8}}, {'transition_in': {'kind': 'flash', 'duration': 0.6}}
    main = [clip('brand-intro', 12, 0, 5), clip('credit-opening-bg', 1, 5, 4, adjust={'brightness': 0.45}),
            clip('lyric-scene-1', 11, 9, 9, living=living('orbit-left', 0.9)), clip('lyric-scene-1-2', 11, 18, 9, living=living('push-in', 0.9), beat_pulse={}, **blur),
            clip('lyric-scene-2', 2, 27, 9, look='warm', **flash), clip('lyric-scene-2-2', 3, 36, 9, look='warm', dreamy_glow=GLOW, **blur),
            clip('lyric-scene-1-9', 1, 45, 9, mirror={}, **flash), clip('lyric-scene-1-10', 1, 54, 16, dreamy_glow=GLOW, exit={'preset': 'fade', 'duration': 3}, **blur)]
    for each in main[2:]:
        each['adjust'] = {'contrast': 1.1, 'brightness': 1}
    return Timeline.model_validate({'format': {'width': 1920, 'height': 1080}, 'finish': {'grain': 0.2}, 'layers': [
        {'id': 'main', 'kind': 'video', 'magnetic': True, 'items': main},
        {'id': 'lyric-light', 'kind': 'video', 'blend': 'screen', 'items': [clip('light-1', 9, 9, 5, transform={'opacity': 0.7}), clip('light-2', 10, 27, 5, transform={'opacity': 0.7})]},
        {'id': 'lyric-titles', 'kind': 'text', 'items': [each for n, each in enumerate(lines) if not n % 2]}, {'id': 'lyrics-answer', 'kind': 'text', 'items': [each for n, each in enumerate(lines) if n % 2]},
        {'id': 'credits-film-1', 'kind': 'text', 'items': [{'id': 'credit-roll-1', 'start': 60, 'length': 8, 'text': 'Song', 'layout': 'film'}]},
        {'id': 'song', 'kind': 'audio', 'items': [{'id': 'sound-1', 'asset_id': 'a' * 32, 'start': 9, 'in': 0, 'out': 60, 'fade_out': 2}]}]}).model_dump(by_alias=True)


def read(timeline=None):
    return song_style.read(timeline or video(), lambda media: FILES.get(media, ''))


class Reading(unittest.TestCase):
    def test_the_words(self):
        words = read()['words']
        self.assertEqual((words['letters']['font'], words['letters']['color'], words['size'], words['scale']), ('Arima', '#fff7e8', 44, 0.68))
        self.assertEqual(words['places'], [[0.72, 0.32, 'bottom'], [0.29, 0.58, 'bottom']], 'not the one moved by hand')
        self.assertEqual((words['glide'], words['two_lines'], words['karaoke']), ({'from': [0.5, 0.5], 'seconds': 0.5}, True, None))
        self.assertEqual((words['enter'], words['exit']), ([{'preset': 'particle-form', 'duration': 0.5}], [{'preset': 'fade', 'duration': 0.4}]))

    def test_the_pictures_without_what_was_only_for_that_song(self):
        style = read()
        pictures = style['pictures']
        self.assertEqual([touch['transition_in']['kind'] for touch in pictures['scene']], ['flash'])
        self.assertEqual({touch['transition_in']['kind'] for touch in pictures['shot']}, {'cross-blur'})
        self.assertNotIn('mirror', json.dumps(pictures), 'used once')
        self.assertNotIn('beat_pulse', json.dumps(style))
        self.assertEqual(pictures['adjust'], {'contrast': 1.1}, 'not the picture dimmed behind the credits')
        self.assertTrue(pictures['painted'] and pictures['shots'])
        self.assertEqual((pictures['living']['moves'], pictures['living']['dust']), (['orbit-left', 'push-in'], 0.2))
        self.assertEqual((style['lights'], style['credits'], style['song_fade'], style['whole']['finish']['grain']), ({'effects': ['fireflies', 'bokeh'], 'opacity': 0.7, 'blend': 'screen'}, {'rolling': True, 'brand_intro': True}, 2, 0.2))
        self.assertEqual(style['mood'], 'romantic')

    def test_entrances_that_take_turns_keep_their_order(self):
        presets = ['blast', 'prism', 'split']
        timeline = video()
        for layer in timeline['layers']:
            for item in layer['items'] if layer['kind'] == 'text' else []:
                if item['id'].startswith('lyric-line'):
                    item['enter'] = {'preset': presets[(int(item['id'][11:]) - 1) % 3], 'duration': 0.6}
        self.assertEqual([each['preset'] for each in read(timeline)['words']['enter']], presets)

    def test_a_video_without_lyrics_has_none(self):
        timeline = video()
        timeline['layers'] = [layer for layer in timeline['layers'] if not layer['id'].startswith('lyric')]
        with self.assertRaises(song_style.NoStyle):
            read(timeline)

    def test_a_tall_video_gives_the_size_a_wide_one_takes(self):
        timeline = video()
        timeline['format'] = {**timeline['format'], 'width': 1080, 'height': 1920}
        for layer in timeline['layers']:
            for item in layer['items'] if layer['id'].startswith('lyric') and layer['kind'] == 'text' else []:
                item['size'], item['transform']['scale'] = 51, 1
        words = read(timeline)['words']
        self.assertEqual((words['size'], words['scale']), (30, 1))


@unittest.skipUnless(shutil.which('node'), 'node lays the song out')
class InANewVideo(unittest.TestCase):
    def build(self, style, **more):
        from kanaa_mcp.lyric_builder import build_lyric_video
        api, made = Mock(), iter(range(100, 200))
        api.get.return_value = {'beats': []}
        self.asked = []

        def post(path, body=None, **_):
            self.asked.append((path, body))
            return {'status': 'ready', 'output_photo_id': next(made)} if path.endswith('/living') else {'media': {'id': next(made)}} if path.startswith('/effects') else {'id': 42}
        api.post.side_effect = post
        cues = [{'text': f'{WORDS[n % 4]}', 'start': 8 + 6 * n, 'end': 12 + 6 * n} for n in range(12)]
        with patch('kanaa_mcp.scene_motion.focus_points', return_value=[(0.5, 0.4)]), patch('kanaa_mcp.lyric_builder.painting', return_value=1):
            build_lyric_video(api, Mock(return_value={'width': 1536, 'height': 1024, 'absolute_path': '/x.png', 'filename': 'x.png', 'media_type': 'image'}), Mock(return_value=[]), Mock(), Mock(), Mock(), Mock(),
                              name='Song', song_asset_id='a' * 32, song_seconds=84, cues=cues, scenes=[{'media_id': 1, 'start': 0}, {'media_id': 2, 'start': 40}], **{**song_style.choices(style), 'style': style, 'brand_intro': False, **more})
        recipe = api.put.call_args.args[1]['recipe']
        return Timeline.model_validate(recipe).model_dump(by_alias=True)

    def test_the_style_comes_back(self):
        style = read()
        timeline = self.build(style, song_by='Poet')
        lines = song_style.lyric_lines(timeline)
        self.assertEqual(len(lines), 12)
        again = song_style.read(timeline, lambda media: 'Fireflies.mp4' if media == 100 else FILES.get(media, ''))
        for key in ('letters', 'size', 'glide', 'enter', 'exit', 'karaoke', 'scale', 'two_lines'):
            self.assertEqual(again['words'][key], style['words'][key], key)
        for key in ('scene', 'adjust'):
            self.assertEqual(again['pictures'][key], style['pictures'][key], key)
        self.assertEqual((again['whole'], sorted(again['pictures']['living']['moves'][:4])), (style['whole'], ['orbit-left'] * 2 + ['push-in'] * 2))
        self.assertEqual({body['dust'] for path, body in self.asked if path.endswith('/living')}, {0.2})
        self.assertEqual([path for path, _ in self.asked if path.startswith('/effects')], ['/effects/fireflies', '/effects/bokeh'])
        self.assertNotIn('beat_pulse": {', json.dumps(timeline))
        self.assertIn('credit-roll-1', json.dumps(timeline))
        self.assertTrue(all(layer['style'].get('font') == 'Arima' for layer in timeline['layers'] if layer['id'] in ('lyric-titles', 'lyrics-answer')))

    def test_a_tall_video_leaves_out_the_soft_balls_of_light(self):
        self.build(read(), canvas='portrait')
        self.assertEqual([path for path, _ in self.asked if path.startswith('/effects')], ['/effects/fireflies'])

    def test_bands_that_take_turns_and_words_that_light_up(self):
        style = read()
        style['words'].update(letters={'style': 'band', 'band_color': '#000000', 'color': '#ffffff'}, places=[[0.5, 0.5, 'top'], [0.5, 0.5, 'bottom']], glide=None, enter=[None], exit=[None], two_lines=False, scale=1,
                              karaoke={'color': '#7dd3fc', 'glow': True})
        style['pictures']['living'], style['lights'] = None, None
        lines = song_style.lyric_lines(self.build(style))
        self.assertEqual([each['position'] for each in lines[:4]], ['top', 'bottom', 'top', 'bottom'])
        self.assertTrue(all(each['enter'] is None and each['style'] == 'band' and each['font'] is None and '\n' not in each['text'] for each in lines))
        self.assertTrue(all(each['karaoke']['color'] == '#7dd3fc' and each['karaoke']['glow'] and each['karaoke']['words'] for each in lines))
        self.assertFalse([path for path, _ in self.asked if path.startswith('/effects') or path.endswith('/living')])

    def test_entrances_that_differ_belong_to_their_lines(self):
        style = read()
        style['words']['enter'] = [{'preset': 'blast', 'duration': 0.6}, {'preset': 'prism', 'duration': 0.6}, {'preset': 'split', 'duration': 0.6}]
        timeline = self.build(style)
        lines = song_style.lyric_lines(timeline)
        self.assertEqual([each['enter']['preset'] for each in lines[:4]], ['blast', 'prism', 'split', 'blast'])
        self.assertTrue(all('enter' in each['own'] for each in lines))
        self.assertFalse([layer for layer in timeline['layers'] if 'enter' in (layer.get('style') or {})], 'the layer would lay its own on all of them')

    def test_the_camera_goes_no_further_than_in_the_old_video(self):
        shot = lambda n: {'id': f'lyric-scene-{n}', 'media_id': 5, 'start': n * 5.0, 'in': 0, 'out': 5, 'transform': {}}
        asked = []
        living_shots.add({'layers': [{'kind': 'video', 'items': [shot(n) for n in range(4)]}]}, lambda _: True, lambda *how: asked.append(how[2:]) or 9, [(0, 9)], like={'moves': ['rise', 'push-in'], 'verse': 0.6, 'chorus': None})
        self.assertEqual(asked, [('rise', 0.6), ('push-in', 0.6), ('rise', 0.6), ('push-in', 0.6)])


class Saved(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        was = settings.data_dir
        settings.data_dir = Path(self.folder.name)
        self.addCleanup(setattr, settings, 'data_dir', was)
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.media = {}
        for number, name in FILES.items():
            path = settings.data_dir / 'media' / f'{number}.png'
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'color=c=0x{number * 9:02x}4060:s=96x64', '-frames:v', '1', '-y', str(path)], check=True)
            self.media[number] = index_media(path, name)['id']

    def project(self, name, timeline):
        for layer in timeline['layers']:
            for item in layer['items'] if layer['kind'] == 'video' else []:
                item['media_id'] = self.media[item['media_id']]
                if item.get('living'):
                    item['living']['original_media_id'] = self.media[item['living']['original_media_id']]
        with get_connection() as conn:
            found = conn.execute('INSERT INTO projects(name,kind,media_id,recipe) VALUES(?,?,?,?)', (name, 'edit', self.media[1], json.dumps(timeline))).lastrowid
            conn.commit()
        return found

    def test_saving_using_and_removing(self):
        plain = video()
        plain['layers'] = [layer for layer in plain['layers'] if not layer['id'].startswith('lyric')]
        song, other = self.project('நிலவே', video()), self.project('Holiday', plain)
        listed = self.client.get('/api/song-styles').json()
        self.assertEqual((listed['saved'], [each['id'] for each in listed['videos']]), ([], [song]))
        self.assertEqual({each['id']: each['has_lyrics'] for each in self.client.get('/api/projects').json()}, {song: True, other: False})
        style = self.client.get(f'/api/song-styles/of/{song}').json()['style']
        self.assertEqual((style['lights']['effects'], style['pictures']['painted']), (['fireflies', 'bokeh'], True), 'files are known by their names')
        self.assertEqual([self.client.get(f'/api/song-styles/of/{each}').status_code for each in (other, 999)], [400, 404])
        kept = self.client.post('/api/song-styles', json={'name': '  Romantic   night ', 'project_id': song}).json()
        self.assertEqual((kept['name'], kept['style']), ('Romantic night', style))
        self.assertEqual(self.client.post('/api/song-styles', json={'name': 'romantic night', 'project_id': song}).status_code, 400)
        with get_connection() as conn:
            conn.execute('DELETE FROM projects WHERE id=?', (song,))
            conn.commit()
        self.assertEqual(service.find(style_id=kept['id']), style, 'it stays when its video goes')
        self.assertEqual([self.client.delete(f"/api/song-styles/{kept['id']}").status_code for _ in range(2)], [200, 404])

    def test_a_new_song_is_built_in_it(self):
        import time
        song, asset = self.project('நிலவே', video()), 'c' * 32
        (settings.data_dir / 'video_audio').mkdir(parents=True, exist_ok=True)
        (settings.data_dir / 'video_audio' / asset).write_bytes(b'song')
        built = {}
        body = {'name': 'New', 'asset_id': asset, 'seconds': 60, 'cues': [{'text': 'One', 'start': 1, 'end': 3}], 'scenes': [{'start': 0, 'media_id': self.media[1]}],
                'build': {'look': 'calm', 'house_style': True, 'karaoke': True, 'song_by': 'Kavin', 'logo_media_id': self.media[2]}, 'like': {'project_id': song}}
        with patch('kanaa_mcp.lyric_builder.build_lyric_video', lambda api, *helpers, **params: built.update(params) or {'project_id': 7}):
            answer = self.client.post('/api/song-video/make', json=body)
            self.assertEqual(answer.status_code, 200, answer.text)
            for _ in range(300):
                if self.client.get(f"/api/jobs/{answer.json()['job_id']}/status").json().get('status') == 'done':
                    break
                time.sleep(0.02)
        self.assertEqual((built['look'], built['house_style'], built['karaoke'], built['brand_intro'], built['song_by'], built['credit_ending']), ('romantic', False, False, True, 'Kavin', 'rolling'))
        self.assertEqual(built['style']['words']['letters']['font'], 'Arima')
        self.assertEqual(self.client.post('/api/song-video/make', json={**body, 'like': {'project_id': 999}}).status_code, 404)
        self.assertEqual(self.client.post('/api/song-video/make', json={**body, 'like': {}}).status_code, 422)


if __name__ == '__main__':
    unittest.main()

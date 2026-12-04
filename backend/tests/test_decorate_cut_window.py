import unittest
from app.services.documentary_audio import decorate as add_sounds
from app.services.source_graphics import decorate as add_sources
from app.services.timeline_schema import Timeline

def cut_window():
    data={'version':2,'format':{'width':426,'height':240,'fps':24},'documentary_sound':{'asset_id':'c'*32,'duration':2,'peak':.5},'layers':[
        {'id':'main','kind':'video','items':[{'id':'picture','media_id':1,'start':0,'in':0,'out':8,'transform':{'keyframes':{'x':[{'t':0,'v':.5},{'t':8,'v':.7}]}}}]},
        {'id':'graphics','kind':'text','items':[{'id':'card','start':1,'length':3,'text':'Card','source':'Notes','graphic':{'kind':'chapter-card','from':[.5,.5],'to':[.5,.5]}}]}]}
    timeline=Timeline.model_validate(data)
    # A render window cut keeps a key before zero for a clip already under way (as render_window._shift_keys does).
    item=timeline.layers[0].items[0];frames=item.transform.keyframes
    keys=frames['x'];keys[0]=keys[0].model_construct(**{**keys[0].__dict__,'t':-1.5})
    return timeline

class DecorateCutWindow(unittest.TestCase):
    def test_sounds_and_sources_keep_keys_before_zero(self):
        timeline=add_sources(add_sounds(cut_window()))
        self.assertEqual(timeline.layers[0].items[0].transform.keyframes['x'][0].t,-1.5)
        ids=[layer.id for layer in timeline.layers]
        self.assertIn('__doc_sound_layer_0',ids);self.assertIn('__source_layer_0',ids)
        again=add_sounds(add_sources(timeline));self.assertEqual(len(again.layers),len(timeline.layers))

if __name__=='__main__':unittest.main()

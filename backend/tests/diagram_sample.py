"""A replication-and-failover diagram used by the diagram tests (Python and, via its printed states, TypeScript)."""
from pathlib import Path
import sys
from app.services.timeline_schema import Text, Format
from app.services import explainer_graphics as eg, diagram_graphics as dg
SAMPLE = {'id':'d1','start':0,'length':12,'text':'Replication','color':'#ffffff','graphic':{'kind':'diagram','style':'documentary','from':[.5,.5],'to':[.5,.5],'width':.9,'height':.8,
 'step_times':[0,2.5,5,8],
 'diagram_nodes':[{'id':'p','label':'Primary account','sub':'AWS · us-east-1','x':.22,'y':.35,'shape':'box','step':0},
   {'id':'s','label':'Secondary account','sub':'Azure · West Europe','x':.78,'y':.35,'step':1},
   {'id':'db','label':'SALES_DB','sub':'failover group','x':.22,'y':.75,'shape':'cylinder','w':.2,'h':.16,'step':0},
   {'id':'c','label':'BI tool','sub':'connection URL','x':.5,'y':.85,'shape':'person','w':.24,'step':3}],
 'diagram_edges':[{'source':'p','target':'s','label':'replication refresh','step':2,'flow':True},
   {'source':'db','target':'p','step':0,'dashed':True},
   {'source':'c','target':'s','label':'client redirect','step':3}]}}
if __name__ == '__main__':
    out = Path(sys.argv[1])
    item = Text.model_validate(SAMPLE)
    fmt = Format(width=1920, height=1080, fps=30)
    print('states', eg.state_count(item, 30))
    for t in (1.0, 3.0, 6.0, 9.5):
        st = eg.state_at(item, t, 30); print(t, st, dg.states(item)[st])
        eg.render(item, fmt, out / f'diag-{t}.png', st / (eg.state_count(item, 30) - 1))

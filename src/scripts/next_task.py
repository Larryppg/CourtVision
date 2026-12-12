import argparse,json,re
from pathlib import Path
r=Path(__file__).resolve().parents[2]
p=argparse.ArgumentParser();p.add_argument('--owner',choices=['A','B','C']);p.add_argument('--max-stage',default='M6',choices=['M0','M1','M2','M3','M4','M5','M6']);p.add_argument('--id');a=p.parse_args()
tasks=json.loads((r/'docs/task_graph.json').read_text(encoding='utf8')); text=(r/'TODO.md').read_text(encoding='utf8')
sections={m.group(1):m.group(0) for m in re.finditer(r'^## ([ABC]\d+(?:\.\d+)?) \|.*?(?=^## |\Z)',text,re.M|re.S)}
status={k:re.search(r'Status: (TODO|IN_PROGRESS|BLOCKED|DONE)',v).group(1) for k,v in sections.items()}
if a.id:
 print(sections[a.id]);print('Dependency status:',[(x,status[x]) for x in next(t for t in tasks if t['id']==a.id)['dependencies']])
else:
 for t in tasks:
  if (not a.owner or t['owner']==a.owner) and t['stage']<=a.max_stage and status[t['id']]=='TODO' and all(status[x]=='DONE' for x in t['dependencies']): print(t['id'],t['stage'],t['title'])

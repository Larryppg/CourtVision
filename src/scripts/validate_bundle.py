import json,re,math,os
from pathlib import Path
from jsonschema import Draft202012Validator
r=Path(__file__).resolve().parents[2]
def load(p):return json.loads((r/p).read_text(encoding='utf8'))
for p in ['README.md','src/README.md','product/README.md','AGENTS.md','TODO.md','PROGRESS.md','docs/CODEX_ORCHESTRATION.md']:assert (r/p).is_file(),p
tasks=load('docs/task_graph.json'); graph={t['id']:t for t in tasks};assert len(graph)==len(tasks)
text=(r/'TODO.md').read_text(encoding='utf8'); headings=re.findall(r'^## ([ABC]\d+) \|',text,re.M);assert set(headings)==set(graph) and len(headings)==len(graph)
seen=set(); active=set()
def visit(k):
 assert k in graph,k
 assert k not in active,('cycle',k)
 if k in seen:return
 active.add(k); t=graph[k]
 for dep in t['dependencies']:
  assert dep in graph,dep
  assert graph[dep]['stage']<=t['stage'],(k,dep)
  if t['stage']<='M4':assert graph[dep]['owner']=='A' and graph[dep]['stage']<='M4'
  visit(dep)
 active.remove(k);seen.add(k)
for k in graph:visit(k)
assert all(t['owner']=='A' for t in tasks if t['stage']<='M4')
schema=load('src/packages/contracts/schema.json');Draft202012Validator.check_schema(schema)
def validate(e):return Draft202012Validator({**schema,'$ref':'#/$defs/'+e['type']}).is_valid(e['data'])
sc=load('src/tests/fixtures/scenario.json');assert sc['simulated']
for e in sc['examples']:assert validate(e),e['type']
for e in load('src/tests/fixtures/invalid_contracts.json'):assert not validate(e),e['type']
for c in load('src/tests/fixtures/geometry_cases.json'):
 x,y=c['pixel'];q=[row[0]*x+row[1]*y+row[2] for row in c['H']];result=None if abs(q[2])<1e-9 else [q[0]/q[2],q[1]/q[2]]
 assert (result is None and c['expected_m'] is None) or (result is not None and all(abs(a-b)<1e-8 for a,b in zip(result,c['expected_m'])))
for c in load('src/tests/fixtures/analytics_cases.json'):
 total=0
 for a,b in zip(c['samples'],c['samples'][1:]):
  dt=(b[0]-a[0])/1000;d=math.dist(a[1:],b[1:]);total+=d if 0<dt<=.5 and d/dt<=8 else 0
 assert abs(total-c['expected_distance_m'])<1e-8
print(f'PASS: {len(tasks)} tasks, {sum(t["stage"]<="M4" for t in tasks)} A-only MVP tasks, acyclic; {len(schema["$defs"])} definitions; {len(sc["examples"])} valid examples; 5 invalid cases; 3 projection and 3 distance cases. Document/fixture validation only, not application tests.')

for root, dirs, files in os.walk(r):
 dirs[:] = [d for d in dirs if d not in {".git", ".venv", ".worktrees", ".npm-cache", "node_modules", "local-data", "dist", "test-results", "playwright-report", "private"}]
 for name in files:
  if not name.endswith(".md"):continue
  md=Path(root)/name
  for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)",md.read_text(encoding="utf8")):
   if "://" in link or link.startswith("#"):continue
   assert (md.parent/link.split("#")[0]).exists(),(md,link)
print("PASS local Markdown links")

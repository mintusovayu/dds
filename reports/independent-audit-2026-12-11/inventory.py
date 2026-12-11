from __future__ import annotations
import ast, json, re
from collections import Counter, defaultdict
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
PKGS=['dds_core','dds_web']
ALL=[]
for pkg in PKGS:
    for p in (ROOT/pkg).rglob('*.py'):
        if '__pycache__' in p.parts: continue
        ALL.append(p)
LABEL={p:str(p.relative_to(ROOT)) for p in ALL}
classes=[]; protocols=[]; dataclasses=[]; funcs=[]; async_funcs=[]
any_refs=[]; getattrs=[]; type_ignores=[]; bare_excepts=[]; broad_excepts=[]
todos=[]; prints=[]; sql_literals=[]; wrappers=[]; imports=defaultdict(set)
for p in ALL:
    text=p.read_text(encoding='utf-8'); rel=LABEL[p]
    try: tree=ast.parse(text)
    except SyntaxError as e:
        print('SYNTAX',rel,e); continue
    for line_no,line in enumerate(text.splitlines(),1):
        if 'type: ignore' in line: type_ignores.append((rel,line_no,line.strip()))
        if re.search(r'\b(TODO|FIXME|XXX|HACK)\b',line): todos.append((rel,line_no,line.strip()[:160]))
        if re.search(r'\bprint\(',line) and not rel.startswith('tools/'): prints.append((rel,line_no,line.strip()[:120]))
    for node in ast.walk(tree):
        if isinstance(node,ast.ClassDef):
            bases=[ast.unparse(b) for b in node.bases]
            rec={'file':rel,'line':node.lineno,'name':node.name,'bases':bases,'methods':sum(isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef)) for x in node.body),'end':getattr(node,'end_lineno',node.lineno)}
            classes.append(rec)
            if any('Protocol' in b for b in bases): protocols.append(rec)
            if any('dataclass' in b for b in bases): dataclasses.append(rec)
        elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            rec={'file':rel,'line':node.lineno,'name':node.name,'end':getattr(node,'end_lineno',node.lineno),'args':len(node.args.args)+len(node.args.kwonlyargs),'async':isinstance(node,ast.AsyncFunctionDef)}
            funcs.append(rec)
            if rec['async']: async_funcs.append(rec)
        elif isinstance(node,ast.Name) and node.id=='Any': any_refs.append((rel,node.lineno))
        elif isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='getattr': getattrs.append((rel,node.lineno))
        elif isinstance(node,ast.ExceptHandler):
            if node.type is None: bare_excepts.append((rel,node.lineno))
            elif ast.unparse(node.type) in {'Exception','BaseException'}: broad_excepts.append((rel,node.lineno,ast.unparse(node.type)))
        elif isinstance(node,ast.Constant) and isinstance(node.value,str) and re.match(r'^\s*(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER)\b',node.value,re.I|re.S):
            sql_literals.append((rel,node.lineno,node.value[:100].replace('\n',' ')))
    # imports (absolute and relative normalized to package path where possible)
    pkg_root=p.relative_to(ROOT).parts[0]
    pkg_path='.'.join(p.relative_to(ROOT).with_suffix('').parts)
    for node in ast.walk(tree):
        mods=[]
        if isinstance(node,ast.Import): mods=[a.name for a in node.names]
        elif isinstance(node,ast.ImportFrom):
            if node.level:
                base=pkg_path.split('.')[:-1][:max(0,len(pkg_path.split('.'))-node.level)]
                mod='.'.join(base+([node.module] if node.module else []))
            else: mod=node.module or ''
            mods=[mod]
        for m in mods:
            first=m.split('.')[0]
            if first in ('dds_core','dds_web'): imports[rel].add(m)
    first=text.splitlines()[0] if text.splitlines() else ''
    if first.startswith('"""Compatibility wrapper'): wrappers.append(rel)

# violations ignoring import-linter allowlists
viol=defaultdict(list)
for src,mods in imports.items():
    layer=src.split('/')[0]
    for m in mods:
        parts=m.split('.')
        if layer=='dds_core' and parts[:2]==['dds_core','domain'] and len(parts)>2:
            # domain importing other dds_core packages
            if parts[2] in ('application','infrastructure','subprocess_tasks'): viol['domain_upward'].append((src,m))
        if layer=='dds_core' and parts[:2]==['dds_core','application'] and len(parts)>2:
            if parts[2] in ('infrastructure','subprocess_tasks'): viol['application_to_infrastructure'].append((src,m))
        if layer=='dds_web' and parts[:2]==['dds_core','infrastructure']:
            viol['web_to_infrastructure'].append((src,m))
        if layer=='dds_web' and parts[:2]==['dds_core','domain']:
            pass
# sizes
sizes=sorted(((len(p.read_text(encoding='utf-8').splitlines()),LABEL[p]) for p in ALL), reverse=True)
func_sizes=sorted(((f['end']-f['line']+1,f['file'],f['line'],f['name']) for f in funcs), reverse=True)
class_sizes=sorted(((c['end']-c['line']+1,c['file'],c['line'],c['name']) for c in classes), reverse=True)

def table(items,n=30): return items[:n]
out={
 'files':len(ALL), 'lines':sum(s for s,_ in sizes),
 'classes':len(classes),'protocols':len(protocols),'dataclasses':len(dataclasses),
 'functions':len(funcs),'async_functions':len(async_funcs),
 'any_refs':len(any_refs),'getattr_calls':len(getattrs),'type_ignores':len(type_ignores),
 'bare_excepts':len(bare_excepts),'broad_excepts':len(broad_excepts),
 'todos':len(todos),'prints_outside_tools':len(prints),'sql_literals':len(sql_literals),
 'wrappers':wrappers,
 'protocols_outside_domain':[p for p in protocols if not p['file'].startswith('dds_core/domain/')],
 'largest_files':table(sizes),
 'largest_functions':table(func_sizes),
 'largest_classes':table(class_sizes),
 'any_by_file':Counter(f for f,_ in any_refs).most_common(20),
 'getattr_by_file':Counter(f for f,_ in getattrs).most_common(20),
 'broad_except_by_file':Counter(f for f,_,_ in broad_excepts).most_common(20),
 'violations':{k:v for k,v in viol.items()},
 'todos_sample':todos[:30], 'type_ignores':type_ignores,
}
Path(__file__).with_name('inventory.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps({k:out[k] for k in ['files','lines','classes','protocols','dataclasses','functions','async_functions','any_refs','getattr_calls','type_ignores','bare_excepts','broad_excepts','todos','prints_outside_tools','sql_literals']},ensure_ascii=False,indent=2))
print('wrappers',len(wrappers)); print('protocols_outside_domain',len(out['protocols_outside_domain']))
print('violations',{k:len(v) for k,v in viol.items()})
print('top files'); print('\n'.join(f'{n:5d} {f}' for n,f in table(sizes,15)))
print('top funcs'); print('\n'.join(f'{n:4d} {f}:{ln} {name}' for n,f,ln,name in table(func_sizes,15)))
print('protocols outside domain'); print('\n'.join(f"{p['file']}:{p['line']} {p['name']}" for p in out['protocols_outside_domain']))

#!/usr/bin/env python3
"""Reads and checks recipes, as RECIPES.md defines them. Needs only Python 3.9 or later. compile.py uses this too.

  recipe.py check RECIPE.json... [--library FOLDER] [--make TARGET]    say what's wrong with a recipe
  recipe.py show RECIPE.json                           print it with every repeat written out
  recipe.py files RECIPE.json [--library FOLDER] [--make TARGET] [--strict]
      list what each version needs, with sizes and checksums. Needs Blender. --strict is for publishing: it stops
      if anything isn't exactly what a tagged release holds

FOLDER holds the repositories side by side. Without it, it's the folder above the recipe's own.
TARGET is adjustable, or a version and level such as "Dorm desk:Standard". Without it, it's all of them.
"""
import ast, json, keyword, math, os, re, sys
from collections import Counter
from pathlib import Path

LEVELS = ('Hero', 'Standard', 'Background')
MOST = 50000   # pieces in one recipe

class Wrong(Exception): pass

# ---- formulas. Text that starts with = is worked out here, never run as code
def power(a, b): return math.pow(a, b)
CALLS = {k: getattr(math, k) for k in ('sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'atan2', 'sqrt', 'floor', 'ceil', 'radians', 'degrees')} | {'pow': power, 'abs': abs, 'min': min, 'max': max}
SUMS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}
TESTS = {ast.Lt: lambda a, b: a < b, ast.Gt: lambda a, b: a > b, ast.LtE: lambda a, b: a <= b, ast.GtE: lambda a, b: a >= b, ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}

def is_formula(v): return isinstance(v, str) and v.startswith('=')

def names_in(text): return {n.id for n in ast.walk(ast.parse(text, mode='eval')) if isinstance(n, ast.Name)} - set(CALLS)

def work_out(text, known):
    def go(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool): return n.value
        if isinstance(n, ast.Name) and n.id in known: return known[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in SUMS: return SUMS[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)): return -go(n.operand) if isinstance(n.op, ast.USub) else go(n.operand)
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in TESTS: return int(TESTS[type(n.ops[0])](go(n.left), go(n.comparators[0])))
        if isinstance(n, ast.IfExp): return go(n.body) if go(n.test) else go(n.orelse)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in CALLS and not n.keywords: return CALLS[n.func.id](*map(go, n.args))
        raise Wrong(f'"{text}" uses {ast.unparse(n)}, which formulas do not know')
    try: return go(ast.parse(text, mode='eval').body)
    except (SyntaxError, RecursionError): raise Wrong(f'"{text}" is not a formula')
    except (ArithmeticError, ValueError, TypeError) as e: raise Wrong(f'"{text}" cannot be worked out: {e}')

# ---- repeats
def fill(v, known):   # works out the text in braces
    if isinstance(v, dict): return {fill(k, known): fill(x, known) for k, x in v.items()}
    if isinstance(v, list): return [fill(x, known) for x in v]
    if not isinstance(v, str) or '{' not in v: return v
    value = lambda text: known[text] if text in known else work_out(text, known)
    whole = re.fullmatch(r'\{([^{}]+)\}', v)
    return value(whole[1]) if whole else re.sub(r'\{([^{}]+)\}', lambda m: str(value(m[1])), v)

def rows(how, at):
    if ('count' in how) == ('rows' in how) or ('each' in how) != ('rows' in how): raise Wrong(f'{at}: a repeat needs either count, or each with rows')
    if 'count' in how: return [{'n': i + 1} for i in range(min(how['count'], MOST + 1))]
    if any(len(r) != len(how['each']) for r in how['rows']): raise Wrong(f'{at}: every row needs {len(how["each"])} values')
    return [{**dict(zip(how['each'], r)), 'n': i + 1} for i, r in enumerate(how['rows'])]

def expand(recipe):
    """The same recipe with every repeat written out."""
    r = {k: v for k, v in recipe.items()}
    for part in ('places', 'assemblies', 'pieces'):
        if part not in r: continue
        out = []
        for e in r[part]:
            if 'repeat' in e: out += [fill({k: v for k, v in e.items() if k != 'repeat'}, known) for known in rows(e['repeat'], e['name'])]
            else: out.append(e)
            if len(out) > MOST: raise Wrong(f'more than {MOST} {part}')
        r[part] = out
    if 'worked_out' in r:
        done = {}
        for k, v in r['worked_out'].items():
            for name, value in [(fill(k, known), fill(v['value'], known)) for known in rows(v['repeat'], k)] if isinstance(v, dict) else [(k, v)]:
                if name in done: raise Wrong(f'worked_out has {name} twice')
                done[name] = value
        r['worked_out'] = done
    return r

# ---- checking
def once(pairs):
    out = {}
    for k, v in pairs:
        if k in out: raise ValueError(f'{k} appears twice')
        out[k] = v
    return out

def read(path):
    try: return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=once)
    except FileNotFoundError: raise Wrong(f'there is no {path}')
    except ValueError as e: raise Wrong(f'{Path(path).name} is not valid JSON: {e}')

def inside(where): return not (where.startswith(('/', '\\')) or '..' in re.split(r'[/\\]', where) or ':' in where)

def child(where, library, beside):   # the recipe of an assembly used inside another
    for f in (Path(library) / (where + '.json'), Path(beside) / (where.rsplit('/', 1)[-1] + '.json')):
        if f.is_file(): return f

def faults(recipe, library=None, beside=None, chosen=None):
    """Everything wrong with a recipe that can be seen without Blender. `chosen` limits the check for missing material files to those versions, as `targets` lists them."""
    from asset_tool import problems
    schema = json.loads((Path(__file__).resolve().parent / 'recipe.schema.json').read_text(encoding='utf-8')); out = []
    if not isinstance(recipe, dict): return ['a recipe should be an object']
    for e in [e for k in ('places', 'assemblies', 'pieces') if isinstance(recipe.get(k), list) for e in recipe[k]] + list(recipe['worked_out'].values() if isinstance(recipe.get('worked_out'), dict) else []):
        if isinstance(e, dict) and 'repeat' in e: out += problems(e['repeat'], schema['$defs']['repeat'], f'{e.get("name", "worked_out")}: repeat', schema['$defs'])
    if out: return out
    try: r = expand(recipe)
    except Wrong as e: return [str(e)]
    except (KeyError, TypeError, AttributeError) as e: return problems(recipe, schema, 'recipe') or [f'a repeat is not in the right form: {e!r}']
    out = problems(r, schema, 'recipe')   # after the repeats are written out, because braces can stand for numbers
    if out: return out
    bad = out.append; controls = r.get('controls', []); known = {}; low = {}; high = {}
    for n in [r['name'], *(q['name'] for q in r.get('ready_made', []))]:
        if n.startswith('.') or re.search(r'[/\\:*?"<>|\x00-\x1f]', n): bad(f'{n!r} cannot be used as a file name')
    for what, names in (('control', [c['name'] for c in controls]), ('short name', [c['as'] for c in controls] + list(r.get('read', {})) + list(r.get('worked_out', {}))), ('place', [p['name'] for p in r.get('places', [])]), ('piece or assembly', [p['name'] for p in r.get('pieces', []) + r.get('assemblies', [])]), ('collection', [c['name'] for c in r.get('collections', [])]), ('ready-made version', [q['name'] for q in r.get('ready_made', [])])):
        for n in sorted(n for n, c in Counter(names).items() if c > 1): bad(f'two things use the {what} {n}')
    for c in controls:
        if not c['min'] <= c['default'] <= c['max']: bad(f'{c["name"]} starts outside its limits')
        if c['name'] == 'Shown': bad('Shown is added to every assembly, so a control cannot use that name')
        known[c['as']], low[c['as']], high[c['as']] = c['default'], c['min'], c['max']
    for n in [c['as'] for c in controls] + list(r.get('read', {})) + list(r.get('worked_out', {})):
        if not n.isidentifier() or keyword.iskeyword(n) or n in CALLS or n in ('VIS', 'frame', 'pi', 'e', 'self', 'depsgraph') : bad(f'{n} cannot be used as a short name')
    for k in r.get('read', {}): known[k] = low[k] = high[k] = 1.   # stored in the part's file, so not known here
    used = set()
    def value(v, at):
        if not is_formula(v): return
        try: used.update(names_in(v[1:])); work_out(v[1:], known)
        except SyntaxError: bad(f'{at}: "{v}" is not a formula'); return
        except Wrong as e: bad(f'{at}: {e}'); return
        if len(v) > 256: bad(f'{at}: the formula is longer than the 255 characters Blender allows. Move some of it to worked_out')
        for ends, word in ((low, 'smallest'), (high, 'largest')):
            try: work_out(v[1:], ends)
            except Wrong as e: bad(f'{at}, with every control at its {word}: {e}')
    for k, v in r.get('worked_out', {}).items():
        value(v, k)
        for ends in (known, low, high):
            try: ends[k] = work_out(v[1:], ends) if is_formula(v) else v
            except Wrong: ends[k] = 0
    places, pieces, cols = ({p['name']: p for p in r.get(k, [])} for k in ('places', 'pieces', 'collections')); curves = r.get('curves', {})
    parts, mats = r.get('parts', {}), r.get('materials', {}); seen_parts, seen_mats = set(), set()
    def file(where, at):
        if not inside(where): bad(f'{at}: {where} is outside the library')
        elif library and not (Path(library) / (where + '.blend')).is_file(): bad(f'{at}: there is no {where}.blend')
    for k, v in mats.items():
        if not inside(v): bad(f'{k}: {v} is outside the library')
    if library and all(map(inside, mats.values())):
        for n, level, swap in targets(r) if chosen is None else chosen:
            for m in sorted(used_materials(r, swap) & set(mats)):
                if not material_file(library, mats[m], level).is_file(): bad(f'{n}: there is no {mats[m]}{PICTURES[level]}.blend' + (f' or {mats[m]}.blend' if PICTURES[level] else ''))
    for k, v in [*parts.items(), *((k, v['from']) for k, v in r.get('read', {}).items())]: file(v, k)
    def material(n, at):
        if n in mats: seen_mats.add(n)
        else: bad(f'{at}: {n} is not in materials')
    def settings(s, at):
        for k, v in s.items():
            if isinstance(v, dict):
                (kind, n), = v.items()
                if kind == 'material': material(n, at)
                elif kind != 'assembly' and n not in {'piece': pieces, 'collection': cols, 'curve': curves}[kind]: bad(f'{at}, {k}: there is no {kind} called {n}')
            else: value(v, f'{at}, {k}')
    def spot(p):
        at = p['name']; [value(v, f'{at}, {k}') for k in ('at', 'turn', 'scale') for v in p.get(k, [])]; value(p.get('show'), f'{at}, show')
        if 'turn' in p and ('x' in p or 'y' in p): bad(f'{at} has both turn and x or y')
        if 'on' in p and p['on'] not in places: bad(f'{at}: there is no place called {p["on"]}')
    def line(c, at):
        n = {len(q) if isinstance(q[0], list) else 0 for q in c['points']}
        if len(n) != 1 or n & {1, 2}: bad(f'{at}: every point of a line needs the same form, a place or a place and two handles')
        if c.get('smooth') and n != {0}: bad(f'{at}: a smooth line has places only, because handles already round it')
        if c.get('smooth') and len(c['points']) < 4: bad(f'{at}: a smooth line needs at least 4 points')
        for q in c['points']: [value(v, at) for w in (q if isinstance(q[0], list) else [q]) for v in (w if isinstance(w, list) else [w])]
    before = set()
    for p in r.get('places', []):
        spot(p)
        if 'on' in p and p['on'] in places and p['on'] not in before: bad(f'{p["name"]} hangs on {p["on"]}, which has to come first')
        before.add(p['name'])
    for n, c in curves.items(): file(c['from'], n) if 'from' in c else line(c, n)
    for p in r.get('pieces', []):
        at = p['name']; spot(p)
        if p['part'] in parts: seen_parts.add(p['part'])
        else: bad(f'{at}: {p["part"]} is not in parts')
        if 'collection' in p and p['collection'] not in cols: bad(f'{at}: there is no collection called {p["collection"]}')
        if sum(k in p for k in ('mesh', 'path', 'start')) > 1: bad(f'{at} starts from more than one thing. Use only one of mesh, path and start')
        if 'start' in p and ('splits' in p or p.get('cutter') or any('cut' in q for q in p.get('then', []))): bad(f'{at} is hair, which cannot be cut or split')
        if 'mesh' in p: file(p['mesh']['from'], at)
        if 'path' in p: line(p['path'], at)
        settings(p.get('settings', {}), at); [value(v, f'{at}, {k}') for k, v in p.get('properties', {}).items()]
        for k, m in p.get('materials', {}).items():
            if isinstance(m, dict): value(m['choose'], f'{at}, {k}'); [material(n, at) for n in m['from']]
            else: material(m, at)
        for q in p.get('then', []):
            if 'cut' in q:
                if not pieces.get(q['cut'], {}).get('cutter'): bad(f'{at}: {q["cut"]} is not a piece marked as a cutter')
            else:
                settings(q.get('settings', {}), at)
                if q['part'] in parts: seen_parts.add(q['part'])
                else: bad(f'{at}: {q["part"]} is not in parts')
            value(q.get('show'), at)
        if 'splits' in p and p['splits']['on'] not in places: bad(f'{at}: there is no place called {p["splits"]["on"]}')
    for p in r.get('assemblies', []):
        spot(p); settings(p.get('settings', {}), p['name'])
        if not inside(p['from']): bad(f'{p["name"]}: {p["from"]} is outside the library'); continue
        f = child(p['from'], library, beside) if library else None
        if library and not f: bad(f'{p["name"]}: there is no recipe for {p["from"]}'); continue
        if f:
            theirs = {c['name']: c for c in read(f).get('controls', [])}; [bad(f'{p["name"]} sets {k}, which {p["from"]} does not have') for k in p.get('settings', {}) if k not in theirs]
    for q in r.get('ready_made', []):
        mine = {c['name']: c for c in controls}
        for k, v in q.get('settings', {}).items():
            if k not in mine: bad(f'{q["name"]} sets {k}, which is not a control')
            elif not mine[k]['min'] <= v <= mine[k]['max']: bad(f'{q["name"]}: {k} is outside its limits')
        for a, b in q.get('swap_materials', {}).items(): material(a, q['name']); material(b, q['name'])
    for n in sorted(set(parts) - seen_parts): bad(f'the part {n} is never used')
    for n in sorted(set(mats) - seen_mats): bad(f'the material {n} is never used')
    for c in controls:
        if c['as'] not in used and c['name'] != 'Detail': bad(f'the control {c["name"]} does nothing')
    return list(dict.fromkeys(out))

def load(path, library=None, chosen=None):
    """A checked recipe with every repeat written out. Stops if anything is wrong with it."""
    r = read(path); bad = faults(r, library, Path(path).resolve().parent, chosen)
    if bad: raise Wrong('\n'.join(f'{Path(path).name}: {b}' for b in bad[:20]) + (f'\n... and {len(bad) - 20} more' if len(bad) > 20 else ''))
    return expand(r)

# ---- what each version needs
PICTURES = {None: '', 'Hero': '', 'Standard': ' - 4K', 'Background': ' - 1K'}   # the size of pictures each level's materials use. None is the adjustable file

def material_file(library, where, level):
    """The one place that decides which file a material comes from. Checking, listing and building all use it."""
    small = Path(library) / (where + PICTURES[level] + '.blend'); return small if small.is_file() else Path(library) / (where + '.blend')

def used_materials(r, swap=None):
    """The materials a version really uses, after its swaps."""
    out = set()
    for p in r.get('pieces', []):
        for m in p.get('materials', {}).values(): out |= set(m['from']) if isinstance(m, dict) else {m}
        for s in [p.get('settings', {}), *(q.get('settings', {}) for q in p.get('then', []))]: out |= {v['material'] for v in s.values() if isinstance(v, dict) and 'material' in v}
    return {(swap or {}).get(m, m) for m in out}

def targets(r):
    """Every version a recipe makes: its name, level and swapped materials."""
    return [('adjustable', None, {})] + [(f'{q["name"]}:{l}', l, q.get('swap_materials', {})) for q in r.get('ready_made', []) for l in q.get('levels', LEVELS)]

def pick(r, only):
    got = [t for t in targets(r) if not only or t[0] in only]; lost = set(only or ()) - {t[0] for t in got}
    if lost: raise Wrong(f'there is no version called {sorted(lost)[0]}')
    return got

def family(path, library, only=None):   # this recipe and every one inside it, the innermost first
    out, order = {}, []; library = Path(library).resolve(); first = read(path); chosen = pick(first, only)
    def go(p, name, chain):
        p = Path(p).resolve()
        if p in chain: raise Wrong(f'{name} is inside itself')
        if p in out: return
        r = load(p, library, [(n, l, s if p == Path(path).resolve() else {}) for n, l, s in chosen]); [go(child(a['from'], library, p.parent), a['from'] + '.json', (*chain, p)) for a in r.get('assemblies', [])]; out[p] = r; order.append((name, p))
    root = Path(path).resolve(); go(root, root.relative_to(library).as_posix() if root.is_relative_to(library) else root.name, ()); return [(n, p, out[p]) for n, p in order]

def files(path, library, only=None, strict=False):
    """For each version: the files it needs, with releases, sizes and checksums. `strict` is for publishing: everything has to be exactly what a tagged release holds."""
    import subprocess, tempfile
    from asset_tool import SCAN, blender, digest, git, release_list
    library = Path(library).resolve(); all_ = family(path, library, only); chosen = pick(all_[-1][2], only); seen, known, repos = {}, {}, {}
    def needs(level, swap):
        w = set()
        for _, _, r in all_:
            w |= {library / (x + '.blend') for x in {*r.get('parts', {}).values(), *(c['from'] for c in r.get('curves', {}).values() if 'from' in c), *(p['mesh']['from'] for p in r.get('pieces', []) if 'mesh' in p), *(v['from'] for v in r.get('read', {}).values())}}
            w |= {material_file(library, r['materials'][m], level) for m in used_materials(r, swap) if m in r.get('materials', {})}
        return sorted(map(str, w))
    first = {n: needs(l, s) for n, l, s in chosen}; todo = sorted({f for w in first.values() for f in w})
    if todo:   # everything each file links to, however deep
        if not blender(): raise Wrong('Blender was not found. Set BLENDER to the program.')
        with tempfile.TemporaryDirectory() as d:
            s, o = Path(d) / 'scan.py', Path(d) / 'out.json'; s.write_text(SCAN); done = subprocess.run([blender(), '-b', '--factory-startup', '--python-exit-code', '1', '-P', str(s), '--', str(o), *todo], capture_output=True, text=True)
            if done.returncode or not o.exists(): raise Wrong('Blender could not read the files: ' + done.stdout[-300:] + done.stderr[-300:])
            seen = json.loads(o.read_text())
        for f in todo:
            if seen.get(f) is None: raise Wrong(f'{f} could not be opened, so what it needs is not known')
    def repo(name):   # its release, and the commit that release is pinned to
        if name not in repos:
            a = library / name / 'asset.json'; d = json.loads(a.read_text(encoding='utf-8')) if a.is_file() else {}; v = d.get('version'); got = git(library / name, 'rev-parse', '--verify', '--quiet', f'v{v}^{{commit}}').stdout.strip() if v else ''
            repos[name] = {'release': v, 'commit': got or None, 'big': release_list(library / name, got) if got else {}}   # the list in the tagged commit, never the one on the drive
        return repos[name]
    def about(p, name=None):
        name = name or p.relative_to(library).as_posix()
        if name not in known:
            here, _, rest = name.partition('/'); r = repo(here); known[name] = e = {'file': name, 'release': r['release'], 'size': p.stat().st_size, 'sha256': digest(p)}
            if strict:
                if not r['commit']: raise Wrong(f'{name}: {here} has no tagged release, so it cannot be pinned')
                if rest in r['big']: same = (r['big'][rest].get('size'), r['big'][rest].get('sha256')) == (e['size'], e['sha256'])
                else: a, b = git(library / here, 'rev-parse', '--verify', '--quiet', f'{r["commit"]}:{rest}').stdout.strip(), git(library / here, 'hash-object', '--', str(p)).stdout.strip(); same = bool(a) and a == b
                if not same: raise Wrong(f'{name} is not what release {r["release"]} holds')
        return known[name]
    out = []
    for name, level, swap in chosen:
        w = {Path(x) for f in first[name] for x in [f, *seen[f]]}; lost = sorted(str(x) for x in w if not x.is_file())
        if lost: raise Wrong(f'{name} needs {lost[0]}, which is missing')
        got = sorted((about(x) for x in w), key=lambda e: e['file']); mine = [about(p, n) for n, p, _ in all_]
        out.append({'target': name, 'build_first': [n for n, _, _ in all_[:-1]] if level is None else [], 'size': sum(e['size'] for e in got + mine), 'recipes': mine, 'files': got})
    return {'targets': out, 'repositories': {n: {'release': r['release'], 'commit': r['commit']} for n, r in sorted(repos.items())}}

def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ('check', 'show', 'files'): sys.exit(__doc__)
    args = sys.argv[2:]; library = None
    if '--library' in args: i = args.index('--library'); library = args[i + 1]; del args[i:i + 2]
    only = []; strict = '--strict' in args; args = [a for a in args if a != '--strict']
    while '--make' in args: i = args.index('--make'); only.append(args[i + 1]); del args[i:i + 2]
    worst = 0
    for a in args:
        try:
            if sys.argv[1] == 'show': print(json.dumps(expand(read(a)), indent=1, ensure_ascii=False)); continue
            where = library or Path(a).resolve().parent.parent
            if sys.argv[1] == 'files': print(json.dumps(files(a, where, only, strict), indent=1, ensure_ascii=False)); continue
            r = read(a); bad = faults(r, where, Path(a).resolve().parent, pick(r, only) if only else None)
        except Wrong as e: bad = [str(e)]
        [print(f'- {Path(a).name}: {b}') for b in bad]; worst |= bool(bad)
        if not bad: print(f'ok {Path(a).name}')
    return worst

if __name__ == '__main__': sys.exit(main())

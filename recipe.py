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

def is_sized(q): return isinstance(q, dict) and isinstance(q.get('pose'), str)   # a pose for something of a size, such as a grip. Not angles for a bone called pose
def listed(v): return v if isinstance(v, list) else [v]
def is_reach(q): return is_sized(q) and 'reach' in q   # a pose that goes as far along a set as it takes to get something to a height
def meets(p): return isinstance(p.get('on'), dict) and 'by' in p['on'] or any(is_reach(q) for v in p.get('pose', {}).values() for q in v)   # has to be worked out beside what it's put with
def holds(r):   # whether it uses anything that came with 1.11.0
    poses = [q for p in [*r.get('assemblies', []), *r.get('ready_made', [])] for v in p.get('pose', {}).values() for q in v]
    return any('follows' in p for p in r.get('places', [])) or any('sizes' in g for g in r.get('rigs', [])) or any(isinstance(p.get('on'), dict) for p in [*r.get('pieces', []), *r.get('assemblies', [])]) or any(isinstance(q, dict) for q in poses)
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
    if 'rigs' in r:   # its lists can have repeats of their own, such as one for each side
        r['rigs'] = [{**g, **{k: [x for e in g[k] for x in ([fill({a: b for a, b in e.items() if a != 'repeat'}, known) for known in rows(e['repeat'], f'{g["name"]}, {k}')] if 'repeat' in e else [e])] for k in ('turns_with', 'limits') if k in g}} for g in r['rigs']]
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

# ---- one recipe that builds on another
KEYED = ('uses', 'parts', 'materials', 'curves', 'read', 'worked_out')   # go together by key
NAMED = ('controls', 'collections', 'places', 'assemblies', 'pieces', 'rigs', 'wears')   # go together by name

def altered(old, new, at):
    """An entry with some of its fields changed. `settings` and other groups change one value at a time, null takes something away, and then_add puts steps on the end."""
    out = dict(old)
    for k, v in new.items():
        if k == 'then_add': out['then'] = [*out.get('then', []), *v]
        elif k == 'name': raise Wrong(f'{at}: a change cannot give it another name')
        elif v is None:
            if k not in out: raise Wrong(f'{at}: there is no {k} to take away')
            del out[k]
        elif k in ('settings', 'properties', 'materials') and isinstance(v, dict) and isinstance(out.get(k), dict):
            lost = [n for n, x in v.items() if x is None and n not in out[k]]
            if lost: raise Wrong(f'{at}, {k}: there is no {lost[0]} to take away')
            out[k] = {n: x for n, x in {**out[k], **v}.items() if x is not None}
        else: out[k] = v
    return out

def bases(path, library):
    """The recipes this one builds on, the nearest first."""
    out, at = [], Path(path).resolve(); r = read(at)
    while 'extends' in r:
        if library is None: raise Wrong(f'{at.name} builds on {r["extends"]}, so it needs the library')
        if not isinstance(r['extends'], str) or not inside(r['extends']): raise Wrong(f'{at.name}: extends should be repository/Recipe, without .json')
        up = Path(library).resolve() / (r['extends'] + '.json')   # not resolved any further, because its place in the library is its name
        if up.resolve() in [x.resolve() for x in (*out, Path(path))]: raise Wrong(f'{at.name} builds on itself')
        out.append(up); at = up; r = read(at)
    return out

# ---- clothes: a short list of what someone wears, written out as pieces
def garment_file(e, library, at):
    """The file that says how one thing is put on."""
    if not isinstance(e, dict) or not isinstance(e.get('from'), str) or '/' not in e['from'] or not inside(e['from']): raise Wrong(f'{at}: from should be repository/Garment, without .garment.json')
    if library is None: raise Wrong(f'{at} needs the library')
    return Path(library).resolve() / (e['from'] + '.garment.json')

def garments(path, library):
    """Every garment file that a recipe needs, with what it builds on counted in and what it takes off left out."""
    return list(dict.fromkeys(garment_file(e, library, e['name']) for e in merged(path, library)[0].get('wears', [])))

def dressed(r, me, library, said=(), own=None):
    """Turns `wears` into ordinary pieces. Each garment's own file says how it's worn, and the person's recipe says, in `wearer`, which of its pieces clothes go by. Done once, after everything a recipe builds on is put together. `said` are the controls that an outfit has set itself."""
    from asset_tool import problems
    schema = json.loads((Path(__file__).resolve().parent / 'recipe.schema.json').read_text(encoding='utf-8')); wears = r['wears']; w = r.get('wearer'); bad = problems(wears, schema['properties']['wears'], f'{me}: wears', schema['$defs'])
    if bad: raise Wrong(bad[0])
    if not isinstance(w, dict) or not {'body', 'unbent'} <= set(w): raise Wrong(f'{me}: nothing it builds on has a wearer, so nothing says how to dress it')
    r = json.loads(json.dumps(r)); pieces = {q['name']: q for q in r.get('pieces', [])}; whose = {**dict.fromkeys(pieces, 'the one who wears it'), 'skin': 'the one who wears it'}; controls = {c['name']: c for c in r.get('controls', [])}; below, cover, makes, sources, tables = None, [], {}, {}, {k: r.setdefault(k, {}) for k in ('uses', 'parts', 'materials')}
    if w['body'] not in pieces: raise Wrong(f'{me}: wearer says its body is {w["body"]}, which is not a piece')
    if 'skin' in pieces: raise Wrong(f'{me}: there is already a piece called skin, which is what the part of the body that shows is called')
    def share(k, name, where, at):   # things that several garments may bring, as long as they mean the same by it
        if tables[k].setdefault(name, where) != where: raise Wrong(f'{at}: {name} is {source(where)[0]} here, but {source(tables[k][name])[0]} elsewhere in {me}')
    for e in wears:
        at = f'{me}, {e["name"]}'; f = garment_file(e, library, at); g = read(f); bad = problems(g, schema['$defs']['garment'], e['from'], schema['$defs']); home = e['from'].split('/')[0]
        if bad: raise Wrong(bad[0])
        for where in [*g.get('parts', {}).values(), *(m['from'] for m in g.get('materials', {}).values()), *(q['mesh'].get('from') for q in g['pieces'] if isinstance(q.get('mesh'), dict))]:
            if not isinstance(where, str) or not inside(where): raise Wrong(f'{at}: {e["from"]} takes something from {where!r}, which should be repository/File')
        if 'uses' in r and home != own and home not in tables['uses']: raise Wrong(f'{at}: {home} is not in uses, so nothing says where it comes from')
        given = {**g.get('settings', {}), **e.get('settings', {})}; cloth = {n: m['name'] for n, m in g.get('materials', {}).items()}
        for k, mine in (('settings', g.get('settings', {})), ('materials', cloth)):
            lost = [n for n in e.get(k, {}) if n not in mine]
            if lost: raise Wrong(f'{at}: {e["from"]} has no {lost[0]} in {k}. It has {", ".join(mine) or "none"}')
        for n, m in g.get('materials', {}).items():
            if n not in e.get('materials', {}): share('materials', m['name'], m['from'], at); continue
            cloth[n] = e['materials'][n]
            if cloth[n] not in tables['materials']: raise Wrong(f'{at}: {cloth[n]} is not in materials')
        gone = object()
        def put(v):   # fills in who wears it, what's under it, and what was chosen
            if isinstance(v, str): return v.replace('{name}', e['name'])
            if isinstance(v, list): return [x for x in map(put, v) if x is not gone]
            if not isinstance(v, dict): return v
            if len(v) == 1:
                (k, n), = v.items()
                if k == 'below': return {'piece': below} if below else gone
                for what, table in (('wearer', w), ('slot', cloth), ('setting', given)):
                    if k != what: continue
                    if n not in table: raise Wrong(f'{at}: {e["from"]} asks for the {what} {n}, which there is none of')
                    return {'piece': table[n]} if k == 'wearer' else {'material': table[n]} if k == 'slot' else table[n]
            return {k: x for k, x in ((k, put(x)) for k, x in v.items()) if x is not gone}
        for n, where in g.get('parts', {}).items(): share('parts', n, where, at)
        for n, ref in g.get('uses', {}).items():
            had, who = sources.setdefault(n, (ref, at))
            if had != ref: raise Wrong(f'{at}: {n} means {source(ref)[0]} here, but {source(had)[0]} in {who}. A build can hold only one of them')
        for q in put(g['pieces']):
            if q['name'] in whose: raise Wrong(f'{at}: it has a piece called {q["name"]}, and so has {whose[q["name"]]}')
            pieces[q['name']] = q; whose[q['name']] = e['name']
        for c in g.get('controls', []):
            if {k: v for k, v in controls.setdefault(c['name'], c).items() if k != 'default'} != {k: v for k, v in c.items() if k != 'default'}: raise Wrong(f'{at}: its control {c["name"]} is not the same as the one already there')
        for n, v in g.get('wearer', {}).items():   # such as how thick the sole is that they stand on. The most that anything asks for
            if n not in controls: raise Wrong(f'{at}: {me} has no control called {n}')
            makes[n] = max(v, makes.get(n, controls[n]['default']))
        cover += put(g.get('covers', [])); below = put(g['outside']) if 'outside' in g else below
        if below and below not in pieces: raise Wrong(f'{at}: {e["from"]} says its outside is {below}, which is not a piece')
    # what's seen is a copy with the covered parts taken away. Everything else goes by the whole body, or each would wait for the other
    body = pieces[w['body']]; pieces['skin'] = {**body, 'name': 'skin', 'then': [*body.get('then', []), *cover]}; pieces[w['body']] = {**{k: v for k, v in body.items() if k != 'open'}, 'helper': True}
    r['pieces'] = list(pieces.values()); r['controls'] = [{**c, 'default': makes[n]} if n in makes and n not in said else c for n, c in controls.items()]; need = folders(r)
    for n, (ref, at) in sources.items():
        if n in need and 'uses' in r and n != own: share('uses', n, ref, at)
    for k in tables:
        if not r[k]: del r[k]
    return r

def joined(base, r, me, on, later=()):
    """One recipe put on top of another. The same entry twice in uses, parts or materials is fine, because what's underneath may come to need something that the one on top already lists."""
    change, copy, without = (r.get(k, {}) for k in ('change', 'copy', 'without')); out = {k: v for k, v in r.items() if k not in (*KEYED, *NAMED, 'change', 'copy', 'without')}
    for what, given in (('change', change), ('without', without)):
        odd = set(given) - {*KEYED, *NAMED}
        if odd: raise Wrong(f'{me}: {what} cannot have {sorted(odd)[0]}')
    for k in (*KEYED, *NAMED):
        old = base.get(k, {}); old = dict(old) if k in KEYED else {e['name']: e for e in old}; mine = r.get(k, {}); mine = list(mine.items()) if k in KEYED else [(e['name'], e) for e in mine]
        for what, given in (('change', change), ('without', without)):
            lost = [n for n in given.get(k, ()) if n not in old]
            if lost: raise Wrong(f'{me}: {what} has {lost[0]}, but {on} has nothing called that in {k}')
        both = set(change.get(k, ())) & set(without.get(k, ()))
        if both: raise Wrong(f'{me}: {sorted(both)[0]} is in both change and without')
        if k == 'pieces':
            made = []
            for n, how in copy.items():
                if how.get('of') not in old: raise Wrong(f'{me}: copy {n} is of {how.get("of")}, but {on} has no piece called that')
                made.append((n, {**altered(old[how['of']], {a: b for a, b in how.items() if a != 'of'}, f'{me}, copy {n}'), 'name': n}))
            mine = made + mine
        new = {n: (altered(e, change[k][n], f'{me}, change {n}') if k in NAMED else change[k][n]) if n in change.get(k, ()) else e for n, e in old.items() if n not in without.get(k, ())}
        for n, e in mine:
            if n in new and not (k in ('uses', 'parts', 'materials') and new[n] == e): raise Wrong(f'{me}: {n} is already in {k} of {on}. Put what is different under change')
            new[n] = e
        if new: out[k] = new if k in KEYED else list(new.values())
    if 'wearer' in base: out.setdefault('wearer', base['wearer'])
    if without.get('wears'):   # what's taken off takes along where it came from
        left = folders(out)
        for e in base.get('wears', []):
            n = e['from'].split('/')[0]
            if e['name'] in without['wears'] and n not in left: out.get('uses', {}).pop(n, None)
            for m in e.get('materials', {}).values() if e['name'] in without['wears'] else ():   # and a cloth that nothing else has
                if json.dumps(m) not in json.dumps([out.get('pieces'), out.get('wears'), [x[0] for x in later]]): out.get('materials', {}).pop(m, None)
    if 'extends' in base and 'extends' in r:   # where the base's own base is from is the base's business, unless something else is from there too
        far = base['extends'].split('/')[0]
        if far not in r.get('uses', {}) and far not in folders(out): out.get('uses', {}).pop(far, None)
    return out

def merged(path, library):
    """A recipe with everything it builds on put in, but not dressed yet. Also the changes to things that only clothes bring, for afterwards, and the controls that an outfit has set itself."""
    r = read(path); me = Path(path).name
    if 'extends' not in r:
        for k in ('change', 'copy', 'without', 'wears'):
            if k in r: raise Wrong(f'{me}: {k} only means something with extends')
        return r, [], set()
    if 'wears' in r:
        from asset_tool import problems
        schema = json.loads((Path(__file__).resolve().parent / 'recipe.schema.json').read_text(encoding='utf-8')); bad = problems(r['wears'], schema['properties']['wears'], f'{me}: wears', schema['$defs']); names = [e.get('name') for e in r['wears'] if isinstance(e, dict)] if not bad else []; twice = [n for n in names if names.count(n) > 1]
        if bad or twice: raise Wrong(bad[0] if bad else f'{me}: two garments are called {twice[0]}')
    base, later, said = merged(bases(path, library)[0], library); late = {}
    gone = []
    if later and isinstance(r.get('without'), dict) and r['without'].get('wears'):   # changes to a garment go for good when it's taken off, even if the next one has the same name
        under = bases(path, library)[0]; bare = joined(base, {'without': {'wears': r['without']['wears']}}, me, r['extends'], later)
        if bare.get('wears'): bare = dressed(bare, me, library, said, Path(under).resolve().parent.name)
        _, later, gone = finished(bare, later, path, library)
    if 'wearer' in base: said = said | {n for n, c in r.get('change', {}).get('controls', {}).items() if isinstance(c, dict) and 'default' in c}
    if (base.get('wears') or r.get('wears')) and isinstance(base.get('wearer'), dict):
        r = dict(r); there = {k: set(base.get(k, {})) if k in KEYED else {e['name'] for e in base.get(k, [])} for k in (*KEYED, *NAMED)}
        for what in ('change', 'without'):
            for k, given in r.get(what, {}).items():
                if k not in there or k == 'wears': continue
                wait = [n for n in given if n not in there[k]]
                if not wait: continue
                late.setdefault(what, {})[k] = {n: given[n] for n in wait} if isinstance(given, dict) else wait; r[what] = {**r[what], k: {n: v for n, v in given.items() if n not in wait} if isinstance(given, dict) else [n for n in given if n not in wait]}
        wait = {n: v for n, v in r.get('copy', {}).items() if isinstance(v, dict) and v.get('of') not in there['pieces']}
        if wait: late['copy'] = wait; r['copy'] = {n: v for n, v in r['copy'].items() if n not in wait}
    return tidied(joined(base, r, me, r['extends'], later), gone, later, r.get('materials', {})), [*later, *([(late, path, r['extends'])] if late else [])], said

def still(late, r, by, library):
    """An earlier outfit's waiting changes, without those to something that only a garment taken off since had brought, and what those said. What that outfit never had is refused."""
    names = {k: set(r.get(k, {})) if k in KEYED else {e['name'] for e in r.get(k, [])} for k in (*KEYED, *NAMED)}; kept, gone = {}, []
    for what, given in late.items():
        for k, v in ({'pieces': given} if what == 'copy' else given).items():
            lost = [n for n in v if (v[n].get('of') if what == 'copy' else n) not in names[k]]; gone += [v[n] for n in lost if isinstance(v, dict)]
            if lost: whole(by, library)   # says what's wrong, if it was wrong before anything was taken off
            left = {n: x for n, x in v.items() if n not in lost} if isinstance(v, dict) else [n for n in v if n not in lost]
            if what == 'copy': kept[what] = left
            else: kept.setdefault(what, {})[k] = left
    return kept, gone

def finished(r, later, path, library):
    """A dressed recipe with the waiting changes made, those that were still wanted, and what the others said."""
    kept, gone = [], []
    for late, by, on in later:
        if Path(by).resolve() != Path(path).resolve(): late, lost = still(late, r, by, library); gone += lost
        r = {**r, **{k: v for k, v in joined(r, late, Path(by).name, on).items() if k in (*KEYED, *NAMED)}}; kept.append((late, by, on))
    return r, kept, gone

def tidied(r, gone, later, mine=()):
    """Takes out a cloth that only the changes in `gone` had, and where it came from."""
    rest = json.dumps([r.get('pieces'), r.get('wears'), [x[0] for x in later]])
    for m in [m for m in r.get('materials', {}) if m not in mine and json.dumps(m) in json.dumps(gone) and json.dumps(m) not in rest]:
        n = r['materials'].pop(m).split('/')[0]
        if n not in folders(r): r.get('uses', {}).pop(n, None)
    return r

def whole(path, library=None):
    """A recipe with everything it builds on put in, and dressed, so that nothing after this has to know. Its name, size, prefix and ready-made versions are always its own."""
    r, later, said = merged(path, library)
    if r.get('wears'): r = dressed(r, Path(path).name, library, said, Path(path).resolve().parent.name)
    r, later, gone = finished(r, later, path, library)
    return tidied(r, gone, later)

def inside(where): return not (where.startswith(('/', '\\')) or '..' in re.split(r'[/\\]', where) or ':' in where)

# ---- where things come from
def source(ref):
    """The reference and the digest in one entry of `uses`."""
    return (ref.get('from'), ref.get('digest')) if isinstance(ref, dict) else (ref, None)

def folders(r, chosen=None):
    """Every folder a written-out recipe takes something from. `chosen` leaves out materials that only other versions use."""
    mats = r.get('materials', {}); mats = mats if chosen is None else {m: mats[m] for _, _, swap in chosen for m in used_materials(r, swap) if m in mats}
    return {w.split('/')[0] for w in [*r.get('parts', {}).values(), *mats.values(), *(c['from'] for c in [*r.get('curves', {}).values(), *r.get('read', {}).values(), *r.get('assemblies', []), *r.get('rigs', []), *(p['mesh'] for p in r.get('pieces', []) if 'mesh' in p)] if 'from' in c), *([r['extends']] if 'extends' in r else []), *(e['from'] for e in r.get('wears', []))]}

def source_faults(r, own=None):
    """What's wrong with `uses`. `own` is the folder the recipe is in, which never has to be listed."""
    if 'uses' not in r: return []
    out = []; need = folders(r) - {own}
    for name, ref in r['uses'].items():
        if not isinstance(ref, (str, dict)) or isinstance(ref, dict) and set(ref) - {'from', 'digest'}: out.append(f'uses {name} should be a reference, or a reference and its digest'); continue
        where, code = source(ref); m = re.fullmatch(r'([a-z][a-z0-9-]*):(\S+)', where) if isinstance(where, str) else None
        if not m: out.append(f'uses {name}: {where!r} should start with its source, such as github:'); continue
        if code is not None and not (isinstance(code, str) and re.fullmatch(r'sha256:[0-9a-f]{64}', code)): out.append(f'uses {name}: the digest should be sha256: and 64 letters and numbers')
        if m[1] == 'github':
            g = re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/([A-Za-z0-9][A-Za-z0-9._-]*)', m[2])
            if '@' in m[2]: out.append(f'uses {name}: leave out the version. Parts are always the latest, and each release records the versions it was made with')
            elif not g: out.append(f'uses {name}: {where} should be github:owner/repository')
            elif g[1] != name: out.append(f'uses {name}: the short name has to be {g[1]}, because Blender files find each other by folder')
            if code is not None: out.append(f'uses {name}: leave out the digest. Each release records the checksums')
        elif code is None: out.append(f'uses {name}: {where} needs its digest, because two computers could hold different things under that name')
    out += [f'{n} is not in uses, so nothing says where it comes from' for n in sorted(need - set(r['uses']))]
    return out + [f'uses lists {n}, but nothing here takes anything from it' for n in sorted(set(r['uses']) - need)]

def child(where, library, beside):   # the recipe of an assembly used inside another
    for f in (Path(library) / (where + '.json'), Path(beside) / (where.rsplit('/', 1)[-1] + '.json')):
        if f.is_file(): return f

def faults(recipe, library=None, beside=None, chosen=None):
    """Everything wrong with a recipe that can be seen without Blender. `chosen` limits the checks for missing folders and material files to what those versions use, as `targets` lists them."""
    from asset_tool import problems
    schema = json.loads((Path(__file__).resolve().parent / 'recipe.schema.json').read_text(encoding='utf-8')); out = []
    if not isinstance(recipe, dict): return ['a recipe should be an object']
    for e in [e for k in ('places', 'assemblies', 'pieces') if isinstance(recipe.get(k), list) for e in recipe[k]] + list(recipe['worked_out'].values() if isinstance(recipe.get('worked_out'), dict) else []):
        if isinstance(e, dict) and 'repeat' in e: out += problems(e['repeat'], schema['$defs']['repeat'], f'{e.get("name", "worked_out")}: repeat', schema['$defs'])
    for g in recipe['rigs'] if isinstance(recipe.get('rigs'), list) else []:
        for k in ('turns_with', 'limits'):
            for e in g.get(k, []) if isinstance(g, dict) and isinstance(g.get(k, []), list) else []:
                if isinstance(e, dict) and 'repeat' in e: out += problems(e['repeat'], schema['$defs']['repeat'], f'{g.get("name", "a rig")}, {k}: repeat', schema['$defs'])
    if out: return out
    try: r = expand(recipe)
    except Wrong as e: return [str(e)]
    except (KeyError, TypeError, AttributeError) as e: return problems(recipe, schema, 'recipe') or [f'a repeat is not in the right form: {e!r}']
    out = problems(r, schema, 'recipe')   # after the repeats are written out, because braces can stand for numbers
    if out: return out
    own = Path(beside).resolve().name if beside else None; out += source_faults(r, own)
    if library: out += [f'there is no folder called {n}. It comes from {source(ref)[0]}' for n, ref in r.get('uses', {}).items() if n != own and (chosen is None or n in folders(r, chosen)) and not (Path(library) / n).is_dir()]
    bad = out.append; controls = r.get('controls', []); known = {}; low = {}; high = {}
    pieces_by = {q['name']: q for q in r.get('pieces', [])}
    for k, n in r.get('wearer', {}).items():
        if n not in pieces_by: bad(f'wearer says its {k} is {n}, which is not a piece')
    for n in [r['name'], *(q['name'] for q in r.get('ready_made', []))]:
        if n.startswith('.') or re.search(r'[/\\:*?"<>|\x00-\x1f]', n): bad(f'{n!r} cannot be used as a file name')
    for what, names in (('control', [c['name'] for c in controls]), ('id', [c['id'] for c in controls if 'id' in c]), ('short name', [c['as'] for c in controls] + list(r.get('read', {})) + list(r.get('worked_out', {}))), ('place', [p['name'] for p in r.get('places', [])]), ('piece, rig or assembly', [p['name'] for p in r.get('pieces', []) + r.get('rigs', []) + r.get('assemblies', [])]), ('collection', [c['name'] for c in r.get('collections', [])]), ('ready-made version', [q['name'] for q in r.get('ready_made', [])])):
        for n in sorted(n for n, c in Counter(names).items() if c > 1): bad(f'two things use the {what} {n}')
    for c in controls:
        if not c['min'] <= c['default'] <= c['max']: bad(f'{c["name"]} starts outside its limits')
        if type(c['default']) is int and ('unit' in c or any(c[k] != int(c[k]) for k in ('min', 'max'))): bad(f'{c["name"]} starts at {c["default"]}, which makes it a whole number, but it has {"a unit" if "unit" in c else "limits that are not whole"}. Write {c["default"]}.0')
        if 'choices' in c and c.get('on_off'): bad(f'{c["name"]} has both choices and on_off')
        if 'choices' in c:
            if [q['value'] for q in c['choices']] != list(range(int(c['min']), int(c['max']) + 1)): bad(f'{c["name"]} needs one choice for each whole number from its smallest to its largest, in order')
            for k in ('name', 'id'):
                if len({q[k] for q in c['choices'] if k in q}) != sum(k in q for q in c['choices']): bad(f'{c["name"]} has two choices with the same {k}')
        if c.get('on_off') and (c['min'], c['max']) != (0, 1): bad(f'{c["name"]} is on or off, so it has to go from 0 to 1')
        if ('choices' in c or c.get('on_off')) and not all(isinstance(c[k], int) for k in ('default', 'min', 'max')): bad(f'{c["name"]} needs whole numbers')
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
        for n in sorted(names_in(v[1:]) - set(known)): bad(f'{at}: "{v[1:]}" uses {n}, which formulas do not know')   # also in a branch that isn't picked at the moment
        if len(v) > 256: bad(f'{at}: the formula is longer than the 255 characters Blender allows. Move some of it to worked_out')
        for ends, word in ((low, 'smallest'), (high, 'largest')):
            try: work_out(v[1:], ends)
            except Wrong as e: bad(f'{at}, with every control at its {word}: {e}')
    for k, v in r.get('worked_out', {}).items():
        value(v, k)
        for ends in (known, low, high):
            try: ends[k] = work_out(v[1:], ends) if is_formula(v) else v
            except Wrong: ends[k] = 0
    [bad(f'{c["name"]} has a unit, but its numbers are all whole, so Blender would only step from one whole number to the next. Write its default as {c["default"]}.0') for c in controls if c.get('unit') and all(isinstance(c[k], int) for k in ('default', 'min', 'max'))]
    [bad(f'{c["name"]} has both motion and motion_lost. It can only be one') for c in controls if c.get('motion') and c.get('motion_lost')]
    places, pieces, cols, rigs = ({p['name']: p for p in r.get(k, [])} for k in ('places', 'pieces', 'collections', 'rigs')); curves = r.get('curves', {})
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
                elif kind != 'assembly' and n not in {'piece': pieces, 'collection': cols, 'curve': curves, 'rig': rigs, 'unshifted': [x for x, g in rigs.items() if 'shift' in g]}.get(kind, ()): bad(f'{at}, {k}: there is no {kind} called {n}')
            else: [value(x, f'{at}, {k}') for x in (v if isinstance(v, list) else [v])]
    def spot(p):
        at = p['name']; [value(v, f'{at}, {k}') for k in ('at', 'turn', 'scale') for v in p.get(k, [])]; value(p.get('show'), f'{at}, show')
        if 'turn' in p and ('x' in p or 'y' in p): bad(f'{at} has both turn and x or y')
        if isinstance(p.get('on'), dict):
            on = p['on']
            if p not in r.get('pieces', []) and p not in r.get('assemblies', []): bad(f'{at}: only a piece or an assembly can go on a place in another assembly')
            elif set(on) - ({'by'} if p in r.get('assemblies', []) else set()) != {'assembly', 'place'} or not all(isinstance(v, str) for v in on.values()): bad(f'{at}: on should be the name of a place, or an assembly and a place in it')
            elif on['assembly'] not in [q['name'] for q in r.get('assemblies', [])]: bad(f'{at}: there is no assembly called {on["assembly"]}')
        elif 'on' in p and p['on'] not in places: bad(f'{at}: there is no place called {p["on"]}')
    def line(c, at):
        n = {len(q) if isinstance(q[0], list) else 0 for q in c['points']}
        if len(n) != 1 or n & {1, 2}: bad(f'{at}: every point of a line needs the same form, a place or a place and two handles')
        if c.get('smooth') and n != {0}: bad(f'{at}: a smooth line has places only, because handles already round it')
        if c.get('smooth') and len(c['points']) < 4: bad(f'{at}: a smooth line needs at least 4 points')
        for q in c['points']: [value(v, at) for w in (q if isinstance(q[0], list) else [q]) for v in (w if isinstance(w, list) else [w])]
    before = set()
    for p in r.get('places', []):
        more = {n: 0. for n in next((g.get('angles', {}) for g in r.get('rigs', []) if g['name'] == p['follows']['rig']), {}) if n not in known} if 'follows' in p else {}
        for ends in (known, low, high): ends.update(more)
        spot(p)
        for ends in (known, low, high): [ends.pop(n) for n in more]
        if 'on' in p and p['on'] in places and p['on'] not in before: bad(f'{p["name"]} hangs on {p["on"]}, which has to come first')
        before.add(p['name'])
        if 'clears' in p:
            if 'follows' not in p: bad(f'{p["name"]} has clears, which is for a place that follows a bone')
            if p['clears']['piece'] not in pieces: bad(f'{p["name"]} clears {p["clears"]["piece"]}, which is not a piece')
            elif is_formula(pieces_by.get(p['clears']['piece'], {}).get('show')): bad(f'{p["name"]} clears {p["clears"]["piece"]}, which can be hidden by its show formula. It has to be there whenever a pose is found')
        if 'keeps' in p and 'follows' not in p: bad(f'{p["name"]} has keeps, which is for a place that follows a bone')
        for n in p.get('keeps', {}):
            if n not in [q['name'] for q in r['places'] if 'follows' in q]: bad(f'{p["name"]} keeps {n}, which should be a place that follows a bone')
        if 'follows' in p:
            if p['follows']['rig'] not in rigs: bad(f'{p["name"]}: there is no rig called {p["follows"]["rig"]}')
            if 'on' in p: bad(f'{p["name"]} follows a bone, so it cannot be on a place too')
            for q in r.get('rigs', []):   # the bones would wait for themselves
                if q.get('on') == p['name']: bad(f'{q["name"]} is on {p["name"]}, which follows a bone')
    for n, c in curves.items(): file(c['from'], n) if 'from' in c else line(c, n)
    inners = {}; sight = {}; clear = {}
    def poses(want, has, at, own=None):   # `has` is the rigs of the recipe being posed, and `own` its places
        for n, names in want.items():
            if n not in has: bad(f'{at}: there is no rig called {n}')
            else:
                for q in names:
                    if is_reach(q):
                        to = q['reach']
                        if own is None: bad(f'{at}: only an assembly inside this recipe can reach for something'); continue
                        if set(q) - {'at'} != {'pose', 'reach', 'with'} or not isinstance(to, dict) or set(to) != {'assembly', 'place'} or not isinstance(q['with'], str): bad(f'{at}: a pose that reaches needs pose, reach with an assembly and a place in it, and with, a place of its own'); continue
                        if q['pose'] not in has[n].get('sizes', {}): bad(f'{at}: {n} has no sizes for {q["pose"]}')
                        if q['with'] not in own: bad(f'{at} has no place of its own called {q["with"]}')
                        if 'at' in q and not (isinstance(q['at'], list) and len(q['at']) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in q['at'])): bad(f'{at}: at, in a pose that reaches, needs three numbers')
                        if to['assembly'] == at or to['assembly'] not in inners: bad(f'{at} reaches for {to["assembly"]}, which has to be an assembly that comes first')
                        elif inners[to['assembly']] is not None and to['place'] not in inners[to['assembly']]: bad(f'{at}: {to["assembly"]} has no place called {to["place"]}')
                    elif is_sized(q):
                        if set(q) != {'pose', 'size'} or isinstance(q['size'], bool) or not isinstance(q['size'], (int, float)) or q['size'] <= 0: bad(f'{at}: a sized pose needs pose, and size in metres')
                        elif q['pose'] not in has[n].get('sizes', {}): bad(f'{at}: {n} has no sizes for {q["pose"]}')
                    elif isinstance(q, dict): [bad(f'{at}: {b} needs three angles, in degrees') for b, t in q.items() if not (isinstance(t, list) and len(t) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in t))]
                    elif q not in has[n].get('poses', {}): bad(f'{at}: {n} has no pose called {q}')
    def tries():   # the numbers a limit could see: as it starts, and with controls at their ends, one at a time and all at once
        if not trials:
            base = {c['as']: c['default'] for c in controls}
            for names, change in [('', {}), *((f' when {c["name"]} is {c[k]:g}', {c['as']: c[k]}) for c in controls for k in ('min', 'max')), (' with every control at its smallest', low), (' with every control at its largest', high)]:
                now = {**base, **{k: v for k, v in change.items() if k in base}, **{k: 1. for k in r.get('read', {})}}
                for k, v in r.get('worked_out', {}).items():
                    try: now[k] = work_out(v[1:], now) if is_formula(v) else v
                    except (Wrong, SyntaxError): now[k] = 0
                trials.append((names, now))
        return trials
    trials = []
    for g in r.get('rigs', []):
        at = g['name']; spot(g); file(g['from'], at); value(g.get('limits_on'), f'{at}, limits_on')
        for n, e in g.get('sizes', {}).items():
            lost = [q for q in e['poses'] if q not in g.get('poses', {})]; same = [q for q in e['poses'] if q not in lost]
            if lost: bad(f'{at}, {n}: there is no pose called {lost[0]}')
            if len(e['poses']) < 2 or len(set(e['poses'].values())) != len(e['poses']): bad(f'{at}, {n}: sizes need two or more poses, each with its own size')
            for q in e.get('settle', []):
                [bad(f'{at}, {n}: {k} should be a place that follows this rig') for k in listed(q['with']) if k not in [p['name'] for p in r.get('places', []) if p.get('follows', {}).get('rig') == at]]
                if q['onto'] not in pieces: bad(f'{at}, {n}: there is no piece called {q["onto"]}')
                elif is_formula(pieces_by[q['onto']].get('show')): bad(f'{at}, {n}: {q["onto"]} can be hidden by its show formula, and something rests on it. It has to be there whenever a pose is found')
                [bad(f'{at}, {n}: {b} has to be turned by the poses too') for b in q['turn'] if any(b not in g['poses'][k] for k in same)]
            if 'above' in e and e['above'] not in g.get('poses', {}): bad(f'{at}, {n}: there is no pose called {e["above"]}')
            elif 'above' in e: same.append(e['above'])
            if any(set(g['poses'][q]) != set(g['poses'][same[0]]) for q in same): bad(f'{at}, {n}: these poses have to turn the same bones')
        if 'looks' in g:
            e = g['looks']; most = {c['name'] for c in controls}
            for n in e['from']:
                if n not in pieces: bad(f'{at}, looks: there is no piece called {n}')
            for n in e['eyes'].values():
                if n not in most: bad(f'{at}, looks: there is no control called {n}')
        if 'joints' in g and g['joints']['piece'] not in pieces: bad(f'{at}: there is no piece called {g["joints"]["piece"]}')
        if 'shift' in g:
            by = pieces.get(g['shift']['piece'])
            if not by: bad(f'{at}: there is no piece called {g["shift"]["piece"]}')
            elif any(v == {'rig': at} for q in [by, *by.get('then', [])] for v in q.get('settings', {}).values()): bad(f'{at} is shifted by {by["name"]}, so {by["name"]} has to use {{"unshifted": "{at}"}}, or each would wait for the other')
        for n in sorted(n for n, c in Counter(e['bone'] for e in g.get('limits', [])).items() if c > 1): bad(f'{at} limits {n} twice')
        for e in g.get('turns_with', []):
            value(e.get('share'), f'{at}, {e["bone"]}')
            if e['bone'] == e['of']: bad(f'{at}: {e["bone"]} cannot copy itself')
        turns = g.get('angles', {}); clash = sorted(set(turns) & set(known)); [bad(f'{at}: {n} is already a short name') for n in clash]
        for n in turns:
            if not n.isidentifier() or keyword.iskeyword(n) or n in CALLS or n in ('VIS', 'frame', 'pi', 'e', 'self', 'depsgraph'): bad(f'{at}: {n} cannot be used as a short name')
        if not clash:
            for ends in (known, low, high): ends.update({n: 0. for n in turns})
            for e in g.get('limits', []):
                where = f'{at}, {e["bone"]}'
                if not set(e) & set('xyz'): bad(f'{where} has no x, y or z to limit')
                for a in sorted(set(e) & set('xyz')):
                    [value(v, f'{where}, {a}') for v in e[a]]
                    for names, now in tries():
                        try: least, most = (work_out(v[1:], {**now, **{n: 0. for n in turns}}) if is_formula(v) else v for v in e[a])
                        except (Wrong, SyntaxError): continue
                        if least > most: bad(f'{where}, {a}: the least is more than the most{names}'); break
                        if not least <= 0 <= most: bad(f'{where}, {a}: 0 is outside the limit{names}, so it would be bent at rest'); break
            for ends in (known, low, high): [ends.pop(n) for n in turns]
    for p in r.get('pieces', []):
        at = p['name']; spot(p)
        if p.get('helper') and (p.get('cutter') or 'splits' in p): bad(f'{at} is a helper, so it cannot be a cutter or split')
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
        if isinstance(p.get('on'), dict) and p['on'].get('assembly') not in inners and p['on'].get('assembly') in [q['name'] for q in r['assemblies']]: bad(f'{p["name"]} is on {p["on"]["assembly"]}, which has to come first')
        inners[p['name']] = None; spot(p); settings(p.get('settings', {}), p['name'])
        if not inside(p['from']): bad(f'{p["name"]}: {p["from"]} is outside the library'); continue
        f = child(p['from'], library, beside) if library else None
        if library and not f: bad(f'{p["name"]}: there is no recipe for {p["from"]}'); continue
        if f:
            inner = expand(whole(f, library)); clear[p['name']] = [q['name'] for q in inner.get('places', []) if 'clears' in q]; sight[p['name']] = next((g['looks'] for g in inner.get('rigs', []) if 'looks' in g), {}); inners[p['name']] = [q['name'] for q in inner.get('places', [])]; poses(p.get('pose', {}), {g['name']: g for g in inner.get('rigs', [])}, p['name'], inners[p['name']]); theirs = {c['name']: c for c in inner.get('controls', [])}; [bad(f'{p["name"]} sets {k}, which {p["from"]} does not have') for k in p.get('settings', {}) if k not in theirs]
    for p in [*r.get('assemblies', []), *r.get('pieces', [])]:
        on = p.get('on')
        if isinstance(on, dict) and inners.get(on.get('assembly')) is not None and on.get('place') not in inners[on['assembly']]: bad(f'{p["name"]}: {on["assembly"]} has no place called {on.get("place")}. It has {", ".join(inners[on["assembly"]]) or "none"}')
        if isinstance(on, dict) and 'by' in on and inners.get(p['name']) is not None and on['by'] not in inners[p['name']]: bad(f'{p["name"]} has no place of its own called {on["by"]}')
    for i, p in enumerate(r.get('assemblies', [])):
        if 'up_to' not in p: continue
        t, at = p['up_to'], p['name']; who = next((q for q in r['assemblies'] if q['name'] == t.get('for')), None); on = (who or {}).get('on')
        if {'at', 'turn', 'x', 'y', 'on'} & set(p): bad(f'{at} has up_to, which says where it goes, so it cannot have at, turn, x, y or on')
        if t['assembly'] not in [q['name'] for q in r['assemblies'][:i]]: bad(f'{at} is drawn up to {t["assembly"]}, which has to be an assembly that comes first')
        elif inners.get(t['assembly']) is not None and t['place'] not in inners[t['assembly']]: bad(f'{at} is drawn up to {t["place"]}, which {t["assembly"]} does not have')
        if not isinstance(on, dict) or on.get('assembly') != at or 'by' not in on: bad(f'{at} is drawn up for {t["for"]}, who has to be on it, with by')
        elif t['for'] in clear and on['by'] not in clear[t['for']]: bad(f'{at} is drawn up for {t["for"]}, whose {on["by"]} does not say what it clears')
    for p in r.get('assemblies', []):
        if 'look' not in p: continue
        t, at = p['look'], p['name']; held = [q['name'] for q in r.get('pieces', [])]
        if sorted(set(t) - {'at', 'place'}) not in (['assembly'], ['piece'], ['point']) or 'place' in t and 'assembly' not in t or 'at' in t and ('point' in t or 'assembly' in t and 'place' not in t): bad(f'{at}: look needs one of: an assembly, with or without a place in it, a piece, or a point'); continue
        for k in ('at', 'point'):
            if k in t and not (isinstance(t[k], list) and len(t[k]) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in t[k])): bad(f'{at}: look, {k} needs three numbers')
        if 'piece' in t and t['piece'] not in held: bad(f'{at} looks at {t["piece"]}, which is not a piece here')
        if 'assembly' in t and t['assembly'] not in inners: bad(f'{at} looks at {t["assembly"]}, which is not an assembly here')
        elif 'place' in t and inners[t['assembly']] is not None and t['place'] not in inners[t['assembly']]: bad(f'{at} looks at {t["place"]}, which {t["assembly"]} does not have')
        if 'assembly' in t and 'place' not in t and (t['assembly'] == at or sight.get(t['assembly']) == {}): bad(f'{at} looks at {t["assembly"]}, which has no eyes of its own. Name a place in it')
        if sight.get(at) == {}: bad(f'{at} has nothing to look with')
        for k in set((sight.get(at) or {}).get('eyes', {}).values()) & set(p.get('settings', {})): bad(f'{at} has look, which sets {k}, so settings cannot set it too')
    for q in r.get('ready_made', []):
        mine = {c['name']: c for c in controls}; poses(q.get('pose', {}), rigs, q['name'])
        for k, v in q.get('settings', {}).items():
            if k not in mine: bad(f'{q["name"]} sets {k}, which is not a control')
            elif not mine[k]['min'] <= v <= mine[k]['max']: bad(f'{q["name"]}: {k} is outside its limits')
        for a, b in q.get('swap_materials', {}).items(): material(a, q['name']); material(b, q['name'])
    for n in sorted(set(parts) - seen_parts): bad(f'the part {n} is never used')
    for n in sorted(set(mats) - seen_mats): bad(f'the material {n} is never used')
    for c in controls:
        if c['as'] not in used and c['name'] != 'Detail': bad(f'the control {c["name"]} does nothing')
    return list(dict.fromkeys(out))

def resting(r, library, beside):   # the pieces in an assembly, and in those inside it, that lie on things such as a desk, and by which setting
    out = {(q['name'], q['rests']) for q in r.get('pieces', []) if 'rests' in q}
    for f in {child(p['from'], library, beside) for p in r.get('assemblies', [])} - {None}: out |= resting(expand(whole(f, library)), library, beside)
    return out

def load(path, library=None, chosen=None):
    """A checked recipe with every repeat written out. Stops if anything is wrong with it."""
    r = whole(path, library); bad = faults(r, library, Path(path).resolve().parent, chosen)
    if bad: raise Wrong('\n'.join(f'{Path(path).name}: {b}' for b in bad[:20]) + (f'\n... and {len(bad) - 20} more' if len(bad) > 20 else ''))
    return expand(r)

# ---- how far things move
def turned(a, axis):   # a turn round X, Y or Z, as rows
    c, s = math.cos(a), math.sin(a); return ([[1, 0, 0], [0, c, -s], [0, s, c]], [[c, 0, s], [0, 1, 0], [-s, 0, c]], [[c, -s, 0], [s, c, 0], [0, 0, 1]])[axis]

def times(a, b): return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]

def undo(m, v): return [sum(m[k][i] * v[k] for k in range(3)) for i in range(3)]   # a direction, as something turned by m sees it

def travel(p, c, known):
    """How one control moves one place, piece or assembly: along or round which of its own axes, and how far from where it is now.
    `known` gives every number for a value of the control. None if it doesn't move."""
    if not any(is_formula(v) for v in [*p.get('at', ()), *p.get('turn', ())]): return None
    lo, hi, now = c['min'], c['max'], known(None)[c['as']]; tries = sorted({now, *(lo + (hi - lo) * i / 64 for i in range(65))}) if not all(isinstance(x, int) for x in (lo, hi, c['default'])) else range(lo, hi + 1)
    value = lambda v, k: work_out(v[1:], k) if is_formula(v) else v; spot = lambda k: ([value(v, k) for v in p.get('at', (0, 0, 0))], [value(v, k) for v in p.get('turn', (0, 0, 0))])
    at, turn = spot(known(None)); moved = [(t, [a - b for a, b in zip(x, at)], [a - b for a, b in zip(y, turn)]) for t in tries for x, y in [spot(known(t))]]
    slides, turns = any(abs(v) > 1e-7 for _, d, _ in moved for v in d), {i for _, _, d in moved for i, v in enumerate(d) if abs(v) > 1e-7}
    if not slides and not turns: return None
    if slides and turns or len(turns) > 1: raise Wrong(f'{c["name"]} moves {p["name"]} in more than one way at once, so it cannot be marked as motion')
    if turns:
        i, = turns; x, y = turned(turn[0], 0), turned(turn[1], 1); axis = [1, 0, 0] if i == 0 else undo(x, [0, 1, 0]) if i == 1 else undo(times(y, x), [0, 0, 1]); far = [d[i] for _, _, d in moved]; kind, unit = 'turn', 'rad'
    else:
        if 'scale' in p: raise Wrong(f'{p["name"]} is scaled, so {c["name"]} cannot be marked as motion')
        far = max((d for _, d, _ in moved), key=lambda d: sum(v * v for v in d)); n = math.sqrt(sum(v * v for v in far)); axis = [v / n for v in far]; far = [sum(a * b for a, b in zip(d, axis)) for _, d, _ in moved]
        if any(abs(v - f * a) > 1e-6 for f, (_, d, _) in zip(far, moved) for v, a in zip(d, axis)): raise Wrong(f'{c["name"]} does not move {p["name"]} in a straight line, so it cannot be marked as motion')
        if 'turn' in p: axis = undo(times(turned(turn[2], 2), times(turned(turn[1], 1), turned(turn[0], 0))), axis)
        else: x, y = p.get('x', (1, 0, 0)), p.get('y', (0, 1, 0)); z = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]; axis = [sum(a * b for a, b in zip(axis, w)) for w in (x, y, z)]
        kind, unit = 'slide', 'm'
    if far[-1] < far[0]: far, axis = [-f for f in far], [-a for a in axis]   # a bigger setting always moves it the positive way
    return {'kind': kind, 'axis': [round(a, 6) + 0. for a in axis], 'unit': unit, 'from': round(min(far), 6) + 0., 'to': round(max(far), 6) + 0.}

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
    root = Path(path).resolve(); go(root, root.relative_to(library).as_posix() if root.is_relative_to(library) else root.name, ()); got = [(n, p, out[p]) for n, p in order]; sources(got); return got

def sources(all_):
    """Where every folder in a recipe and the ones inside it comes from. A build holds one version of each thing, so they have to agree."""
    out = {}
    for name, _, r in all_:
        for n, ref in r.get('uses', {}).items():
            if n in out and out[n][0] != ref: raise Wrong(f'{n} means {source(out[n][0])[0]} in {out[n][1]}, but {source(ref)[0]} in {name}. A build can hold only one of them')
            out.setdefault(n, (ref, name))
    return {n: ref for n, (ref, _) in sorted(out.items())}

def files(path, library, only=None, strict=False):
    """For each version: the files it needs, with releases, sizes and checksums. `strict` is for publishing: everything has to be exactly what a tagged release holds."""
    import subprocess, tempfile
    from asset_tool import SCAN, blender, digest, git, release_list
    library = Path(library).resolve(); all_ = family(path, library, only); come = sources(all_); private = [n for n, ref in come.items() if not source(ref)[0].startswith('github:')]
    if strict and private: raise Wrong(f'{private[0]} comes from {source(come[private[0]])[0]}, which other people cannot get. Something published can only use published things')
    under = list(dict.fromkeys(b for _, p, _ in all_ for b in (*bases(p, library), *garments(p, library))))   # what they build on. Nothing has to be built from these, but a release still has to pin them
    chosen = pick(all_[-1][2], only); seen, known, repos = {}, {}, {}
    def needs(level, swap):
        w = set()
        for _, _, r in all_:
            w |= {library / (x + '.blend') for x in {*r.get('parts', {}).values(), *(c['from'] for c in r.get('curves', {}).values() if 'from' in c), *(p['mesh']['from'] for p in r.get('pieces', []) if 'mesh' in p), *(g['from'] for g in r.get('rigs', [])), *(v['from'] for v in r.get('read', {}).values())}}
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
        got = sorted((about(x) for x in w), key=lambda e: e['file']); mine = [about(p, n) for n, p, _ in all_] + [about(p) for p in under]
        out.append({'target': name, 'build_first': [n for n, _, _ in all_[:-1]] if level is None else [], 'size': sum(e['size'] for e in got + mine), 'recipes': mine, 'files': got})
    return {'targets': out, 'uses': come, 'repositories': {n: {'release': r['release'], 'commit': r['commit']} for n, r in sorted(repos.items())}}

def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ('check', 'show', 'files'): sys.exit(__doc__)
    args = sys.argv[2:]; library = None
    if '--library' in args: i = args.index('--library'); library = args[i + 1]; del args[i:i + 2]
    only = []; strict = '--strict' in args; args = [a for a in args if a != '--strict']
    while '--make' in args: i = args.index('--make'); only.append(args[i + 1]); del args[i:i + 2]
    worst = 0
    for a in args:
        try:
            where = library or Path(a).resolve().parent.parent
            if sys.argv[1] == 'show': print(json.dumps(expand(whole(a, where)), indent=1, ensure_ascii=False)); continue
            if sys.argv[1] == 'files': print(json.dumps(files(a, where, only, strict), indent=1, ensure_ascii=False)); continue
            r = whole(a, where); bad = faults(r, where, Path(a).resolve().parent, pick(r, only) if only else None)
        except Wrong as e: bad = [str(e)]
        [print(f'- {Path(a).name}: {b}') for b in bad]; worst |= bool(bad)
        if not bad: print(f'ok {Path(a).name}')
    return worst

if __name__ == '__main__': sys.exit(main())

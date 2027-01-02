#!/usr/bin/env python3
"""Work with asset.json files. Needs Python 3.9 or later and git. Checking what files use also needs Blender.

  asset_tool.py check FOLDER...            check asset.json against the format, the git tags and the files
  asset_tool.py fetch FOLDER [--build]     download what an asset needs, into folders beside it
  asset_tool.py tree FOLDER [--build]      show what an asset needs, without downloading anything
  asset_tool.py describe FOLDER [--write]  show the interface entry its Blender files give, or write it into asset.json.
                                           For an asset with recipes that say where parts come from, --write fills in dependencies too
  asset_tool.py catalogue LIBRARY          list every asset in a folder, what uses it, and which were made with older parts
  asset_tool.py fits FOLDER FOLDER...      show whether what the first one needs is provided by the others

--build includes what is only needed to rebuild it from its scripts.
Set BLENDER to the Blender program if the check can't find it.
"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

SCHEMA = json.loads((Path(__file__).resolve().parent / 'asset.schema.json').read_text())

def problems(value, rule=SCHEMA, at='asset.json', defs=None):
    """The parts of JSON Schema that asset.schema.json and recipe.schema.json use, so nothing needs installing."""
    defs = defs or rule.get('$defs') or SCHEMA['$defs']
    if '$ref' in rule: rule = {**defs[rule['$ref'].rsplit('/', 1)[1]], **{k: v for k, v in rule.items() if k != '$ref'}}
    kind = {'object': dict, 'array': list, 'string': str, 'integer': int, 'number': (int, float), 'boolean': bool}.get(rule.get('type'))
    if kind and (not isinstance(value, kind) or kind in (int, (int, float)) and isinstance(value, bool)): return [f"{at} should be {'an' if rule['type'][0] in 'aio' else 'a'} {rule['type']}"]
    out = []
    if 'const' in rule and (value != rule['const'] or isinstance(value, bool)): out.append(f"{at} should be {rule['const']!r}")
    if 'enum' in rule and value not in rule['enum']: out.append(f"{at} should be one of {', '.join(rule['enum'])}")
    if isinstance(value, int) and value < rule.get('minimum', value): out.append(f'{at} is too small')
    if isinstance(value, str):
        if len(value) < rule.get('minLength', 0): out.append(f'{at} is empty')
        if 'pattern' in rule and not re.search(rule['pattern'].replace('$', r'\Z'), value): out.append(f'{at} is not in the right form: {value!r}')
    if isinstance(value, list):
        if len(value) < rule.get('minItems', 0): out.append(f'{at} is empty')
        if len(value) > rule.get('maxItems', len(value)): out.append(f'{at} has too many entries')
        if rule.get('uniqueItems') and any(v in value[:i] for i, v in enumerate(value)): out.append(f'{at} has the same thing twice')
        for i, v in enumerate(value): out += problems(v, rule.get('items', {}), f'{at}[{i}]', defs)
    if isinstance(value, dict):
        out += [f'{at} has no {k}' for k in rule.get('required', []) if k not in value]
        for k, v in value.items():
            if 'propertyNames' in rule and not re.search(rule['propertyNames']['pattern'].replace('$', r'\Z'), k): out.append(f'{at} has a bad name: {k!r}'); continue
            if k in rule.get('properties', {}): out += problems(v, rule['properties'][k], f'{at} {k}', defs)
            elif any(re.search(p, k) for p in rule.get('patternProperties', {})): pass
            elif rule.get('additionalProperties') is False: out.append(f'{at} has an unknown entry: {k}')
            elif isinstance(rule.get('additionalProperties'), dict): out += problems(v, rule['additionalProperties'], f'{at} {k}', defs)
    return out

def once(pairs):
    out = {}
    for k, v in pairs:
        if k in out: raise ValueError(f'{k} appears twice')
        out[k] = v
    return out

def read(folder):
    """Returns the asset.json, and any problems with it."""
    try: data = json.loads((Path(folder) / 'asset.json').read_text(encoding='utf-8'), object_pairs_hook=once)
    except FileNotFoundError: return None, ['no asset.json']
    except ValueError as e: return None, [f'asset.json is not valid JSON: {e}']
    return data, problems(data)

def git(folder, *args):
    return subprocess.run(['git', '-C', str(folder), *args], capture_output=True, text=True)

RELEASES = 'https://github.com/{}/releases/download/v{}/{}'
TOO_BIG = 100 * 1024 * 1024   # GitHub refuses bigger files in git

def release_name(path):
    """The name a file has in a release. GitHub doesn't allow spaces there."""
    return re.sub(r'[^A-Za-z0-9_-]+', '.', path)

def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for part in iter(lambda: f.read(1 << 20), b''): h.update(part)
    return h.hexdigest()

def big_files(folder, data, get):
    """Download the files that are in the GitHub release and not in git. Never replaces a file that is already there."""
    failed = 0; owner = '/'.join(data['repository'].split('/')[3:5])
    for path, want in data.get('release_files', {}).items():
        to = folder / path; size = f"{want['size'] / 1e6:.0f} MB"
        if to.exists():
            same = to.stat().st_size == want['size'] and digest(to) == want['sha256']; print(f"  {path}: {'present' if same else 'a different file is already there'}"); failed |= get and not same; continue
        if not to.resolve().is_relative_to(folder): print(f'  {path}: would be outside the folder'); failed = 1; continue
        if not get: print(f'  {path}: missing, {size} from the release'); continue
        print(f'  getting {path}, {size} ...', flush=True); to.parent.mkdir(parents=True, exist_ok=True); part = to.with_name(to.name + '.part'); h, n = hashlib.sha256(), 0
        try:
            with urllib.request.urlopen(RELEASES.format(owner, data['version'], release_name(path)), timeout=60) as r, open(part, 'wb') as f:
                while (b := r.read(1 << 20)) and n <= want['size']: f.write(b); h.update(b); n += len(b)
            if n != want['size'] or h.hexdigest() != want['sha256']: raise ValueError('it does not match the size and checksum in asset.json')
            part.rename(to); print(f'  {path}: downloaded and checked')
        except (OSError, ValueError) as e: print(f'  FAILED {path}: {e}'); failed = 1
        finally: part.unlink(missing_ok=True)
    return int(failed)

def picture_size(path):
    """Width and height of a JPEG or PNG, or None if it is neither."""
    d = Path(path).read_bytes()
    if d[:8] == b'\x89PNG\r\n\x1a\n' and len(d) >= 24: return int.from_bytes(d[16:20], 'big'), int.from_bytes(d[20:24], 'big')
    i = 2
    while d[:2] == b'\xff\xd8' and i + 9 <= len(d) and d[i] == 0xff:
        if 0xc0 <= d[i + 1] <= 0xcf and d[i + 1] not in (0xc4, 0xc8, 0xcc): return int.from_bytes(d[i + 7:i + 9], 'big'), int.from_bytes(d[i + 5:i + 7], 'big')
        i += 2 + int.from_bytes(d[i + 2:i + 4], 'big')

def thumbnail_faults(folder, path):
    p = folder / path
    if not p.is_file() or not p.resolve().is_relative_to(folder): return [f'thumbnail points to a missing file, {path}']
    size = picture_size(p); kind = '.png' if p.read_bytes()[:4] == b'\x89PNG' else '.jpg'; out = []
    if not size: return [f'{path} is not a JPEG or PNG picture']
    if kind != p.suffix: out.append(f'{path} is really a {kind} picture')
    if size[0] != size[1]: out.append(f'{path} is not square, but {size[0]} x {size[1]}')
    if min(size) < 256: out.append(f'{path} is smaller than 256 pixels')
    if p.stat().st_size > 200_000: out.append(f'{path} is over 200 kB')
    return out

def tags(folder):
    return {t for t in git(folder, 'tag').stdout.split() if re.fullmatch(r'v\d+\.\d+\.\d+', t)}

def release_list(folder, at):
    try: return json.loads(git(folder, 'show', f'{at}:asset.json').stdout).get('release_files', {})
    except ValueError: return {}

def blender():
    for p in (os.environ.get('BLENDER'), shutil.which('blender'), '/Applications/Blender.app/Contents/MacOS/Blender'):
        if p and os.path.exists(p): return p

SCAN = r'''
import bpy, json, os, sys
args = sys.argv[sys.argv.index('--') + 1:]; out = {}
for f in args[1:]:
    try: bpy.ops.wm.open_mainfile(filepath=f, load_ui=False, use_scripts=False)
    except RuntimeError as e: out[f] = None; continue
    out[f] = sorted({os.path.realpath(bpy.path.abspath(d.filepath, library=d.library)) for d in [*bpy.data.libraries, *(i for i in bpy.data.images if i.source in {'FILE', 'SEQUENCE', 'MOVIE', 'TILED'} and not i.packed_file)] if d.filepath})
json.dump(out, open(args[0], 'w'))
'''

def used_by_files(folders):
    """What each Blender file points to. Returns None without Blender."""
    exe = blender(); files = [str(f) for r in folders for f in sorted(r.glob('**/*.blend')) if not f.name.startswith('._') and '.git' not in f.relative_to(r).parts]
    if not exe: return None
    if not files: return {}
    with tempfile.TemporaryDirectory() as d:
        script, result = Path(d) / 'scan.py', Path(d) / 'out.json'; script.write_text(SCAN)
        done = subprocess.run([exe, '-b', '--factory-startup', '--python-exit-code', '1', '-P', str(script), '--', str(result), *files], capture_output=True, text=True)
        if done.returncode or not result.exists(): sys.exit('Blender could not read the files:\n' + done.stdout[-800:] + done.stderr[-800:])
        return json.loads(result.read_text())

LOOK = r"""
import bpy, hashlib, json, os, re, sys
import numpy as np
args = sys.argv[sys.argv.index('--') + 1:]; jobs = json.load(open(args[0])); out = {}
base = lambda n: re.sub(r'\.\d{3}$', '', n); num = lambda v: round(float(v), 5) + 0.
UNIT = {'DISTANCE': 'm', 'ANGLE': 'rad', 'FACTOR': 'factor'}

def openit(f): bpy.ops.wm.open_mainfile(filepath=f, load_ui=False, use_scripts=False)

def marked(f):   # what a file offers as its own. Copies of other assets' parts are not marked
    with bpy.data.libraries.load(f, link=True, assets_only=True) as (a, b): return {k: list(getattr(a, k)) for k in ('node_groups', 'materials', 'objects', 'collections', 'actions')}

def choices(group, name, seen=()):   # the words a menu setting offers, found by following it to the switch that uses it
    if group in seen: return []
    todo = [s for n in group.nodes if n.bl_idname == 'NodeGroupInput' for s in n.outputs if s.name == name]
    while todo:
        for l in todo.pop().links:
            n = l.to_node
            if n.bl_idname == 'NodeReroute': todo.append(n.outputs[0])
            elif hasattr(n, 'enum_items'): return [i.name for i in n.enum_items]
            elif n.bl_idname == 'GeometryNodeGroup' and n.node_tree:
                got = choices(n.node_tree, l.to_socket.name, (*seen, group))
                if got: return got
    return []

def limits(e, lo, hi, whole):
    for k, v in (('min', lo), ('max', hi)):
        if v is not None and abs(v) < (2147483647 if whole else 1e30): e[k] = int(v) if whole else num(v)

def of_group(g):
    kinds = {'Float': 'number', 'Int': 'integer', 'Bool': 'boolean', 'Menu': 'choice', 'String': 'text', 'Vector': 'vector', 'Object': 'object'}; settings, slots = [], []
    for s in g.interface.items_tree:
        if s.item_type != 'SOCKET' or s.in_out != 'INPUT': continue
        k = s.socket_type.replace('NodeSocket', '')
        if k == 'Geometry': continue
        if k == 'Material': slots.append(s.name); continue
        e = {'name': s.name, 'type': kinds.get(k, 'other')}; u = UNIT.get(getattr(s, 'subtype', ''))
        if u: e['unit'] = u
        v = getattr(s, 'default_value', None)
        if k == 'Vector': e['default'] = [num(x) for x in v]
        elif k == 'Float': e['default'] = num(v)
        elif k in ('Int', 'Bool', 'Menu', 'String') and v is not None: e['default'] = v
        if k in ('Float', 'Int'): limits(e, s.min_value, s.max_value, k == 'Int')
        if k == 'Menu' and choices(g, s.name): e['choices'] = choices(g, s.name)
        if s.description: e['description'] = s.description
        settings.append(e)
    return settings, slots

def of_control(o):
    settings = []
    for k in o.keys():
        if k.startswith('_'): continue
        v = o[k]; ui = o.id_properties_ui(k).as_dict() if isinstance(v, (int, float, str)) else {}; e = {'name': k, 'type': 'boolean' if isinstance(v, bool) else 'integer' if isinstance(v, int) else 'number' if isinstance(v, float) else 'text' if isinstance(v, str) else 'other'}; u = UNIT.get(ui.get('subtype'))
        if u: e['unit'] = u
        if e['type'] != 'other': e['default'] = num(v) if isinstance(v, float) else v
        if e['type'] in ('number', 'integer'): limits(e, ui.get('min'), ui.get('max'), e['type'] == 'integer')
        if ui.get('items'): e['choices'] = [i[1] for i in ui['items']]
        if ui.get('description'): e['description'] = ui['description']
        settings.append(e)
    return settings

def size(obs):
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf); dg = bpy.context.evaluated_depsgraph_get()
    for o in obs:
        if o.type not in ('MESH', 'CURVES') or o.hide_render: continue
        if o.type == 'CURVES':
            e = o.evaluated_get(dg); p = np.empty(len(e.data.points) * 3, 'f'); e.data.points.foreach_get('position', p)
            if len(p): q = p.reshape(-1, 3) @ np.array(e.matrix_world)[:3, :3].T + np.array(e.matrix_world)[:3, 3]; lo, hi = np.minimum(lo, q.min(0)), np.maximum(hi, q.max(0))
            continue
        e = o.evaluated_get(dg); m = e.to_mesh(); p = np.empty(len(m.vertices) * 3, 'f'); m.vertices.foreach_get('co', p); e.to_mesh_clear()
        if len(p): q = p.reshape(-1, 3) @ np.array(e.matrix_world)[:3, :3].T + np.array(e.matrix_world)[:3, 3]; lo, hi = np.minimum(lo, q.min(0)), np.maximum(hi, q.max(0))
    return [round(float(v), 4) + 0. for v in hi - lo] if np.isfinite(lo).all() else None

def shape(m):   # the same number for the same points with the same surface: its UV map, wear and so on
    h = hashlib.sha256(np.array([len(m.polygons)], 'i').tobytes())
    for a in sorted(m.attributes, key=lambda a: a.name):
        key, n = {'FLOAT': ('value', 1), 'FLOAT_VECTOR': ('vector', 3), 'FLOAT2': ('vector', 2)}.get(a.data_type, (None, 0))
        if key: v = np.empty(len(a.data) * n, 'f'); a.data.foreach_get(key, v); h.update(a.name.encode() + (np.round(v, 4) + 0.).tobytes())
    return h.hexdigest()

def code():   # anything in the file that is a script, or needs one to be allowed
    out = [f'holds a text block, {x.name}. Take it out, because it could be a script' for x in bpy.data.texts if not x.library]
    trees = [*bpy.data.node_groups, *(x.node_tree for x in bpy.data.materials if x.node_tree)]
    out += [f'has a script node in {t.name}' for t in trees if not t.library for n in t.nodes if n.bl_idname == 'ShaderNodeScript']
    for kind in ('objects', 'meshes', 'curves', 'hair_curves', 'materials', 'node_groups', 'shape_keys', 'scenes', 'lights', 'cameras'):
        for x in getattr(bpy.data, kind):
            if not x.library and x.animation_data and any(c.driver.type == 'SCRIPTED' and not c.driver.is_simple_expression for c in x.animation_data.drivers): out.append(f'has a formula on {x.name} that needs Python to be allowed')
    return out

def shapes(): return {m.name: shape(m) for m in bpy.data.meshes if not m.library and len(m.vertices) > 8}

seen = {}
blends = lambda d: sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith('.blend') and not f.startswith('._'))
def offered(d):   # the node groups and materials a part offers
    if d not in seen: seen[d] = {(w, n) for f in blends(d) for a in [marked(f)] for w, k in (('node group', 'node_groups'), ('material', 'materials')) for n in a[k]}
    return seen[d]

made = {}
def part(d):   # the shapes in a part's Standard files
    if d not in made:
        made[d] = set()
        for f in blends(d):
            if f.endswith(' - Standard.blend'): openit(f); made[d] |= set(shapes().values())
    return made[d]

for job in jobs:
    d, title, kind, parts = job['folder'], job['title'], job['type'], job['parts']; r = out[d] = {'faults': [], 'notes': [], 'interface': None}; bad = r['faults'].append
    files = sorted((f for f in os.listdir(d) if f.endswith('.blend') and not f.startswith('._')), key=lambda f: (' - ' in f, len(f), f))
    if not files: bad('there is no Blender file'); continue
    offers = {f: marked(os.path.join(d, f)) for f in files}; got = r['interface'] = {'offers': []}; mine = {('node group', n) for a in offers.values() for n in a['node_groups']} | {('material', n) for a in offers.values() for n in a['materials']}
    for f in files:
        if ' - ' in f: continue   # a ready-made version
        openit(os.path.join(d, f)); dg = bpy.context.evaluated_depsgraph_get()
        for n in sorted(offers[f]['node_groups']):
            g = bpy.data.node_groups[n]; settings, slots = of_group(g); wrote = set()
            for x in bpy.data.objects:
                if x.type == 'MESH' and any(m.type == 'NODES' and m.node_group == g for m in x.modifiers): e = x.evaluated_get(dg); m = e.to_mesh(); wrote |= {a.name for a in m.attributes if not a.is_internal and a.name not in ('position', 'material_index', 'sharp_face', 'sharp_edge', 'crease_edge', 'custom_normal')}; e.to_mesh_clear()
            got['offers'].append({'name': n, 'kind': 'node_group', 'file': f, 'settings': settings, 'slots': slots, 'attributes': sorted(wrote)})
        for n in sorted(offers[f]['collections']):
            o = bpy.data.objects.get(n); settings = of_control(o) if o else []; got['offers'].append({'name': n, 'kind': 'collection', 'file': f, 'settings': settings})
            fixed = [s['name'] for s in settings if not o.is_property_overridable_library(f'["{s["name"]}"]')]
            if fixed: bad(f'{len(fixed)} settings of {n} are not library overridable, so changes made where it is linked are lost on saving: ' + ', '.join(fixed[:4]) + (' ...' if len(fixed) > 4 else ''))
        for n in sorted(offers[f]['objects']): got['offers'].append({'name': n, 'kind': 'object', 'file': f})
        for n in sorted(offers[f]['materials']):
            trees = [t for t in [bpy.data.materials[n].node_tree] if t]; reads = set()
            for t in trees:   # the list grows while groups inside groups are found
                for x in t.nodes:
                    if x.bl_idname == 'ShaderNodeAttribute' and x.attribute_name: reads.add(x.attribute_name)
                    if x.bl_idname == 'ShaderNodeGroup' and x.node_tree and x.node_tree not in trees: trees.append(x.node_tree)
            got['offers'].append({'name': n, 'kind': 'material', 'file': f, 'attributes': sorted(reads)})
        for n in sorted(offers[f]['actions']):   # a pose has only one frame, and is listed with its rig
            a = bpy.data.actions[n]; first, last = a.frame_range; s = bpy.context.scene.render
            if last <= first: continue
            if first % 1 or last % 1: bad(f'{n} starts or ends between two frames'); continue
            got['offers'].append({'name': n, 'kind': 'action', 'file': f, 'animation': {'slots': [x.identifier for x in a.slots], 'start': int(first), 'end': int(last) + (not a.use_cyclic), 'fps': num(s.fps / s.fps_base), 'loops': bool(a.use_cyclic)}})
    got['offers'] = [{k: v for k, v in x.items() if v != []} for x in got['offers']]
    if not got['offers']: bad('nothing in its adjustable files is marked as an asset'); r['interface'] = None
    owners = {}
    for p in job['all']:
        for x in offered(p): owners.setdefault(x, os.path.basename(p))
    copies, same = {}, {}; [part(p) for p in parts]
    for f in files:
        openit(os.path.join(d, f)); [bad(f'{f} {x}') for x in code()]; level = os.path.splitext(f)[0].rsplit(' - ', 1)
        if len(level) == 2 and r['interface']:
            e = {'file': f, 'level': level[1]}
            if kind != 'material': e['items'] = [{'name': n, 'size': s} for n in sorted(offers[f]['collections'] or offers[f]['objects']) for s in [size(bpy.data.collections[n].all_objects if offers[f]['collections'] else [bpy.data.objects[n]])] if s]
            got.setdefault('ready_made', []).append(e)
        for word, col in (('node group', bpy.data.node_groups), ('material', bpy.data.materials)):
            for x in col:
                k = word, base(x.name)
                if not x.library and k in owners and k not in mine: copies.setdefault((owners[k], f'the {word} {k[1]}'), set()).add(f)
        if f.endswith(' - Standard.blend'):
            sh = shapes(); n = len(sh) - len(set(sh.values()))
            if n: r['notes'].append(f'{f} stores {n} shapes that are the same as another one in it')
            for p in parts:
                for k, v in sh.items():
                    if v in part(p): same.setdefault(os.path.basename(p), {}).setdefault(k, set()).add(f)
    for p, ks in same.items(): copies[p, f'{len(ks)} of the ready-made shapes, such as {min(ks)}'] = set().union(*ks.values())
    for (p, what), fs in sorted(copies.items()): bad(f'it holds a copy of {what}, from {p}, and should link to it ({len(fs)} file{"s" * (len(fs) > 1)})')
json.dump(out, open(args[1], 'w'))
"""

def since(data, *version):
    m = re.search(r'/v(\d+)\.(\d+)\.\d+/asset\.schema\.json$', data.get('$schema', '')); return bool(m) and (int(m[1]), int(m[2])) >= version

def follows_links(data):
    """From format 1.3.0, an asset links to its parts instead of copying them, and describes itself."""
    return since(data, 1, 3)

def breaks(old, new):
    """What something made with the old interface would lose with the new one. Everything uses the latest parts, so this should be nothing."""
    out = []; have = {(o['kind'], o['name']): o for o in new.get('offers', [])}
    for o in old.get('offers', []):
        n = have.get((o['kind'], o['name'])); at = o['name']
        if not n: out.append(f'{at} is gone'); continue
        if n['file'] != o['file']: out.append(f'{at} moved from {o["file"]} to {n["file"]}')
        there = {s['name']: s for s in n.get('settings', [])}
        for s in o.get('settings', []):
            t = there.get(s['name']); w = f'{at}: {s["name"]}'
            if not t: out.append(f'{w} is gone'); continue
            if (s['type'], s.get('unit')) != (t['type'], t.get('unit')): out.append(f'{w} is a different kind of setting'); continue
            if s.get('default') != t.get('default'): out.append(f'{w} starts at {t.get("default")}, and not {s.get("default")}')
            if 'min' in t and t['min'] > s.get('min', float('-inf')) or 'max' in t and t['max'] < s.get('max', float('inf')): out.append(f'{w} has tighter limits')
            a, b = s.get('choices', []), t.get('choices', [])
            if s['type'] == 'integer' and a:
                a, b = ({q: i + x.get('min', 0) for i, q in enumerate(c)} for x, c in ((s, a), (t, b)))
                if any(b.get(q) != i for q, i in a.items()): out.append(f'{w} has choices that changed their number or name')
            elif set(a) - set(b): out.append(f'{w} lost the choice {sorted(set(a) - set(b))[0]}')
        if o['kind'] == 'action':
            was, now = o['animation'], n['animation']; out += [f'{at} lost the slot {x}' for x in was['slots'] if x not in now['slots']]
            if any(was[k] != now[k] for k in ('start', 'end', 'fps', 'loops')): out.append(f'{at} has other frames or another speed, or its looping has changed')
        for k in ('slots', 'attributes') if o['kind'] == 'node_group' else ():
            out += [f'{at} lost the {k[:-1]} {x}' for x in o.get(k, []) if x not in n.get(k, [])]
    return out

def lost_names(old, new):
    """Presets and specifications that a release no longer has. Other files name them too."""
    out = [f'the preset {q["id"]} is gone' for q in old.get('presets', []) if q['id'] not in {p['id'] for p in new.get('presets', [])}]; key = lambda p: (p['specification'], p['version'], p['offer']['kind'], p['offer']['name'])
    return out + [f'{p["offer"]["name"]} no longer provides {p["specification"]} {p["version"]}' for p in old.get('provides', []) if key(p) not in {key(q) for q in new.get('provides', [])}]

def value_fault(s, v):
    """What's wrong with a value for a setting, or None."""
    k = s['type']; number = isinstance(v, (int, float)) and not isinstance(v, bool)
    if k == 'object': return None if isinstance(v, dict) and list(v) == ['object'] and isinstance(v['object'], str) else 'should name an object in the same file, such as {"object": "Name"}'
    if k == 'other': return 'cannot be set from data'
    if k == 'choice' or k == 'text': return None if isinstance(v, str) and v in s.get('choices', [v]) else f'cannot be {v!r}'
    if k == 'boolean': return None if isinstance(v, bool) else 'should be true or false'
    if k == 'vector': return None if isinstance(v, list) and len(v) in (2, 3, 4) and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v) else 'should be a list of numbers'
    if not number or k == 'integer' and not isinstance(v, int): return 'should be a whole number' if k == 'integer' else 'should be a number'
    return f'cannot be {v}' if v < s.get('min', v) - 1e-5 or v > s.get('max', v) + 1e-5 else None

def named_faults(r, data):
    """What's wrong with presets, movement, provides and needs. Each has to point to exactly one thing the asset offers, and to settings it has."""
    out = []; used = [k for k in ('presets', 'movement', 'provides', 'needs') if k in data]; offers = data.get('interface', {}).get('offers', [])
    if used and '$schema' in data and not since(data, 1, 7): out.append(f'it has {used[0]}, so $schema should point to v1.7.0 or later')
    moves = [o for o in offers if o['kind'] == 'action']
    if (moves or data.get('type') == 'motion') and '$schema' in data and not since(data, 1, 16): out.append('it holds animation, so $schema should point to v1.16.0 or later')
    if data.get('type') == 'motion' and offers != moves: out.append('a motion can only offer actions')
    out += [f'{o["name"]} {"is an action, so it needs" if o["kind"] == "action" else "is not an action, so it cannot have"} animation' for o in offers if (o['kind'] == 'action') != ('animation' in o)]
    def offer(at, e):
        got = [o for o in offers if (o['kind'], o['name']) == (e['offer']['kind'], e['offer']['name'])]
        if len(got) != 1: out.append(f'{at} is for the {e["offer"]["kind"]} {e["offer"]["name"]}, which {"is offered more than once" if got else "is not in interface offers"}')
        return got[0] if len(got) == 1 else None
    def settings(at, o, values):
        have = {s['name']: s for q in ([o] if 'settings' in o or o['kind'] != 'object' else [q for q in offers if q['kind'] == 'node_group' and q['file'] == o['file']]) for s in q.get('settings', [])}   # an object has the settings of the node group it's made with
        for k, v in values.items():
            if k not in have: out.append(f'{at} sets {k}, which {o["name"]} does not have')
            elif value_fault(have[k], v): out.append(f'{at}: {k} {value_fault(have[k], v)}')
    for q in data.get('presets', []):
        at = f'preset {q["id"]}'; o = offer(at, q)
        if q['offer']['kind'] not in ('node_group', 'object'): out.append(f'{at} has to be for a node group or an object'); continue
        if o: settings(at, o, q['settings']); out += [f'{at} has a material for {m}, which is not one of its slots' for m in q.get('materials', {}) if m not in o.get('slots', [m])]
        if 'Detail' in q['settings']: out.append(f'{at} sets Detail, which comes from the level being made')
        out += [f'{at} uses {m.split("/")[0]}, but dependencies.open does not list it' for m in q.get('materials', {}).values() if m.split('/')[0] not in {n.split('/')[1] for n in data.get('dependencies', {}).get('open', {})}]
    for k in ('id', 'name'):
        all_ = [q[k].lower() for q in data.get('presets', [])]; out += [f'two presets have the {k} {x}' for x in sorted({x for x in all_ if all_.count(x) > 1})]
    for q in data.get('movement', []):
        o = offer(f'movement {q["setting"]}', q)
        if o and q['setting'] not in {s['name'] for s in o.get('settings', [])}: out.append(f'movement names {q["setting"]}, which {o["name"]} does not have')
    mine = 'github:' + '/'.join(data['repository'].split('/')[3:5]) + '/'; seen = set()
    for q in data.get('provides', []):
        at = f'provides {q["specification"]} {q["version"]}'; o = offer(at, q)
        if o: settings(at, o, q.get('settings', {}))
        if (own := q['specification'].startswith(mine)) != ('file' in q): out.append(f'{at}: ' + ('this repository owns it, so file should say where it is' if own else 'only the repository that owns it can give its file'))
        if 'file' in q and not ((r / q['file']).is_file() and (r / q['file']).resolve().is_relative_to(r)): out.append(f'{at}: there is no {q["file"]}')
        key = q['specification'], q['version'], q['offer']['kind'], q['offer']['name']; out += [f'{at} is there twice for {q["offer"]["name"]}'] if key in seen else []; seen.add(key)
    for q in data.get('needs', []): offer(f'needs {q["specification"]}', q)
    return out

def fits(data, others):
    """For each thing an asset needs: whether one of the others provides it. Names and version numbers have to be the same, and nothing is guessed."""
    out = []
    for q in data.get('needs', []):
        same = [(d['name'], p) for d in others for p in d.get('provides', []) if p['specification'] == q['specification']]; good = [(n, p) for n, p in same if p['version'] in q['versions']]
        out.append({'offer': q['offer'], 'specification': q['specification'], 'versions': q['versions'], 'state': 'met' if good else 'missing', 'by': [{'asset': n, 'offer': p['offer'], 'version': p['version'], **({'settings': p['settings']} if 'settings' in p else {})} for n, p in good], 'other_versions': sorted({p['version'] for _, p in same if p['version'] not in q['versions']})})
    return out

def before(r, version):
    """The asset.json of the release before this version, or None."""
    old = [t for t in tags(r) if order(t[1:]) < order(version)]
    if not old: return None
    try: return json.loads(git(r, 'show', f'{max(old, key=lambda t: order(t[1:]))}:asset.json').stdout)
    except ValueError: return None

def silent(d, moving):
    """Controls that move something inside a part, but don't say so. A ready-made version would lose that without anyone knowing. `d` is an expanded recipe, and `moving` gives a repository's moving settings."""
    import recipe
    behind, plain, marked, out = {}, {c['as']: c['name'] for c in d.get('controls', [])}, {c['as'] for c in d.get('controls', []) if c.get('motion') or c.get('motion_lost')}, []
    source = lambda v: set().union(*(behind.get(x, {x}) for x in recipe.names_in(v[1:]))) if recipe.is_formula(v) else set().union(*map(source, v)) if isinstance(v, list) else set()   # the controls behind a formula
    for n, v in d.get('worked_out', {}).items(): behind[n] = source(v)
    for p in d.get('pieces', []):
        for q in [p, *p.get('then', [])]:
            where = d.get('parts', {}).get(q.get('part'))
            for s in sorted(moving(where.split('/')[0]) & set(q.get('settings', {}))) if where else ():
                by = source(q['settings'][s])   # once one of them says so, the rest only limit how far it goes
                out += [f'{plain[c]} moves {s} on {p["name"]}. Mark it with motion, or with motion_lost if ready-made versions cannot keep it' for c in sorted(by & set(plain)) if not by & marked]
    return out

def recipe_faults(r, data):
    """What's wrong with an asset's recipes, and the repositories they use."""
    import recipe
    out, uses = [], {'asset-format'} if data.get('recipes') else set(); moving = {}
    if data.get('recipes') and '$schema' in data and not since(data, 1, 4): out.append('it has recipes, so $schema should point to v1.4.0 or later')
    for f in data.get('recipes', []):
        try: d = recipe.whole(r / f, r.parent)
        except (recipe.Wrong, OSError, ValueError) as e: out.append(f'{f}: {e}'); continue
        if d.get('rigs') and '$schema' in data and not since(data, 1, 8): out.append(f'{f} has rigs, so $schema should point to v1.8.0 or later')
        if any('shift' in g for g in d.get('rigs', [])) and '$schema' in data and not since(data, 1, 10): out.append(f'{f} has a rig with shift, so $schema should point to v1.10.0 or later')
        if recipe.holds(d) and '$schema' in data and not since(data, 1, 11): out.append(f'{f} uses follows, sizes, or a place in another assembly, so $schema should point to v1.11.0 or later')
        if (any(recipe.meets(p) for p in d.get('assemblies', [])) or any('keeps' in p for p in d.get('places', [])) or any('above' in e or 'settle' in e for g in d.get('rigs', []) for e in g.get('sizes', {}).values())) and '$schema' in data and not since(data, 1, 12): out.append(f'{f} uses by, reach, above, settle or keeps, so $schema should point to v1.12.0 or later')
        if (any('look' in p for p in d.get('assemblies', [])) or any('looks' in g for g in d.get('rigs', []))) and '$schema' in data and not since(data, 1, 13): out.append(f'{f} uses look or looks, so $schema should point to v1.13.0 or later')
        if (any('up_to' in p for p in d.get('assemblies', [])) or any('clears' in p for p in d.get('places', [])) or any('rests' in p for p in d.get('pieces', []))) and '$schema' in data and not since(data, 1, 14): out.append(f'{f} uses up_to, clears or rests, so $schema should point to v1.14.0 or later')
        if ('wears' in d or 'wearer' in d) and '$schema' in data and not since(data, 1, 15): out.append(f'{f} uses wears or wearer, so $schema should point to v1.15.0 or later')
        if 'extends' in d and '$schema' in data and not since(data, 1, 9): out.append(f'{f} has extends, so $schema should point to v1.9.0 or later')
        wrong = recipe.faults(d, r.parent, r); out += [f'{f}: {w}' for w in wrong[:10]]
        if wrong: continue
        d = recipe.expand(d); uses |= recipe.folders(d) - {r.name}
        if since(data, 1, 6) and 'uses' not in d: out.append(f'{f}: it has no uses, so nothing says where its parts come from')
        if 'uses' in d and not since(data, 1, 6): out.append(f'{f} has uses, so $schema should point to v1.6.0 or later')
        out += [f'{f}: {n} comes from {recipe.source(ref)[0]}, which other people cannot get' for n, ref in d.get('uses', {}).items() if not recipe.source(ref)[0].startswith('github:')]
        if since(data, 1, 7): out += [f'{f}: {w}' for w in silent(d, lambda n: moving.setdefault(n, {m['setting'] for m in (read(r.parent / n)[0] or {}).get('movement', [])}))]
        offer = next((o for o in data.get('interface', {}).get('offers', []) if o['name'] == d['name'] and o['kind'] == 'collection'), None)
        if not offer: out.append(f'{f}: no Blender file here offers {d["name"]}. Build its adjustable file'); continue
        near = lambda s: {c['name']: tuple(round(float(c[k]), 4) for k in ('default', 'min', 'max')) for c in s if all(isinstance(c.get(k), (int, float)) for k in ('default', 'min', 'max'))}
        if {k: v for k, v in near(offer.get('settings', [])).items() if k != 'Shown'} != near(d.get('controls', [])) or {s['name']: s['choices'] for s in offer.get('settings', []) if 'choices' in s} != {c['name']: ['Off', 'On'] if c.get('on_off') else [q['name'] for q in c['choices']] for c in d.get('controls', []) if 'choices' in c or c.get('on_off')}: out.append(f'{f}: its controls are not the ones in {offer["file"]}. Build that file again')
    return out, uses

def garment_faults(r, data):
    """What's wrong with the garments in an asset, and the repositories they use."""
    import recipe
    out, uses = [], set(); rules = json.loads((Path(__file__).resolve().parent / 'recipe.schema.json').read_text(encoding='utf-8'))['$defs']; here = {p.name for p in r.glob('*.garment.json') if not p.name.startswith('.')}; told = data.get('garments', [])
    out += [f'{f} is not in garments' for f in sorted(here - set(told))] + [f'garments lists {f}, which is not here' for f in told if f not in here]
    if told and '$schema' in data and not since(data, 1, 15): out.append('it has garments, so $schema should point to v1.15.0 or later')
    for f in told:
        if f not in here: continue
        try: g = json.loads((r / f).read_text(encoding='utf-8'), object_pairs_hook=once)
        except ValueError as e: out.append(f'{f} is not valid JSON: {e}'); continue
        wrong = problems(g, rules['garment'], f, rules); out += wrong
        if wrong: continue
        from_ = g.get('uses', {}); uses |= set(from_) - {r.name}
        try: out += [f'{f}: {n} comes from {recipe.source(ref)[0]}, which other people cannot get' for n, ref in from_.items() if not recipe.source(ref)[0].startswith('github:')]
        except recipe.Wrong as e: out.append(f'{f}: {e}'); continue
        wants = [('node_group', w, n) for n, w in g.get('parts', {}).items()] + [('material', m['from'], m['name']) for m in g.get('materials', {}).values()] + [('object', p['mesh']['from'], p['mesh']['object']) for p in g['pieces'] if {'from', 'object'} <= set(p.get('mesh', {}))]; used = {w.split('/')[0] for _, w, _ in wants}
        out += [f'{f}: {n} is used, but uses does not say where it comes from' for n in sorted(used - set(from_) - {r.name})] + [f'{f}: uses lists {n}, but nothing here uses it' for n in sorted(set(from_) - used - {r.name})]
        for kind, where, name in dict.fromkeys(wants):
            n, file = where.split('/', 1); there = data if n == r.name else read(r.parent / n)[0]
            if there and 'interface' in there and not any((o['kind'], o['name'], o['file']) == (kind, name, file + '.blend') for o in there['interface']['offers']): out.append(f'{f}: {where} has no {kind.replace("_", " ")} called {name}')
    return out, uses

def look(folders):
    """What each asset offers, and any copies of its parts that it holds. Returns None without Blender."""
    exe = blender(); jobs = []
    if not exe: return None
    for r in folders:
        data = read(r)[0]; near = [r.parent / n.split('/')[1] for n in sorted(needs(data, True))]; jobs.append({'folder': str(r), 'title': data['title'], 'type': data['type'], 'parts': [str(p) for p in near if p.is_dir()], 'all': [str(r.parent / n) for n in sorted(reachable(r, data, True) - {r.name}) if (r.parent / n).is_dir()]})
    if not jobs: return {}
    with tempfile.TemporaryDirectory() as d:
        script, ask, result = Path(d) / 'look.py', Path(d) / 'in.json', Path(d) / 'out.json'; script.write_text(LOOK); ask.write_text(json.dumps(jobs))
        done = subprocess.run([exe, '-b', '--factory-startup', '--python-exit-code', '1', '-P', str(script), '--', str(ask), str(result)], capture_output=True, text=True)
        if done.returncode or not result.exists(): sys.exit('Blender could not describe the files:\n' + done.stdout[-800:] + done.stderr[-800:])
        out = json.loads(result.read_text())
    for r in folders: name_choices(r, read(r)[0], out[str(r)]['interface'])
    return out

def name_choices(r, data, interface):
    """Blender only stores the number of a choice, so what each one means comes from the recipe."""
    import recipe
    for f in data.get('recipes', []):
        try: d = recipe.whole(r / f, r.parent)
        except (recipe.Wrong, OSError): continue   # check says what's wrong with it
        named = {c['name']: ['Off', 'On'] if c.get('on_off') else [q['name'] for q in c['choices']] for c in d.get('controls', []) if c.get('on_off') or 'choices' in c}
        for o in (interface or {}).get('offers', []):
            if o['name'] == d.get('name') and o['kind'] == 'collection' and d.get('rigs'): o['rigs'] = [{'name': g['name'], 'poses': list(g.get('poses', {})), 'limits': bool(g.get('limits')), **({'sizes': list(g['sizes'])} if 'sizes' in g else {})} for g in d['rigs']]
            if o['name'] == d.get('name') and o['kind'] == 'collection': o['settings'] = [{**{k: v for k, v in s.items() if k != 'description'}, 'choices': named[s['name']], **({'description': s['description']} if 'description' in s else {})} if s['name'] in named else s for s in o.get('settings', [])]

def reachable(folder, data, build=False):
    """Every repository that comes with what it opens, or with what it is built from too. A linked part brings its own links with it."""
    out, queue = set(), [n.split('/')[1] for n in needs(data, build)]
    while queue:
        n = queue.pop()
        if n in out: continue
        out.add(n); there = read(folder.parent / n)[0]; queue += [x.split('/')[1] for x in needs(there, build)] if there else []
    return out

def pretty(v, at=0, width=140):
    """JSON with short things on one line."""
    line = json.dumps(v, ensure_ascii=False)
    if not isinstance(v, (dict, list)) or at and len(line) + at <= width: return line
    pad = ' ' * (at + 2); rows = [pad + (json.dumps(k, ensure_ascii=False) + ': ' + pretty(x, at + 2, width)) for k, x in v.items()] if isinstance(v, dict) else [pad + pretty(x, at + 2, width) for x in v]
    return ('{' if isinstance(v, dict) else '[') + '\n' + ',\n'.join(rows) + '\n' + ' ' * at + ('}' if isinstance(v, dict) else ']')

def newest_parts(r, data):
    """The dependency lists for an asset whose recipes or garments say where everything comes from: each part at the version beside it, which should be the latest. None for other assets."""
    import recipe
    each = [recipe.expand(recipe.whole(r / f, r.parent)) for f in data.get('recipes', [])]
    try: worn = [json.loads((r / f).read_text(encoding='utf-8')) for f in data.get('garments', [])]; needs_ = set(recipe.sources([(f, None, g) for f, g in zip(data.get('garments', []), worn)])) - {r.name}   # clothes can't be worn without these, so they go in open
    except (recipe.Wrong, OSError, ValueError) as e: sys.exit(f'{r.name}: {e}')
    if not each and not worn or not all('uses' in d for d in each): return None
    made = recipe.sources([(f, None, d) for f, d in zip(data.get('recipes', []), each)]); from_ = recipe.sources([*((f, None, d) for f, d in zip(data.get('recipes', []), each)), *((f, None, g) for f, g in zip(data.get('garments', []), worn))]); from_.pop(r.name, None); made.pop(r.name, None)
    private = [n for n, ref in from_.items() if not recipe.source(ref)[0].startswith('github:')]
    if private: sys.exit(f'{private[0]} comes from {recipe.source(from_[private[0]])[0]}, so this cannot be published and asset.json cannot list it')
    lost = [n for n in from_ if not read(r.parent / n)[0]]
    if lost: sys.exit(f'{lost[0]} is not beside it, so its version is not known')
    at = {n: (recipe.source(ref)[0][7:], read(r.parent / n)[0]['version']) for n, ref in from_.items()}; seen = used_by_files([r])
    if seen is None: sys.exit('Blender was not found. Set BLENDER to the program.')
    opened = {Path(t).relative_to(r.parent).parts[0] for f in seen.values() for t in f or [] if Path(t).is_relative_to(r.parent) and not Path(t).is_relative_to(r)}
    if not each:   # what a garment's file links to isn't in any recipe, so it's named by its own asset.json
        for n in sorted(opened - set(at)):
            d = read(r.parent / n)[0]
            if not d: sys.exit(f'{n} is not beside it, so its version is not known')
            at[n] = '/'.join(d['repository'].split('/')[3:5]), d['version']
        return {**data.get('dependencies', {}), 'open': dict(at[n] for n in sorted(at))}
    tool = re.search(r"^VERSION = '([\d.]+)'", (Path(__file__).resolve().parent / 'compile.py').read_text(encoding='utf-8'), re.M)[1]
    return {'open': dict(at[n] for n in sorted(at) if n in opened | needs_), 'build': dict(sorted([*(at[n] for n in made), ('StoryUniverseStudio/asset-format', tool)]))}

def catalogue(library):
    """Every asset in a folder, what it was made with, and what uses it."""
    out = {}
    for p in sorted(Path(library).resolve().iterdir()):
        d = read(p)[0] if (p / 'asset.json').is_file() else None
        if d: out[p.name] = {'title': d['title'], 'version': d['version'], 'type': d['type'], 'from': 'github:' + '/'.join(d['repository'].split('/')[3:5]), 'made_with': {n.split('/')[1]: v for n, v in sorted(needs(d, True).items()) if not n.endswith('/asset-format')}, 'used_by': []}
    for n, e in out.items():
        for part in e['made_with']:
            if part in out: out[part]['used_by'].append(n)
        old = {k: [v, out[k]['version']] for k, v in e['made_with'].items() if k in out and out[k]['version'] != v}
        if old: e['older_parts'] = old
    return out

def describe(folder, write):
    r = Path(folder).resolve(); data, bad = read(r)
    if bad: sys.exit(f'{r.name}: ' + '; '.join(bad))
    seen = look([r])
    if seen is None: sys.exit('Blender was not found. Set BLENDER to the program.')
    seen = seen[str(r)]; [print(f'- {b}', file=sys.stderr) for b in seen['faults']]; [print(f'. {b}', file=sys.stderr) for b in seen['notes']]
    if not seen['interface']: return 1
    new = dict(seen['interface']); kept = data.get('interface', {}).get('attachments')
    if kept: new['attachments'] = kept
    if not write: print(pretty(new)); return 0
    data['interface'] = new; lists = newest_parts(r, data)
    if lists: data['dependencies'] = lists
    (r / 'asset.json').write_text(pretty(data) + '\n', encoding='utf-8'); print(f'wrote interface{" and dependencies" if lists else ""} in {r.name}/asset.json'); return 0

def check(folders):
    folders = [Path(f).resolve() for f in folders]; seen = used_by_files(folders); bad_total = 0; abouts = {f: read(f) for f in folders}; looked = look([f for f, (d, b) in abouts.items() if d and not b and follows_links(d)])
    for r in folders:
        data, bad = read(r); notes = []
        if data and not bad:
            deps = data.get('dependencies', {}); short = {k: {n.split('/')[1]: v for n, v in deps.get(k, {}).items()} for k in ('open', 'build')}
            if data['name'] != r.name: bad.append(f"name is {data['name']}, but the folder is {r.name}")
            if data['repository'].split('/')[4] != data['name']: bad.append('repository and name do not match')
            if data['name'] in {**short['open'], **short['build']}: bad.append('it depends on itself')
            bad += [f'{n} has two different versions' for n in short['open'] if short['build'].get(n, short['open'][n]) != short['open'][n]]
            if 'thumbnail' in data: bad += thumbnail_faults(r, data['thumbnail'])
            # files that belong in the release
            listed = data.get('release_files', {}); tracked = set(git(r, 'ls-files', '-z').stdout.split('\0')) if (r / '.git').exists() else set()
            for path, want in listed.items():
                if path in tracked: bad.append(f'{path} is in release_files, but it is also in git')
                if not (r / path).exists(): notes.append(f'{path} is in the release and is not here, so it was not checked')
                elif (r / path).stat().st_size != want['size'] or digest(r / path) != want['sha256']: bad.append(f'{path} does not match its size and checksum in release_files')
            if len({release_name(p).lower() for p in listed}) != len(listed): bad.append('two release_files would get the same name in the release')
            for p in r.rglob('*'):
                if '.git' not in p.relative_to(r).parts and not p.name.startswith('._') and p.is_file() and p.stat().st_size > TOO_BIG and p.relative_to(r).as_posix() not in listed: bad.append(f'{p.name} is too big for git, but release_files does not list it')
            # git tag
            if (r / '.git').exists():
                have = tags(r); newest = max(have, key=lambda t: tuple(map(int, t[1:].split('.'))), default=None)
                if newest != 'v' + data['version']: bad.append(f"version is {data['version']}, but the newest git tag is {newest}")
                elif git(r, 'show', f'{newest}:asset.json').stdout != (r / 'asset.json').read_text(encoding='utf-8'): bad.append(f'asset.json has changed since {newest}')
            wrong, garment_uses = garment_faults(r, data); bad += wrong
            # what the Blender files and garments point to
            if seen is None: notes.append('Blender was not found, so its files were not checked')
            else:
                need = set(garment_uses)
                for f, targets in seen.items():
                    if Path(f).is_relative_to(r):
                        if targets is None: bad.append(f'{Path(f).name} did not open'); continue
                        for t in map(Path, targets):
                            if not t.exists(): bad.append(f'{Path(f).name} points to a missing file, {t.name}')
                            if t.is_relative_to(r): continue
                            if t.is_relative_to(r.parent): need.add(t.relative_to(r.parent).parts[0])
                            else: bad.append(f'{Path(f).name} points outside the asset folders, to {t.name}')
                bad += [f'files open {n}, but dependencies.open does not list it' for n in sorted(need - reachable(r, data))]
                bad += [f'dependencies.open lists {n}, but no file uses it' for n in sorted(set(short['open']) - need)]
            bad += named_faults(r, data)
            # links and interface
            told = data.get('interface')
            if told:
                names = {s['name'] for o in told['offers'] for s in o.get('settings', [])}; bad += [f"attachment {a['name']} is on {a['of']}, which is not in offers" for a in told.get('attachments', []) if 'of' in a and a['of'] not in {o['name'] for o in told['offers']}]; bad += [f"attachment {a['name']} moves with {n}, which is not a setting" for a in told.get('attachments', []) for n in a.get('moves_with', []) if n not in names]
            if not follows_links(data): notes.append('it uses a format older than 1.3.0, so copies of its parts were not looked for')
            elif looked is not None:
                saw = looked[str(r)]; bad += saw['faults']; notes += saw['notes']
                if not told: bad.append('it has no interface. Run asset_tool.py describe --write')
                elif saw['interface'] and {k: v for k, v in told.items() if k != 'attachments'} != saw['interface']: bad.append('interface does not match the Blender files. Run asset_tool.py describe --write')
                old = before(r, data['version']) or {}; lost = (breaks(old.get('interface', {}), told) if told else []) + lost_names(old, data); kept = old.get('version', '').split('.')[0] == data['version'].split('.')[0]
                if lost: (bad if kept and since(data, 1, 6) else notes).extend(f'since version {old["version"]}, {x}. Anything that uses it could break' for x in lost)
            # what the scripts mention
            code = '\n'.join(p.read_text(encoding='utf-8') for p in sorted((r / 'source').glob('*.py')) if not p.name.startswith('._')) if (r / 'source').is_dir() else ''
            wrong, uses = recipe_faults(r, data); bad += wrong
            near = {p.name for p in r.parent.iterdir() if p.is_dir() and not p.name.startswith('.')} | set(short['build']); near.discard(r.name)
            need = {n for n in near if re.search(rf"""['"]{re.escape(n)}['"/]""", code)} | uses
            bad += [f'{"scripts" if n not in uses else "recipes"} use {n}, but dependencies.build does not list it' for n in sorted(need - set(short['build']))]
            bad += [f'dependencies.build lists {n}, but no script or recipe uses it' for n in sorted(set(short['build']) - need)]
            # the versions exist, and match what is beside it
            for n, v in sorted({**short['build'], **short['open']}.items()):
                d = r.parent / n
                if not (d / '.git').exists(): notes.append(f'{n} is not beside it, so its version was not checked'); continue
                if 'v' + v not in tags(d) and git(d, 'rev-parse', '--is-shallow-repository').stdout.strip() == 'true': notes.append(f'{n} was downloaded without its older versions, so {v} was not checked'); continue
                if 'v' + v not in tags(d): bad.append(f'{n} has no version {v}'); continue
                there = read(d)[0]
                if follows_links(data) and there and there['version'].split('.')[0] != v.split('.')[0]: bad.append(f"{n} is now version {there['version']}, which may not fit something made with {v}"); continue
                if git(d, 'diff', '--quiet', 'v' + v, 'HEAD', '--', '*.blend', 'maps').returncode or release_list(d, 'v' + v) != release_list(d, 'HEAD'): notes.append(f'{n} has changed since version {v}, which this was made with')
        print(('FAIL ' if bad else 'ok   ') + r.name + ''.join(f'\n     - {b}' for b in bad) + ''.join(f'\n     . {n}' for n in notes)); bad_total += bool(bad)
    return 1 if bad_total else 0

def needs(data, build):
    d = data.get('dependencies', {}); return {**(d.get('build', {}) if build else {}), **d.get('open', {})}

RAW = 'https://raw.githubusercontent.com/{}/v{}/asset.json'
order = lambda v: tuple(map(int, v.split('.')))

def about(n, v):
    """The asset.json of a version that isn't here yet."""
    try:
        with urllib.request.urlopen(RAW.format(n, v), timeout=60) as r: data = json.loads(r.read(), object_pairs_hook=once)
        return data if not problems(data) else None
    except (OSError, ValueError): return None

def walk(folder, build, get):
    """Follow what an asset needs, then use the newest version of each that anything asks for.
    Versions with the same first number work together. The build list is only followed for the asset itself."""
    folder = Path(folder).resolve(); data, bad = read(folder)
    if bad: sys.exit(f'{folder.name}: ' + '; '.join(bad))
    queue, wants, done_, failed = [(n, v, folder.name) for n, v in needs(data, build).items()], {}, set(), 0
    if not queue: print(f'{folder.name} needs no other repositories.')
    failed |= big_files(folder, data, get)
    while queue:   # first find out everything that is wanted
        n, v, by = queue.pop(0); d = folder.parent / n.split('/')[1]
        if d == folder: continue
        wants.setdefault(n.lower(), []).append((n, v, by)); key = n.lower(), None if d.exists() else v
        if key in done_: continue
        done_.add(key); there = read(d) if d.exists() else (about(n, v), []) if get else (None, [])
        if there[0] and not there[1]: queue += [(a, b, n.split('/')[1]) for a, b in needs(there[0], False).items()]
    for asked in wants.values():
        n, v, by = max(asked, key=lambda a: order(a[1])); d = folder.parent / n.split('/')[1]; other = next((a for a in asked if order(a[1])[0] != order(v)[0]), None)
        if other: print(f'CONFLICT  {n}: {by} wants {v}, but {other[2]} wants {other[1]}'); failed = 1; continue
        state = 'missing'
        if d.exists():
            there, wrong = read(d); origin = git(d, 'remote', 'get-url', 'origin').stdout.strip().lower() if (d / '.git').exists() else ''
            if origin and not re.search(rf"[/:]{re.escape(n.lower())}(\.git)?/?$", origin): print(f'PROBLEM   {d.name} is already there, but it is a different repository'); failed = 1; continue
            at = there['version'] if there and not wrong else next((t[1:] for t in sorted(git(d, 'tag', '--points-at', 'HEAD').stdout.split()) if re.fullmatch(r'v\d+\.\d+\.\d+', t)), None)
            fits = bool(at) and order(at)[0] == order(v)[0] and order(at) >= order(v); state = 'present' if at == v else f"version {at or 'unknown'} is already there" + (', and works too' if fits else '')
            if not fits: failed = failed or int(get)
        elif get:
            print(f'getting   {n} {v} ...', flush=True)
            done = subprocess.run(['git', '-c', 'advice.detachedHead=false', 'clone', '-q', '--depth', '1', '--branch', 'v' + v, f'https://github.com/{n}.git', str(d)], capture_output=True, text=True, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
            if done.returncode: print(f'FAILED    {n} {v}: {done.stderr.strip()[-300:]}'); failed = 1; continue
            state = 'downloaded'
        print(f'{n} {v}  (for {by}): {state}')
        if d.exists():
            there, wrong = read(d)
            if there and not wrong and order(there['version']) >= order(v): failed |= big_files(d, there, get)
    if failed and get: print('Nothing that was already there was changed. Move or update those folders yourself, then run this again.')
    return failed

if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if x not in ('--build', '--write')]; b = '--build' in sys.argv; w = '--write' in sys.argv
    if len(a) == 2 and a[0] == 'describe' and not b: sys.exit(describe(a[1], w))
    if w: sys.exit(__doc__)
    if len(a) == 2 and a[0] == 'catalogue' and not b: print(pretty(catalogue(a[1]))); sys.exit()
    if len(a) >= 3 and a[0] == 'fits' and not b:
        got = [read(x) for x in a[1:]]; wrong = [f'{x}: {"; ".join(p)}' for x, (_, p) in zip(a[1:], got) if p]
        if wrong: sys.exit('\n'.join(wrong))
        ans = fits(got[0][0], [d for d, _ in got[1:]]); print(pretty(ans)); sys.exit(int(any(q['state'] != 'met' for q in ans)))
    if len(a) >= 2 and a[0] == 'check' and not b: sys.exit(check(a[1:]))
    if len(a) == 2 and a[0] in ('fetch', 'tree'): sys.exit(walk(a[1], b, a[0] == 'fetch'))
    sys.exit(__doc__)

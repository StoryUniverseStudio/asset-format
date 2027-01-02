"""Turns a recipe into Blender files. This is the only program that builds assemblies: a recipe is data and holds no code.

    blender -b --factory-startup --python-exit-code 1 -P compile.py -- RECIPE.json [--library FOLDER] [--out FOLDER] [--make adjustable] [--make "Name:Hero"] ...

--library is where the repositories sit side by side: without it, the folder above the recipe's own. --out is where the files go: without it, beside the recipe.
Without --make, it makes the adjustable file and every ready-made one. RECIPES.md describes recipes.

Give it an asset.json instead to make a part's presets: compile.py -- leather-strap/asset.json --make "Belt 1000:Hero"
"""
import ast, re, json, math, os, sys
import bmesh, bpy
import numpy as np
from mathutils import Matrix, Vector
sys.dont_write_bytecode = True   # the cache would hold folder paths
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recipe as recipes
from recipe import CALLS, Wrong, inside, is_formula, names_in, work_out

VERSION = '1.16.0'   # the same as the asset-format release it comes in
LEVELS = {'Hero': 1, 'Standard': 2, 'Background': 3}
UNITS = {'m': 'DISTANCE', 'rad': 'ANGLE', 'share': 'FACTOR', None: 'NONE'}


def stop(text): raise Wrong(text)


def safe(where):
    if not inside(where): stop(f'{where} is outside the library')
    return where


def words(c):   # what each number of a control means, for its tooltip. Never a menu on the control itself: adding or removing one makes Blender drop the choices saved in files that link to it
    each = [(0, 'off'), (1, 'on')] if c.get('on_off') else [(q['value'], q['name']) for q in c.get('choices', [])]
    return ', '.join(f'{v} {n}' for v, n in each)


def renamed(n, old, new): return new if n == old else f'{new}, {n.removeprefix(old + ", ")}'


def sized(o, g, q):   # a pose between two others, for something of the size asked for
    how = g['sizes'][q['pose']]; e = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones; long = (o.matrix_world @ e[how['from']].head - o.matrix_world @ e[how['to']].head).length; want = q['size'] / long; steps = sorted((v, k) for k, v in how['poses'].items())
    if not steps[0][0] - 1e-6 <= want <= steps[-1][0] + 1e-6: stop(f'{o.name}: {q["pose"]} takes {steps[0][0] * long:.4f} to {steps[-1][0] * long:.4f} m at this size of body, not {q["size"]:g}')
    return between(g, steps, want)


def between(g, steps, want):   # the pose at one number along a set of them
    i = next((k for k in range(1, len(steps)) if want <= steps[k][0]), len(steps) - 1); (a, x), (b, y) = steps[i - 1], steps[i]; t = min(1., max(0., (want - a) / (b - a))); return {n: [u + (w - u) * t for u, w in zip(g['poses'][x][n], g['poses'][y][n])] for n in g['poses'][x]}


class Assembly:
    """One recipe, being built. With `level` None it's adjustable, and formulas become drivers."""
    def __init__(self, recipe, library, title=None, level=None, settings=None, swap=None, inside=None, called=None, pose=None):
        self.swap = swap or {}; self.inside, self.called = inside, called or recipe['name']; self.fixed = {}; self.parts_of = []; self.r, self.library, self.level, self.live = recipe, library, level, level is None; self.name = recipe['name']; self.title = title or self.name
        self.controls = recipe.get('controls', []); names = {c['name'] for c in self.controls}; lost = set(settings or {}) - names
        if lost: stop(f'{self.title} sets {sorted(lost)}, which it does not have')
        given = dict(settings or {})
        if level and 'Detail' in names: given['Detail'] = LEVELS[level]
        self.known = {c['as']: given.get(c['name'], c['default']) for c in self.controls}
        self.loaded = inside.loaded if inside else {}; self.fixed_numbers = {k: self.stored(k, v) for k, v in recipe.get('read', {}).items()}; self.known |= self.fixed_numbers
        for k, v in recipe.get('worked_out', {}).items(): self.known[k] = self.number(v)
        self.all_tries = self.tries()
        self.pieces = {}; self.rigs = {}; self.still = {}; self.theirs = {}; self.roots = {}; self.has = {}; self.within = {}; self.again = []; self.tops = {}; self.rests = None; self.higher = {}; self.aside = []; self.starts = {}; self.pose = pose or {}; self.places = {}; self.cols = {}; self.curves = {}; self.recipes = {}

    # -- values
    def tries(self):   # the numbers a formula could see: as it is now, all controls at one end, and each whole-number control at every step
        base = {c['as']: self.known[c['as']] for c in self.controls}; out = [dict(base)]
        if self.live:
            out += [{c['as']: c[k] for c in self.controls} for k in ('min', 'max')]
            for c in self.controls:
                if all(isinstance(c[k], int) for k in ('default', 'min', 'max')) and c['max'] - c['min'] <= 100: out += [{**base, c['as']: i} for i in range(c['min'], c['max'] + 1)]
        for known in out:
            known |= self.fixed_numbers
            for k, v in self.r.get('worked_out', {}).items(): known[k] = work_out(v[1:], known) if is_formula(v) else v
        return out

    def menu(self, q, v, where):   # the word a menu formula picks. Blender quietly uses the first word if the number isn't one of the menu's own
        words = {e.value: e.identifier for e in q.bl_rna.properties['value'].enum_items}
        for known in self.all_tries:
            x = work_out(v[1:], known)
            if x not in words: stop(f'{where} is "{v}", which can give {x:g}. This menu only has ' + ', '.join(f'{k} {w}' for k, w in words.items()))
        return words[self.number(v)]

    def number(self, v): return work_out(v[1:], self.known) if is_formula(v) else [self.number(x) for x in v] if isinstance(v, list) else v

    def drive(self, owner, path, index, formula):
        d = (owner.driver_add(path, index) if index >= 0 else owner.driver_add(path)).driver; d.type = 'SCRIPTED'
        if len(formula) > 255: stop(f'this formula is too long for Blender, so move some of it to worked_out: {formula[:80]}...')
        for n in sorted(names_in(formula)):
            v = d.variables.new(); v.name = n; mine = {c['as']: c['name'] for c in self.controls} | {'VIS': 'Shown'}
            v.targets[0].id, v.targets[0].data_path = (self.root, f'["{mine[n]}"]') if n in mine else (self.workings, f'["{n}"]')
        d.expression = formula

    def put(self, owner, path, index, v):   # sets one number, and ties it to the controls if it's a formula
        x = self.number(v); at = getattr(owner, path)
        if index >= 0: at[index] = x
        else: setattr(owner, path, x)
        if self.level and is_formula(v): self.again.append([v, x, lambda y: at.__setitem__(index, y) if index >= 0 else setattr(owner, path, y)])
        if self.live and is_formula(v): self.drive(owner, path, index, v[1:])

    def retune(self, settings):   # gives a ready-made version other settings before its shapes are fixed
        mine = {c['name']: c['as'] for c in self.controls}; self.known |= {mine[k]: v for k, v in settings.items()}
        for k, v in self.r.get('worked_out', {}).items(): self.known[k] = self.number(v)
        for e in self.again:
            x = self.number(e[0])
            if x != e[1]: e[2](x); e[1] = x

    # -- things from other files
    def load(self, where, kind, name):
        path = os.path.join(self.library, safe(where))
        path += '.blend'
        if (path, kind, name) not in self.loaded:
            if not os.path.exists(path): stop(f'missing {where}.blend. Get it with asset_tool.py fetch')
            with bpy.data.libraries.load(path, link=True) as (src, dst):
                if name not in getattr(src, kind): stop(f'{where}.blend has no {name}')
                setattr(dst, kind, [name])
            self.loaded[path, kind, name] = getattr(dst, kind)[0]
        return self.loaded[path, kind, name]

    def stored(self, name, how):   # a number that a part's own file carries
        o = self.load(how['from'], 'objects', how['object']); v = o.get(how['property'])
        if v is None: stop(f'{name}: {how["object"]} has no property called {how["property"]}')
        if 'index' in how:
            if not hasattr(v, '__len__') or how['index'] >= len(v): stop(f'{name}: {how["property"]} has no number {how["index"]}')
            v = v[how['index']]
        if isinstance(v, bool) or not isinstance(v, (int, float)): stop(f'{name}: {how["property"]} is not a number')
        return v

    def part(self, name):
        if name not in self.r['parts']: stop(f'{name} is not in parts')
        return self.load(self.r['parts'][name], 'node_groups', name)

    def material(self, name):   # a ready-made version can swap some materials for others
        name = self.swap.get(name, name)
        if name not in self.r['materials']: stop(f'{name} is not in materials')
        safe(self.r['materials'][name]); return self.load(recipes.material_file(self.library, self.r['materials'][name], self.level).relative_to(self.library).as_posix()[:-6], 'materials', name)

    def thing(self, v):   # what a setting refers to
        (kind, name), = v.items()
        if kind == 'material': return self.material(name)
        if kind == 'collection': return self.cols[name]
        if kind == 'piece': return self.pieces[name]
        if kind == 'rig': return self.rigs[name]
        if kind == 'unshifted': return self.still[name]
        if kind == 'assembly': return self.root
        if kind == 'curve': return self.curves[name]
        stop(f'nothing is called {kind}')

    # -- building
    def named(self, p):   # a piece's full name. Inside another assembly, it starts with the name it has there
        n = self.r.get('prefix', f'{self.name}, ') + p['name']; return p.get('full_name', n) if not self.inside else renamed(n, self.name, self.called)

    def collection(self, name, parent):
        c = bpy.data.collections.new(name); parent.children.link(c); return c

    def empty(self, name, col, size=.1):
        o = bpy.data.objects.new(name, None); o.empty_display_size = size; col.objects.link(o); return o

    def place_it(self, o, p):   # `at` is a point, and x and y are which way its own X and Y point. Or `turn`, angles round X, Y and Z
        if 'turn' in p:
            for i, v in enumerate(p['turn']): self.put(o, 'rotation_euler', i, v)
        else: x, y = Vector(p.get('x', (1, 0, 0))), Vector(p.get('y', (0, 1, 0))); o.rotation_euler = Matrix((x, y, x.cross(y))).transposed().to_euler()
        for i, v in enumerate(p.get('at', (0, 0, 0))): self.put(o, 'location', i, v)
        for i, v in enumerate(p.get('scale', ())): self.put(o, 'scale', i, v)

    def modifier(self, o, part, settings, materials=None):
        g = self.part(part) if isinstance(part, str) else part; md = o.modifiers.new(g.name, 'NODES'); md.node_group = g; ids = {s.name: s for s in g.interface.items_tree if s.item_type == 'SOCKET' and s.in_out == 'INPUT'}
        todo = dict(settings)
        if 'Detail' in ids and (self.level or 'Detail' not in todo): todo['Detail'] = max(self.level or 'Standard', todo.get('Detail'), key=lambda l: list(LEVELS).index(l) if l in LEVELS else -1)   # a piece that names its own detail, such as a board under a floor, is never made finer than that
        for n, m in (materials or {}).items(): todo[n] = self.choice(m) if 'choose' in m else {'material': m}
        for n, v in todo.items():
            if n not in ids: stop(f'{g.name} has no setting called {n}')
            s = ids[n]; q = getattr(md.properties.inputs, s.identifier)
            if isinstance(v, bpy.types.ID): q.value = v
            elif isinstance(v, dict): q.value = self.thing(v)
            elif isinstance(v, list): q.value = self.number(v); [self.drive(o, f'modifiers["{md.name}"].properties.inputs.{s.identifier}.value', i, x[1:]) for i, x in enumerate(v) if self.live and is_formula(x)]
            elif is_formula(v):
                x = self.number(v); fit = {'NodeSocketBool': bool, 'NodeSocketInt': lambda y: int(round(y))}.get(s.socket_type, float)
                if s.socket_type == 'NodeSocketMenu': q.value = self.menu(q, v, f'{o.name}, {g.name}: {n}')
                else:
                    q.value = fit(x)
                    if self.level: self.again.append([v, x, lambda y, q=q, fit=fit, o=o: (setattr(q, 'value', fit(y)), o.update_tag())])
                if self.live: self.drive(o, f'modifiers["{md.name}"].properties.inputs.{s.identifier}.value', -1, v[1:])
            else: q.value = v
        for s in ids.values():
            if s.socket_type == 'NodeSocketMaterial' and getattr(md.properties.inputs, s.identifier).value is None: stop(f'{o.name}: nothing says which material {g.name} uses for {s.name}')
        return md

    def choice(self, c):   # a stand-in, which the Material choices group swaps for whichever one is chosen
        k = (c['choose'], tuple(c['from']))
        if k not in self.recipes: self.recipes[k] = bpy.data.materials.new(f'{c["from"][0]} (chosen by a setting)')
        return self.recipes[k]

    def choices(self):
        g = bpy.data.node_groups.new(f'{self.name} material choices', 'GeometryNodeTree'); g.is_modifier = True; link = g.links.new; sockets = {}
        for way in ('OUTPUT', 'INPUT'): g.interface.new_socket('Geometry', in_out=way, socket_type='NodeSocketGeometry')
        for f in dict.fromkeys(k[0] for k in self.recipes): sockets[f] = f'Choice {len(sockets) + 1}'; g.interface.new_socket(sockets[f], in_out='INPUT', socket_type='NodeSocketInt')
        start, end = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput'); start.location = (-400, 0); geo = start.outputs['Geometry']
        for i, ((f, names), stand_in) in enumerate(self.recipes.items()):
            n = g.nodes.new('GeometryNodeIndexSwitch'); n.data_type = 'MATERIAL'; [n.index_switch_items.new() for _ in names[2:]]; link(start.outputs[sockets[f]], n.inputs[0]); n.location = (i * 260, -300)
            for j, m in enumerate(names): n.inputs[j + 1].default_value = self.material(m)
            r = g.nodes.new('GeometryNodeReplaceMaterial'); r.location = (i * 260 + 130, 0); link(geo, r.inputs['Geometry']); r.inputs['Old'].default_value = stand_in; link(n.outputs[0], r.inputs['New']); geo = r.outputs[0]
        end.location = (len(self.recipes) * 260 + 200, 0); link(geo, end.inputs[0]); return g, {s: f for f, s in sockets.items()}

    def line(self, name, c):   # a curved line. Each point is a place and its two handles, or only a place where the line is straight
        d = bpy.data.curves.new(name, 'CURVE'); d.dimensions = '3D'; d.resolution_u = c.get('resolution', 12); curved = isinstance(c['points'][0][0], list); soft = c.get('smooth', False); s = d.splines.new('BEZIER' if curved else 'NURBS' if soft else 'POLY'); points = s.bezier_points if curved else s.points; points.add(len(c['points']) - 1); s.use_cyclic_u = c.get('closed', False)
        if soft:
            s.order_u = 4; s.use_endpoint_u = not s.use_cyclic_u   # it starts and ends exactly on its first and last points
            for q in points: q.co[3] = 1
        for i, (p, point) in enumerate(zip(points, c['points'])):
            if curved: p.handle_left_type = p.handle_right_type = 'FREE'
            for part, xyz in zip(('co', 'handle_left', 'handle_right'), point if curved else [point]):
                for a, v in enumerate(xyz):
                    getattr(p, part)[a] = self.number(v)
                    if self.live and is_formula(v): self.drive(d, f'splines[0].{"bezier_points" if curved else "points"}[{i}].{part}', a, v[1:])
        return d

    # -- what things hang on
    def holder(self, p):   # a place here, a place in an assembly that is already here, or the assembly itself
        on = p.get('on')
        if isinstance(on, dict): return self.theirs[on['assembly']](on['place'])
        return self.places[on] if on else self.root

    def showing(self, p):   # what hangs on another assembly is hidden along with it
        mine = p.get('show', 1); on = p.get('on')
        if not isinstance(on, dict): return mine
        up = self.showing(next(q for q in self.r['assemblies'] if q['name'] == on['assembly'])); each = [v for v in (mine, up) if v != 1]; return each[0] if len(each) == 1 else '=' + '*'.join(f'({v[1:] if is_formula(v) else v})' for v in each) if each else 1

    def follow(self, p):   # a place that goes with a bone. Blender counts from the end of the bone, and recipes from its start
        o, f = self.places[p['name']], p['follows']; g = next(g for g in self.r['rigs'] if g['name'] == f['rig']); rig = self.rigs[f['rig']]; b = self.bone(g, f['bone']); long = b.bone.length; turns = g.get('angles', {}); mine = {c['as']: c['name'] for c in self.controls}
        if 'from' in f:   # turns with one bone and starts at another, which takes a second empty
            h = self.starts[p['name']] = self.empty(f'{o.name}, start', self.top, .01); h.hide_set(True); c = h.constraints.new('COPY_LOCATION'); c.target = rig; c.subtarget = self.bone(g, f['from']).name; o.parent = h; long = 0.
        else: h = o
        h.parent = rig; h.parent_type = 'BONE'; h.parent_bone = b.name
        class Swap(ast.NodeTransformer):
            def visit_Name(_, n): return ast.parse(f'degrees({n.id})', mode='eval').body if n.id in turns else n if self.live or n.id not in self.known else ast.Constant(self.known[n.id])
        for i, v in enumerate(p.get('at', (0, 0, 0))):
            text = ast.unparse(Swap().visit(ast.parse(v[1:] if is_formula(v) else repr(float(v)), mode='eval'))); less = f'-{long!r}' if i == 1 and long else ''; text = f'LONG*({text}){less}' if 'to' in f else f'{text}{less}'
            if len(text) > 255: stop(f'{p["name"]}: a formula is too long for Blender, so move some of it to worked_out: {v[:80]}...')
            d = o.driver_add('location', i).driver; d.type = 'SCRIPTED'
            for n in sorted(names_in(text)):
                w = d.variables.new(); w.name = n; t = w.targets[0]
                if n == 'LONG':
                    w.type = 'LOC_DIFF'
                    for t, name in zip(w.targets, (f['bone'], f['to'])): t.id = rig; t.bone_target = self.bone(g, name).name; t.transform_space = 'WORLD_SPACE'
                elif n in turns: w.type = 'TRANSFORMS'; t.id = rig; t.bone_target = self.bone(g, turns[n]['bone']).name; t.transform_type = 'ROT_' + turns[n]['axis'].upper(); t.transform_space = 'LOCAL_SPACE'; t.rotation_mode = 'YXZ'
                else: t.id, t.data_path = (self.root, f'["{mine[n]}"]') if n in mine else (self.workings, f'["{n}"]')
            d.expression = text

    def settle(self):   # a ready-made version has no bones, so its places stay where the pose put them
        follows = [self.places[p['name']] for p in self.r.get('places', []) if 'follows' in p]
        if not follows: return
        bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); at = [(o, self.root.evaluated_get(dg).matrix_world.inverted() @ o.evaluated_get(dg).matrix_world) for o in follows]
        for o, m in at: o.animation_data_clear(); o.parent_type = 'OBJECT'; o.parent_bone = ''; o.parent = self.root; o.matrix_basis = m
        for h in self.starts.values(): bpy.data.objects.remove(h)
        self.starts = {}

    # -- rigs
    def rig(self, g):   # the bones are linked. How they're turned belongs to this object
        first = self.load(g['from'], 'objects', g['object'])
        if first.type != 'ARMATURE': stop(f'{g["name"]}: {g["object"]} is not an armature')
        o = self.rigs[g['name']] = bpy.data.objects.new(self.named(g), first.data); self.top.objects.link(o); o.parent = self.places[g['on']] if 'on' in g else self.root; self.place_it(o, g); o.show_in_front = True
        bpy.context.view_layer.update()   # makes its pose
        for b in o.pose.bones: b.rotation_mode = 'YXZ'   # the order the limits use, so a pose and a limit mean the same angles
        for where, bones in [*((q, turn) for q, turn in g.get('poses', {}).items()), ('angles', [a['bone'] for a in g.get('angles', {}).values()])]:   # in every build, whether they're used or not
            for b in bones:
                if b not in o.pose.bones: stop(f'{g["name"]}, {where}: there is no bone called {b}')
        if 'shift' in g:   # a second skeleton, never seen, which isn't shifted. What works out the shift reads this one, or it would wait for itself
            q = self.still[g['name']] = bpy.data.objects.new(f'{o.name}, unshifted', first.data); self.top.objects.link(q); q.parent = o.parent; q.matrix_basis = o.matrix_basis.copy(); q.hide_render = True; bpy.context.view_layer.update()
            for b in o.pose.bones:   # it takes the angles that were set, not where the bones ended up
                q.pose.bones[b.name].rotation_mode = 'YXZ'
                for path in ('rotation_euler', *(() if b.parent else ('location',))):
                    for i in range(3): d = q.driver_add(f'pose.bones["{b.name}"].{path}', i).driver; d.type = 'AVERAGE'; w = d.variables.new(); w.name = 'v'; w.targets[0].id = o; w.targets[0].data_path = f'pose.bones["{b.name}"].{path}[{i}]'

    def bone(self, g, name, o=None):
        b = (o or self.rigs[g['name']]).pose.bones.get(name)
        if not b: stop(f'{g["name"]} has no bone called {name}')
        return b

    def bones(self, g):
        for o in filter(None, (self.still.get(g['name']), self.rigs[g['name']])): self.bend(g, o)
        if 'shift' in g:
            e = g['shift']; j = self.pieces[e['piece']]; value = e.get('value', 'shift'); bpy.context.view_layer.update(); m = j.evaluated_get(bpy.context.evaluated_depsgraph_get()).data; at = m.attributes.get(value)
            if not at or at.domain != 'POINT' or at.data_type != 'FLOAT_VECTOR' or not len(at.data): stop(f'{g["name"]}: {e["piece"]} has no {value} to shift it by')
            c = self.bone(g, e['bone']).constraints.new('GEOMETRY_ATTRIBUTE'); c.name = 'Shift'; c.target = j; c.attribute_name = value; c.data_type = 'VECTOR'; c.domain = 'POINT'; c.sample_index = 0
            c.mix_loc = True; c.mix_rot = c.mix_scl = False; c.owner_space = 'POSE'; c.apply_target_transform = False; c.mix_mode = 'BEFORE_SPLIT'
        if self.live: self.pose_assets(g)
        bpy.context.view_layer.update(); self.take(o, g, self.pose.get(g['name'], ()))

    def bend(self, g, o):   # what holds the bones of one skeleton
        if 'joints' in g:   # the joints follow the shape of the body, so a posed figure can change its age or height
            j = self.pieces[g['joints']['piece']]; value = g['joints'].get('value', 'shift'); bpy.context.view_layer.update(); m = j.evaluated_get(bpy.context.evaluated_depsgraph_get()).data; at = m.attributes.get(value)
            if len(m.vertices) != len(o.data.bones) or not at or at.domain != 'POINT' or at.data_type != 'FLOAT_VECTOR': stop(f'{g["name"]} has {len(o.data.bones)} bones, so {g["joints"]["piece"]} needs that many points, each with {value}. It has {len(m.vertices)}')
            for i, b in enumerate(o.data.bones):
                c = o.pose.bones[b.name].constraints.new('GEOMETRY_ATTRIBUTE'); c.name = 'Follow the shape'; c.target = j; c.attribute_name = value; c.data_type = 'VECTOR'; c.domain = 'POINT'; c.sample_index = i
                c.mix_loc = True; c.mix_rot = c.mix_scl = False; c.owner_space = 'LOCAL'; c.apply_target_transform = False; c.mix_mode = 'BEFORE_SPLIT'
        for e in g.get('turns_with', []):
            c = self.bone(g, e['bone'], o).constraints.new('COPY_ROTATION'); c.name = f'Turns with {e["of"]}'; c.target = o; c.subtarget = self.bone(g, e['of']).name; c.euler_order = 'YXZ'; c.owner_space = c.target_space = 'LOCAL'
            for a in 'xyz': setattr(c, f'use_{a}', a in e.get('axes', 'xyz'))
            self.put(c, 'influence', -1, e.get('share', 1.))
        for e in g.get('limits', []):
            c = self.bone(g, e['bone'], o).constraints.new('LIMIT_ROTATION'); c.name = 'Joint limits'; c.owner_space = 'LOCAL'; c.euler_order = 'YXZ'; c.use_transform_limit = False; self.put(c, 'influence', -1, g.get('limits_on', 1.))
            for a in 'xyz':
                if a in e: setattr(c, f'use_limit_{a}', True); [self.limit(g, c, f'{end}_{a}', v) for end, v in zip(('min', 'max'), e[a])]

    def limit(self, g, c, path, v):   # given in degrees. A formula can also use how far another bone is turned
        turns = g.get('angles', {}); now = {**self.known, **{n: 0. for n in turns}}; x = work_out(v[1:], now) if is_formula(v) else v; setattr(c, path, math.radians(x)); used = names_in(v[1:]) if is_formula(v) else set()
        if not (used & set(turns) or self.live and used): return
        class Swap(ast.NodeTransformer):
            def visit_Name(_, n): return ast.parse(f'degrees({n.id})', mode='eval').body if n.id in turns else n if self.live or n.id not in self.known else ast.Constant(self.known[n.id])
        text = f'radians({ast.unparse(Swap().visit(ast.parse(v[1:], mode="eval").body))})'
        if len(text) > 255: stop(f'{g["name"]}: a limit is too long for Blender, so move some of it to worked_out: {v[:80]}...')
        d = c.driver_add(path).driver; d.type = 'SCRIPTED'; mine = {q['as']: q['name'] for q in self.controls}
        for n in sorted(names_in(text)):
            w = d.variables.new(); w.name = n; t = w.targets[0]
            if n in turns: w.type = 'TRANSFORMS'; t.id = self.still.get(g['name'], self.rigs[g['name']]); t.bone_target = self.bone(g, turns[n]['bone']).name; t.transform_type = 'ROT_' + turns[n]['axis'].upper(); t.transform_space = 'LOCAL_SPACE'; t.rotation_mode = 'YXZ'
            else: t.id, t.data_path = (self.root, f'["{mine[n]}"]') if n in mine else (self.workings, f'["{n}"]')
        d.expression = text

    @staticmethod
    def take(o, g, names):   # puts a rig into its poses, one on top of the other
        for q in names:
            for b, turn in (sized(o, g, q) if recipes.is_sized(q) else q if isinstance(q, dict) else g['poses'][q]).items():
                if b not in o.pose.bones: stop(f'{o.name} has no bone called {b}')
                o.pose.bones[b].rotation_euler = [math.radians(v) for v in turn]

    def pose_assets(self, g):   # each pose is listed in the Asset Browser, to apply to this rig
        o = self.rigs[g['name']]
        for q, turns in g.get('poses', {}).items():
            self.take(o, g, [q])
            for b in turns: o.pose.bones[b].keyframe_insert('rotation_euler', frame=1)
            a = o.animation_data.action; a.name = f'{self.name}, {g["name"]}, {q}' if len(self.r['rigs']) > 1 else f'{self.name}, {q}'; a.use_fake_user = True; a.asset_mark(); a.asset_data.description = f'A pose for {o.name}'; o.animation_data.action = None
            for b in turns: o.pose.bones[b].rotation_euler = (0, 0, 0)

    # -- an assembly inside this one
    def gather(self, recipe, called, first, had, objects):   # a linked assembly with assemblies of its own gets ordinary collections, the same as the linked ones and holding its own objects. Blender would leave them linked, and then copy everything in them for each piece that uses one, every time the file is opened
        for c in [c for c in bpy.data.collections if c not in had and not c.library]: bpy.data.collections.remove(c)
        mine = {o.override_library.reference: o for o in objects}; made = {}; owner = lambda c: c.override_library and (c.override_library.hierarchy_root or c).name
        owners = sorted({owner(c) for c in first.children_recursive if c.override_library}, key=len, reverse=True); begun = {}
        for old, o in mine.items():   # a linked collection can still list the objects it was first made from. Which assembly it's in tells two of the same thing apart
            if old.override_library: begun[next((n for n in owners if old.name == n or old.name.startswith(n + ', ')), None), old.override_library.reference] = o
        def own(c, o): return mine.get(o) or begun.get((owner(c), o))
        def copy(old):
            if old in made: return made[old]
            new = made[old] = bpy.data.collections.new(renamed(old.name, recipe['name'], called)); new.hide_viewport, new.hide_render, new.color_tag = old.hide_viewport, old.hide_render, old.color_tag
            [new.objects.link(own(old, o)) for o in old.objects if own(old, o)]; [new.children.link(copy(c)) for c in old.children]; return new
        top = copy(first); [top.objects.link(o) for o in set(mine.values()) - set(top.all_objects)]
        for o in objects:
            for md in o.modifiers:
                if md.type != 'NODES' or not md.node_group: continue
                for s in md.node_group.interface.items_tree:
                    if s.item_type != 'SOCKET' or s.in_out != 'INPUT' or s.socket_type not in ('NodeSocketCollection', 'NodeSocketObject'): continue
                    q = getattr(md.properties.inputs, s.identifier); was = getattr(o.override_library.reference.modifiers[md.name].properties.inputs, s.identifier).value   # asked of the linked piece, because this one's own can be lost by now
                    if not was: continue
                    if s.socket_type == 'NodeSocketObject': q.value = mine.get(was, was)
                    elif any(own(c, x) for c in [was, *was.children_recursive] for x in c.objects): q.value = copy(was)
        return top

    def only(self, recipe, piece):   # shows just the pieces that finding a pose measures, and gives back what puts the rest right. Clothes and hair are slow, and nothing is fitted to them. What a shown piece needs is worked out even while it's hidden
        names = {e['onto'] for g in recipe.get('rigs', []) for z in g.get('sizes', {}).values() for e in z.get('settle', [])} | {q['clears']['piece'] for q in recipe.get('places', []) if 'clears' in q} | {n for g in recipe.get('rigs', []) for n in g.get('looks', {}).get('from', [])}; was = []
        for q in recipe.get('pieces', []):
            o = piece(q['name'])
            if not o: continue   # left out of this version
            f = o.animation_data and o.animation_data.drivers.find('hide_viewport'); f = None if not f or f.mute else f; was.append((o, o.hide_viewport, f))
            if f: f.mute = True
            o.hide_viewport = q['name'] not in names
        def back():
            for o, hidden, f in was:
                o.hide_viewport = hidden
                if f: f.mute = False
            bpy.context.view_layer.update()
        return back

    def meet(self, p, recipe, root, rig, place, piece):   # puts an assembly by a place of its own, and poses it until its places are as high as they should be. Worked out once, when it's built
        view = bpy.context.view_layer; on = p['on'] if isinstance(p.get('on'), dict) else {}; by = on.get('by'); done = {}; keeps = next((q.get('keeps', {}) for q in recipe.get('places', []) if q['name'] == by), {})
        def now(o): view.update(); return self.root.matrix_world.inverted() @ o.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world
        def land():
            if by: gap = now(place(by)).translation - now(root).translation; root.delta_location = -(now(root.parent).to_3x3().inverted() @ gap)
            for mine, front in keeps.items() if by else ():   # such as calves, which stay in front of a seat
                if front not in self.has[on['assembly']]: continue
                edge = now(self.theirs[on['assembly']](front)).translation; way = edge - now(root.parent).translation; way.z = 0; short = (edge - now(place(mine)).translation).dot(way.normalized())
                if way.length > 1e-6 and short > 0: root.delta_location += now(root.parent).to_3x3().inverted() @ way.normalized() * short
        def under(tip, skin):   # how far a fingertip is above the surface it should rest on
            at = now(tip).translation; e = skin.evaluated_get(bpy.context.evaluated_depsgraph_get()); now_skin = now(skin); back = now_skin.inverted(); up = (back.to_3x3() @ Vector((0, 0, 1))).normalized(); start = back @ (at - Vector((0, 0, .08)))
            met = []
            for _ in range(20):   # everything straight up through the fingertip, and whether each surface faces up
                hit, spot, face, _i = e.ray_cast(start, up)
                if not hit: break
                z = (now_skin @ spot).z - at.z
                if z > .1: break
                met.append((z, face.dot(up) > 0)); start = spot + up * 1e-5
            own = min((i for i, (z, top) in enumerate(met) if not top and abs(z) < .008), key=lambda i: abs(met[i][0]), default=None)   # the fingertip's own underside
            if own is not None:
                over = [z for z, top in met[own + 1:own + 3] if top]
                if len(over) == 2: return -max(over[0], 0.)   # inside something else, or there would be a gap after the finger's own top
            under = [z for z, top in met[:own] if top and (own is not None or z < 0)]; return -under[-1] if under else None
        def settle(g, o, q):   # turns a little more, until what should rest on the body does
            rest = g['sizes'][q['pose']].get('settle', []); names = [recipes.listed(e['with']) for e in rest]
            for n, e in enumerate(rest):
                was = {b: [math.degrees(v) for v in o.pose.bones[b].rotation_euler] for b in e['turn']}; tips, skin = [place(k) for k in names[n]], piece(e['onto']); tried = []
                def turned(k): return {b: [u + w * k for u, w in zip(was[b], e['turn'][b])] for b in was}
                def off(k): self.take(o, g, [turned(k)]); x = min((u for u in (under(t, skin) for t in tips) if u is not None), default=None); tried.append((math.inf if x is None else abs(x), k)); return x
                u = off(0.); x, y = 0., 0. if u is None else .2 if u > 0 else -.2
                if e.get('lift') and (u is None or u > -.001): self.take(o, g, [turned(0.)]); continue   # not sunk in, so leave it
                for _ in range(8):
                    if u is None or min(tried)[0] < .001: break
                    w = off(y)
                    if w is None or abs(w - u) < 1e-6: break
                    x, y, u = y, min(1., y + .35, max(-1., y - .35, y - w * (y - x) / (w - u))), w
                    if x == y: break
                best = min(tried); last = turned(best[1] if best[0] < math.inf else 0.); self.take(o, g, [last]); done[g['name']].append(last)
                if best[0] > .005 and not any(set(names[n]) & set(k) for k in names[n + 1:]): print(f'{p["name"]}: {", ".join(names[n])} is {"not over" if best[0] == math.inf else f"{best[0] * 1000:.0f} mm from"} {e["onto"]}')
        for g in recipe.get('rigs', []):
            o = rig(g['name']); done[g['name']] = []
            for n, q in enumerate(p.get('pose', {}).get(g['name'], ())):
                if not recipes.is_reach(q): self.take(o, g, [q]); done[g['name']].append(sized(o, g, q) if recipes.is_sized(q) else q); continue
                land(); a, b = q['reach']['assembly'], q['reach']['place']; seat = q['with'] == by; goal = now(self.theirs[a](b)).translation.z + self.higher.get((p['name'], g['name'], n), 0); want = goal - now(self.roots[a]).translation.z if seat else goal   # sitting on something, it stands on the same floor
                steps = sorted((v, k) for k, v in g['sizes'][q['pose']]['poses'].items()); mine = place(q['with']); tip = Vector(q.get('at', (0, 0, 0)))
                def off(v): self.take(o, g, [between(g, steps, v)]); m = now(mine); return m.translation.z + (m.to_3x3().normalized() @ tip).z - (now(root).translation.z if seat else 0) - want
                x, y = steps[0][0], steps[-1][0]; u, w = off(x), off(y); best = min((abs(u), x), (abs(w), y))
                top = g['sizes'][q['pose']].get('above')
                if top and max(u, w) < -.005: self.take(o, g, [top]); done[g['name']].append(top); print(f'{p["name"]}: {b} on {a} is {want:.3f} m high, more than {q["pose"]} reaches, so it takes {top}'); settle(g, o, q); continue
                if u * w > 0 and best[0] > .005: stop(f'{p["name"]}: {q["pose"]} can put {q["with"]} {want + min(u, w):.3f} to {want + max(u, w):.3f} m high, and {b} on {a} is {want:.3f} m')
                for _ in range(20):
                    if best[0] < .0003 or u * w > 0: break
                    v = (x * w - y * u) / (w - u); e = off(v); best = min(best, (abs(e), v))
                    if e * w < 0: x, u = y, w
                    else: u /= 2
                    y, w = v, e
                last = between(g, steps, best[1]); self.take(o, g, [last]); done[g['name']].append(last); settle(g, o, q)
        land(); return done

    def eyes(self, name):   # the middles of both eyes, and the pieces they belong to
        recipe, get, *_ = self.within[name]; g = next((g for g in recipe.get('rigs', []) if 'looks' in g), None)
        if not g: stop(f'{name} has nothing to look with')
        dg = bpy.context.evaluated_depsgraph_get(); back = self.root.evaluated_get(dg).matrix_world.inverted(); out = []
        for n in g['looks']['from']:
            e = get(n).evaluated_get(dg); v = np.empty(len(e.data.vertices) * 3, 'f'); e.data.vertices.foreach_get('co', v); v = v.reshape(-1, 3); out.append(back @ e.matrix_world @ Vector(((v.min(0) + v.max(0)) / 2).tolist()))
        return g, out

    def look(self):   # turns heads and eyes to what they look at, once everything is in its place
        view = bpy.context.view_layer; todo = [p for p in self.r.get('assemblies', []) if 'look' in p and p['name'] in self.within]; was = {}
        def target(t):
            view.update(); dg = bpy.context.evaluated_depsgraph_get(); at = Vector(t.get('at', (0, 0, 0)))
            if 'point' in t: return Vector(t['point'])
            if 'assembly' in t and 'place' not in t: _g, two = self.eyes(t['assembly']); return (two[0] + two[1]) / 2
            m = self.root.evaluated_get(dg).matrix_world.inverted() @ (self.pieces[t['piece']] if 'piece' in t else self.theirs[t['assembly']](t['place'])).evaluated_get(dg).matrix_world; return m.translation + m.to_3x3().normalized() @ at
        for turn in range(2 if len(todo) > 1 else 1):   # twice, because turning a head moves its eyes, which someone else may be looking at
            for p in todo:
                recipe, get, root, own = self.within[p['name']]; g, _two = self.eyes(p['name']); how = g['looks']; o = get(g['name']); bones = {b for w in how['turn'].values() for b in w}; base = was.setdefault(p['name'], {b: [math.degrees(v) for v in o.pose.bones[b].rotation_euler] for b in bones}); goal = target(p['look'])
                def turned(left, up):
                    out = {b: list(v) for b, v in base.items()}
                    for way, k in (('left' if left > 0 else 'right', abs(left)), ('up' if up > 0 else 'down', abs(up))):
                        for b, t in how['turn'][way].items(): out[b] = [u + w * k for u, w in zip(out[b], t)]
                    return out
                def seen():   # how far the eyes have to turn from straight ahead, and how near it is
                    view.update(); _g, two = self.eyes(p['name']); dg = bpy.context.evaluated_depsgraph_get(); e = o.evaluated_get(dg); b = e.pose.bones[how['bone']]; face = (self.root.evaluated_get(dg).matrix_world.inverted() @ e.matrix_world @ b.matrix).to_3x3().normalized() @ b.bone.matrix_local.to_3x3().inverted(); d = face.inverted() @ (goal - (two[0] + two[1]) / 2); far = d.length
                    if far < .02: stop(f'{p["name"]} looks at something inside the head')
                    return math.degrees(math.atan2(d.x, -d.y)), math.degrees(math.asin(d.z / far)), math.atan((two[0] - two[1]).length / 2 / far)
                k = [0., 0.]; self.take(o, g, [turned(*k)]); left, up, near = seen(); most = how['eyes_most']; mine = [max(-m, min(m, v * how['eyes_share'])) for v, m in zip((left, up), most)]; step = [75., 50.]
                for _ in range(12):
                    off = [left - mine[0], up - mine[1]]; new = [max(-1., min(1., a + b / s)) for a, b, s in zip(k, off, step)]
                    if max(map(abs, off)) < .2 or max(abs(a - b) for a, b in zip(k, new)) < 1e-4: break
                    k = new; self.take(o, g, [turned(*k)]); left, up, near = seen()
                limits = {c['name']: c for c in recipe['controls']}; eyes = how['eyes']; given = {n: max(limits[n]['min'], min(limits[n]['max'], v)) for n, v in ((eyes['left'], math.radians(left)), (eyes['up'], math.radians(up)), (eyes['together'], near))}
                miss = max(abs(math.degrees(given[eyes['left']]) - left), abs(math.degrees(given[eyes['up']]) - up))
                if miss > 1 and turn == (len(todo) > 1): print(f'{p["name"]}: cannot turn far enough to look at it. It is {miss:.0f} degrees further')
                if own: own.retune(given); own.pose = {**own.pose, g['name']: [*(q for q in own.pose.get(g['name'], ()) if not (isinstance(q, dict) and set(q) == bones)), turned(*k)]}
                else:
                    for n, v in given.items(): root[n] = v
                    root.update_tag()
        view.update()

    def up_to(self, p):   # where something starts when it's drawn up to an edge, such as a chair to a desk. It faces the edge, and `drawn_up` finds the distance
        t = p['up_to']; bpy.context.view_layer.update(); back = self.root.matrix_world.inverted(); edge = back @ self.theirs[t['assembly']](t['place']).evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world; floor = (back @ self.roots[t['assembly']].matrix_world).translation.z
        turn = math.atan2(edge[1][0], edge[0][0]); out = Vector((math.sin(turn), -math.cos(turn), 0)); side = Vector((math.cos(turn), math.sin(turn), 0)); at = edge.translation + out * .6 + side * t.get('along', 0); at.z = floor
        return {**{k: v for k, v in p.items() if k != 'up_to'}, 'at': list(at), 'turn': [0, 0, turn + math.pi]}

    def drawn_up(self, p, recipe):   # moves the seat under someone, until the front of their body is as far from the edge as it should be
        seat = next((q for q in self.r['assemblies'] if q.get('up_to', {}).get('for') == p['name']), None)
        if not seat: return
        t = seat['up_to']; _r, get, *_ = self.within[p['name']]; how = next(q['clears'] for q in recipe['places'] if q['name'] == p['on']['by']); rig = get(next(q['follows']['rig'] for q in recipe['places'] if q['name'] == p['on']['by']))
        bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); edge = self.theirs[t['assembly']](t['place']).evaluated_get(dg).matrix_world.normalized().inverted(); skin = get(how['piece']).evaluated_get(dg); v = np.empty(len(skin.data.vertices) * 3, 'f'); skin.data.vertices.foreach_get('co', v); m = np.array(edge @ skin.matrix_world); v = v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        a, b = (edge @ rig.evaluated_get(dg).matrix_world @ rig.evaluated_get(dg).pose.bones[n].head for n in how['between']); near = (abs(v[:, 0] - (a.x + b.x) / 2) < .35 * abs(a.x - b.x)) & (v[:, 2] < -.012) & (v[:, 2] > -.07)   # the trunk, without the arms. Just below the top, because hands rest on it
        if not near.any(): stop(f'{p["name"]}: no part of the body is level with {t["place"]} on {t["assembly"]}, so {seat["name"]} cannot be drawn up to it')
        move = -t.get('gap', .03) - float(v[near, 1].max()); chair = self.roots[seat['name']]; way = self.theirs[t['assembly']](t['place']).evaluated_get(dg).matrix_world.normalized().to_3x3() @ Vector((0, move, 0)); chair.location += chair.parent.matrix_world.to_3x3().inverted() @ way if chair.parent else way; bpy.context.view_layer.update()

    def touch(self, p, recipe):   # a place on a desk gives its height at the edge. This finds the top itself where each hand ends up, which is higher or lower if it slopes
        by = p['on'].get('by') if isinstance(p.get('on'), dict) else None; todo = [(g, n, q) for g, v in p.get('pose', {}).items() for n, q in enumerate(v) if recipes.is_reach(q) and q['with'] != by]; _r, get, root, own = self.within[p['name']]; place = own.places.__getitem__ if own else get
        for _ in range(4 if todo else 0):
            bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); worst = 0
            for g, n, q in todo:
                m = place(q['with']).evaluated_get(dg).matrix_world; tip = m.translation + m.to_3x3().normalized() @ Vector(q.get('at', (0, 0, 0))); met = []
                for o in self.tops[q['reach']['assembly']].all_objects:
                    if o.type != 'MESH' or o.hide_viewport: continue
                    e = o.evaluated_get(dg); back = e.matrix_world.inverted()
                    if not len(e.data.polygons): continue
                    hit, spot, _n, _i = e.ray_cast(back @ (tip + Vector((0, 0, .12))), (back.to_3x3() @ Vector((0, 0, -1))).normalized())
                    if hit: met.append((e.matrix_world @ spot).z - tip.z)
                off = max(met, default=0)
                if .001 < abs(off) < .12: self.higher[p['name'], g, n] = self.higher.get((p['name'], g, n), 0) + off; worst = max(worst, abs(off))
            if not worst: return
            pose = self.meet(p, recipe, root, *([own.rigs.__getitem__, own.places.__getitem__, own.pieces.__getitem__] if own else [get] * 3))
            if own: own.pose = pose
            self.drawn_up(p, recipe)

    def rest(self, p, recipe):   # hair lies on whatever its owner reaches for, such as a desk
        names = list(dict.fromkeys(q['reach']['assembly'] for v in p.get('pose', {}).values() for q in v if recipes.is_reach(q) and q['with'] != (p['on'].get('by') if isinstance(p.get('on'), dict) else None))); todo = [q for q in recipe.get('pieces', []) if 'rests' in q]
        if not names or not todo: return
        c = self.tops[names[0]]
        if len(names) > 1: c = bpy.data.collections.new(f'{self.called if self.inside else self.name}, {p["name"]} rests on'); [c.children.link(self.tops[n]) for n in names]
        _r, get, _root, own = self.within[p['name']]
        if own: own.rests = p['name']
        for q in todo:
            o = get(q['name']) if not own or q['name'] in own.pieces else None
            if not o: continue   # left out of this ready-made version
            for md in o.modifiers:
                if md.type != 'NODES' or not md.node_group: continue
                s = next((s for s in md.node_group.interface.items_tree if s.item_type == 'SOCKET' and s.in_out == 'INPUT' and s.name == q['rests']), None)
                if s: getattr(md.properties.inputs, s.identifier).value = c; o.update_tag()

    def lying(self, first, recipe):   # what hair in a linked assembly lies on. Taken off while Blender makes it editable, or it makes some of it twice. Other collections, such as the ironwork that stains a board, are left alone
        out = []; mine = recipes.resting(recipe, self.library, BESIDE)
        if not mine: return out
        for o in [o for o in bpy.data.objects if o.library and o.library == first.library]:
            for md in o.modifiers:
                if md.type != 'NODES' or not md.node_group: continue
                for s in md.node_group.interface.items_tree:
                    if s.item_type != 'SOCKET' or s.in_out != 'INPUT' or s.socket_type != 'NodeSocketCollection' or not any(s.name == setting and o.name.endswith(', ' + piece) for piece, setting in mine): continue
                    q = getattr(md.properties.inputs, s.identifier)
                    if q.value: out.append((o, md.name, s.identifier, [c.name for c in q.value.children] or [q.value.name])); q.value = None
        return out

    def put_assembly(self, scene, p):
        if 'up_to' in p: p = self.up_to(p)
        safe(p['from']); called = renamed(self.r.get('prefix', f'{self.name}, ') + p['name'], self.name, self.called) if self.inside else self.r.get('prefix', f'{self.name}, ') + p['name']; holder = self.holder(p)
        file = recipes.child(p['from'], self.library, BESIDE)   # in its own repository, or beside this recipe
        if not file: stop(f'missing the recipe {p["from"]}.json')
        recipe = recipes.load(file, self.library, [(p['name'], self.level, self.swap)]); lost = set(p.get('settings', {})) - {c['name'] for c in recipe.get('controls', [])}
        if lost: stop(f'{p["name"]} sets {sorted(lost)}, which {recipe["name"]} does not have')
        self.has[p['name']] = {q['name'] for q in recipe.get('places', [])}
        if self.level:   # fixed shapes, straight from its recipe
            a = Assembly(recipe, self.library, None, self.level, {k: self.number(v) for k, v in p.get('settings', {}).items()}, self.swap, self, called, None if recipes.meets(p) else p.get('pose')).build(scene); a.path, a.entry = p['from'], p; self.parts_of.append(a); self.theirs[p['name']] = a.places.__getitem__; self.roots[p['name']] = a.root; a.root.parent = holder; self.place_it(a.root, p)
            self.aside += [o for o in a.pieces.values() if o.type == 'CURVES' and not o.hide_viewport] if recipes.meets(p) or 'look' in p else []; [setattr(o, 'hide_viewport', True) for o in self.aside]   # hair is slow, and nothing is fitted to it
            back = self.only(recipe, a.pieces.get) if recipes.meets(p) else None
            if recipes.meets(p): a.pose = self.meet(p, recipe, a.root, a.rigs.__getitem__, a.places.__getitem__, a.pieces.__getitem__)
            self.tops[p['name']] = a.top; self.within[p['name']] = recipe, lambda n: a.pieces.get(n) or a.rigs[n], a.root, a; self.rest(p, recipe); self.drawn_up(p, recipe); self.touch(p, recipe)
            if back: back()
            return
        first = self.load(p['from'], 'collections', recipe['name']); view = bpy.context.view_layer; had = set(bpy.data.collections); were = set(bpy.data.objects); lies = self.lying(first, recipe); scene.collection.children.link(first); first.override_hierarchy_create(scene, view, do_fully_editable=True)
        new = next(c for c in bpy.data.collections if c not in had and c.override_library and c.override_library.reference == first)
        for up in [scene.collection, *(c for c in bpy.data.collections if not c.library)]: [up.children.unlink(c) for c in list(up.children) if c in (first, new)]
        if recipe.get('assemblies'): new = self.gather(recipe, called, first, had, [o for o in bpy.data.objects if o not in were and not o.library and o.override_library])
        self.top.children.link(new); new.name = called; objects = {o.override_library.reference: o for o in new.all_objects}; [setattr(o, 'name', renamed(old.name, recipe['name'], called)) for old, o in objects.items()]
        for old, name, sid, on in lies:   # back onto the same things, which are this assembly's own now
            on = [renamed(n, recipe['name'], called) for n in on]; here = {c.name: c for c in bpy.data.collections if not c.library}   # by name, because Blender forgets what is in them
            for n in on:
                if n not in here: here[n] = bpy.data.collections.new(n); [here[n].objects.link(o) for o in objects.values() if o.name == n or o.name.startswith(n + ', ')]
            c = here[on[0]] if len(on) == 1 else bpy.data.collections.new(f'{objects[old].name} rests on'); [c.children.link(here[n]) for n in on if len(on) > 1]; getattr(objects[old].modifiers[name].properties.inputs, sid).value = c
        self.theirs[p['name']] = lambda n: next(o for old, o in objects.items() if old.name == recipe.get('prefix', f'{recipe["name"]}, ') + n)
        root = next(o for old, o in objects.items() if not old.parent and 'Shown' in old.keys()); root.parent = holder; self.place_it(root, p); self.roots[p['name']] = root
        for k, v in p.get('settings', {}).items():
            root[k] = self.number(v)
            if is_formula(v): self.drive(root, f'["{k}"]', -1, v[1:])
        root.update_tag()
        if p.get('pose'): view.update()   # a linked rig has no pose until then
        back = self.only(recipe, lambda n: next((o for old, o in objects.items() if old.name == recipe.get('prefix', f'{recipe["name"]}, ') + n), None)) if recipes.meets(p) else None
        if recipes.meets(p): view.update(); self.meet(p, recipe, root, *[self.theirs[p['name']]] * 3)
        else: [self.take(self.theirs[p['name']](g['name']), g, p['pose'][g['name']]) for g in recipe.get('rigs', []) if g['name'] in p.get('pose', {})]
        self.tops[p['name']] = new; self.within[p['name']] = recipe, self.theirs[p['name']], root, None; self.rest(p, recipe); self.drawn_up(p, recipe); self.touch(p, recipe)
        if back: back()
        shown = self.showing(p); self.drive(root, '["Shown"]', -1, 'VIS' if shown == 1 else f'({shown[1:] if is_formula(shown) else shown})*VIS')

    def build(self, scene):
        r = self.r; self.top = self.collection(self.called if self.inside else self.title, self.inside.top if self.inside else scene.collection); self.root = self.empty(self.called, self.top, r.get('size', .1))
        out = {c['name'] for c in r.get('collections', []) if c.get('loose')} if self.inside else set()   # loose things, such as a key, are left out when this is part of something else
        todo = [p for p in r.get('pieces', []) if (self.live or self.number(self.showing(p))) and p.get('collection') not in out]
        if self.live:
            for c in [*self.controls, {'name': 'Shown', 'default': 1, 'min': 0, 'max': 1, 'about': '0 hides all of it'}]:
                n = c['name']; self.root[n] = c['default']; self.root.id_properties_ui(n).update(min=c['min'], max=c['max'], soft_min=c['min'], soft_max=c['max'], default=c['default'], description='. '.join(q for q in (c.get('group'), c.get('about'), words(c)) if q), **({'subtype': UNITS[c.get('unit')]} if isinstance(c['default'], float) else {}))
                self.root.property_overridable_library_set(f'["{n}"]', True)   # so changes are kept where this is linked
            if r.get('worked_out') or self.fixed_numbers:
                self.workings = w = self.empty(f'{self.name}, workings', self.top, .01); w.parent = self.root; w.hide_set(True)
                for n in [*self.fixed_numbers, *r.get('worked_out', {})]: w[n] = float(self.known[n])
                for n, v in r.get('worked_out', {}).items():
                    if is_formula(v): self.drive(w, f'["{n}"]', -1, v[1:])
        loose = set()
        for c in [c for c in r.get('collections', []) if c['name'] not in out]: self.cols[c['name']] = self.collection(c['name'], scene.collection if c.get('loose') else self.top); loose |= {c['name']} if c.get('loose') else set()
        for n, c in r.get('curves', {}).items():
            if 'from' in c: o = self.load(c['from'], 'objects', n); self.curves[n] = o; continue
            o = self.curves[n] = bpy.data.objects.new(n, self.line(n, c)); self.top.objects.link(o); o.parent = self.root; o.hide_render = True; o.hide_set(True)
        for p in r.get('places', []):   # empties that carry pieces which move together
            o = self.places[p['name']] = self.empty(self.named(p), self.top, .05); o.parent = self.places[p['on']] if 'on' in p else self.root; self.place_it(o, {k: v for k, v in p.items() if k != 'at'} if 'follows' in p else p)
        for g in r.get('rigs', []): self.rig(g)
        for p in r.get('assemblies', []):
            if self.live or self.number(self.showing(p)): self.put_assembly(scene, p)
        for p in todo:
            n = self.named(p); o = self.pieces[p['name']] = bpy.data.objects.new(n, bpy.data.hair_curves.new(n) if p.get('start') == 'hair' else self.line(n, p['path']) if 'path' in p else self.load(p['mesh']['from'], 'objects', p['mesh']['object']).data if 'mesh' in p else bpy.data.meshes.new(n)); (self.cols[p['collection']] if 'collection' in p else self.top).objects.link(o)
            if p.get('collection') not in loose: o.parent = self.holder(p)
            self.place_it(o, p)
        for p in todo:
            o = self.pieces[p['name']]; self.modifier(o, p['part'], p.get('settings', {}), p.get('materials'))
            for k, v in p.get('properties', {}).items():   # for its material to read
                o[k] = float(self.number(v))
                if self.live: o.property_overridable_library_set(f'["{k}"]', True)
                if self.live and is_formula(v): self.drive(o, f'["{k}"]', -1, v[1:])
            for q in p.get('then', []):
                if self.level and (self.level not in q.get('levels', LEVELS) or not self.number(q.get('show', 1))): continue
                if 'cut' in q:
                    if q['cut'] not in self.pieces: continue
                    md = o.modifiers.new(q['cut'], 'BOOLEAN'); md.object = self.pieces[q['cut']]; md.solver = 'EXACT'; md.material_mode = 'TRANSFER'
                else: md = self.modifier(o, q['part'], q.get('settings', {}))
                if self.live and is_formula(q.get('show')): [self.drive(o, f'modifiers["{md.name}"].{a}', -1, q['show'][1:]) for a in ('show_viewport', 'show_render')]
            if p.get('cutter') or p.get('helper'): o.hide_render = True; o.display_type = 'WIRE'; o.hide_set(True)
            elif self.live and p.get('collection') not in loose:
                shown = self.showing(p); f = '1-VIS' if shown == 1 else f'1-({shown[1:] if is_formula(shown) else shown})*VIS'; [self.drive(o, a, -1, f) for a in ('hide_render', 'hide_viewport')]
        for g in r.get('rigs', []):
            self.bones(g)
            if self.live: self.drive(self.rigs[g['name']], 'hide_viewport', -1, '1-VIS')
        for o in self.still.values(): o.hide_viewport = True
        for p in r.get('places', []):
            if 'follows' in p: self.follow(p)
        for p in todo:
            if p.get('helper') or p.get('cutter'): self.pieces[p['name']].hide_viewport = True   # hide_set isn't kept where this is linked
        for o in self.curves.values():
            if not o.library: o.hide_viewport = True
        if self.recipes:
            g, settings = self.choices()
            for p in todo:
                if any('choose' in m for m in p.get('materials', {}).values()): self.modifier(self.pieces[p['name']], g, settings)
        if any('look' in p for p in r.get('assemblies', [])): self.look()
        for o in self.aside: o.hide_viewport = False
        if not self.inside: self.top.asset_mark(); [self.cols[n].asset_mark() for n in loose]; bpy.context.view_layer.update()
        return self

    # -- ready-made: fixed shapes, with nothing left to work out
    def hair(self, o):   # real strands, with everything the nodes stored on them
        e = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        if type(e) != bpy.types.Curves or not len(e.curves): stop(f'{o.name} starts from hair, but its part makes no hair at {self.level}')
        n = e.copy(); n.name = o.name; [n.attributes.remove(n.attributes[a]) for a in [a.name for a in n.attributes if a.name.startswith('.')]]
        for i, m in enumerate(n.materials):
            if m: n.materials[i] = m.original
        used = {q.value for q in n.attributes['material_index'].data} if 'material_index' in n.attributes else {0}
        if any(i >= len(n.materials) or not n.materials[i] for i in used): stop(f'{o.name} has hair with no material')
        n.use_fake_user = False; return n

    def shape(self, o):
        if o.type == 'CURVES': return self.hair(o)
        dg = bpy.context.evaluated_depsgraph_get(); me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg); me.name = o.name; return me

    def check(self, name, me):
        if type(me) == bpy.types.Curves: return me   # hair has no surface to have gaps
        bm = bmesh.new(); bm.from_mesh(me); gaps = sum(len(e.link_faces) != 2 for e in bm.edges); size = bm.calc_volume(signed=True); bm.free()
        if not len(me.polygons) or not me['open'] and (gaps or size <= 0): stop(f'{name} is not a closed surface at {self.level}: {gaps} gaps')
        i = np.empty(len(me.polygons), 'i'); me.polygons.foreach_get('material_index', i); used = sorted(set(i.tolist()))
        if any(k >= len(me.materials) or not me.materials[k] for k in used): stop(f'{name} has faces with no material')
        keep = list(dict.fromkeys(me.materials[k] for k in used)); to = np.zeros(max(used) + 1, 'i'); to[used] = [keep.index(me.materials[k]) for k in used]; me.materials.clear(); [me.materials.append(m) for m in keep]; me.polygons.foreach_set('material_index', to[i]); return me

    def freeze(self):
        seen = self.inside.fixed if self.inside else self.fixed; me_too = json.dumps([getattr(self, 'path', ''), self.known, self.pose, self.rests], sort_keys=True); twin = seen.get(me_too); mine = {}   # the same assembly with the same settings has the same shapes
        self.settle()
        for a in self.parts_of: a.fixed = seen; a.freeze()
        made, swaps, halves = {}, [], []
        for p in [p for p in self.r.get('pieces', []) if p['name'] in self.pieces and not p.get('cutter') and not p.get('helper')]:
            o = self.pieces[p['name']]; same = json.dumps([p['part'], {k: self.number(v) if not isinstance(v, dict) else v for k, v in p.get('settings', {}).items()}, p.get('materials'), p.get('path'), p.get('mesh'), p.get('open'), p.get('start')], sort_keys=True) if not p.get('then') and not p.get('splits') else p['name']
            if twin and p['name'] in twin:
                me, half = twin[p['name']]; swaps.append((o, me)); halves += [(o, p, half)] if half else []; continue
            if same not in made:
                me = self.shape(o); me['open'] = int(p.get('open', False))
                if 'splits' in p: halves.append((o, p, self.split(o, me, p['splits'])))
                made[same] = self.check(p['name'], me)
            swaps.append((o, made[same])); mine[p['name']] = made[same], halves[-1][2] if halves and halves[-1][0] == o else None
        seen.setdefault(me_too, mine)
        for i, (o, me) in enumerate(swaps):
            old = o.data; o.modifiers.clear()
            if o.type in ('MESH', 'CURVES'):
                o.data = me
                if not old.library: (bpy.data.meshes if o.type == 'MESH' else bpy.data.hair_curves).remove(old)
                continue
            n = bpy.data.objects.new('new', me); [n.__setitem__(k, o[k]) for k in o.keys()]; o.users_collection[0].objects.link(n); n.parent = o.parent; n.matrix_basis = o.matrix_basis.copy(); name = o.name; self.pieces = {k: n if v == o else v for k, v in self.pieces.items()}; bpy.data.objects.remove(o); bpy.data.curves.remove(old); n.name = name   # a line can't hold a finished shape
        for o, p, me in halves:
            holder = self.places[p['splits']['on']]; n = bpy.data.objects.new(f'{o.name}, {p["splits"]["name"]}', self.check(p['name'], me) if not me.get('checked') else me); [n.__setitem__(k, o[k]) for k in o.keys()]; me['checked'] = 1; o.users_collection[0].objects.link(n); n.parent = holder; n.matrix_local = holder.matrix_world.inverted() @ o.matrix_world
        for p in self.r.get('pieces', []):
            if (p.get('cutter') or p.get('helper')) and p['name'] in self.pieces: bpy.data.objects.remove(self.pieces[p['name']])
        for o in [*self.still.values(), *self.rigs.values()]: bpy.data.objects.remove(o)   # the shapes are already posed
        for o in self.curves.values():
            if not o.library: bpy.data.objects.remove(o)
        self.motions()
        if not self.inside: [bpy.data.node_groups.remove(n) for n in list(bpy.data.node_groups) if not n.library]

    def motions(self):   # nothing in a ready-made version follows the controls any more, so each thing that could move says how far
        marked, seen = [c for c in self.controls if c.get('motion')], {}; lost = {c['name']: {'of': self.called if self.inside else self.title} for c in self.controls if c.get('motion_lost')} | {g['name']: {'of': self.called if self.inside else self.title} for g in self.r.get('rigs', [])}
        if lost: self.root['motion_lost'] = lost
        if not marked: return
        def known(v, c):   # worked out once for each value, because a room has a thousand pieces
            if (c['as'], v) not in seen:
                k = seen[c['as'], v] = {**self.known, **({} if v is None else {c['as']: v})}
                for n, f in self.r.get('worked_out', {}).items(): k[n] = work_out(f[1:], k) if is_formula(f) else f
            return seen[c['as'], v]
        things = [(p, self.places[p['name']]) for p in self.r.get('places', []) if self.places[p['name']].children and 'follows' not in p] + [(p, self.pieces[p['name']]) for p in self.r.get('pieces', []) if p['name'] in self.pieces and not p.get('cutter') and not p.get('helper')] + [(a.entry, a.root) for a in self.parts_of]
        for p, o in things:
            got = {c['name']: {'of': self.called if self.inside else self.title, **t} for c in marked for t in [recipes.travel(p, c, lambda v, c=c: known(v, c))] if t}
            if got: o['motion'] = got

    def split(self, o, me, how):   # leaves the points that stay still, and returns the ones that move with a setting
        md = o.modifiers[0]; s = next(s for s in md.node_group.interface.items_tree if s.item_type == 'SOCKET' and s.name == how['setting']); q = getattr(md.properties.inputs, s.identifier); was = q.value; q.value = was + .5 if was + .5 <= s.max_value else was - .5; o.update_tag(); bpy.context.view_layer.update(); moved = self.shape(o); q.value = was; o.update_tag(); bpy.context.view_layer.update()
        top = list(range(len(me.vertices)))   # a point on the axis stays still while the rest of its piece turns, so go by whole connected pieces
        def head(i):
            while top[i] != i: top[i] = top[top[i]]; i = top[i]
            return i
        for e in me.edges: top[head(e.vertices[0])] = head(e.vertices[1])
        going = {head(i) for i, (a, b) in enumerate(zip(me.vertices, moved.vertices)) if (a.co - b.co).length > 1e-6}; goes = [head(i) in going for i in range(len(top))]; bpy.data.meshes.remove(moved); other = me.copy()
        for m, keep in ((me, False), (other, True)): bm = bmesh.new(); bm.from_mesh(m); bm.verts.ensure_lookup_table(); bmesh.ops.delete(bm, geom=[v for v, g in zip(bm.verts, goes) if g != keep], context='VERTS'); bm.to_mesh(m); bm.free()
        return other


def preset(q, data, folder, library, out, level):
    """One fixed shape from a part's own settings. A part that makes a volume, such as smoke, keeps its settings, because Blender can't store a finished one."""
    bpy.ops.wm.read_factory_settings(use_empty=True); s = bpy.context.scene; s.unit_settings.system = 'METRIC'; name, kind, title = q['name'], q['offer']['kind'], q['offer']['name']
    a = Assembly({'name': name}, library, name, level); repo = os.path.basename(folder); offers = data['interface']['offers']; file = next(o['file'] for o in offers if (o['kind'], o['name']) == (kind, title)); own = os.path.join(folder, file); where = f'{repo}/{file[:-6]}'
    if kind == 'object': first = a.load(where, 'objects', title); o = first.copy(); o.name = name; o.animation_data_clear(); o.matrix_basis = Matrix()
    else: first = None; o = bpy.data.objects.new(name, bpy.data.meshes.new(name)); md = o.modifiers.new(title, 'NODES'); md.node_group = a.load(where, 'node_groups', title)
    s.collection.objects.link(o); md = o.modifiers[0]; ids = {t.name: t for t in md.node_group.interface.items_tree if t.item_type == 'SOCKET' and t.in_out == 'INPUT'}; put = lambda k, v: setattr(getattr(md.properties.inputs, ids[k].identifier), 'value', v)
    moving = [q['offer'], {'kind': 'node_group', 'name': md.node_group.name}]   # an object moves with the settings of the node group it's made with
    if kind == 'node_group':   # its slots start with the materials of the object in the same file
        for e in offers:
            if e['kind'] != 'object' or e['file'] != file: continue
            m = a.load(where, 'objects', e['name']).modifiers
            if len(m) and m[0].type == 'NODES' and m[0].node_group == md.node_group:
                [put(k, getattr(m[0].properties.inputs, t.identifier).value) for k, t in ids.items() if t.socket_type == 'NodeSocketMaterial']; break
    for k, v in {**q['settings'], **({'Detail': level} if 'Detail' in ids else {})}.items():
        if k not in ids: stop(f'{name} sets {k}, which {title} does not have')
        put(k, a.load(where, 'objects', v['object']) if isinstance(v, dict) else v)
    for k, m in q.get('materials', {}).items():
        if k not in ids: stop(f'{name} has a material for {k}, which {title} does not have')
        w, _, n = m.partition(':'); put(k, a.load(os.path.relpath(str(recipes.material_file(library, w, level)), library)[:-6], 'materials', n))
    o.update_tag(); bpy.context.view_layer.update(); e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if e.evaluated_geometry().volume is None:
        me = a.shape(o); me['open'] = int(q.get('open', False)); a.check(name, me); del me['open']
        old = o.data; o.modifiers.clear(); o.data = me; me.name = name
        if not old.library and not old.users: bpy.data.meshes.remove(old)
        for i, m in enumerate(me.materials):   # plain placeholders come along. Real materials stay linked, with the size of pictures that this level uses
            if not m.library: continue
            at = os.path.realpath(bpy.path.abspath(m.library.filepath))
            if at == os.path.realpath(own) and not m.asset_data: me.materials[i] = next((x for x in bpy.data.materials if not x.library and x.name == m.name), None) or m.copy(); continue
            full = os.path.relpath(at, os.path.realpath(library))[:-6]; small = recipes.material_file(library, full, level)
            if os.path.realpath(small) != at: me.materials[i] = a.load(os.path.relpath(str(small), library)[:-6], 'materials', m.name)
        me.uv_layers.active = me.uv_layers.get('UVMap') or me.uv_layers.active
    o['preset'] = f'{repo}/{q["id"]}'; lost = {m['setting']: {'kind': m['kind'], 'of': m['offer']['name']} for m in data.get('movement', []) if m['offer'] in moving}
    if lost and not len(o.modifiers): o['motion_lost'] = lost
    o.asset_mark(); [bpy.data.objects.remove(x) for x in list(bpy.data.objects) if x != o]; bpy.data.orphans_purge(do_recursive=True); [bpy.data.libraries.remove(x) for x in list(bpy.data.libraries) if not x.users_id]
    bpy.context.preferences.filepaths.save_version = 0; os.makedirs(out, exist_ok=True); bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, f'{name} - {level}.blend'), compress=True, relative_remap=True); print('MADE', name, level, len(o.data.polygons) if o.type == 'MESH' else '', 'faces')


def presets(path, library, out, only):
    import asset_tool
    folder = os.path.dirname(os.path.abspath(path)); data, bad = asset_tool.read(folder); bad = bad or asset_tool.named_faults(asset_tool.Path(folder).resolve(), data)
    if bad: stop('\n'.join(bad))
    jobs = [(q, l) for q in data.get('presets', []) for l in LEVELS]; names = {f'{q[k]}:{l}': (q, l) for q, l in jobs for k in ('id', 'name')}; lost = [j for j in only or () if j not in names]
    if not jobs: stop('it has no presets')
    if lost: stop(f'there is no preset {lost[0]}')
    for q, l in [names[j] for j in only] if only else jobs: preset(q, data, folder, library, out, l)


BESIDE = ''   # the folder of the recipe being built


def make(recipe, library, out, title=None, level=None, settings=None, swap=None, pose=None):
    bpy.ops.wm.read_factory_settings(use_empty=True); s = bpy.context.scene; s.unit_settings.system = 'METRIC'; a = Assembly(recipe, library, title, level, settings, swap, pose=pose).build(s)
    if level:
        a.freeze()
        for m in [*bpy.data.meshes, *bpy.data.hair_curves]:
            for k in ('checked', 'open'):
                if k in m and not m.library: del m[k]
    else:
        wrong = [(o.name, f.data_path) for o in bpy.data.objects if not o.library and o.animation_data for f in o.animation_data.drivers if not f.driver.is_valid or f.driver.type == 'SCRIPTED' and not f.driver.is_simple_expression]
        if wrong: stop(f'these formulas do not work as drivers: {wrong[:4]}')
    bpy.data.orphans_purge(do_recursive=True); [bpy.data.libraries.remove(x) for x in list(bpy.data.libraries) if not x.users_id]
    name = f'{title} - {level}' if level else recipe['name']; bpy.context.preferences.filepaths.save_version = 0; os.makedirs(out, exist_ok=True); bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, name + '.blend'), compress=True, relative_remap=True)
    print('MADE', name, len(a.pieces), 'pieces,', len({o.data.name for o in bpy.data.objects if o.type in ('MESH', 'CURVES') and not o.library}), 'shapes')


def main():
    global BESIDE
    import argparse
    p = argparse.ArgumentParser(prog='compile.py'); p.add_argument('recipe'); p.add_argument('--library'); p.add_argument('--out'); p.add_argument('--make', action='append')
    k = p.parse_args(sys.argv[sys.argv.index('--') + 1:]); BESIDE = os.path.dirname(os.path.abspath(k.recipe)); library = os.path.abspath(k.library or os.path.dirname(BESIDE)); out = os.path.abspath(k.out or BESIDE)
    print('compile.py', VERSION)
    if os.path.basename(k.recipe) == 'asset.json': presets(k.recipe, library, out, k.make); return
    recipes.family(k.recipe, library, k.make)   # everything inside it is sound too, and agrees on where things come from
    recipe = recipes.load(k.recipe, library, recipes.pick(recipes.read(k.recipe), k.make)); ready = {q['name']: q for q in recipe.get('ready_made', [])}
    for job in k.make or ['adjustable', *(f'{n}:{l}' for n, q in ready.items() for l in q.get('levels', LEVELS))]:
        if job == 'adjustable': make(recipe, library, out); continue
        n, _, l = job.rpartition(':')
        if n not in ready or l not in LEVELS: stop(f'there is no ready-made {job}')
        make(recipe, library, out, n, l, ready[n].get('settings'), ready[n].get('swap_materials'), ready[n].get('pose'))


if __name__ == '__main__':
    try: main()
    except Wrong as e: raise SystemExit(f'Recipe error: {e}')

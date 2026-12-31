"""Compares compiled files with the ones the old scripts made: every piece's points, surface values, materials and place.
    blender ... -P compare.py -- JOBS.json      JOBS: [[old file, new file, how far to move the old one along X, {setting: value}, only names starting with]]"""
import json, sys
import bpy, numpy as np
KEY = {'FLOAT': ('value', 1), 'FLOAT_VECTOR': ('vector', 3), 'FLOAT2': ('vector', 2)}
def hair(o, e, move):   # strands: every point's place and thickness, the points in each strand, and its material
    d = e.data; M = np.array(e.matrix_world); v = {}
    for a in d.attributes:
        if a.data_type in KEY and not a.name.startswith('.') and len(a.data): k, n = KEY[a.data_type]; q = np.empty(len(a.data) * n, 'f'); a.data.foreach_get(k, q); v[a.name] = q.reshape(-1, n)
    if 'position' not in v: return None, None
    v['position'] = v['position'] @ M[:3, :3].T + M[:3, 3] + [move, 0, 0]; v['strands'] = np.array([[c.points_length] for c in d.curves], 'f'); i = np.zeros(len(d.curves), 'i')
    if 'material_index' in d.attributes: d.attributes['material_index'].data.foreach_get('value', i)
    return v, np.array([m.name if m else '' for m in d.materials] or [''])[i]
def read(path, settings, move, only):
    bpy.ops.wm.open_mainfile(filepath=path); out = {}
    for o in bpy.data.objects:
        if o.type == 'EMPTY' and not o.library and settings and all(k in o.keys() for k in settings):
            for k, v in settings.items(): o[k] = v
            o.update_tag()
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get()
    for o in bpy.data.objects:
        if o.library or not (o.type in ('MESH', 'CURVES') or o.type == 'CURVE' and o.modifiers) or o.display_type == 'WIRE' or not o.name.startswith(only): continue
        e = o.evaluated_get(dg)
        if e.hide_render: continue
        if o.type == 'CURVES': out[o.name] = hair(o, e, move); continue
        m = e.to_mesh(); M = np.array(e.matrix_world); v = {}
        for a in m.attributes:
            if a.data_type in KEY and a.name != 'custom_normal' and len(a.data): k, n = KEY[a.data_type]; q = np.empty(len(a.data) * n, 'f'); a.data.foreach_get(k, q); v[a.name] = q.reshape(-1, n)
        if 'position' not in v: out[o.name] = (None, None); e.to_mesh_clear(); continue   # nothing in it, such as milk teeth before they grow
        v['position'] = v['position'] @ M[:3, :3].T + M[:3, 3] + [move, 0, 0]
        i = np.empty(len(m.polygons), 'i'); m.polygons.foreach_get('material_index', i); names = [s.material.name if s.material else '' for s in o.material_slots] if not o.modifiers or any(s.link == 'OBJECT' for s in o.material_slots) else []; names = names if len(names) == len(m.materials) else [x.name if x else '' for x in m.materials]
        out[o.name] = (v, np.array(names)[i] if len(i) else i); e.to_mesh_clear()
    return out, [l.filepath for l in bpy.data.libraries if l.is_missing]
total = wrong = 0
for old, new, move, settings, only in json.load(open(sys.argv[-1])):
    A, _ = read(old, settings, move, only); B_, missing = read(new, settings, 0, ''); bad = []; empty = [n for n in sorted(set(A) & set(B_)) if A[n][0] is None and B_[n][0] is None]
    if set(A) != set(B_): bad.append(('only old', sorted(set(A) - set(B_))[:4], 'only new', sorted(set(B_) - set(A))[:4]))
    for n in sorted(set(A) & set(B_)):
        (a, m), (b, k) = A[n], B_[n]; d = []
        if n in empty: continue
        if a is None or b is None: bad.append((n, 'empty in the ' + ('old' if a is None else 'new') + ' file only')); continue
        if set(a) != set(b): d.append(('values', sorted(set(a) ^ set(b))))
        for q in set(a) & set(b):
            if a[q].shape != b[q].shape: d.append((q, a[q].shape, b[q].shape))
            else:
                w = float(np.abs(a[q] - b[q]).max())
                if w > (2e-5 if q == 'position' else 1e-6 if q == 'radius' else 2e-3): d.append((q, round(w, 7 if q == 'radius' else 6), 'share of points', round(float((np.abs(a[q] - b[q]).max(1) > 2e-3).mean()), 4)))
        if m.shape != k.shape or (m != k).any(): d.append(('materials', sorted(set(m)), sorted(set(k))))
        if d: bad.append((n, d))
    total += len(A); wrong += len(bad); print('CMP', new.split('/')[-1], settings or '', len(A), 'pieces', 'SAME' if not bad else f'{len(bad)} differ', bad[:3], *(['empty in both:', empty] if empty else []), 'missing' if missing else '', missing[:2])
print('CMP TOTAL', total, 'pieces,', wrong, 'differ')

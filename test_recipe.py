"""Tests for recipe.py. Run python3 test_recipe.py. They need no Blender."""
import copy, hashlib, json, math, subprocess, tempfile, unittest
from pathlib import Path
from recipe import resting, Wrong, bases, expand, family, faults, files, garments, material_file, pick, travel, used_materials, whole, work_out

GOOD = {'recipe': 1, 'name': 'Shelf', 'controls': [{'name': 'Width', 'as': 'W', 'default': .8, 'min': .4, 'max': 1.6, 'unit': 'm'}], 'worked_out': {'inside': '=W-0.036'},
        'parts': {'Board': 'board/Board'}, 'materials': {'Oak': 'oak/Oak'}, 'places': [{'name': 'lid'}],
        'pieces': [{'name': 'top', 'at': [0, 0, '=W/2'], 'on': 'lid', 'part': 'Board', 'settings': {'Length': '=inside'}, 'materials': {'Wood': 'Oak'}}], 'ready_made': [{'name': 'Shelf'}]}

class Recipes(unittest.TestCase):
    def bad(self, change, words):
        r = copy.deepcopy(GOOD); change(r); got = faults(r); self.assertTrue(any(words in g for g in got), got)
    def test_good(self): self.assertEqual(faults(GOOD), [])
    def test_sums(self):
        self.assertEqual(work_out('1 if a<2 else 0', {'a': 1}), 1); self.assertAlmostEqual(work_out('max(a,2)*sqrt(4)-1', {'a': 1}), 3)
        for t in ('__import__("os")', 'a.b', '(1).real', 'open(1)', '[1][0]', '"x"', 'a**2', 'lambda: 1', 'True', 'b', '1/0', 'sqrt(-1)', 'pow(9,9999)'):
            with self.assertRaises(Wrong, msg=t): work_out(t, {'a': 1})
    def test_repeat(self):
        r = expand({'pieces': [{'repeat': {'count': 3}, 'name': 'peg {n}', 'at': ['=W/{n+1}', 0, '{n*0.5}']}, {'repeat': {'each': ['x', 's'], 'rows': [[.1, 4], [.2, 9]]}, 'name': 'nail {n}', 'at': ['{x}', 0, 0], 'settings': {'Seed': '{s}'}}]})
        self.assertEqual([p['name'] for p in r['pieces']], ['peg 1', 'peg 2', 'peg 3', 'nail 1', 'nail 2']); self.assertEqual(r['pieces'][1]['at'], ['=W/3', 0, 1.]); self.assertEqual(r['pieces'][4], {'name': 'nail 2', 'at': [.2, 0, 0], 'settings': {'Seed': 9}})
        self.assertEqual(expand({'worked_out': {'g{n}': {'repeat': {'count': 2}, 'value': '=W*{n}'}}})['worked_out'], {'g1': '=W*1', 'g2': '=W*2'})
    def test_braces_for_numbers(self):
        r = copy.deepcopy(GOOD); r['pieces'][0].update(name='top {n}', repeat={'each': ['x'], 'rows': [[1], [-1]]}, x=['{x}', 0, 0], y=[0, '{x}', 0]); self.assertEqual(faults(r), [])
        r['pieces'][0]['repeat']['rows'][0] = ['left']; self.assertTrue(faults(r))
    def test_repeat_faults(self):
        self.bad(lambda r: r['pieces'][0].update(repeat={'count': 2}), 'two things use'); self.bad(lambda r: r['pieces'][0].update(name='a{n}', repeat={'count': 10 ** 9}), 'more than')
        self.bad(lambda r: r['pieces'][0].update(name='a{n}', repeat={'each': ['x'], 'rows': [[1, 2]]}), 'every row'); self.bad(lambda r: r['pieces'][0].update(repeat={}), 'needs either')
    def test_faults(self):
        P = lambda r: r['pieces'][0]
        for change, words in ((lambda r: r.update(hello=1), 'unknown entry'), (lambda r: r.update(name='../x'), 'file name'), (lambda r: r['parts'].update(Board='../x/Board'), 'outside'), (lambda r: P(r).update(part='Bord'), 'not in parts'), (lambda r: P(r).update(on='lib'), 'no place'),
                              (lambda r: P(r)['settings'].update(Length='=Z'), 'do not know'), (lambda r: P(r)['settings'].update(Length='=1 if W<9 else Z'), 'do not know'), (lambda r: P(r)['settings'].update(Across=[0, '=Z', 1]), 'do not know'), (lambda r: P(r)['settings'].update(Length='=1/(W-0.4)'), 'smallest'), (lambda r: P(r)['materials'].update(Wood='Ash'), 'not in materials'), (lambda r: r['materials'].update(Ash='ash/Ash'), 'never used'),
                              (lambda r: r['controls'].append(dict(r['controls'][0], name='B', **{'as': 'B'})), 'does nothing'), (lambda r: r['ready_made'].append({'name': 'x', 'settings': {'Width': 9}}), 'limits'), (lambda r: P(r).update(turn=[0, 0, 0], x=[1, 0, 0]), 'both'),
                              (lambda r: r['controls'][0].update({'as': 'max'}), 'cannot be used'), (lambda r: r['controls'][0].update(default=1, min=1, max=2), 'all whole'), (lambda r: P(r)['settings'].update(Length='=W+' + '+'.join(['1'] * 200)), '255'), (lambda r: P(r).update(then=[{'cut': 'top'}]), 'cutter')): self.bad(change, words)
    def test_only_the_chosen_materials(self):
        with tempfile.TemporaryDirectory() as d:
            for f in ('board/Board.blend', 'oak/Oak - 4K.blend'): (Path(d) / f).parent.mkdir(exist_ok=True); (Path(d) / f).touch()
            check = lambda *only: faults(GOOD, d, d, pick(GOOD, only))
            self.assertEqual(check('Shelf:Standard'), []); self.assertTrue(check('Shelf:Background')); self.assertTrue(check('adjustable')); self.assertTrue(faults(GOOD, d, d)); self.assertEqual(material_file(d, 'oak/Oak', 'Standard').name, 'Oak - 4K.blend')
            (Path(d) / 'oak/Oak.blend').touch(); self.assertEqual(faults(GOOD, d, d), []); self.assertEqual(material_file(d, 'oak/Oak', 'Background').name, 'Oak.blend')
        with self.assertRaises(Wrong): pick(GOOD, ['Shelf:Best'])
    def test_only_the_chosen_folders(self):
        r = copy.deepcopy(GOOD); r['uses'] = {n: f'github:someone/{n}' for n in ('board', 'oak', 'pine')}; r['materials']['Pine'] = 'pine/Pine'; r['ready_made'].append({'name': 'Pine shelf', 'swap_materials': {'Oak': 'Pine'}})
        with tempfile.TemporaryDirectory() as d:
            check = lambda *only: faults(r, d, d, pick(r, only) if only else None)
            for f in ('board/Board.blend', 'oak/Oak.blend'): (Path(d) / f).parent.mkdir(exist_ok=True); (Path(d) / f).touch()
            self.assertEqual(check('adjustable'), []); self.assertEqual(check('Shelf:Hero'), [])
            for lost in (check('Pine shelf:Hero'), check('adjustable', 'Pine shelf:Hero'), check()): self.assertTrue(any('no folder called pine' in w for w in lost), lost)
            (Path(d) / 'pine').mkdir(); (Path(d) / 'pine/Pine.blend').touch(); (Path(d) / 'oak/Oak.blend').unlink(); (Path(d) / 'oak').rmdir(); self.assertEqual(check('Pine shelf:Hero'), []); self.assertTrue(any('no folder called oak' in w for w in check('adjustable')))
    def test_smooth_line(self):
        line = lambda pts: (lambda r: r['pieces'][0].update(path={'points': pts, 'smooth': True}))
        r = copy.deepcopy(GOOD); line([[0, 0, i] for i in range(4)])(r); self.assertEqual(faults(r), [])
        self.bad(line([[0, 0, i] for i in range(3)]), 'at least 4'); self.bad(line([[[0, 0, i]] * 3 for i in range(4)]), 'places only')
    def test_hair(self):
        r = copy.deepcopy(GOOD); r['pieces'][0]['start'] = 'hair'; self.assertEqual(faults(r), [])
        self.bad(lambda r: r['pieces'][0].update(start='wire'), 'one of'); self.bad(lambda r: r['pieces'][0].update(start='hair', path={'points': [[0, 0, 0], [0, 0, 1]]}), 'only one'); self.bad(lambda r: r['pieces'][0].update(start='hair', cutter=True), 'cannot be cut')
    def test_rigs(self):
        def rigged():
            r = copy.deepcopy(GOOD); r['parts']['Joints'] = 'cat/Cat'; r['pieces'].append({'name': 'joints', 'part': 'Joints', 'settings': {'Rig': {'rig': 'bones'}}, 'helper': True}); r['pieces'][0]['settings']['Rig'] = {'rig': 'bones'}
            r['rigs'] = [{'name': 'bones', 'from': 'cat/Cat', 'object': 'Cat', 'joints': {'piece': 'joints'}, 'turns_with': [{'bone': 'twist.{s}', 'of': 'paw.{s}', 'axes': 'y', 'share': .5, 'repeat': {'each': ['s'], 'rows': [['L'], ['R']]}}], 'angles': {'toes': {'bone': 'toes', 'axis': 'x'}},
                          'limits': [{'bone': 'claw', 'x': ['=min(0,-60-toes)', '=40*W']}], 'limits_on': '=min(1,W)', 'poses': {'Sit': {'paw.L': [90, 0, 0]}}}]; r['ready_made'][0]['pose'] = {'bones': ['Sit']}; return r
        self.assertEqual(faults(rigged()), []); self.assertEqual([(c['bone'], c['of']) for c in expand(rigged())['rigs'][0]['turns_with']], [('twist.L', 'paw.L'), ('twist.R', 'paw.R')])
        for change, words in ((lambda r, g: g.update({'from': '../cat/Cat'}), 'outside'), (lambda r, g: g['joints'].update(piece='jonts'), 'no piece'), (lambda r, g: g['limits'].append({'bone': 'claw'}), 'twice'), (lambda r, g: g['limits'][0].update(x=[5, 1]), 'least is more'), (lambda r, g: g['limits'][0].update(x=[0, '=tows']), 'do not know'),
                              (lambda r, g: r['pieces'][0]['settings'].update(Length='=toes'), 'do not know'), (lambda r, g: g['angles'].update(W=g['angles']['toes']), 'already'), (lambda r, g: g['turns_with'].append({'bone': 'a', 'of': 'a'}), 'itself'), (lambda r, g: r['ready_made'][0].update(pose={'bones': ['Stand']}), 'no pose'),
                              (lambda r, g: r['ready_made'][0].update(pose={'cat': ['Sit']}), 'no rig'), (lambda r, g: r['pieces'][1]['settings'].update(Rig={'rig': 'bone'}), 'bone'), (lambda r, g: r['pieces'][1].update(cutter=True), 'helper'), (lambda r, g: g['limits'][0].update(x=['=W*10-9', 10]), 'when Width is 1.6'), (lambda r, g: g['limits'].append({'bone': 'ear'}), 'no x, y or z'), (lambda r, g: g['limits'][0].update(x=[2, 5]), 'bent at rest'), (lambda r, g: g['poses'].update(Lie={'paw.L': [90, 0]}), ''), (lambda r, g: g.update(name='top'), 'two things')):
            r = rigged(); change(r, r['rigs'][0]); got = faults(r); self.assertTrue(any(words in q for q in got), (words, got))
    def test_swaps(self): self.assertEqual(used_materials(GOOD, {'Oak': 'Pine'}), {'Pine'})
    def test_strict_uses_the_tagged_list(self):   # a recipe with no parts, so nothing has to be opened in Blender
        with tempfile.TemporaryDirectory() as d:
            box = Path(d).resolve() / 'box'; box.mkdir(); big = box / 'Big.json'; body = json.dumps({'recipe': 1, 'name': 'Box', 'places': [{'name': 'lid'}], 'pieces': []})
            git = lambda *a: subprocess.run(['git', '-C', str(box), '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', *a], check=True, capture_output=True)
            def put(version, size=0, listed=True, tag=True):   # Big.json is never in git, only in the list
                data = big.read_bytes(); (box / 'asset.json').write_text(json.dumps({'version': version, 'release_files': {'Big.json': {'size': len(data) + size, 'sha256': hashlib.sha256(data).hexdigest()}} if listed else {}}))
                if tag: git('add', 'asset.json'); git('commit', '-q', '-m', version); git('tag', 'v' + version)
            strict = lambda: files(big, d, strict=True); git('init', '-q'); big.write_text(body)
            put('1.0.0'); self.assertEqual(strict()['repositories']['box']['release'], '1.0.0')
            put('1.0.0', listed=False, tag=False); strict()   # taking it out of the folder's list changes nothing
            put('1.0.1', listed=False); put('1.0.1', tag=False)   # listed in the folder only
            with self.assertRaisesRegex(Wrong, 'is not what release 1.0.1 holds'): strict()
            put('1.0.2', size=1)
            with self.assertRaisesRegex(Wrong, 'is not what release 1.0.2 holds'): strict()
            put('1.0.3'); big.write_text(body + ' '); put('1.0.3', tag=False)   # file and list both changed after the release
            with self.assertRaisesRegex(Wrong, 'is not what release 1.0.3 holds'): strict()
    # ---- where things come from
    HERE = {'board': 'github:someone/board', 'oak': 'github:someone/oak'}
    def test_uses(self):
        put = lambda **more: (lambda r: r.update(uses={**self.HERE, **more})); local = {'from': 'assetstudio:building.board@3', 'digest': 'sha256:' + 'a' * 64}
        for more in ({}, {'board': local}): r = copy.deepcopy(GOOD); put(**more)(r); self.assertEqual(faults(r), [], more)
        for more, words in (({'board': 'github:someone/board@1.0.0'}, 'leave out the version'), ({'board': 'github:someone/plank'}, 'short name has to be plank'), ({'board': 'someone/board'}, 'start with its source'), ({'board': 5}, 'should be a reference'), ({'board': local['from']}, 'needs its digest'), ({'board': {**local, 'digest': 'sha256:1'}}, '64 letters'), ({'board': {**local, 'path': '/x'}}, 'should be a reference'), ({'board': {'from': 'github:someone/board', 'digest': local['digest']}}, 'leave out the digest'), ({'nail': 'github:someone/nail'}, 'nothing here takes')): self.bad(put(**more), words)
        self.bad(lambda r: r.update(uses={'oak': self.HERE['oak']}), 'board is not in uses')
        with tempfile.TemporaryDirectory() as d: r = copy.deepcopy(GOOD); put(board=local)(r); self.assertIn('there is no folder called board. It comes from assetstudio:building.board@3', faults(r, d))
    def test_uses_have_to_agree(self):
        with tempfile.TemporaryDirectory() as d:
            top = Path(d).resolve(); [(top / n).mkdir() for n in ('a', 'b', 'oak')]; oak = lambda c: {'from': 'assetstudio:oak@1', 'digest': 'sha256:' + c * 64}; (top / 'oak/Oak.blend').touch(); (top / 'oak/Board.blend').touch()
            piece = {'parts': {'Board': 'oak/Board'}, 'pieces': [{'name': 'x', 'part': 'Board'}]}
            def put(x, y): (top / 'b/B.json').write_text(json.dumps({'recipe': 1, 'name': 'B', 'uses': {'oak': y}, **piece})); (top / 'a/A.json').write_text(json.dumps({'recipe': 1, 'name': 'A', 'uses': {'oak': x, 'b': 'github:someone/b'}, **piece, 'assemblies': [{'name': 'b', 'from': 'b/B'}]}))
            put(oak('1'), oak('1')); self.assertEqual(len(family(top / 'a/A.json', top)), 2)
            put(oak('1'), oak('2'))
            with self.assertRaisesRegex(Wrong, 'only one of them'): family(top / 'a/A.json', top)
            put(oak('1'), oak('1'))
            with self.assertRaisesRegex(Wrong, 'other people cannot get'): files(top / 'a/A.json', top, strict=True)
    # ---- what controls mean
    def test_choices(self):
        def side(**more): return lambda r: (r['controls'].append({'name': 'Side', 'as': 'S', 'default': 0, 'min': 0, 'max': 1, **more}), r['pieces'][0].update(show='=S'))
        two = [{'value': 0, 'name': 'Left', 'id': 'left'}, {'value': 1, 'name': 'Right'}]
        for more in ({'choices': two, 'id': 'side'}, {'on_off': True}): r = copy.deepcopy(GOOD); side(**more)(r); self.assertEqual(faults(r), [], more)
        for more, words in (({'choices': two, 'on_off': True}, 'both'), ({'choices': two, 'max': 2}, 'one choice for each'), ({'choices': two[::-1]}, 'in order'), ({'choices': [two[0], {'value': 1, 'name': 'Left'}]}, 'same name'), ({'on_off': True, 'max': 2}, 'from 0 to 1'), ({'on_off': True, 'default': 0.0}, 'whole numbers'), ({'id': 'Side one'}, 'right form')): self.bad(side(**more), words)
        self.bad(lambda r: r['controls'].extend([{'name': n, 'as': n, 'default': 0, 'min': 0, 'max': 1, 'id': 'same'} for n in 'AB']), 'the id same')
    def go(self, p, now=0., lo=0, hi=1.): return travel({'name': 'x', **p}, {'name': 'Open', 'as': 'O', 'default': 0., 'min': lo, 'max': hi}, lambda v: {'O': now if v is None else v, 'L': .4})
    def test_travel(self):
        self.assertIsNone(self.go({'at': [1, 2, '=L']}))
        self.assertEqual(self.go({'at': [0, '=-min(O,L)', 1]}, .1), {'kind': 'slide', 'axis': [0, -1, 0], 'unit': 'm', 'from': -.1, 'to': .3})
        self.assertEqual(self.go({'at': ['=O', 0, 0], 'x': [0, 1, 0], 'y': [-1, 0, 0]})['axis'], [0, -1, 0])   # along its own axes
        self.assertEqual(self.go({'turn': [0, 0, '=-O*2']}, .25), {'kind': 'turn', 'axis': [0, 0, -1], 'unit': 'rad', 'from': -.5, 'to': 1.5})
        self.assertEqual(self.go({'turn': [math.pi / 2, 0, '=O']})['axis'], [0, 1, 0])   # standing on end, so up is its own Y
        for p in ({'at': ['=O', 0, 0], 'turn': ['=O', 0, 0]}, {'turn': ['=O', '=O', 0]}, {'at': ['=cos(O)', '=sin(O)', 0]}, {'at': ['=O', 0, 0], 'scale': [2, 1, 1]}):
            with self.assertRaises(Wrong): self.go(p)
    def test_motion_lost(self):
        r = copy.deepcopy(GOOD); r['controls'][0]['motion_lost'] = True; self.assertEqual(faults(r), []); self.bad(lambda r: r['controls'][0].update(motion_lost=True, motion=True), 'only be one')
    # ---- building on another recipe
    def on(self, d, over, base=None):   # a recipe in a/A.json that builds on b/B.json
        top = Path(d).resolve(); [(top / n).mkdir(exist_ok=True) for n in ('a', 'b', 'board', 'oak', 'elm')]; [(top / f).touch() for f in ('board/Board.blend', 'oak/Oak.blend', 'elm/Elm.blend')]
        b = copy.deepcopy(GOOD); b['pieces'][0]['then'] = [{'part': 'Board'}]; b['uses'] = dict(self.HERE); (base or (lambda r: None))(b); (top / 'b/B.json').write_text(json.dumps(b))
        (top / 'a/A.json').write_text(json.dumps({'recipe': 1, 'name': 'Tall shelf', 'extends': 'b/B', 'uses': {'b': 'github:someone/b'}, **over})); return top / 'a/A.json', top
    def test_extends(self):
        with tempfile.TemporaryDirectory() as d:
            f, top = self.on(d, {}); r = whole(f, top); self.assertEqual(faults(r, top, f.parent), []); self.assertEqual((r['name'], r['controls'], r['pieces'][0]['part'], 'ready_made' in r, 'size' in r), ('Tall shelf', GOOD['controls'], 'Board', False, False))
            f, top = self.on(d, {'uses': {'b': 'github:someone/b', 'elm': 'github:someone/elm'}, 'materials': {'Elm': 'elm/Elm'}, 'copy': {'shelf': {'of': 'top', 'on': None, 'settings': {'Depth': 1}}}, 'pieces': [{'name': 'foot', 'part': 'Board'}],
                'change': {'controls': {'Width': {'max': 3}}, 'worked_out': {'inside': '=W'}, 'pieces': {'top': {'settings': {'Length': None, 'Depth': 2}, 'materials': {'Wood': 'Elm'}, 'then_add': [{'part': 'Board', 'settings': {'Seed': 1}}]}}}})
            r = whole(f, top); self.assertEqual(faults(r, top, f.parent), []); t, c, foot = r['pieces']
            self.assertEqual((t['settings'], t['materials'], t['then']), ({'Depth': 2}, {'Wood': 'Elm'}, [{'part': 'Board'}, {'part': 'Board', 'settings': {'Seed': 1}}]))
            self.assertEqual((c['name'], c['settings'], 'on' in c, 'of' in c), ('shelf', {'Length': '=inside', 'Depth': 1}, False, False))   # a copy is of the piece as it was, before the changes
            self.assertEqual((r['controls'][0]['max'], r['controls'][0]['min'], r['worked_out']['inside'], foot['name']), (3, .4, '=W', 'foot'))
            f, top = self.on(d, {'without': {'pieces': ['top'], 'places': ['lid']}, 'pieces': [{'name': 'top', 'part': 'Board', 'settings': {'Length': '=inside'}}]}); r = whole(f, top); self.assertEqual((r['pieces'], 'places' in r), ([{'name': 'top', 'part': 'Board', 'settings': {'Length': '=inside'}}], False))
    def test_extends_faults(self):
        with tempfile.TemporaryDirectory() as d:
            for over, words in (({'pieces': [{'name': 'top', 'part': 'Board'}]}, 'top is already in pieces of b/B'), ({'parts': {'Board': 'oak/Oak'}}, 'Board is already in parts'), ({'change': {'pieces': {'lid': {}}}}, 'change has lid, but b/B has nothing'), ({'without': {'controls': ['Depth']}}, 'without has Depth'),
                    ({'change': {'pieces': {'top': {'show': None}}}}, 'there is no show to take away'), ({'change': {'pieces': {'top': {'settings': {'Seed': None}}}}}, 'there is no Seed to take away'), ({'change': {'pieces': {'top': {'name': 'x'}}}}, 'another name'), ({'change': {'size': 2}}, 'change cannot have size'),
                    ({'change': {'pieces': {'top': {}}}, 'without': {'pieces': ['top']}}, 'both change and without'), ({'copy': {'x': {'of': 'lid'}}}, 'no piece called that'), ({'copy': {'top': {'of': 'top'}}}, 'already in pieces'), ({'extends': 'c/C'}, 'there is no'), ({'extends': '../b/B'}, 'extends should be'), ({'extends': 'a/A'}, 'builds on itself')):
                f, top = self.on(d, over)
                with self.assertRaisesRegex(Wrong, words, msg=over) as e: whole(f, top)
                if 'there is no' not in words or 'take' in words: self.assertIn('A.json', str(e.exception))   # says which file to look in
            f, top = self.on(d, {}, lambda r: r.update(extends='a/A'))
            with self.assertRaisesRegex(Wrong, 'builds on itself'): whole(f, top)
            f, top = self.on(d, {'uses': {}}); self.assertIn('b is not in uses, so nothing says where it comes from', faults(whole(f, top), top, f.parent))
            f, top = self.on(d, {'hello': 1}); self.assertTrue(any('unknown entry' in x for x in faults(whole(f, top), top, f.parent)))
            f.write_text(json.dumps({**GOOD, 'change': {}}))
            with self.assertRaisesRegex(Wrong, 'only means something with extends'): whole(f, top)
    # ---- clothes
    SHIRT = {'garment': 1, 'name': 'Shirt', 'uses': {'elm': 'github:someone/elm'}, 'parts': {'Cloth': 'board/Board'}, 'materials': {'Cloth': {'from': 'elm/Elm', 'name': 'Elm'}}, 'settings': {'Fit': '=fits', 'Loose': 1}, 'controls': [{'name': 'Fit', 'as': 'fits', 'default': 1., 'min': 0, 'max': 1}],
             'wearer': {'Width': 1.5}, 'outside': '{name}', 'covers': [{'part': 'Cloth', 'settings': {'Garment': {'piece': '{name}'}}}],
             'pieces': [{'name': '{name}', 'part': 'Cloth', 'settings': {'Body': {'wearer': 'body'}, 'Under': {'below': True}, 'Fit': {'setting': 'Fit'}, 'Loose': {'setting': 'Loose'}, 'Stuff': {'slot': 'Cloth'}}}]}
    def wear(self, d, wears, shirt={}, base=None, **over):
        f, top = self.on(d, {'uses': {'b': 'github:someone/b', 'hats': 'github:someone/hats'}, 'wears': wears, **over}, lambda r: (r.update(wearer={'body': 'top', 'unbent': 'top'}), (base or (lambda r: None))(r))); (top / 'hats').mkdir(exist_ok=True); (top / 'hats/Shirt.garment.json').write_text(json.dumps({**self.SHIRT, **shirt})); return f, top
    def over(self, top, name='C', on='a/A', **more):   # another outfit on top
        (top / 'a').mkdir(exist_ok=True); g = top / f'a/{name}.json'; g.write_text(json.dumps({'recipe': 1, 'name': name, 'extends': on, **more})); return g
    VEST, COAT = {'name': 'vest', 'from': 'hats/Shirt'}, {'name': 'coat', 'from': 'hats/Shirt', 'settings': {'Loose': 2}, 'materials': {'Cloth': 'Oak'}}
    def seen(self, f, top): r = whole(f, top); self.assertEqual(faults(r, top, f.parent), []); return r, {q['name']: q for q in r['pieces']}, {c['name']: c for c in r['controls']}
    def test_wears(self):
        with tempfile.TemporaryDirectory() as d:
            f, top = self.wear(d, [self.VEST, self.COAT]); r, p, c = self.seen(f, top)
            self.assertEqual(p['vest']['settings'], {'Body': {'piece': 'top'}, 'Fit': '=fits', 'Loose': 1, 'Stuff': {'material': 'Elm'}})   # nothing is under the first, so it has no Under
            self.assertEqual((p['coat']['settings']['Under'], p['coat']['settings']['Loose'], p['coat']['settings']['Stuff']), ({'piece': 'vest'}, 2, {'material': 'Oak'}))
            self.assertEqual([q['settings'] for q in p['skin']['then'][1:]], [{'Garment': {'piece': 'vest'}}, {'Garment': {'piece': 'coat'}}]); self.assertTrue(p['top']['helper']); self.assertNotIn('helper', p['skin']); self.assertEqual(len(p['top']['then']), 1)
            self.assertEqual((len(c), c['Width']['default'], r['uses']['elm']), (len(GOOD['controls']) + 1, 1.5, 'github:someone/elm')); self.assertEqual([x.name for x in garments(f, top)], ['Shirt.garment.json'])
    def test_wears_on_top(self):   # everything is put together first, and then dressed once
        with tempfile.TemporaryDirectory() as d:
            f, top = self.wear(d, [self.VEST, self.COAT]); r, p, c = self.seen(self.over(top, wears=[{'name': 'cape', 'from': 'hats/Shirt'}]), top); self.assertEqual((p['cape']['settings']['Under'], len(p['skin']['then'])), ({'piece': 'coat'}, 4))
            r, p, c = self.seen(self.over(top, without={'wears': ['vest']}), top); self.assertEqual(('vest' in p, 'Under' in p['coat']['settings'], len(p['skin']['then'])), (False, False, 2))   # taken off, and the next one closes up
            g = self.over(top, without={'wears': ['vest', 'coat']}); r, p, c = self.seen(g, top); self.assertEqual(('skin' in p, 'helper' in p['top'], 'Fit' in c, 'hats' in r['uses'], garments(g, top)), (False, False, False, False, []))
            h = self.over(top, 'Silk', materials={'Silk': 'elm/Elm'}, uses={'elm': 'github:someone/elm'}, wears=[{'name': 'cape', 'from': 'hats/Shirt', 'materials': {'Cloth': 'Silk'}}]); self.seen(h, top); r, p, c = self.seen(self.over(top, 'D', 'a/Silk', without={'wears': ['cape']}), top); self.assertEqual(('Silk' in r['materials'], 'cape' in p), (False, False))
            r, p, c = self.seen(self.over(top, change={'wears': {'coat': {'settings': {'Loose': 3}}}}), top); self.assertEqual(p['coat']['settings']['Loose'], 3)
            r, p, c = self.seen(self.over(top, change={'pieces': {'top': {'settings': {'Depth': 7}}}}), top); self.assertEqual((p['top']['settings']['Depth'], p['skin']['settings']['Depth']), (7, 7))   # the body that shows changes along with the whole one
            one = self.over(top, 'One', uses={'elm': 'github:someone/elm'}, materials={'Silk': 'elm/Elm'}, change={'pieces': {'vest': {'settings': {'Loose': 9}, 'materials': {'Trim': 'Silk'}}}}, copy={'spare vest': {'of': 'vest'}}); self.assertEqual(self.seen(one, top)[1]['vest']['settings']['Loose'], 9)
            r, p, c = self.seen(self.over(top, 'D', 'a/One', without={'wears': ['vest']}), top); self.assertEqual(('vest' in p, 'spare vest' in p, 'Silk' in r['materials']), (False, False, False))   # an earlier outfit's changes go with the garment
            for more in ({}, {'change': {'pieces': {'vest': {'settings': {'Loose': 4}}}}}):   # and don't come back on a new one of the same name
                off = self.over(top, 'Off', 'a/One', without={'wears': ['vest']}); new = {'wears': [self.VEST], **more}
                for g in (self.over(top, 'D', 'a/Off', **new), self.over(top, 'E', 'a/One', without={'wears': ['vest']}, **{'wears': [self.VEST]}) if not more else off):
                    if g != off: r, p, c = self.seen(g, top); self.assertEqual((p['vest']['settings']['Loose'], 'spare vest' in p, 'Silk' in r['materials']), (4 if more else 1, False, False))
            self.over(top, 'One', change={'pieces': {'vets': {}}})
            with self.assertRaisesRegex(Wrong, 'One.json: change has vets'): whole(self.over(top, 'D', 'a/One', without={'wears': ['vest']}), top)
            self.over(top, 'One')
            with self.assertRaisesRegex(Wrong, 'D.json: change has vest'): whole(self.over(top, 'D', 'a/One', without={'wears': ['vest']}, change={'pieces': {'vest': {}}}), top)
            loose = self.over(top, 'Loose', change={'controls': {'Fit': {'default': 0}, 'Width': {'default': 1.4}}, 'pieces': {'skin': {'settings': {'Depth': 8}}}}); r, p, c = self.seen(self.over(top, 'D', 'a/Loose', wears=[{'name': 'cape', 'from': 'hats/Shirt'}]), top)
            self.assertEqual((c['Fit']['default'], c['Width']['default'], p['skin']['settings']['Depth'], p['top']['settings'].get('Depth')), (0, 1.4, 8, GOOD['pieces'][0]['settings'].get('Depth')))   # what an outfit says itself wins
            f, top = self.wear(d, [self.VEST], change={'controls': {'Fit': {'default': 0}}}); self.assertEqual(self.seen(f, top)[2]['Fit']['default'], 0)   # in the same file as the garment that brings it
    def test_wears_faults(self):
        one = self.VEST; piece = lambda **q: {'shirt': {'pieces': [{'name': '{name}', 'part': 'Cloth', **q}]}}
        for wears, more, words in (([one, one], {}, 'two garments'), ([{**one, 'settings': {'Fitt': 1}}], {}, 'no Fitt in settings'), ([{**one, 'materials': {'Cloth': 'Silk'}}], {}, 'not in materials'), ([{**one, 'materials': {'Lining': 'Oak'}}], {}, 'no Lining in materials'), ([{**one, 'from': 'hats/Hat'}], {}, 'there is no'), ([{'name': 'vest'}], {}, 'from'), ([], {}, 'empty'),
                                   ([one], {'shirt': {'wearer': {'Hat size': 1}}}, 'no control called Hat size'), ([one], piece(settings={'B': {'wearer': 'tail'}}), 'wearer tail'), ([one], {'base': lambda r: r.pop('wearer')}, 'how to dress it'), ([one], {'shirt': {'controls': [{'name': 'Width', 'as': 'X', 'default': 1, 'min': 0, 'max': 2}]}}, 'not the same as the one'),
                                   ([{**one, 'from': 'hats/../../x/Shirt'}], {}, 'should be repository'), ([{**one, 'from': '../x/Shirt'}], {}, ''), ([one], {'shirt': {'parts': {'Cloth': '../x/Y'}}}, ''), ([one], {'shirt': {'parts': {'Cloth': 'a/../../x/Y'}}}, 'should be repository'), ([one], piece(mesh={'from': '/x/Y', 'object': 'Z'}), 'should be repository'),
                                   ([one], {'uses': {'b': 'github:someone/b'}}, 'hats is not in uses'), ([one, self.COAT], {'shirt': {'pieces': [{'name': 'hem', 'part': 'Cloth'}], 'outside': 'hem'}}, 'called hem, and so has vest'), ([{**one, 'name': 'top'}], {}, 'the one who wears it'), ([{**one, 'name': 'skin'}], {}, 'skin'), ([one], {'shirt': {'outside': 'x'}}, 'outside is x'),
                                   ([one], {'shirt': {'pieces': ['x']}}, 'object'), ([one], {'shirt': {'controls': [3]}}, 'object'), ([one], {'without': {'pieces': ['collar']}}, 'nothing called that'), ([one], {'change': {'pieces': {'collar': {}}}}, 'nothing called that'), ([one], {'without': {'wears': ['hat']}}, 'nothing called that')):
            with self.subTest(words), tempfile.TemporaryDirectory() as d:
                with self.assertRaisesRegex(Wrong, words): r = whole(*self.wear(d, wears, **more)); raise AssertionError(r)
        with tempfile.TemporaryDirectory() as d:
            f, top = self.wear(d, [self.VEST, {'name': 'hat', 'from': 'hats/Hat'}]); (top / 'hats/Hat.garment.json').write_text(json.dumps({**self.SHIRT, 'uses': {'elm': {'from': 'mine:elm', 'digest': 'sha256:' + 'a' * 64}}}))
            with self.assertRaisesRegex(Wrong, 'elm means mine:elm here, but github:someone/elm in'): whole(f, top)   # a build holds one copy of each repository
            f, top = self.on(d, {}, lambda r: r.update(wearer={'body': 'top', 'unbent': 'gone'})); self.assertTrue(any('which is not a piece' in x for x in faults(whole(f, top), top, f.parent)))
    def test_only(self):   # finding a pose shows just the pieces it measures, and puts the rest back as it was
        import sys, unittest.mock as m; from types import SimpleNamespace as N
        fake = {n: m.MagicMock() for n in ('bpy', 'numpy', 'mathutils', 'mathutils.bvhtree', 'bmesh') if n not in sys.modules}
        with m.patch.dict(sys.modules, fake): sys.modules.pop('compile', None); import compile as c
        sys.modules.pop('compile', None); line = N(mute=False); old = N(mute=True); thing = lambda hidden, f=None: N(hide_viewport=hidden, animation_data=N(drivers=N(find=lambda _: f)))
        o = {'lap': thing(True), 'shirt': thing(False, line), 'body': thing(True, old), 'hair': thing(False)}
        r = {'pieces': [{'name': n} for n in (*o, 'left out')], 'places': [{'name': 'seat', 'clears': {'piece': 'body'}}], 'rigs': [{'sizes': {'sit': {'settle': [{'onto': 'lap'}]}}}]}
        back = c.Assembly.only(None, r, o.get); self.assertEqual({n: x.hide_viewport for n, x in o.items()}, {'lap': False, 'shirt': True, 'body': False, 'hair': True}); self.assertTrue(line.mute)
        back(); self.assertEqual({n: x.hide_viewport for n, x in o.items()}, {'lap': True, 'shirt': False, 'body': True, 'hair': False}); self.assertEqual((line.mute, old.mute), (False, True))
    def test_whole_numbers(self):   # a whole default asks for a control that only takes whole numbers
        for more, words in (({'max': .03}, 'limits that are not whole. Write 0.0'), ({'min': -.5, 'max': 1}, 'Write 0.0'), ({'max': 1, 'unit': 'm'}, 'a unit. Write 0.0'), ({'max': 3}, None), ({'max': 3.0}, None), ({'default': 0.0, 'max': .03, 'unit': 'm'}, None)):
            r = copy.deepcopy(GOOD); r['controls'].append({'name': 'Lift', 'as': 'lift', 'default': 0, 'min': 0, **more}); r['pieces'][0]['at'] = [0, 0, '=W/2+lift']; got = faults(r)
            self.assertTrue(any(words in q for q in got), (more, got)) if words else self.assertEqual(got, [], more)
    def test_the_same_entry_twice(self):   # the one underneath may come to need what the one on top already lists
        with tempfile.TemporaryDirectory() as d:
            same = {'uses': {'board': 'github:someone/board', 'b': 'github:someone/b'}, 'parts': {'Board': 'board/Board'}, 'materials': {'Oak': 'oak/Oak'}}; f, top = self.on(d, same, lambda r: r.update(uses={'board': 'github:someone/board', 'oak': 'github:someone/oak'})); self.assertEqual(faults(whole(f, top), top, f.parent), [])
            for k, v in (('uses', {'board': 'github:other/board', 'b': 'github:someone/b'}), ('parts', {'Board': 'oak/Oak'}), ('materials', {'Oak': 'board/Board'})):
                f, top = self.on(d, {**same, k: v}, lambda r: r.update(uses={'board': 'github:someone/board', 'oak': 'github:someone/oak'}))
                with self.assertRaisesRegex(Wrong, 'is already in ' + k): whole(f, top)
    def test_extends_inside_another(self):   # an assembly that uses one which builds on another sees all of its controls
        with tempfile.TemporaryDirectory() as d:
            f, top = self.on(d, {}); (top / 'r').mkdir(); g = top / 'r/Room.json'; put = lambda **s: g.write_text(json.dumps({'recipe': 1, 'name': 'Room', 'uses': {'a': 'github:someone/a'}, 'assemblies': [{'name': 'x', 'from': 'a/A', 'settings': s}]}))
            put(Width=1); self.assertEqual(faults(whole(g, top), top, g.parent), []); self.assertEqual([n for n, _, _ in family(g, top)], ['a/A.json', 'r/Room.json'])
            put(Depth=1); self.assertIn('x sets Depth, which a/A does not have', faults(whole(g, top), top, g.parent))
    def test_shift(self):
        r = copy.deepcopy(GOOD); r['parts']['Bones'] = 'board/Bones'; r['rigs'] = [{'name': 'rig', 'from': 'board/Bones', 'object': 'Bones', 'shift': {'bone': 'hips', 'piece': 'floor'}}]; r['pieces'].append({'name': 'floor', 'part': 'Bones', 'helper': True, 'settings': {'Rig': {'unshifted': 'rig'}}})
        self.assertEqual(faults(r), [])
        for change, words in ((lambda r: r['pieces'][1]['settings'].update(Rig={'rig': 'rig'}), 'each would wait for the other'), (lambda r: r['rigs'][0]['shift'].update(piece='x'), 'no piece called x'), (lambda r: r['rigs'][0].pop('shift'), 'there is no unshifted called rig'), (lambda r: r['rigs'][0]['shift'].pop('bone'), 'bone')):
            q = copy.deepcopy(r); change(q); got = faults(q); self.assertTrue(any(words in g for g in got), (words, got))
    def test_follows(self):   # a place that goes with a bone
        r = copy.deepcopy(GOOD); r['parts']['Bones'] = 'board/Bones'; r['rigs'] = [{'name': 'rig', 'from': 'board/Bones', 'object': 'Bones'}]; r['pieces'].append({'name': 'body', 'part': 'Bones', 'settings': {'Rig': {'rig': 'rig'}}}); r['places'] = [*r.get('places', []), {'name': 'grip', 'follows': {'rig': 'rig', 'bone': 'hand', 'to': 'finger'}, 'at': [0, '=W', .4]}]
        self.assertEqual(faults(r), [])
        for change, words in ((lambda r: r['places'][-1]['follows'].update(rig='x'), 'no rig called x'), (lambda r: r['places'][-1].update(on=r['places'][0]['name']), 'cannot be on a place too'), (lambda r: r['rigs'][0].update(on='grip'), 'which follows a bone'), (lambda r: r['places'][-1]['follows'].pop('bone'), 'bone')):
            q = copy.deepcopy(r); change(q); got = faults(q); self.assertTrue(any(words in g for g in got), (words, got))
    def test_sizes(self):   # a pose that fits something of a size
        r = copy.deepcopy(GOOD); r['parts']['Bones'] = 'board/Bones'; r['pieces'].append({'name': 'body', 'part': 'Bones', 'settings': {'Rig': {'rig': 'rig'}}}); two = {'thin': {'a': [90, 0, 0]}, 'wide': {'a': [30, 0, 0]}}
        r['rigs'] = [{'name': 'rig', 'from': 'board/Bones', 'object': 'Bones', 'poses': two, 'angles': {'bend': {'bone': 'a', 'axis': 'x'}}, 'sizes': {'hold': {'from': 'a', 'to': 'b', 'poses': {'thin': .1, 'wide': .9}}}}]; r['ready_made'] = [{'name': 'Held', 'pose': {'rig': ['thin', {'pose': 'hold', 'size': .03}, {'a': [1, 2, 3]}]}}]
        r['places'] = [*r.get('places', []), {'name': 'grip', 'follows': {'rig': 'rig', 'bone': 'a', 'from': 'b', 'to': 'b'}, 'at': [0, '=.1+bend*W', '=min(90,bend)']}]; self.assertEqual(faults(r), [])
        for change, words in ((lambda r: r['ready_made'][0]['pose']['rig'].append({'pose': 'grab', 'size': .03}), 'no sizes for grab'), (lambda r: r['ready_made'][0]['pose']['rig'].append({'pose': 'hold', 'size': 0}), 'size in metres'), (lambda r: r['ready_made'][0]['pose']['rig'].append({'pose': 'hold'}), 'size in metres'), (lambda r: r['ready_made'][0]['pose']['rig'].append({'a': [1, 2]}), 'three angles'),
                (lambda r: r['rigs'][0]['sizes']['hold']['poses'].update(other=.5), 'no pose called other'), (lambda r: r['rigs'][0]['sizes']['hold']['poses'].update(wide=.1), 'its own size'), (lambda r: two['wide'].update(c=[0, 0, 0]), 'same bones'), (lambda r: r['pieces'][0].update(at=['=bend', 0, 0]), 'uses bend')):
            q = copy.deepcopy(r); two = q['rigs'][0]['poses']; change(q); got = faults(q); self.assertTrue(any(words in g for g in got), (words, got))
    def test_reach(self):   # a pose that goes as far as it takes, and an assembly put down by a place of its own
        with tempfile.TemporaryDirectory() as d:
            top = Path(d); (top / 'a').mkdir(); (top / 'r').mkdir(); (top / 'a/asset.json').write_text('{}'); a = copy.deepcopy(GOOD); a['name'] = 'A'; a.pop('ready_made', None); there = a['places'][0]['name']
            a['rigs'] = [{'name': 'rig', 'from': 'board/Bones', 'object': 'Bones', 'poses': {'low': {'a': [0, 0, 0]}, 'high': {'a': [9, 0, 0]}}, 'sizes': {'sit': {'from': 'a', 'to': 'b', 'poses': {'low': .1, 'high': .9}}}}]; (top / 'a/A.json').write_text(json.dumps(a)); g = top / 'r/Room.json'
            good = {'pose': 'sit', 'reach': {'assembly': 'x', 'place': there}, 'with': there, 'at': [0, 0, .1]}
            def got(on=None, **change):
                q = {k: v for k, v in {**good, **change}.items() if v is not None}
                g.write_text(json.dumps({'recipe': 1, 'name': 'Room', 'uses': {'a': 'github:someone/a'}, 'assemblies': [{'name': 'x', 'from': 'a/A'}, {'name': 'y', 'from': 'a/A', 'on': on or {'assembly': 'x', 'place': there, 'by': there}, 'pose': {'rig': [q]}}]})); return faults(whole(g, top), top, g.parent)
            self.assertEqual(got(), [])
            for wrong, words in ((got({'assembly': 'x', 'place': there, 'by': 'nowhere'}), 'no place of its own called nowhere'), (got(pose='stand'), 'no sizes for stand'), (got(**{'with': 'nowhere'}), 'no place of its own called nowhere'), (got(**{'with': None}), 'needs pose, reach'), (got(at=[1, 2]), 'three numbers'),
                    (got(reach={'assembly': 'x', 'place': 'nowhere'}), 'x has no place called nowhere'), (got(reach={'assembly': 'y', 'place': there}), 'comes first'), (got(reach='x'), 'needs pose, reach')): self.assertTrue(any(words in w for w in wrong), (words, wrong))
            a['rigs'][0]['sizes']['sit']['above'] = 'high'; (top / 'a/A.json').write_text(json.dumps(a)); self.assertEqual(got(), []); a['rigs'][0]['sizes']['sit']['above'] = 'hang'; self.assertTrue(any('no pose called hang' in w for w in faults(a))); a['rigs'][0]['sizes']['sit']['above'] = 'high'
            a['ready_made'] = [{'name': 'Alone', 'pose': {'rig': [good]}}]; self.assertTrue(any('only an assembly inside' in w for w in faults(a)))
    def test_settle_and_keeps(self):   # hands that rest on the lap, and calves that stay clear of the seat
        r = copy.deepcopy(GOOD); r['parts']['Bones'] = 'board/Bones'; r['pieces'].append({'name': 'body', 'part': 'Bones', 'settings': {'Rig': {'rig': 'rig'}}}); on = {'rig': 'rig', 'bone': 'a'}
        r['rigs'] = [{'name': 'rig', 'from': 'board/Bones', 'object': 'Bones', 'poses': {'low': {'a': [0, 0, 0]}, 'high': {'a': [9, 0, 0]}}, 'sizes': {'sit': {'from': 'a', 'to': 'b', 'poses': {'low': .1, 'high': .9}, 'settle': [{'with': 'tip', 'onto': 'body', 'turn': {'a': [5, 0, 0]}}]}}}]
        r['places'] = [*r.get('places', []), {'name': 'tip', 'follows': on}, {'name': 'calf', 'follows': on}, {'name': 'seat', 'follows': on, 'keeps': {'calf': 'seat front'}}]; self.assertEqual(faults(r), [])
        for change, words in ((lambda s, r: s.update({'with': 'x'}), 'place that follows this rig'), (lambda s, r: s.update({'with': ['tip', 'x']}), 'x should be a place'), (lambda s, r: s.update(onto='x'), 'no piece called x'), (lambda s, r: next(p for p in r['pieces'] if p['name'] == 'body').update(show='=W-1'), 'hidden by its show'), (lambda s, r: s['turn'].update(c=[1, 0, 0]), 'turned by the poses'), (lambda s, r: s['turn'].update(a=[1]), 'turn'), (lambda s, r: r['places'][-1].update(keeps={'x': 'seat front'}), 'keeps x'), (lambda s, r: r['places'][-1].pop('follows'), 'has keeps')):
            q = copy.deepcopy(r); change(q['rigs'][0]['sizes']['sit']['settle'][0], q); got = faults(q); self.assertTrue(any(words in g for g in got), (words, got))
    def test_look(self):   # figures that look at something
        with tempfile.TemporaryDirectory() as d:
            top = Path(d); (top / 'a').mkdir(); (top / 'r').mkdir(); (top / 'a/asset.json').write_text('{}'); a = copy.deepcopy(GOOD); a['name'] = 'A'; a.pop('ready_made', None); there, eye, control = a['places'][0]['name'], a['pieces'][0]['name'], a['controls'][0]['name']; turn = {'a': [9, 0, 0]}
            a['rigs'] = [{'name': 'rig', 'from': 'board/Bones', 'object': 'Bones', 'looks': {'from': [eye, eye], 'bone': 'a', 'eyes': {'left': control, 'up': control, 'together': control}, 'eyes_share': .4, 'eyes_most': [20, 25], 'turn': {k: turn for k in ('left', 'right', 'up', 'down')}}}]; self.assertEqual(faults(a), [])
            for change, words in ((lambda e: e.update({'from': ['x', eye]}), 'no piece called x'), (lambda e: e['eyes'].update(up='x'), 'no control called x'), (lambda e: e.pop('bone'), 'bone')): q = copy.deepcopy(a); change(q['rigs'][0]['looks']); got = faults(q); self.assertTrue(any(words in w for w in got), (words, got))
            (top / 'a/A.json').write_text(json.dumps(a)); b = copy.deepcopy(a); b['name'] = 'B'; b.pop('rigs'); (top / 'a/B.json').write_text(json.dumps(b)); g = top / 'r/Room.json'
            def got(look, **more): g.write_text(json.dumps({'recipe': 1, 'name': 'Room', 'uses': {'a': 'github:someone/a'}, 'assemblies': [{'name': 'x', 'from': 'a/A', 'look': look, **more}, {'name': 'y', 'from': 'a/A'}, {'name': 'z', 'from': 'a/B'}]})); return faults(whole(g, top), top, g.parent)
            for good in ({'assembly': 'y'}, {'assembly': 'y', 'place': there, 'at': [0, 0, 1]}, {'assembly': 'x', 'place': there}, {'assembly': 'z', 'place': there}, {'point': [1, 2, 3]}): self.assertEqual(got(good), [])
            for look, words in (({'assembly': 'x'}, 'no eyes of its own'), ({'assembly': 'z'}, 'no eyes of its own'), ({'assembly': 'q'}, 'not an assembly here'), ({'assembly': 'y', 'place': 'q'}, 'does not have'), ({'piece': 'q'}, 'not a piece here'), ({'point': [1, 2]}, 'point'), ({}, 'look needs one of'), ({'point': [1, 2, 3], 'assembly': 'y'}, 'look needs one of')): w = got(look); self.assertTrue(any(words in e for e in w), (words, w))
            self.assertTrue(any('cannot set it too' in w for w in got({'assembly': 'y'}, settings={control: a['controls'][0]['default']})))
    def test_drawn_up(self):   # chairs that find their own place at a desk, and hair that lies on it
        with tempfile.TemporaryDirectory() as d:
            top = Path(d); (top / 'a').mkdir(); (top / 'r').mkdir(); (top / 'a/asset.json').write_text('{}'); a = copy.deepcopy(GOOD); a['name'] = 'A'; a.pop('ready_made', None); there, piece = a['places'][0]['name'], a['pieces'][0]['name']
            a['rigs'] = [{'name': 'rig', 'from': 'board/Bones', 'object': 'Bones'}]; a['places'].append({'name': 'seat', 'follows': {'rig': 'rig', 'bone': 'a'}, 'clears': {'piece': piece, 'between': ['a', 'b']}}); a['places'].append({'name': 'foot', 'follows': {'rig': 'rig', 'bone': 'a'}}); a['pieces'][0]['rests'] = 'Rests on'; self.assertEqual(faults(a), [])
            for change, words in ((lambda q: q['places'][-2]['clears'].update(piece='x'), 'not a piece'), (lambda q: q['pieces'][0].update(show='=W-1'), 'hidden by its show'), (lambda q: q['places'][0].update(clears={'piece': piece, 'between': ['a', 'b']}), 'follows a bone')): q = copy.deepcopy(a); change(q); got = faults(q); self.assertTrue(any(words in w for w in got), (words, got))
            (top / 'a/A.json').write_text(json.dumps(a)); g = top / 'r/Room.json'
            def got(up, by='seat', first='desk', **more): them = [{'name': 'desk', 'from': 'a/A'}, {'name': 'chair', 'from': 'a/A', 'up_to': up, **more}]; g.write_text(json.dumps({'recipe': 1, 'name': 'Room', 'uses': {'a': 'github:someone/a'}, 'assemblies': [*(them if first == 'desk' else them[::-1]), {'name': 'man', 'from': 'a/A', 'on': {'assembly': 'chair', 'place': there, 'by': by}}]})); return faults(whole(g, top), top, g.parent)
            good = {'assembly': 'desk', 'place': there, 'for': 'man'}; self.assertEqual(got(good), []); self.assertEqual(got({**good, 'gap': .05, 'along': .2}), [])
            room = expand(whole(g, top)); self.assertEqual(got(good), []); self.assertEqual(resting(room, top, g.parent), {(piece, 'Rests on')}); a['pieces'][0].pop('rests'); a['pieces'][0]['settings']['Ironwork'] = {'collection': 'x'}; (top / 'a/A.json').write_text(json.dumps(a)); self.assertEqual(resting(room, top, g.parent), set()); a['pieces'][0]['settings'].pop('Ironwork'); a['pieces'][0]['rests'] = 'Rests on'; (top / 'a/A.json').write_text(json.dumps(a))   # an ordinary collection, such as the nails in a board, is left alone
            for w, words in ((got({**good, 'place': 'x'}), 'does not have'), (got({**good, 'for': 'desk'}), 'has to be on it'), (got(good, by='foot'), 'does not say what it clears'), (got(good, first='chair'), 'comes first'), (got(good, at=[0, 0, 0]), 'cannot have at'), (got({'assembly': 'desk', 'place': there}), 'for')): self.assertTrue(any(words in e for e in w), (words, w))
    def test_on_another(self):   # something held by an assembly
        with tempfile.TemporaryDirectory() as d:
            f, top = self.on(d, {}); (top / 'r').mkdir(); g = top / 'r/Room.json'; there = GOOD['places'][0]['name']
            def got(on, first='x', pose=None):
                g.write_text(json.dumps({'recipe': 1, 'name': 'Room', 'uses': {'a': 'github:someone/a'}, 'assemblies': [{'name': first, 'from': 'a/A', **({'pose': pose} if pose else {})}, {'name': 'y', 'from': 'a/A', 'on': on}]})); return faults(whole(g, top), top, g.parent)
            self.assertEqual(got({'assembly': 'x', 'place': there}), [])
            for on, words in (({'assembly': 'x', 'place': 'nowhere'}, 'x has no place called nowhere'), ({'assembly': 'z', 'place': there}, 'no assembly called z'), ({'assembly': 'y', 'place': there}, 'has to come first'), ({'assembly': 'x'}, 'on should be')):
                self.assertTrue(any(words in q for q in got(on)), (words, got(on)))
    def test_extends_twice(self):
        with tempfile.TemporaryDirectory() as d:
            f, top = self.on(d, {'pieces': [{'name': 'foot', 'part': 'Board'}]}); (top / 'c').mkdir(); g = top / 'c/C.json'; g.write_text(json.dumps({'recipe': 1, 'name': 'C', 'extends': 'a/A', 'uses': {'a': 'github:someone/a'}, 'change': {'pieces': {'top': {'show': 0}, 'foot': {'show': 0}}}}))
            r = whole(g, top); self.assertEqual([(p['name'], p['show']) for p in r['pieces']], [('top', 0), ('foot', 0)]); self.assertEqual([b.name for b in bases(g, top)], ['A.json', 'B.json']); self.assertEqual(faults(r, top, g.parent), [])
            (top / 'b/B.json').write_text(json.dumps({**GOOD, 'uses': self.HERE, 'pieces': [{**GOOD['pieces'][0], 'name': 'lid board'}]}))   # the first one renames a piece, so the others stop
            with self.assertRaisesRegex(Wrong, 'change has top'): whole(g, top)

if __name__ == '__main__': unittest.main()

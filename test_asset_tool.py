#!/usr/bin/env python3
"""Tests for asset_tool.py. No downloads, and Blender isn't needed. Needs git."""
import contextlib, copy, hashlib, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.dont_write_bytecode = True
import asset_tool as T

GOOD = {'schema': 1, 'name': 'box', 'title': 'Box', 'description': 'A box.', 'version': '1.0.0', 'type': 'assembly', 'license': 'CC0-1.0', 'repository': 'https://github.com/someone/box',
        'dependencies': {'open': {'someone/wood': '1.0.0'}, 'build': {'someone/wood': '1.0.0', 'someone/nail': '2.0.0'}}}

class Format(unittest.TestCase):
    def bad(self, **change):
        d = copy.deepcopy(GOOD); d.update(change); return T.problems(d)
    def test_good(self): self.assertEqual(T.problems(GOOD), [])
    def test_extra(self): self.assertEqual(self.bad(**{'x-mine': {'any': 1}}), []); self.assertTrue(self.bad(mine=1))
    def test_missing(self):
        for k in T.SCHEMA['required']: d = copy.deepcopy(GOOD); del d[k]; self.assertTrue(T.problems(d), k)
    def test_wrong(self):
        for c in ({'schema': 2}, {'schema': True}, {'version': 'v1.0.0'}, {'version': '1.0'}, {'version': '1.0.0\n'}, {'version': 1}, {'type': 'thing'}, {'title': ''}, {'name': 'My Box'}, {'repository': 'https://example.com/a/b'}, {'dependencies': {'use': {}}}, {'dependencies': []}, {'sources': [{'title': 'x'}]}, {'sources': [{'title': 'x', 'url': 'http://x', 'license': 'y'}]}): self.assertTrue(self.bad(**c), c)
    def test_release_files(self):
        ok = {'size': 5, 'sha256': 'a' * 64}; self.assertEqual(self.bad(release_files={'Box - Hero.blend': ok, 'maps/8K/a.jpg': ok}), [])
        for k in ('../a', '/a', 'a/../b', 'a//b', '.git/config', 'a/.git/x', '-a', 'a\\b', ''): self.assertTrue(self.bad(release_files={k: ok}), k)
        for v in ({'size': 5}, {**ok, 'size': 0}, {**ok, 'size': True}, {**ok, 'size': '5'}, {**ok, 'sha256': 'x'}, {**ok, 'url': 'https://x'}): self.assertTrue(self.bad(release_files={'a': v}), v)
        self.assertEqual(self.bad(release_files={'Box, open - Hero.blend': ok}), [])
        self.assertEqual(T.release_name('Box - Hero.blend'), 'Box.-.Hero.blend'); self.assertEqual(T.release_name('Box, open.blend'), 'Box.open.blend')
    def test_garments(self):
        self.assertEqual(self.bad(garments=['Shirt.garment.json']), [])
        for v in ([], ['Shirt.json'], ['../a.garment.json'], ['a/b.garment.json'], ['a.garment.json'] * 2, 'a.garment.json'): self.assertTrue(self.bad(garments=v), v)
    def test_tags(self):
        self.assertEqual(self.bad(tags=['axe', 'hand-tool', '1800s']), [])
        for v in ([], ['axe', 'axe'], ['Axe'], ['hand tool'], ['-axe'], [''], [1], 'axe'): self.assertTrue(self.bad(tags=v), v)
    def test_thumbnail_path(self):
        for v in ('images/thumbnail.jpg', 'a.png'): self.assertEqual(self.bad(thumbnail=v), [], v)
        for v in ('', '/a.jpg', '../a.jpg', 'a/../b.jpg', 'a.gif', 'https://example.com/a.jpg', '.git/a.jpg', 1): self.assertTrue(self.bad(thumbnail=v), v)
    def test_unsafe_names(self):
        for n in ('wood', '../wood', 'someone/..', 'someone/../x', '-x/wood', 'someone/-wood', 'someone/wood\n', 'a/b/c'): self.assertTrue(self.bad(dependencies={'open': {n: '1.0.0'}}), n)
        for v in ('*', '^1.0.0', 'main', '--upload-pack=x', ''): self.assertTrue(self.bad(dependencies={'open': {'someone/wood': v}}), v)

    def test_interface(self):
        thing = {'name': 'Box', 'kind': 'node_group', 'file': 'Box.blend', 'settings': [{'name': 'Width', 'type': 'number', 'unit': 'm', 'default': .5, 'min': 0, 'max': 2.5}, {'name': 'Lid', 'type': 'choice', 'default': 'Flat', 'choices': ['Flat', 'Domed']}], 'slots': ['Wood'], 'attributes': ['wear']}
        ok = {'offers': [thing], 'ready_made': [{'file': 'Box - Hero.blend', 'level': 'Hero', 'items': [{'name': 'Box', 'size': [1, .5, .2]}]}], 'attachments': [{'name': 'Lid', 'location': [0, 0, .2], 'direction': [0, 0, 1], 'moves_with': ['Width']}]}
        self.assertEqual(self.bad(interface=ok), []); self.assertEqual(self.bad(interface={'offers': [{**thing, 'file': 'Box, open.blend'}]}), [])
        for c in ({'offers': 1}, {'offers': []}, *({'offers': [{**thing, **x}]} for x in ({'file': '../a.blend'}, {'kind': 'mesh'}, {'settings': [{'name': 'a', 'type': 'float'}]}, {'settings': [{'name': 'a', 'type': 'number', 'min': '0'}]}, {'settings': [{'name': 'a', 'type': 'number', 'min': True}]}, {'slots': ['a', 'a']})), {'attachments': [{'name': 'a', 'location': [0, 0]}]}, {'attachments': [{'name': 'a', 'location': [0, 0, 0, 0]}]}, {'colour': 1}): self.assertTrue(self.bad(interface={**ok, **c}), c)
        self.assertTrue(self.bad(interface={}))
    def test_animation(self):
        walk = {'name': 'Walk', 'kind': 'action', 'file': 'Walk.blend', 'animation': {'slots': ['OBrig'], 'start': 1, 'end': 27, 'fps': 24, 'loops': True}}; new = {'$schema': 'https://example.com/v1.16.0/asset.schema.json'}; self.assertEqual(self.bad(type='motion', interface={'offers': [walk]}), [])
        for c in ({'slots': []}, {'end': 27.5}, {'start': '1'}, {'fps': 0}, {'loops': 1}, {'speed': 1}): self.assertTrue(self.bad(interface={'offers': [{**walk, 'animation': {**walk['animation'], **c}}]}), c)
        said = lambda offers, **k: ' | '.join(T.named_faults(Path('.'), {**GOOD, 'type': 'motion', **new, **k, 'interface': {'offers': offers}})); self.assertEqual(said([walk]), ''); plain = {k: v for k, v in walk.items() if k != 'animation'}
        for text, got in (('needs animation', said([plain])), ('only offer actions', said([walk, {'name': 'Box', 'kind': 'object', 'file': 'Walk.blend'}])), ('v1.16.0', said([walk], **{'$schema': 'https://example.com/v1.15.0/asset.schema.json'})), ('cannot have animation', said([{**walk, 'kind': 'object'}], type='model'))): self.assertIn(text, got)
        change = lambda **c: ' | '.join(T.breaks({'offers': [walk]}, {'offers': [{**walk, 'animation': {**walk['animation'], **c}}]})); self.assertEqual(change(), ''); self.assertIn('lost the slot OBrig', change(slots=['OBother'])); self.assertIn('other frames', change(end=31))
    def test_pretty(self): d = {**GOOD, 'tags': ['a'] * 80}; self.assertEqual(json.loads(T.pretty(d)), d); self.assertLess(max(map(len, T.pretty(d).splitlines())), 141)
    def test_which_format(self):
        for v, want in (('v1.2.0', False), ('v1.3.0', True), ('v1.10.1', True), ('v2.0.0', True)): self.assertEqual(T.follows_links({'$schema': f'https://example.com/{v}/asset.schema.json'}), want, v)
        self.assertFalse(T.follows_links({}))

class Folders(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.top = Path(self.t.name).resolve(); self.addCleanup(self.t.cleanup); self.real = T.used_by_files; self.addCleanup(lambda: setattr(T, 'used_by_files', self.real))
        T.used_by_files = lambda folders: {str(self.top / 'box/box.blend'): self.links}
        self.make('wood', version='1.0.0'); self.make('nail', version='2.0.0'); self.links = [str(self.top / 'wood/wood.blend')]
        self.make('box', code="load('wood'); load('nail')", **GOOD)
    def make(self, n, code='', **change):
        d = self.top / n; (d / 'source').mkdir(parents=True); (d / 'source/build.py').write_text(code); (d / f'{n}.blend').write_text(n)
        a = {**GOOD, 'dependencies': {}, 'name': n, 'repository': f'https://github.com/someone/{n}', **change}; (d / 'asset.json').write_text(json.dumps(a)); self.git(n, 'init', '-q'); self.save(n, 'v' + a['version'])
    def git(self, n, *a): subprocess.run(['git', '-C', str(self.top / n), '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', '-c', 'tag.gpgsign=false', *a], check=True, capture_output=True)
    def save(self, n, tag): self.git(n, 'add', '-A'); self.git(n, 'commit', '-qm', 'x'); self.git(n, 'tag', tag)
    def run_(self, f, *a):
        o = io.StringIO()
        with contextlib.redirect_stdout(o): c = f(*a)
        return c, o.getvalue()
    def edit(self, **change): d = {**GOOD, **change}; (self.top / 'box/asset.json').write_text(json.dumps(d)); self.save('box', 'v' + d['version'])
    def expect(self, text): c, o = self.run_(T.check, [self.top / 'box']); self.assertEqual(c, 1, o); self.assertIn(text, o)
    def test_garments(self):
        offer = lambda n, kind, name: {'offers': [{'name': name, 'kind': kind, 'file': f'{n}.blend'}]}; new = {'$schema': 'https://example.com/v1.15.0/asset.schema.json'}
        for n, kind, name in (('kit', 'node_group', 'Wear'), ('cotton', 'material', 'Grey')): self.make(n, version='1.2.0', interface=offer(n, kind, name))
        shirt = {'garment': 1, 'name': 'Shirt', 'uses': {n: f'github:someone/{n}' for n in ('shirt', 'kit', 'cotton')}, 'parts': {'Wear': 'kit/kit'}, 'materials': {'Cloth': {'from': 'cotton/cotton', 'name': 'Grey'}}, 'pieces': [{'name': '{name}', 'part': 'Wear', 'mesh': {'from': 'shirt/shirt', 'object': 'Shirt'}}]}
        self.make('shirt', type='model', garments=['Shirt.garment.json'], interface=offer('shirt', 'object', 'Shirt'), **new); d = self.top / 'shirt'; get = lambda: json.loads((d / 'asset.json').read_text()); put = lambda g: (d / 'Shirt.garment.json').write_text(json.dumps(g)); told = lambda: T.garment_faults(d, get())
        self.assertIn('not here', told()[0][0]); put(shirt); self.assertEqual(told(), ([], {'kit', 'cotton'})); self.links = []
        self.assertEqual(T.newest_parts(d, get()), {'open': {'someone/cotton': '1.2.0', 'someone/kit': '1.2.0'}})   # so that fetch brings what it's worn with
        self.links = [str(self.top / 'wood/wood.blend')]; self.assertEqual(T.newest_parts(d, get())['open'], {'someone/cotton': '1.2.0', 'someone/kit': '1.2.0', 'someone/wood': '1.0.0'})   # with what its file links to
        (d / 'Box.json').write_text(json.dumps({'recipe': 1, 'name': 'Box', 'size': 1, 'uses': {'wood': 'github:someone/wood', 'nail': 'github:someone/nail'}, 'parts': {'Wood': 'wood/wood', 'Nail': 'nail/nail'}, 'pieces': [{'name': 'side', 'part': 'Wood'}, {'name': 'pin', 'part': 'Nail'}]}))
        both = T.newest_parts(d, {**get(), 'recipes': ['Box.json']}); self.assertEqual(both['open'], {'someone/cotton': '1.2.0', 'someone/kit': '1.2.0', 'someone/wood': '1.0.0'}); self.assertEqual({k.split('/')[1] for k in both['build']}, {'asset-format', 'nail', 'wood'})   # a recipe beside it changes nothing for the garment
        seen, T.used_by_files = T.used_by_files, lambda folders: None
        for more in ({}, {'recipes': ['Box.json']}): self.assertRaises(SystemExit, T.newest_parts, d, {**get(), **more})   # without Blender nobody knows what the files link to
        T.used_by_files = seen; self.links = []
        for change, words in (({'parts': {'Wears': 'kit/kit'}}, 'no node group called Wears'), ({'materials': {'Cloth': {'from': 'cotton/cotton', 'name': 'Gray'}}}, 'no material called Gray'), ({'uses': {n: f'github:someone/{n}' for n in ('shirt', 'kit')}}, 'cotton is used'), ({'uses': {**shirt['uses'], 'wood': 'github:someone/wood'}}, 'nothing here uses it'), ({'uses': {**shirt['uses'], 'cotton': {'from': 'mine:cotton', 'digest': 'sha256:' + 'a' * 64}}}, 'other people cannot get'), ({'pieces': []}, 'Shirt.garment.json')):
            put({**shirt, **change}); self.assertTrue(any(words in x for x in told()[0]), (change, told()[0]))
        put(shirt); (d / 'Hat.garment.json').write_text('{}'); self.assertEqual(told()[0], ['Hat.garment.json is not in garments'])
    def test_good(self): self.assertEqual(self.run_(T.check, [self.top / 'box']), (0, 'ok   box\n     . it uses a format older than 1.3.0, so copies of its parts were not looked for\n'))
    def test_unlisted_link(self): self.links.append(str(self.top / 'nail/nail.blend')); self.expect('files open nail')
    def test_unused_link(self): self.links.clear(); self.expect('no file uses it')
    def test_missing_file(self): self.links.append(str(self.top / 'box/gone.png')); self.expect('missing file, gone.png')
    def test_outside(self): self.links.append(sys.executable); self.expect('outside the asset folders')
    def recipe(self, **change):
        r = {'recipe': 1, 'name': 'Box', 'controls': [{'name': 'Width', 'as': 'W', 'default': 1.0, 'min': .5, 'max': 2.0}], 'parts': {'Nail': 'nail/nail'}, 'materials': {'Wood': 'wood/wood'}, 'pieces': [{'name': 'a', 'part': 'Nail', 'settings': {'Length': '=W'}, 'materials': {'Metal': 'Wood'}}], **change}
        (self.top / 'box/Box.json').write_text(json.dumps(r)); return dict(recipes=['Box.json'], **{'$schema': 'https://raw.githubusercontent.com/StoryUniverseStudio/asset-format/v1.4.0/asset.schema.json'}, interface={'offers': [{'name': 'Box', 'kind': 'collection', 'file': 'Box.blend', 'settings': [{'name': 'Width', 'type': 'number', 'default': 1.0, 'min': .5, 'max': 2.0}]}]})
    def recipe_faults(self, **change):
        d = {**GOOD, **self.recipe(**change)}; return T.recipe_faults(self.top / 'box', d)
    def test_recipe(self):
        [(self.top / f'{n}/{n}.blend').write_text('x') for n in ('nail', 'wood')]; self.assertEqual(self.recipe_faults(), ([], {'nail', 'wood', 'asset-format'}))
        self.assertIn('Build that file again', self.recipe_faults(controls=[{'name': 'Width', 'as': 'W', 'default': 1.0, 'min': .5, 'max': 3.0}])[0][0]); self.assertIn('no Blender file here offers', self.recipe_faults(name='Crate')[0][0]); self.assertIn('there is no', ' '.join(self.recipe_faults(parts={'Nail': 'nail/gone'})[0]))
        self.assertIn('v1.4.0', T.recipe_faults(self.top / 'box', {**GOOD, **self.recipe(), '$schema': 'https://x/v1.3.0/asset.schema.json'})[0][0]); self.assertEqual(T.recipe_faults(self.top / 'box', GOOD), ([], set()))
        for v in ([], ['../a.json'], ['a/b.json'], ['a.txt'], ['.a.json']): self.assertTrue(T.problems({**GOOD, 'recipes': v}), v)
    def test_unlisted_build(self): self.edit(version='1.0.1', dependencies={'open': GOOD['dependencies']['open'], 'build': {'someone/wood': '1.0.0'}}); self.expect('scripts use nail')
    def test_unused_build(self): self.edit(version='1.0.1', dependencies={**GOOD['dependencies'], 'build': {**GOOD['dependencies']['build'], 'someone/rope': '1.0.0'}}); self.expect('lists rope')
    def test_no_such_version(self): self.edit(version='1.0.1', dependencies={**GOOD['dependencies'], 'build': {'someone/wood': '1.0.0', 'someone/nail': '9.0.0'}}); self.expect('nail has no version 9.0.0')
    def test_shallow_part(self):
        self.edit(version='1.0.1', dependencies={**GOOD['dependencies'], 'build': {'someone/wood': '1.0.0', 'someone/nail': '1.0.0'}}); self.git('nail', 'commit', '--allow-empty', '-qm', 'y'); (self.top / 'nail').rename(self.top / 'full')
        subprocess.run(['git', 'clone', '-q', '--depth', '1', (self.top / 'full').as_uri(), str(self.top / 'nail')], check=True, capture_output=True); c, o = self.run_(T.check, [self.top / 'box']); self.assertEqual(c, 0, o); self.assertIn('without its older versions', o)
    def test_two_versions(self): self.edit(version='1.0.1', dependencies={**GOOD['dependencies'], 'build': {'someone/wood': '1.0.1', 'someone/nail': '2.0.0'}}); self.expect('two different versions')
    def test_untagged(self): (self.top / 'box/asset.json').write_text(json.dumps({**GOOD, 'version': '1.0.1'})); self.expect('newest git tag is v1.0.0')
    def test_edited_after_tag(self): (self.top / 'box/asset.json').write_text(json.dumps({**GOOD, 'title': 'New'})); self.expect('changed since v1.0.0')
    def test_newer_part(self): (self.top / 'nail/nail.blend').write_text('new'); self.save('nail', 'v2.1.0'); c, o = self.run_(T.check, [self.top / 'box']); self.assertEqual(c, 0); self.assertIn('nail has changed since version 2.0.0', o)
    def test_fetch_leaves_folders_alone(self):
        self.assertEqual(self.run_(T.walk, self.top / 'box', True, True)[0], 0); w = self.top / 'wood'; (w / 'asset.json').write_text(json.dumps({**GOOD, 'dependencies': {}, 'name': 'wood', 'version': '3.0.0'})); before = (w / 'asset.json').read_bytes()
        c, o = self.run_(T.walk, self.top / 'box', False, True); self.assertEqual(c, 1); self.assertIn('version 3.0.0 is already there', o); self.assertEqual((w / 'asset.json').read_bytes(), before)
    NEW = {'$schema': 'https://example.com/v1.3.0/asset.schema.json'}; FACE = {'offers': [{'name': 'Box', 'kind': 'collection', 'file': 'box.blend', 'settings': [{'name': 'Width', 'type': 'number'}]}]}
    def seen(self, **change): old = T.look; self.addCleanup(lambda: setattr(T, 'look', old)); T.look = lambda folders: {str(f): {'faults': [], 'notes': [], 'interface': self.FACE, **change} for f in folders}
    def test_described(self): self.seen(); self.edit(version='1.0.1', interface=self.FACE, **self.NEW); self.assertEqual(self.run_(T.check, [self.top / 'box']), (0, 'ok   box\n'))
    def test_not_described(self): self.seen(); self.edit(version='1.0.1', **self.NEW); self.expect('has no interface')
    def test_described_wrongly(self): self.seen(); self.edit(version='1.0.1', interface={'offers': [{**self.FACE['offers'][0], 'slots': ['Wood']}]}, **self.NEW); self.expect('does not match the Blender files')
    def test_copy(self): self.seen(faults=['it holds a copy of x']); self.edit(version='1.0.1', interface=self.FACE, **self.NEW); self.expect('holds a copy')
    def test_attachment(self):
        self.seen(); a = {'name': 'Lid', 'location': [0, 0, 1], 'moves_with': ['Width']}; self.edit(version='1.0.1', interface={**self.FACE, 'attachments': [a]}, **self.NEW); self.assertEqual(self.run_(T.check, [self.top / 'box'])[0], 0)
        self.edit(version='1.0.2', interface={**self.FACE, 'attachments': [{**a, 'moves_with': ['Height']}]}, **self.NEW); self.expect('not a setting')
        self.edit(version='1.0.3', interface={**self.FACE, 'attachments': [{**a, 'of': 'Bag'}]}, **self.NEW); self.expect('not in offers')
    def test_breaks(self):
        old = {'offers': [{'name': 'Box', 'kind': 'node_group', 'file': 'Box.blend', 'slots': ['Wood'], 'attributes': ['wear'], 'settings': [{'name': 'Width', 'type': 'number', 'unit': 'm', 'default': .5, 'min': 0, 'max': 2}, {'name': 'Side', 'type': 'integer', 'default': 0, 'min': 0, 'max': 1, 'choices': ['Left', 'Right']}, {'name': 'Lid', 'type': 'choice', 'default': 'Flat', 'choices': ['Flat', 'Domed']}]}]}
        def now(change): n = copy.deepcopy(old); change(n['offers'][0]); return T.breaks(old, n)
        self.assertEqual(now(lambda o: (o['settings'].insert(0, {'name': 'New', 'type': 'number', 'default': 0}), o['settings'][1].update(min=-1, max=3), o['settings'][2].update(max=2, choices=['Left', 'Right', 'Both']), o['settings'][3].update(choices=['Domed', 'Flat', 'Round']), o['slots'].append('Metal'))), [])
        for change, words in ((lambda o: o.update(name='Case'), 'is gone'), (lambda o: o.update(file='B.blend'), 'moved'), (lambda o: o['settings'].pop(0), 'Width is gone'), (lambda o: o['settings'][0].update(default=.6), 'starts at'), (lambda o: o['settings'][0].update(max=1), 'tighter'), (lambda o: o['settings'][0].update(unit='rad'), 'different kind'), (lambda o: o['settings'][1].update(choices=['Right', 'Left']), 'changed their number'), (lambda o: o['settings'][2].update(choices=['Flat']), 'lost the choice Domed'), (lambda o: o.update(slots=[]), 'lost the slot'), (lambda o: o.update(attributes=[]), 'lost the attribute')): got = now(change); self.assertTrue(len(got) == 1 and words in got[0], (words, got))
    def test_breaking_release(self):
        v6 = {'$schema': 'https://example.com/v1.6.0/asset.schema.json'}; self.seen(); self.edit(version='1.0.1', interface=self.FACE, **v6); self.assertEqual(self.run_(T.check, [self.top / 'box'])[0], 0)
        less = {'offers': [{'name': 'Box', 'kind': 'collection', 'file': 'box.blend'}]}; T.look = lambda f: {str(x): {'faults': [], 'notes': [], 'interface': less} for x in f}
        self.edit(version='1.0.2', interface=less, **v6); self.expect('since version 1.0.1, Box: Width is gone')
        self.git('box', 'tag', '-d', 'v1.0.2'); self.edit(version='2.0.0', interface=less, **v6); c, o = self.run_(T.check, [self.top / 'box']); self.assertEqual(c, 0, o); self.assertIn('Width is gone', o)
    def test_choices_come_from_the_recipe(self):
        (self.top / 'box/Box.json').write_text(json.dumps({'recipe': 1, 'name': 'Box', 'controls': [{'name': 'Side', 'choices': [{'value': 0, 'name': 'Left'}, {'value': 1, 'name': 'Right'}]}, {'name': 'Lid', 'on_off': True}, {'name': 'Width'}]}))
        i = {'offers': [{'name': 'Box', 'kind': 'collection', 'settings': [{'name': n, 'type': 'integer', 'description': 'x'} for n in ('Side', 'Lid', 'Width')]}]}; T.name_choices(self.top / 'box', {'recipes': ['Box.json']}, i)
        self.assertEqual([s.get('choices') for s in i['offers'][0]['settings']], [['Left', 'Right'], ['Off', 'On'], None])
    def test_rigs_come_from_the_recipe(self):
        (self.top / 'box/Box.json').write_text(json.dumps({'recipe': 1, 'name': 'Box', 'rigs': [{'name': 'rig', 'from': 'x/X', 'object': 'X', 'limits': [{'bone': 'a', 'x': [0, 1]}], 'poses': {'Sitting': {}}}]}))
        i = {'offers': [{'name': 'Box', 'kind': 'collection'}, {'name': 'Lid', 'kind': 'node_group'}]}; T.name_choices(self.top / 'box', {'recipes': ['Box.json']}, i); self.assertEqual([o.get('rigs') for o in i['offers']], [[{'name': 'rig', 'poses': ['Sitting'], 'limits': True}], None])
    def test_catalogue(self):
        (self.top / 'nail/asset.json').write_text(json.dumps({**GOOD, 'dependencies': {}, 'name': 'nail', 'version': '2.1.0'})); c = T.catalogue(self.top)
        self.assertEqual((c['nail']['used_by'], c['box']['older_parts'], c['box']['made_with']), (['box'], {'nail': ['2.0.0', '2.1.0']}, {'nail': '2.0.0', 'wood': '1.0.0'})); self.assertNotIn('older_parts', c['wood'])
    def test_part_moved_on(self):
        self.seen(); (self.top / 'nail/asset.json').write_text(json.dumps({**GOOD, 'dependencies': {}, 'name': 'nail', 'version': '3.0.0', 'repository': 'https://github.com/someone/nail'})); self.save('nail', 'v3.0.0'); self.edit(version='1.0.1', interface=self.FACE, **self.NEW); self.expect('nail is now version 3.0.0')
    def test_link_through_a_part(self):   # box opens wood, and wood opens oil
        self.make('oil'); (self.top / 'wood/asset.json').write_text(json.dumps({**GOOD, 'name': 'wood', 'version': '1.0.1', 'repository': 'https://github.com/someone/wood', 'dependencies': {'open': {'someone/oil': '1.0.0'}}})); self.save('wood', 'v1.0.1'); self.links.append(str(self.top / 'oil/oil.blend')); c, o = self.run_(T.check, [self.top / 'box']); self.assertEqual(c, 0, o)
    def wants(self, *versions):   # parts that want different versions of oil, none of it downloaded yet
        old = T.about, T.subprocess.run; self.addCleanup(lambda: (setattr(T, 'about', old[0]), setattr(T.subprocess, 'run', old[1]))); got = []; T.about = lambda n, v: {**GOOD, 'dependencies': {}, 'name': 'oil', 'version': v}
        for i, v in enumerate(versions): self.make(f'p{i}', dependencies={'open': {'someone/oil': v}})
        self.edit(version='1.0.1', dependencies={'open': {f'someone/p{i}': '1.0.0' for i in range(len(versions))}})
        def run(a, **k):
            if 'clone' in a: got.append(a[a.index('--branch') + 1]); return subprocess.CompletedProcess(a, 0, '', '')
            return old[1](a, **k)
        T.subprocess.run = run; return *self.run_(T.walk, self.top / 'box', False, True), got
    def test_newest_wanted(self): c, o, got = self.wants('1.0.0', '1.10.0', '1.2.0'); self.assertEqual((c, got), (0, ['v1.10.0']), o)
    def test_wants_do_not_fit(self): c, o, got = self.wants('1.0.0', '2.0.0'); self.assertEqual((c, got), (1, []), o); self.assertIn('CONFLICT', o)
    def test_there_and_newer(self): (self.top / 'wood/asset.json').write_text(json.dumps({**GOOD, 'dependencies': {}, 'name': 'wood', 'version': '1.4.0'})); c, o = self.run_(T.walk, self.top / 'box', False, True); self.assertEqual(c, 0, o); self.assertIn('works too', o)
    def test_there_and_older(self): self.edit(version='1.0.1', dependencies={'open': {'someone/wood': '1.5.0'}}); c, o = self.run_(T.walk, self.top / 'box', False, True); self.assertEqual(c, 1, o); self.assertIn('version 1.0.0 is already there', o)
    def big(self, body=b'hello', real=b'hello', git=False):   # box has one file in its release
        old = T.RELEASES; self.addCleanup(lambda: setattr(T, 'RELEASES', old)); host = self.top / 'host'; host.mkdir(); (host / 'Box.-.Hero.blend').write_bytes(real); T.RELEASES = host.as_uri() + '/{2}'
        if not git: (self.top / 'box/.gitignore').write_text('Box - Hero.blend')
        else: (self.top / 'box/Box - Hero.blend').write_bytes(body)
        self.edit(version='1.0.1', release_files={'Box - Hero.blend': {'size': len(body), 'sha256': hashlib.sha256(body).hexdigest()}}); return self.top / 'box/Box - Hero.blend'
    def thumb(self, data):
        (self.top / 'box/t.png').write_bytes(data); self.edit(version='1.0.1', thumbnail='t.png')
    def png(self, w, h, extra=0): return b'\x89PNG\r\n\x1a\n' + b'\0\0\0\rIHDR' + w.to_bytes(4, 'big') + h.to_bytes(4, 'big') + b'\0' * extra
    def test_thumbnail(self): self.thumb(self.png(512, 512)); self.assertEqual(self.run_(T.check, [self.top / 'box'])[0], 0)
    def test_thumbnail_wide(self): self.thumb(self.png(512, 300)); self.expect('not square')
    def test_thumbnail_small(self): self.thumb(self.png(128, 128)); self.expect('smaller than 256')
    def test_thumbnail_heavy(self): self.thumb(self.png(512, 512, 200_000)); self.expect('over 200 kB')
    def test_thumbnail_broken(self): self.thumb(b'text'); self.expect('not a JPEG or PNG')
    def test_thumbnail_cut_short(self): self.thumb(b'\xff\xd8\xff'); self.expect('not a JPEG or PNG')
    def test_thumbnail_jpeg(self): self.thumb(b'\xff\xd8\xff\xe0\0\x04ab\xff\xc0\0\x11\x08\x02\0\x02\0'); self.assertEqual(T.picture_size(self.top / 'box/t.png'), (512, 512)); self.expect('really a .jpg')
    def test_thumbnail_missing(self): self.edit(version='1.0.1', thumbnail='gone.jpg'); self.expect('missing file, gone.jpg')
    def test_big_file(self):
        f = self.big(); c, o = self.run_(T.check, [self.top / 'box']); self.assertEqual(c, 0, o); self.assertIn('not here', o)
        c, o = self.run_(T.walk, self.top / 'box', False, False); self.assertEqual(c, 0, o); self.assertFalse(f.exists())
        c, o = self.run_(T.walk, self.top / 'box', False, True); self.assertEqual(c, 0, o); self.assertEqual(f.read_bytes(), b'hello'); self.assertEqual(self.run_(T.check, [self.top / 'box'])[0], 0)
        c, o = self.run_(T.walk, self.top / 'box', False, True); self.assertIn('present', o)
    def test_big_file_wrong(self):
        for real in (b'jello', b'hello there', b'he'):
            with self.subTest(real): self.setUp(); f = self.big(real=real); c, o = self.run_(T.walk, self.top / 'box', False, True); self.assertEqual(c, 1); self.assertIn('does not match', o); self.assertEqual([p.name for p in f.parent.glob('Box*')], [])
    def test_big_file_kept(self): f = self.big(); f.write_bytes(b'mine'); c, o = self.run_(T.walk, self.top / 'box', False, True); self.assertEqual(c, 1); self.assertEqual(f.read_bytes(), b'mine'); self.expect('does not match its size')
    def test_big_file_in_git(self): self.big(git=True); self.expect('also in git')
    def test_big_file_unlisted(self):
        old = T.TOO_BIG; self.addCleanup(lambda: setattr(T, 'TOO_BIG', old)); T.TOO_BIG = 2000; (self.top / 'box/huge.bin').write_bytes(b'x' * 3000); self.expect('too big for git')
    def test_other_repository(self): self.git('wood', 'remote', 'add', 'origin', 'https://github.com/else/wood.git'); c, o = self.run_(T.walk, self.top / 'box', False, True); self.assertEqual(c, 1); self.assertIn('different repository', o)

class Named(unittest.TestCase):
    """Presets, movement, provides and needs."""
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup); self.r = Path(self.dir.name).resolve(); (self.r / 'spec.json').write_text('{}')
        of = {'kind': 'node_group', 'name': 'Box'}; settings = [{'name': 'Width', 'type': 'number', 'default': .5, 'min': 0, 'max': 2.5}, {'name': 'Pegs', 'type': 'integer', 'default': 1, 'min': 0, 'max': 4}, {'name': 'Lid', 'type': 'choice', 'default': 'Flat', 'choices': ['Flat', 'Domed']}, {'name': 'Open', 'type': 'number', 'default': 0, 'min': 0, 'max': 1}, {'name': 'Fit', 'type': 'boolean', 'default': False}, {'name': 'On', 'type': 'object'}]
        self.d = {**copy.deepcopy(GOOD), '$schema': 'https://raw.githubusercontent.com/StoryUniverseStudio/asset-format/v1.7.0/asset.schema.json',
                  'interface': {'offers': [{'name': 'Box', 'kind': 'object', 'file': 'Box.blend'}, {'name': 'Box', 'kind': 'node_group', 'file': 'Box.blend', 'settings': settings, 'slots': ['Wood']}]},
                  'presets': [{'id': 'wide-box', 'name': 'Wide box', 'offer': of, 'settings': {'Width': 2, 'Lid': 'Domed', 'On': {'object': 'Shelf'}}, 'materials': {'Wood': 'wood/Wood:Old wood'}}], 'movement': [{'offer': of, 'setting': 'Open', 'kind': 'turn'}],
                  'provides': [{'specification': 'github:someone/box/peg-fit', 'version': 1, 'offer': of, 'settings': {'Fit': True}, 'file': 'spec.json'}], 'needs': [{'specification': 'studio:shelf/rail', 'versions': [1, 3], 'offer': of}]}
    def test_good(self): self.assertEqual(T.problems(self.d), []); self.assertEqual(T.named_faults(self.r, self.d), [])
    def test_shape(self):
        for k, change in (('presets', {'id': 'Wide Box'}), ('presets', {'name': '../x'}), ('presets', {'offer': 'Box'}), ('presets', {'offer': {'name': 'Box'}}), ('presets', {'materials': {'Wood': '../wood/Wood:Old'}}), ('movement', {'kind': 'wobble'}), ('provides', {'version': '1'}), ('provides', {'version': 0}),
                          ('provides', {'specification': 'peg-fit'}), ('provides', {'file': '../spec.json'}), ('needs', {'versions': []}), ('needs', {'versions': '>=1'}), ('needs', {'version': 1})):
            d = copy.deepcopy(self.d); d[k][0].update(change); self.assertTrue(T.problems(d), (k, change))
    def test_faults(self):
        gone = {'kind': 'collection', 'name': 'Box'}
        for k, change, words in (('presets', {'settings': {'Height': 1}}, 'does not have'), ('presets', {'settings': {'Width': 9}}, 'cannot be 9'), ('presets', {'settings': {'Width': True}}, 'a number'), ('presets', {'settings': {'Pegs': 1.5}}, 'whole number'), ('presets', {'settings': {'Lid': 'Round'}}, "'Round'"), ('presets', {'settings': {'Fit': 1}}, 'true or false'), ('presets', {'settings': {'On': 'x'}}, 'name an object'),
                                 ('presets', {'settings': {'Detail': 'Hero'}}, 'level'), ('presets', {'offer': gone}, 'node group or an object'), ('presets', {'materials': {'Iron': 'wood/Wood:Old wood'}}, 'slots'), ('presets', {'materials': {'Wood': 'oak/Oak:Oak'}}, 'dependencies.open'), ('movement', {'setting': 'Shut'}, 'does not have'),
                                 ('provides', {'offer': gone}, 'not in interface'), ('provides', {'file': 'lost.json'}, 'no lost.json'), ('provides', {'specification': 'github:other/box/peg-fit'}, 'only the repository'), ('provides', {'settings': {'Fat': True}}, 'does not have'), ('needs', {'offer': gone}, 'not in interface')):
            d = copy.deepcopy(self.d); d[k][0].update(change); got = T.named_faults(self.r, d); self.assertTrue(any(words in g for g in got), (k, change, got))
        d = copy.deepcopy(self.d); d['presets'].append({**d['presets'][0], 'id': 'other'}); self.assertTrue(any('two presets' in g for g in T.named_faults(self.r, d)))
        d = copy.deepcopy(self.d); del d['provides'][0]['file']; self.assertTrue(any('should say where' in g for g in T.named_faults(self.r, d)))
        d = copy.deepcopy(self.d); d['interface']['offers'].append(d['interface']['offers'][1]); self.assertTrue(any('more than once' in g for g in T.named_faults(self.r, d)))
        d = copy.deepcopy(self.d); d['$schema'] = d['$schema'].replace('1.7', '1.6'); self.assertTrue(any('v1.7.0' in g for g in T.named_faults(self.r, d)))
    def test_object_settings(self):
        d = copy.deepcopy(self.d); d['presets'][0].update(offer={'kind': 'object', 'name': 'Box'}, settings={'Width': 2}); del d['presets'][0]['materials']; self.assertEqual(T.named_faults(self.r, d), [])
        d['presets'][0]['settings'] = {'Height': 2}; self.assertTrue(any('does not have' in g for g in T.named_faults(self.r, d)))
    def test_lost(self):
        new = copy.deepcopy(self.d); new['presets'][0]['name'] = 'Broad box'; self.assertEqual(T.lost_names(self.d, new), [])
        new['presets'][0]['id'] = 'broad'; new['provides'][0]['version'] = 2; got = T.lost_names(self.d, new); self.assertEqual(len(got), 2); self.assertIn('wide-box', got[0]); self.assertIn('peg-fit 1', got[1])
    def test_silent(self):
        moving = {'blind': {'Lowered'}, 'wall': set()}.get; d = {'controls': [{'name': 'Blind down', 'as': 'B'}, {'name': 'Width', 'as': 'W'}], 'worked_out': {'half': '=B/2', 'low': '=half+0.1'}, 'parts': {'Blind': 'blind/Blind', 'Wall': 'wall/Wall'},
             'pieces': [{'name': 'wall', 'part': 'Wall', 'settings': {'Lowered': '=B'}}, {'name': 'blind', 'part': 'Blind', 'settings': {'Lowered': '=low', 'Width': '=W'}}]}
        got = T.silent(d, moving); self.assertEqual(len(got), 1); self.assertIn('Blind down moves Lowered on blind', got[0])
        for k in ('motion', 'motion_lost'): self.assertEqual(T.silent({**d, 'controls': [{**d['controls'][0], k: True}, d['controls'][1]]}, moving), [])
        d['worked_out']['low'] = '=half+W/9'; d['controls'][0]['motion'] = True; self.assertEqual(T.silent(d, moving), [])   # the width only limits it
    def test_fits(self):
        rail = lambda v: {'name': 'rail', 'provides': [{'specification': 'studio:shelf/rail', 'version': v, 'offer': {'kind': 'object', 'name': 'Rail'}, 'settings': {'Long': True}}]}
        self.assertEqual(T.fits({}, []), []); got = T.fits(self.d, [rail(3)])[0]; self.assertEqual((got['state'], got['by'][0]['settings']), ('met', {'Long': True}))
        for v in (2, 4): got = T.fits(self.d, [rail(v)])[0]; self.assertEqual((got['state'], got['by'], got['other_versions']), ('missing', [], [v]))
        self.assertEqual(T.fits(self.d, [{'name': 'plain'}])[0]['state'], 'missing')

if __name__ == '__main__': unittest.main()

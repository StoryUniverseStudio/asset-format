"""Tests for recipe.py. Run python3 test_recipe.py. They need no Blender."""
import copy, hashlib, json, subprocess, tempfile, unittest
from pathlib import Path
from recipe import Wrong, expand, faults, files, material_file, pick, used_materials, work_out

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
                              (lambda r: P(r)['settings'].update(Length='=Z'), 'do not know'), (lambda r: P(r)['settings'].update(Length='=1/(W-0.4)'), 'smallest'), (lambda r: P(r)['materials'].update(Wood='Ash'), 'not in materials'), (lambda r: r['materials'].update(Ash='ash/Ash'), 'never used'),
                              (lambda r: r['controls'].append(dict(r['controls'][0], name='B', **{'as': 'B'})), 'does nothing'), (lambda r: r['ready_made'].append({'name': 'x', 'settings': {'Width': 9}}), 'limits'), (lambda r: P(r).update(turn=[0, 0, 0], x=[1, 0, 0]), 'both'),
                              (lambda r: r['controls'][0].update({'as': 'max'}), 'cannot be used'), (lambda r: P(r)['settings'].update(Length='=W+' + '+'.join(['1'] * 200)), '255'), (lambda r: P(r).update(then=[{'cut': 'top'}]), 'cutter')): self.bad(change, words)
    def test_only_the_chosen_materials(self):
        with tempfile.TemporaryDirectory() as d:
            for f in ('board/Board.blend', 'oak/Oak - 4K.blend'): (Path(d) / f).parent.mkdir(exist_ok=True); (Path(d) / f).touch()
            check = lambda *only: faults(GOOD, d, d, pick(GOOD, only))
            self.assertEqual(check('Shelf:Standard'), []); self.assertTrue(check('Shelf:Background')); self.assertTrue(check('adjustable')); self.assertTrue(faults(GOOD, d, d)); self.assertEqual(material_file(d, 'oak/Oak', 'Standard').name, 'Oak - 4K.blend')
            (Path(d) / 'oak/Oak.blend').touch(); self.assertEqual(faults(GOOD, d, d), []); self.assertEqual(material_file(d, 'oak/Oak', 'Background').name, 'Oak.blend')
        with self.assertRaises(Wrong): pick(GOOD, ['Shelf:Best'])
    def test_smooth_line(self):
        line = lambda pts: (lambda r: r['pieces'][0].update(path={'points': pts, 'smooth': True}))
        r = copy.deepcopy(GOOD); line([[0, 0, i] for i in range(4)])(r); self.assertEqual(faults(r), [])
        self.bad(line([[0, 0, i] for i in range(3)]), 'at least 4'); self.bad(line([[[0, 0, i]] * 3 for i in range(4)]), 'places only')
    def test_hair(self):
        r = copy.deepcopy(GOOD); r['pieces'][0]['start'] = 'hair'; self.assertEqual(faults(r), [])
        self.bad(lambda r: r['pieces'][0].update(start='wire'), 'one of'); self.bad(lambda r: r['pieces'][0].update(start='hair', path={'points': [[0, 0, 0], [0, 0, 1]]}), 'only one'); self.bad(lambda r: r['pieces'][0].update(start='hair', cutter=True), 'cannot be cut')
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

if __name__ == '__main__': unittest.main()

#!/usr/bin/env python3
"""Work with asset.json files. Needs Python 3.9 or later and git. Checking what files use also needs Blender.

  asset_tool.py check FOLDER...            check asset.json against the format, the git tags and the files
  asset_tool.py fetch FOLDER [--build]     download what an asset needs, into folders beside it
  asset_tool.py tree FOLDER [--build]      show what an asset needs, without downloading anything

--build includes what is only needed to rebuild it from its scripts.
Set BLENDER to the Blender program if the check can't find it.
"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

SCHEMA = json.loads((Path(__file__).resolve().parent / 'asset.schema.json').read_text())

def problems(value, rule=SCHEMA, at='asset.json'):
    """The parts of JSON Schema that asset.schema.json uses, so nothing needs installing."""
    if '$ref' in rule: rule = {**SCHEMA['$defs'][rule['$ref'].rsplit('/', 1)[1]], **{k: v for k, v in rule.items() if k != '$ref'}}
    kind = {'object': dict, 'array': list, 'string': str, 'integer': int}.get(rule.get('type'))
    if kind and (not isinstance(value, kind) or kind is int and isinstance(value, bool)): return [f"{at} should be {rule['type']}"]
    out = []
    if 'const' in rule and (value != rule['const'] or isinstance(value, bool)): out.append(f"{at} should be {rule['const']!r}")
    if 'enum' in rule and value not in rule['enum']: out.append(f"{at} should be one of {', '.join(rule['enum'])}")
    if isinstance(value, int) and value < rule.get('minimum', value): out.append(f'{at} is too small')
    if isinstance(value, str):
        if len(value) < rule.get('minLength', 0): out.append(f'{at} is empty')
        if 'pattern' in rule and not re.search(rule['pattern'].replace('$', r'\Z'), value): out.append(f'{at} is not in the right form: {value!r}')
    if isinstance(value, list):
        if len(value) < rule.get('minItems', 0): out.append(f'{at} is empty')
        if rule.get('uniqueItems') and any(v in value[:i] for i, v in enumerate(value)): out.append(f'{at} has the same thing twice')
        for i, v in enumerate(value): out += problems(v, rule.get('items', {}), f'{at}[{i}]')
    if isinstance(value, dict):
        out += [f'{at} has no {k}' for k in rule.get('required', []) if k not in value]
        for k, v in value.items():
            if 'propertyNames' in rule and not re.search(rule['propertyNames']['pattern'].replace('$', r'\Z'), k): out.append(f'{at} has a bad name: {k!r}'); continue
            if k in rule.get('properties', {}): out += problems(v, rule['properties'][k], f'{at} {k}')
            elif any(re.search(p, k) for p in rule.get('patternProperties', {})): pass
            elif rule.get('additionalProperties') is False: out.append(f'{at} has an unknown entry: {k}')
            elif isinstance(rule.get('additionalProperties'), dict): out += problems(v, rule['additionalProperties'], f'{at} {k}')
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

def check(folders):
    folders = [Path(f).resolve() for f in folders]; seen = used_by_files(folders); bad_total = 0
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
            # what the Blender files point to
            if seen is None: notes.append('Blender was not found, so its files were not checked')
            else:
                need = set()
                for f, targets in seen.items():
                    if Path(f).is_relative_to(r):
                        if targets is None: bad.append(f'{Path(f).name} did not open'); continue
                        for t in map(Path, targets):
                            if not t.exists(): bad.append(f'{Path(f).name} points to a missing file, {t.name}')
                            if t.is_relative_to(r): continue
                            if t.is_relative_to(r.parent): need.add(t.relative_to(r.parent).parts[0])
                            else: bad.append(f'{Path(f).name} points outside the asset folders, to {t.name}')
                bad += [f'files open {n}, but dependencies.open does not list it' for n in sorted(need - set(short['open']))]
                bad += [f'dependencies.open lists {n}, but no file uses it' for n in sorted(set(short['open']) - need)]
            # what the scripts mention
            code = '\n'.join(p.read_text(encoding='utf-8') for p in sorted((r / 'source').glob('*.py')) if not p.name.startswith('._')) if (r / 'source').is_dir() else ''
            near = {p.name for p in r.parent.iterdir() if p.is_dir() and not p.name.startswith('.')} | set(short['build']); near.discard(r.name)
            need = {n for n in near if re.search(rf"""['"]{re.escape(n)}['"/]""", code)}
            bad += [f'scripts use {n}, but dependencies.build does not list it' for n in sorted(need - set(short['build']))]
            bad += [f'dependencies.build lists {n}, but no script uses it' for n in sorted(set(short['build']) - need)]
            # the versions exist, and match what is beside it
            for n, v in sorted({**short['build'], **short['open']}.items()):
                d = r.parent / n
                if not (d / '.git').exists(): notes.append(f'{n} is not beside it, so its version was not checked'); continue
                if 'v' + v not in tags(d) and git(d, 'rev-parse', '--is-shallow-repository').stdout.strip() == 'true': notes.append(f'{n} was downloaded without its older versions, so {v} was not checked'); continue
                if 'v' + v not in tags(d): bad.append(f'{n} has no version {v}'); continue
                if git(d, 'diff', '--quiet', 'v' + v, 'HEAD', '--', '*.blend', 'maps').returncode or release_list(d, 'v' + v) != release_list(d, 'HEAD'): notes.append(f'{n} has changed since version {v}, which this was made with')
        print(('FAIL ' if bad else 'ok   ') + r.name + ''.join(f'\n     - {b}' for b in bad) + ''.join(f'\n     . {n}' for n in notes)); bad_total += bool(bad)
    return 1 if bad_total else 0

def needs(data, build):
    d = data.get('dependencies', {}); return {**(d.get('build', {}) if build else {}), **d.get('open', {})}

def walk(folder, build, get):
    """Follow what an asset needs. The build list is only followed for the asset itself, because its parts come ready-made."""
    folder = Path(folder).resolve(); data, bad = read(folder)
    if bad: sys.exit(f'{folder.name}: ' + '; '.join(bad))
    chosen, queue, failed = {}, [(n, v, folder.name) for n, v in needs(data, build).items()], 0
    if not queue: print(f'{folder.name} needs no other repositories.')
    failed |= big_files(folder, data, get)
    while queue:
        n, v, by = queue.pop(0); d = folder.parent / n.split('/')[1]
        if n.lower() in chosen:
            if chosen[n.lower()] != v: print(f'CONFLICT  {n}: {by} wants {v}, but {chosen[n.lower()]} is already chosen'); failed = 1
            continue
        if d == folder: continue
        chosen[n.lower()] = v; state = 'missing'
        if d.exists():
            there, wrong = read(d); origin = git(d, 'remote', 'get-url', 'origin').stdout.strip().lower() if (d / '.git').exists() else ''
            if origin and not re.search(rf"[/:]{re.escape(n.lower())}(\.git)?/?$", origin): print(f'PROBLEM   {d.name} is already there, but it is a different repository'); failed = 1; continue
            at = there['version'] if there and not wrong else next((t[1:] for t in sorted(git(d, 'tag', '--points-at', 'HEAD').stdout.split()) if t.startswith('v')), 'unknown')
            state = 'present' if at == v else f'version {at} is already there'
            if at != v: failed = failed or (1 if get else 0)
        elif get:
            print(f'getting   {n} {v} ...', flush=True)
            done = subprocess.run(['git', '-c', 'advice.detachedHead=false', 'clone', '-q', '--depth', '1', '--branch', 'v' + v, f'https://github.com/{n}.git', str(d)], capture_output=True, text=True, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
            if done.returncode: print(f'FAILED    {n} {v}: {done.stderr.strip()[-300:]}'); failed = 1; continue
            state = 'downloaded'
        print(f'{n} {v}  (for {by}): {state}')
        if d.exists():
            there, wrong = read(d)
            if there and not wrong and there['version'] == v: failed |= big_files(d, there, get)
            if there and not wrong: queue += [(a, b, d.name) for a, b in needs(there, False).items()]
    if failed and get: print('Nothing that was already there was changed. Move or update those folders yourself, then run this again.')
    return failed

if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if x != '--build']; b = '--build' in sys.argv
    if len(a) >= 2 and a[0] == 'check' and not b: sys.exit(check(a[1:]))
    if len(a) == 2 and a[0] in ('fetch', 'tree'): sys.exit(walk(a[1], b, a[0] == 'fetch'))
    sys.exit(__doc__)

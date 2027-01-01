# Asset format: notes for AI agents

Defines `asset.json`, which says what a 3D asset repository is and which other repositories it needs. `README.md` explains the format to people. This file covers using and changing it.

## Files

| File | What it is |
|---|---|
| `asset.schema.json` | The rules. **This is the master** |
| `asset_tool.py` | `check`, `fetch`, `tree`, `describe`, `fits` and `catalogue`. Uses only Python's standard library and git, plus Blender for part of `check` |
| `AGENT_GUIDE.md` | What agents need for any asset. Asset repositories link to it |
| `RECIPES.md`, `recipe.schema.json` | How an assembly is described as data. The page explains it, and the schema is **the master** for its form |
| `recipe.py` | Checks recipes and lists the files they need. `compile.py` uses it too |
| `compile.py` | Turns recipes and presets into Blender files. Runs in Blender |
| `compare.py` | Compares two sets of Blender files, piece by piece. Runs in Blender |
| `test_recipe.py` | Tests for `recipe.py`. Run `python3 test_recipe.py` |
| `test_asset_tool.py` | Tests for the tool. Run `python3 test_asset_tool.py` |

## If you need an asset to work

Run `python3 asset_tool.py fetch ../<asset>` and read what it prints. It exits with 1 if anything is missing or has the wrong version. To read `asset.json` yourself, put every repository in `dependencies.open` beside the asset, in a folder with the repository's name. Then do the same for what those need. If several ask for the same one, use the newest version asked for. They must share the first number. If an `asset.json` has `release_files`, download those from the release `v<version>` too.

## To find out what an asset can do

Read `interface` in its `asset.json`: what to link, every setting with its limits, material slots, surface attributes, ready-made sizes and attachment points. Older assets don't have it. `python3 asset_tool.py describe <folder>` works it out from the files.

## If you write or change an asset.json

- `version` must match the newest git tag, without the `v`.
- Point `$schema` to v1.3.0 or later for anything new or rebuilt. That turns on the checks for copies and for `interface`. Only do it once the asset really links to its parts.
- `recipes`: the recipes in the top folder, for an assembly that has them. `dependencies.build` then lists what they name, plus `asset-format`. `$schema` must point to v1.6.0 or later, and each recipe needs `uses`.
- Run `python3 asset_tool.py describe <folder> --write` after the last change to the Blender files. Write only `attachments` yourself. For an asset whose recipes have `uses`, it writes `dependencies` too.
- `presets`, `movement`, `provides`, `needs`: write these yourself. `$schema` must point to v1.7.0 or later. Never change a preset's `id` or drop one, and never drop a version from `provides`, because other files name them. `check` treats that as a change that breaks things.
- A recipe with `up_to`, `clears` or `rests` needs `$schema` v1.14.0 or later.
- A recipe with `look` or `looks` needs `$schema` v1.13.0 or later.
- A recipe with `by`, `reach`, `above`, `settle` or `keeps` needs `$schema` v1.12.0 or later.
- A recipe with `follows`, `sizes`, a sized pose, or something `on` a place in another assembly needs `$schema` v1.11.0 or later.
- A rig with `shift` needs `$schema` v1.10.0 or later.
- An assembly whose recipe has `extends` needs `$schema` v1.9.0 or later. Never read such a recipe on its own: `recipe.py show` prints it in full.
- An assembly whose recipe has `rigs` needs `$schema` v1.8.0 or later. `describe` then lists each rig, its poses and whether it has limits.
- `dependencies.open`: what the Blender files link to directly. What those link to is found through their own lists. `dependencies.build`: what the recipes or scripts load.
- Build with the latest version of every part, and list the versions that were really used. `python3 asset_tool.py catalogue ..` shows which assets were made with older parts.
- Textures and other included work go in `sources`, not in `dependencies`.
- Files over 50 MB that change with new versions, and any over 100 MB, go in `release_files` and `.gitignore`, and are attached to the GitHub release. `$schema` must then point to v1.1.0 or later.
- `tags`: singular, lower case, hyphens for spaces. Reuse words that other assets already have before making new ones. `thumbnail`: a square picture, normally `images/thumbnail.jpg` at 512 pixels. With either, `$schema` must point to v1.2.0 or later.
- Then run `python3 asset_tool.py check <folder>`. A line starting with `-` is a fault, and one starting with `.` is only for information.

## What check can and can't see

- It looks for copies by comparing the names of node groups and materials with what the asset's parts offer, and the points and surface attributes of shapes in the Standard files with theirs. Renamed or altered copies are missed. Parts that aren't beside the asset aren't compared.
- Only things marked as assets in Blender count as offered.
- It opens every `.blend` in Blender without running scripts, and lists linked libraries and images.
- It finds build dependencies by looking for quoted folder names in `source/*.py`. A name that is put together in code is missed.
- It can only check versions of repositories that are beside the asset. `fetch` downloads one version of each, so some versions are reported as not checked.

## Change it

- `asset_tool.py` reads its rules from `asset.schema.json`, but understands only the parts of JSON Schema used there now. If you use a new keyword, add it to `problems()` too, and add a test.
- Files out in the world point to a tagged copy of the schema. Never move a tag. Anything that would make an existing file invalid needs `schema` 2.
- Change `compile.py`, `recipe.py` and `recipe.schema.json` together, and keep every recipe that already works building the same thing. Set `VERSION` in `compile.py` to the new release.
- After changing the compiler, build a few real assemblies and compare them with `compare.py`. The tests don't run it.
- The two Blender scripts are the texts `SCAN` and `LOOK` in `asset_tool.py`. The tests don't run them, so also try `check` and `describe` on a real model, material and assembly.
- `fetch` must never change or delete a folder that already exists, must only download from GitHub, and must check every release file's size and checksum before putting it in place.

## Rules for changes

- Keep everything CC0.
- Say in the readme that AI was used, and name the model.
- Don't put personal details, private project names or folder paths in any file.
- Add a line to **Versions** in the readme, and tag the release to match.

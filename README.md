# Asset format

A small file, `asset.json`, that says what a 3D asset repository is and which other repositories it needs. There's also a tool that checks it and downloads what's missing.

It also has **recipes:** a way to describe an assembly, such as a desk, as data. One shared program builds the Blender files from them, so an asset doesn't need its own scripts.

It's made for the Blender assets by [StoryUniverseStudio](https://github.com/StoryUniverseStudio), but anyone can use it.

## Get an asset with everything it needs

You need [git](https://git-scm.com/) and Python 3.9 or later.

```
git clone https://github.com/StoryUniverseStudio/asset-format.git
git clone https://github.com/StoryUniverseStudio/strongbox.git
python3 asset-format/asset_tool.py fetch strongbox
```

This puts the repositories that Strongbox needs in folders beside it, at versions that work together. It never changes a folder that is already there. If one is too old, or too different, it tells you.

| Command | What it does |
|---|---|
| `fetch FOLDER` | Downloads what the asset needs to open |
| `fetch FOLDER --build` | Also downloads what it needs to be rebuilt from its scripts |
| `tree FOLDER` | Shows what it needs, without downloading anything. Takes `--build` too |
| `check FOLDER...` | Checks `asset.json` against the format, the git tags, the Blender files and the build scripts. Also looks for copies of parts that should be links |
| `fits FOLDER FOLDER...` | Shows whether the others provide what the first one needs |
| `describe FOLDER` | Shows what the Blender files offer, for the `interface` entry. With `--write`, puts it in `asset.json` |

## The file

`asset.json` goes in the top folder of the repository:

```json
{
  "$schema": "https://raw.githubusercontent.com/StoryUniverseStudio/asset-format/v1.3.0/asset.schema.json",
  "schema": 1,
  "name": "strongbox",
  "title": "Strongbox",
  "description": "An adjustable iron-bound strongbox.",
  "version": "2.0.1",
  "type": "assembly",
  "license": "CC0-1.0",
  "repository": "https://github.com/StoryUniverseStudio/strongbox",
  "tags": ["box", "chest", "iron", "oak", "storage"],
  "thumbnail": "images/thumbnail.jpg",
  "blender": { "tested": "5.3" },
  "dependencies": {
    "open": { "StoryUniverseStudio/wood-oak": "1.0.4" },
    "build": { "StoryUniverseStudio/metal-hasp": "1.0.1" }
  }
}
```

| Entry | Required | Meaning |
|---|---|---|
| `schema` | Yes | The version of this format, which is 1 |
| `name` | Yes | The repository's name, and the name its folder must have |
| `title`, `description` | Yes | For people |
| `version` | Yes | This release. Its git tag is the same with a `v` in front |
| `type` | Yes | `model`, `material`, `effect`, `assembly` or `motion`. An assembly is made of separate objects from other assets. A motion holds only animation, and is new in 1.16.0 |
| `license` | Yes | An [SPDX identifier](https://spdx.org/licenses/) |
| `repository` | Yes | Its GitHub address |
| `tags` | No | Words to find it by, explained below. New in 1.2.0 |
| `thumbnail` | No | A small square picture, explained below. New in 1.2.0 |
| `blender` | No | `tested` is the version it was made and tested in |
| `dependencies` | No | `open` and `build`, explained below |
| `recipes` | No | The recipes an assembly is built from, explained below. New in 1.4.0 |
| `garments` | No | The clothes it holds, as files such as `T-shirt.garment.json`. [RECIPES.md](RECIPES.md#clothes) explains them. New in 1.15.0 |
| `presets` | No | Named settings worth keeping, such as common sizes, explained below. New in 1.7.0 |
| `movement` | No | The settings that open, turn or bend something, explained below. New in 1.7.0 |
| `provides`, `needs` | No | Specifications that it follows, or has to be used with, explained below. New in 1.7.0 |
| `interface` | From 1.3.0 | What programs can use and change, explained below. New in 1.3.0 |
| `release_files` | No | Files too big for git, explained below. New in 1.1.0 |
| `sources` | No | Other people's work that is included, such as textures, with `title`, `url` and `license`, and optionally `author` and `download` |
| `x-` anything | No | Your own additions. Tools ignore them |

The exact rules are in [asset.schema.json](asset.schema.json), a [JSON Schema](https://json-schema.org/).

## Dependencies

- **`open`** is needed to open the files properly. It's every repository that the Blender files link to. For clothes, it's also what they need to be worn.
- **`build`** is only needed to rebuild the files from their recipes or scripts. Most people never need it.
- **Something can be in both,** with the same version.
- **The version is the one it was made and tested with.** Later versions with the same first number work too, so 1.4.0 can stand in for 1.0.0, but 2.0.0 can't.
- **One version of each is used.** If two things ask for different ones, `fetch` gets the newest that was asked for. If their first numbers differ, it stops and tells you.
- **List direct dependencies only.** Tools follow the `open` lists of whatever they find. They don't follow `build` lists any further, because parts come ready-made.
- **All the repositories go side by side,** in folders with their own names.

Only GitHub repositories are supported for now.

## Links, not copies

Each shape and material lives in one repository, and everything else links to it. This is so for every type of asset, from a hinge to a whole room.

- **Link to a part's node group** and give each object its own settings. The settings are stored with the object, so one part can be used at many sizes.
- **Link to an assembly's collection** and make it a library override. All its settings can then still be changed.
- **Keep only what is new:** positions, settings, drivers, and shapes that no other repository has. A ready-made shape that a part already has at that size is linked too.
- **Let settings be changed from outside.** Blender only saves changes to the custom properties of a linked assembly if they are marked as library overridable.
- **Use relative paths** to the folders beside it, such as `//../metal-strap/Metal strap.blend`.

`check` tests this for assets that use version 1.3.0 or later of this format. It finds copied node groups, copied materials, and copied shapes in the Standard files. A copy that was changed or renamed is missed.

**Because links follow the part,** a new version of a part changes everything that uses it. Everything should use the latest version, so an update must never break what already uses it. Keep names, settings, starting values, slots, origins and the normal look the same, and add new settings switched off. From version 1.6.0 of this format, `check` compares each asset with its last release and fails if something was lost. A new first number, such as 2.0.0, is only for a break that can't be avoided.

## Recipes

A recipe is one JSON file. It lists an assembly's settings, its parts, and where each piece goes. The rules are in [RECIPES.md](RECIPES.md).

To build an asset from its recipe, get what it needs and run Blender:

```
python3 asset-format/asset_tool.py fetch dorm-desk --build
blender -b --factory-startup --python-exit-code 1 -P asset-format/compile.py -- "dorm-desk/Dorm desk.json" --make adjustable
```

| Program | What it does |
|---|---|
| `compile.py` | Builds the adjustable file, or a ready-made version such as `--make "Dorm desk:Standard"`. Leave out `--make` for all of them. `--out FOLDER` puts them somewhere else |
| `recipe.py check` | Says what's wrong with a recipe. Doesn't need Blender |
| `recipe.py files` | Lists every file each version needs, with sizes and checksums |
| `compare.py` | Compares two sets of Blender files, piece by piece |

**You don't have to run any of this** to use an asset. The adjustable Blender file is already in its repository, with no scripts inside.

## Interface

This lets a program find out what it can use and change, without opening Blender:

```json
"interface": {
  "offers": [
    {
      "name": "Metal hinge",
      "kind": "node_group",
      "file": "Metal hinge.blend",
      "settings": [
        { "name": "Angle", "type": "number", "unit": "rad", "default": 3.14159, "min": 0.0, "max": 6.28319 },
        { "name": "End 1", "type": "choice", "default": "Leaf", "choices": ["Square", "Rounded", "Pointed", "Leaf"] }
      ],
      "slots": ["Metal"],
      "attributes": ["UVMap", "cavity", "wear"]
    }
  ],
  "ready_made": [
    { "file": "Metal hinge - Hero.blend", "level": "Hero", "items": [{ "name": "Butt hinge 40", "size": [0.04, 0.0445, 0.0062] }] }
  ],
  "attachments": [
    { "name": "Pin", "location": [0, 0, 0], "direction": [0, 1, 0] }
  ]
}
```

- **`offers`** is everything to link to: node groups, collections, objects, materials and, from 1.16.0, actions.
- **`settings`** have a type, the starting value and the limits. Units are `m`, `rad`, or `factor` for 0 to 1. A whole number with `choices` lists what each number means, starting from `min`.
- **`animation`** is for an action: the identifiers of its `slots`, its `start` and `end` frames, its `fps`, and whether it `loops`. The `end` frame isn't played, so the length is `end` minus `start`. In a loop, it has the same pose as the first frame. Poses aren't listed here, because they come with their rig.
- **`slots`** are the materials a shape takes. **`attributes`** are what a shape writes on its surface, or what a material reads. If the names match, they work together.
- **`ready_made`** lists the files with fixed shapes or smaller textures, and the sizes in metres.
- **`attachments`** are places where other things join on. The location is with every setting at its starting value. `moves_with` lists the settings that change it, and `of` says which offer it's on.
- **Don't write it by hand,** apart from `attachments`. Run `describe --write`, which leaves those alone. `check` fails if the rest doesn't match the files.

## Presets

A part has one adjustable Blender file. Its common sizes are data, not more files:

```json
"presets": [
  { "id": "belt-1000", "name": "Belt 1000", "offer": { "kind": "node_group", "name": "Leather strap" }, "settings": { "Length": 1.0, "Width": 0.034, "Holes": 6 } }
]
```

Any of them can be made into a fixed shape, at the `Hero`, `Standard` or `Background` level of detail:

```
blender -b --factory-startup --python-exit-code 1 -P asset-format/compile.py -- leather-strap/asset.json --make "belt-1000:Hero"
```

- **`id`** never changes. `name` is for people, and can.
- **`offer`** is one entry in `interface`. It takes the kind as well as the name, because an object and a node group can share a name.
- **`settings`** that are left out keep their starting value. A setting that takes an object names one in the same Blender file, as `{"object": "Drawer knob"}`.
- **`materials`** is optional, such as `"Leather": "leather/Leather:Brown leather"`. Without it, the shape has plain placeholder materials.
- **`open`** is for shapes that are meant to have open edges. Otherwise, gaps stop the build.

## Movement

```json
"movement": [
  { "offer": { "kind": "node_group", "name": "Mini blind" }, "setting": "Lowered", "kind": "shape" }
]
```

This lists the settings that open, turn or bend something. `slide` and `turn` are one straight line or one axis. `shape` is anything else, such as a blind folding up or leather bending.

**A fixed shape can't move any more.** So that nobody loses this without knowing, a preset made from the part has a `motion_lost` property with these settings. In an assembly, `check` makes sure that every control behind one of these settings is marked with [`motion` or `motion_lost`](RECIPES.md#what-controls-mean). The adjustable files keep all of it.

## Provides and needs

Some things only work together, such as a shirt and the body it was fitted to. This says so, without either one naming the other:

```json
"provides": [
  { "specification": "github:someone/body/fit", "version": 1, "offer": { "kind": "object", "name": "Body" }, "settings": { "Fitting mesh": true }, "file": "specification/fit-1.json" }
],
"needs": [
  { "specification": "github:someone/body/fit", "versions": [1], "offer": { "kind": "node_group", "name": "Shirt" } }
]
```

- **A specification has a name and a whole-number version.** The name starts with the source that owns it. Other bodies can provide the same specification.
- **A new version is only for a change that would stop something fitting.** The old one keeps its number and its file.
- **`needs` lists every version that works.** Nothing is guessed from higher or lower numbers.
- **`file`** is the specification itself. Only the repository that owns it gives one, and this format never reads what's inside.
- **It isn't a dependency.** Nothing is downloaded because of it, and the compiler doesn't look at it. A program that puts assets together should show what's missing, and never swap in something else silently.
- **No entry means unknown,** not that it fits.

## Big files

GitHub refuses files over 100 MB in git, and git keeps every old version of the rest. Big files can go in the GitHub release instead, where each can be almost 2 GB. List them in `release_files`:

```json
"release_files": {
  "Log - Hero.blend": { "size": 123456789, "sha256": "the file's SHA-256 checksum" }
}
```

- **The name is where the file belongs** in the repository. Add it to `.gitignore`, so it isn't in git as well.
- **Attach it to the release for the same version.** In its name there, every run of characters other than letters, digits, `_` and `-` becomes one dot, so this one is `Log.-.Hero.blend`.
- **`fetch` puts it in place,** for the asset and for everything it needs, after checking the size and checksum. It never replaces a file that is already there.
- **Use version 1.1.0 or later** of this format. Older copies of the tool reject files with this entry.

To download one by hand, get it from the repository's Releases page, then rename it.

## Tags and thumbnail

These are for asset browsers, catalogues and search, so someone can find an asset without opening it.

```json
"tags": ["axe", "hand-tool", "iron", "woodworking"],
"thumbnail": "images/thumbnail.jpg"
```

- **Tags** are singular, in lower case, with hyphens instead of spaces. Say what it is, what it's made of, what it's for and, if it matters, its period. Leave out the `type`, because that has its own entry.
- **The thumbnail** is one square JPEG or PNG, at least 256 pixels wide and at most 200 kB. 512 pixels is a good size.
- **Show one thing, filling the square,** on a plain background. For a material, show it on a ball.
- **Use version 1.2.0 or later** of this format. Older copies of the tool reject files with these entries.

## Why not an existing standard?

These were checked in December 2026:

| Standard | Why it isn't enough by itself |
|---|---|
| [Blender's remote asset libraries](https://docs.blender.org/manual/en/latest/files/asset_libraries/remote_asset_libraries.html) | Lists assets for Blender's Asset Browser, but every file has to stand alone |
| [Data Package](https://datapackage.org/standard/data-package/) | Made for data files, with no standard entry for dependencies. The idea for `sources` comes from it |
| [OpenUSD](https://openusd.org/release/api/class_usd_model_a_p_i.html) | Can list dependencies, but only inside USD files |
| [SPDX](https://spdx.dev/) | Covers dependencies and licences, but is made for software audits. The licence names come from it |
| [npm's package.json](https://docs.npmjs.com/cli/v11/configuring-npm/package-json) | The closest model for `dependencies`, but it marks a folder as a JavaScript package |

Notes for AI agents are in [AGENTS.md](AGENTS.md).

## Made with AI assistance

This was made with AI assistance, using **Claude Opus 5.6** by [Anthropic](https://www.anthropic.com/) (model ID `claude-opus-5-6`) in [Claude Code](https://claude.com/claude-code). The AI researched the existing standards and wrote the format, the tool and this readme. A person directed the work and reviewed the results.

## Licence

[CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/). You can copy, change and use this for anything, including commercial work, without asking or giving credit. The full text is in [LICENSE](LICENSE).

## Versions

- **1.16.0:** an asset can be animation. `type` can be `motion`, and `interface` lists each action with its slots, frames and speed, and whether it loops. Everything from before works the same
- **1.15.0:** people can be dressed. `wears` is a short list of garments, from the skin outwards, and each garment's own file says how it's worn. `garments` in `asset.json` lists the clothes a repository holds. Finding a pose for someone dressed is much faster. Something that hands rest on, or that is kept clear of a desk, can no longer have a `show` formula. Every recipe made before this builds as it did
- **1.14.2:** a version can be built with only the files its list names. Before, a folder was asked for even if only other versions used it, such as the brass, pine and rosewood in Strongbox. Nothing else changes
- **1.14.1:** fixes adjustable scenes inside scenes inside scenes. When opened, pieces that use a collection, such as a strongbox and its nails, could move out of place and leave hidden copies in the file. Build the inner scene again first, then the outer one. Nothing else changes
- **1.14.0:** a chair can find its own place at a desk (`up_to`, `clears`), and hair can lie on the desk someone uses (`rests`). Hands that `reach` for a desk now find the top itself, so it may slope. Scenes from before this move by 0.2 mm at most where a hand was already on the desk. Older versions refuse recipes that use the new entries
- **1.13.0:** a figure can look at something (`look`): an object, a place, a point or another person. Its own recipe says how its eyes, neck and head share the turn (`looks`). Every recipe made before this builds as it did. Older versions refuse recipes that use it
- **1.12.0:** an assembly can be put down by a place of its own (`by`), and a pose can go as far as it takes to get there (`reach`), so a figure can sit on a chair and write at a desk. `sizes` can name a pose for anything higher (`above`), and what should come to rest on the body, such as hands on a lap (`settle`). A place can keep another clear of something, such as calves in front of a seat (`keeps`). Every recipe made before this builds as it did. Older versions refuse recipes that use it
- **1.11.0:** a place can go with a bone (`follows`), and a piece or an assembly can go on a place in another assembly, so a figure can hold things. A pose can fit something of a size (`sizes`), or be written as angles. Fixes a fault: an adjustable assembly couldn't be used inside another if it held assemblies of its own. Every recipe made before this builds as it did. Older versions refuse recipes that use it
- **1.10.0:** a rig can have a `shift`, which moves a skeleton by something worked out from its own pose, such as how far the floor is. Fixes a fault in 1.9.0: a recipe couldn't change the settings of an assembly that uses `extends`
- **1.9.0:** a recipe can build on another with `extends`, and hold only what's different. Every recipe made before this builds as it did. Older versions refuse recipes that use it
- **1.8.0:** recipes can have `rigs`: skeletons with joint limits and named poses, all as data. Pieces can be a `helper`, which works something out and is never seen. `describe` lists each rig and its poses. Cutters and guide lines no longer show in files that link to an assembly, once it's compiled again. Everything that worked before still builds the same
- **1.7.4:** the numbers in a direction setting, such as which way a strap faces, can be formulas. `check` now finds unknown names in every branch of a formula, where it used to read only the one in use, and a control with a unit that could only move in whole steps
- **1.7.3:** a fixed shape made from an object now says which movements it lost, as one made from a node group already did. `compare.py` no longer stops on a piece with nothing in it. It names pieces that are empty in both files, and counts one that is empty in only one file as a difference. The shapes themselves come out the same as before
- **1.7.2:** `check` no longer asks for `motion` on a control that only limits how far something else moves, and `splits` keeps each moving piece whole
- **1.7.1:** a preset can name an object in the part's own file, such as an outline. Fixed shapes use the smaller pictures for Standard and Background, as assemblies already did
- **1.7.0:** a part's common sizes can be data, in `presets`, and `compile.py` makes fixed shapes from them. `movement` lists what a part can open, turn or bend, and fixed shapes say what they lost. `provides` and `needs` say which assets work together, and `fits` compares them. Everything that worked before still builds the same
- **1.6.2:** Blender files can have a comma in their name, as recipes already could, such as `Riding saddle, on a horse.blend`. Nothing else has changed
- **1.6.1:** controls with choices are plain numbers in Blender again, with the names in the tooltip. Version 1.6.0 made them menus, and Blender then dropped the choices saved in files that link to the assembly. Each `motion` record also says which assembly its control belongs to. Big assemblies build faster
- **1.6.0:** recipes say where their parts come from, with `uses`, so they can use private assets as well as GitHub ones. Controls can name their choices, be on or off, and have an `id`. Ready-made versions record how far each door and drawer can move. `describe --write` fills in the dependency lists, `check` fails if an update would break what uses an asset, and `catalogue` shows what uses what. Older recipes still work
- **1.5.2:** `recipe.py files --strict` checks big files against the list in the tagged release, by size and checksum. It used to trust the list in the folder, so a file that was never released could pass
- **1.5.1:** the compiler stops if a formula could give a number that a menu doesn't have. Blender would quietly use the menu's first choice. Ready-made versions now follow menu formulas too, where they used to keep the menu's starting choice
- **1.5.0:** recipes can hold hair. A piece can start from hair, ready-made versions keep real strands, and `compare.py` compares them
- **1.4.0:** adds recipes, with a compiler, a checker and a comparison tool. Adds `recipes` to `asset.json`, and a guide for AI agents that every asset can share. `check` now refuses Blender files that hold scripts
- **1.3.1:** `check` no longer takes the same shape with different wear for a copy
- **1.3.0:** adds `interface` and `describe`. Assets link to their parts instead of copying them, and `check` looks for copies. `fetch` picks versions that work together, where it used to need an exact match
- **1.2.0:** adds `tags` and `thumbnail`
- **1.1.0:** adds `release_files`, for files too big for git
- **1.0.1:** `check` no longer fails a part because `fetch` downloaded only one version of it
- **1.0.0:** first version

# Recipes and base models

New in asset-format 1.4.0.

Everything is one of two things:

| | Base model or material | Assembly |
|---|---|---|
| Examples | A board, a hinge, an eye, a skin material | A desk, a head, a room |
| What it is | One small Blender file, authored by hand or by script | One JSON recipe, and no code |
| What its repository keeps | The Blender file, and any image maps | The recipe, and the adjustable Blender file made from it |
| How it's changed | In the Blender file, or by its authoring script | By editing the recipe |
| Ready-made versions | Generated | Generated |

One shared program, `compile.py`, turns recipes into Blender files. It's the only program that builds assemblies. An asset never brings its own build script, and the people who use an asset never need to run its Python.

**If you need something the compiler can't do, stop and ask for it to be added here.** Don't write a build script to get round it.

## Base models

A base model file holds the adjustable model and nothing generated from it.

1. **One node group with the name of the model,** marked as an asset. Its inputs are the settings and the material slots. It must work on an empty mesh, unless rule 2 applies.
2. **If it starts from a sculpted or imported mesh,** the file also holds one object that carries that mesh, marked as an asset. Fitted shapes, rest positions and masks are stored on the mesh as named attributes. The node group reads them by name. Don't use shape keys, because the node group can't mix them for each person separately. List the attributes in the asset's `AGENTS.md`.
3. **`Detail` is a menu input with `Hero`, `Standard` and `Background`.** All three share the origin, size, material slots and names. Leave it out only if the model looks right at one level.
4. **It never looks at other models.** If two parts must fit, such as an eye and its lids, both have the same setting and the assembly gives both the same value. An input that takes an object or collection is fine for effects that depend on contact, such as grime. The assembly fills it in.
5. **It never says what it's made of.** It has material inputs, and the files hold plain placeholders.
6. **Settings are plain numbers, whole numbers, on/off or menus,** in metres and radians, with limits and a description.
7. **One thing to a file.** Something that could be replaced on its own, such as brows or teeth, is its own base model.
8. **No scripts inside.** No text blocks, script nodes or drivers that need Python to be allowed. Driver formulas must be ones Blender calls simple.

Python that makes a base model is an authoring tool. Keep it, but it isn't part of what people download or build.

## Materials

A material is a base model without a shape. It reads named attributes from the surface, such as `wear` or `cavity`. If one material has to look different on different objects, it reads **object properties** with an Attribute node set to Object. The recipe sets those properties on the piece, under `properties`.

## Recipes

A recipe sits in its repository with the name of the asset, such as `dorm-desk/Dorm desk.json`. One recipe makes one assembly.

```json
{
  "recipe": 1,
  "name": "Small shelf",
  "controls": [
    {"name": "Width", "as": "W", "default": 0.8, "min": 0.4, "max": 1.6, "unit": "m", "about": "Left to right"}
  ],
  "worked_out": {"inside": "=W-0.036"},
  "uses": {
    "sawn-board": "github:StoryUniverseStudio/sawn-board",
    "wood-oak": "github:StoryUniverseStudio/wood-oak"
  },
  "parts": {"Sawn board": "sawn-board/Sawn board"},
  "materials": {"Oak": "wood-oak/Oak wood", "Oak end grain": "wood-oak/Oak wood"},
  "pieces": [
    {"name": "top", "at": [0, 0, 0.5], "part": "Sawn board",
     "settings": {"Length 1": "=W", "Width": 0.2, "Thickness": 0.018},
     "materials": {"Wood": "Oak", "End grain": "Oak end grain"}},
    {"repeat": {"count": 2}, "name": "peg {n}", "at": ["=({n}-1.5)*inside", 0, 0.4], "part": "Sawn board",
     "settings": {"Length 1": 0.05, "Width": 0.02, "Thickness": 0.02, "Seed": "{n}"},
     "materials": {"Wood": "Oak", "End grain": "Oak end grain"}}
  ],
  "ready_made": [{"name": "Small shelf"}, {"name": "Small shelf wide", "settings": {"Width": 1.2}}]
}
```

| Entry | What it holds |
|---|---|
| `recipe` | Always 1 |
| `name` | The asset's name. The file, the collection and the control object all use it |
| `size` | How big the control object is drawn, in metres |
| `controls` | The settings people change. `as` is the short name that formulas use. `unit` is `m`, `rad` or `share`. `group` is the heading it belongs under, such as Nose. See [What controls mean](#what-controls-mean) for the rest |
| `read` | Numbers stored on a part, so they're never copied by hand. See [below](#numbers-stored-on-a-part) |
| `worked_out` | Named formulas. Each can use the controls, the `read` numbers and the ones above it |
| `uses` | Where each folder comes from. See [Where things come from](#where-things-come-from) |
| `parts` | Node groups by name, and the file each comes from, as `repository/File` without `.blend` |
| `materials` | The same for materials |
| `collections` | Groups of pieces. With `"loose": true` it sits beside the assembly, and is left out when the assembly is used inside another |
| `curves` | Lines that parts follow. Either `points`, or `from` a file |
| `places` | Empties that carry pieces which move together, such as a lid |
| `assemblies` | Whole assemblies used inside this one |
| `pieces` | Everything else. Each one becomes a separate object |
| `ready_made` | The versions to generate as fixed shapes, with their `settings`, `levels` and `swap_materials` |

### Where things come from

New in 1.6.0. `uses` lists every folder the recipe takes something from, except its own, and where to get it. Each reference starts with its source:

```json
"uses": {
  "sawn-board": "github:StoryUniverseStudio/sawn-board",
  "entry-door": {"from": "assetstudio:building.entry_door@3", "digest": "sha256:<64 letters and numbers>"}
}
```

- **The rest of the recipe uses only the folder name.** Moving an asset from a private store to GitHub changes one line.
- **`github:` has no version, because parts are always the latest.** The release records which version of each part it was made with, in `dependencies` and in its file list. The folder name has to be the repository's name.
- **Any other source decides what comes after its colon.** It has to include a digest, because two computers could hold different things under the same name. Whoever supplies the folder checks the digest.
- **The compiler never downloads.** It needs a folder for each name, side by side, and says where a missing one comes from.
- **A build holds one version of everything.** If a recipe and one inside it use the same folder name for different things, it stops.
- **Something published can only use published things.** `files --strict` and `asset_tool.py check` refuse any source except `github:`.

### What controls mean

New in 1.6.0. A program that shows a control to people needs more than a number.

| On a control | What it does |
|---|---|
| `"choices": [{"value": 0, "name": "Left"}, {"value": 1, "name": "Right"}]` | Says what each number means. Blender lists them in the control's tooltip. Every whole number from `min` to `max` needs one, in order. Each can have an `id` |
| `"on_off": true` | 0 is off and 1 is on |
| `"motion": true` | It opens, slides or turns something, such as a drawer or a lid |
| `"motion_lost": true` | It moves something in a way that `motion` can't describe, such as a blind folding up |
| `"id": "drawer_side"` | A name for other programs that never changes. Without it, the control's name is its identity |

**A whole `default` makes a control that only takes whole numbers.** Write `0.0`, not `0`, for anything in between, and for anything with a `unit`.

**In Blender, a control with choices is still a plain number.** Blender can show a menu instead, but don't use one: adding or removing a menu makes Blender drop the choices already saved in files that link to the assembly.

**Motion in ready-made versions.** Nothing follows the controls there, so each object that a motion control moves carries a `motion` property. It's worked out from the recipe, for the settings that version was built with:

```json
{"Drawer 1 open": {"of": "Dorm desk open", "kind": "slide", "axis": [0, -1, 0], "unit": "m", "from": -0.3, "to": 0.131}}
```

- `of` is the assembly the control belongs to, by its name in this file. A room can hold two desks, each with a Drawer 1. New in 1.6.1.
- `kind` is `slide` or `turn`. `unit` is `m` or `rad`.
- `axis` is one of the object's own directions, as it stands in the file. A turn goes round the object's origin.
- `from` and `to` are how far it can go from where it is now. A bigger setting moves it towards `to`.
- To move it, multiply its `matrix_basis` by the slide or turn. Move every object with the same control and the same `of`.
- The limits hold while the other controls stay as they were built. A closed fridge door also holds its inner door shut, for example.

A motion control has to slide things in a straight line or turn them round one axis. The compiler stops if it does anything else. On a control that is only passed to an assembly inside, leave `motion` out: the inner recipe marks its own.

For movement that isn't one slide or turn, use `motion_lost` instead. Ready-made versions then have a `motion_lost` property on their top object, naming the control, so it's clear that this movement is only in the adjustable file.

Parts list their moving settings under `movement` in their `asset.json`. For an assembly whose `$schema` is v1.7.0 or later, `check` fails if a control reaches one of them without `motion` or `motion_lost`.

### A piece

| Entry | What it holds |
|---|---|
| `name` | Unique in the recipe. The object is called `<asset>, <name>` |
| `part`, `settings`, `materials` | The node group, its inputs, and its material slots. Leave out settings that stay at the part's default |
| `mesh` | A stored mesh to start from, as `{"from": "repository/File", "object": "Name"}`. It's linked, never copied |
| `path` | A line to start from, for a part that follows one. See [Lines](#lines) |
| `start` | `"hair"` for a part that makes strands, such as an eyebrow. Blender doesn't show strands that nodes make on a mesh. Use only one of `mesh`, `path` and `start` |
| `at` | Its origin |
| `x`, `y` or `turn` | Which way its own X and Y point, or angles round X, Y and Z |
| `scale` | Avoid it. Use the part's own size settings |
| `on` | The place that carries it. Without it, the control object does |
| `collection` | The group it's in |
| `then` | What happens to it next, in order: another `part`, such as grime, or a `cut` by another piece |
| `properties` | Numbers or formulas stored on the object for its material to read. Ready-made versions keep them |
| `open` | True if the shape is meant to have open edges. Otherwise gaps stop the build |
| `show` | A formula. 0 hides it |
| `cutter` | True if it only cuts other pieces and is never seen |
| `helper` | True if it only works something out for other pieces and is never seen |
| `splits` | For ready-made versions of something that opens: which `setting` moves, the place it moves `on`, and the second half's `name` |

A setting can be a number, a menu word, a formula, a direction such as `[0, "=sin(A)", 1]`, or something in the recipe: `{"piece": name}`, `{"collection": name}`, `{"curve": name}`, `{"rig": name}`, `{"material": name}` or `{"assembly": "itself"}`. A material can depend on a control: `{"choose": "=T", "from": ["Oak", "Maple"]}`, where 0 picks the first.

**A formula can pick from a menu,** but it has to give Blender's own number for the word, and those usually start at 2. Detail is often 2 for Hero, 3 for Standard and 4 for Background. The compiler stops if any setting could give a number the menu doesn't have, and lists the ones it does. If the choice never changes, write the word instead.

Give `Detail` only to a piece that must never be finer than that, such as a board under a floor. Every other piece gets the level being built.

### Lines

`curves` and `path` hold `points`, and can add `resolution` and `closed`. There are three kinds:

- **Straight between points:** each point is a place, such as `[0, 0.1, 0]`.
- **Curved with handles:** each point is `[place, left handle, right handle]`, for exact outlines.
- **Smooth:** each point is a place, and the line has `"smooth": true`. It rounds itself off like a rope or cable. It passes near its points, and touches only the first and last. It needs at least 4 points.

Keep 9 figures in points that ropes and straps follow. Fewer can change how many rings they get.

### Hair

A piece with `"start": "hair"` begins as an empty hair object, and its part grows the strands. The part should store a `radius` on each point and set its own material. Properties and settings work as on any other piece, so the part can take the surface it grows on as `{"piece": "body"}`.

Ready-made versions keep real strands. They are never turned into tubes.

### Rigs

New in 1.8.0. A rig is a skeleton for something that bends anywhere, such as a person or an animal. Lids, doors and drawers don't need one: use `places`.

```json
"rigs": [{
  "name": "rig", "from": "some-animal/Skeleton", "object": "Skeleton",
  "joints": {"piece": "joints"},
  "turns_with": [{"bone": "forearm twist.{s}", "of": "hand.{s}", "axes": "y", "share": 0.5, "repeat": {"each": ["s"], "rows": [["L"], ["R"]]}}],
  "angles": {"toes": {"bone": "toes.L", "axis": "x"}},
  "limits": [{"bone": "shin.L", "x": [0, "=134+6*S"]}, {"bone": "big toe 1.L", "x": ["=min(0,-75-toes)", "=max(0,45-toes)"]}],
  "limits_on": "=joint_limits",
  "poses": {"Sitting": {"thigh.L": [-90, 0, 0], "shin.L": [90, 0, 0]}}
}]
```

| Entry | What it holds |
|---|---|
| `name` | Unique, like a piece's name. A setting takes the rig as `{"rig": name}` |
| `from`, `object` | The armature in a part's file. Its bones are linked, never copied. How they're turned belongs to this assembly |
| `at`, `x`, `y`, `turn`, `on` | Where it stands, as for a piece |
| `joints` | A piece with one point for each bone, in the order of the bones. Its `shift` value on each point says how far that joint has moved, along the bone's own axes. This lets a posed figure change its height or age. `value` gives another name for `shift` |
| `shift` | Moves one bone, and all that hangs from it, by something worked out from the pose: `{"bone": "hips", "piece": "floor", "value": "floor"}`. New in 1.10.0, and explained below |
| `turns_with` | Bones that turn with another one. `axes` picks which of x, y and z, and `share` is how much of the turn |
| `limits` | The least and the most a bone turns round its own axes, in degrees. Axes that aren't listed turn freely. 0 has to be allowed, wherever the controls are, or the figure would be bent at rest |
| `angles` | Short names for how far a bone is turned now, in degrees. Only formulas in `limits` can use them |
| `limits_on` | 0 turns the limits off. Tie it to a control |
| `poses` | Named poses: each bone and its angles round x, y and z, in degrees |

All angles are in the order YXZ, so a pose, a limit and a name in `angles` mean the same thing. Blender's bones are set to it too.

**Shifting a skeleton by its own pose:** to put a figure's feet on the floor, something has to bend the body first and see how low it gets. If that used the skeleton it moves, each would wait for the other. So a rig with `shift` gets a second, hidden skeleton that takes the same angles but isn't shifted. The piece that works out the distance uses that one, as `{"unshifted": "rig"}`, and everything else uses `{"rig": "rig"}`. The first point of the piece holds the distance in `value`, in the skeleton's own x, y and z. The hidden skeleton copies angles, and the position of bones that have no parent. It doesn't know about targets that someone adds later.

The skeleton only supplies angles. **The bending is done by a part,** added as the last step in `then`, so it works on skin, eyes and hair alike and stays adjustable. Pieces that only work something out, such as the joints or the unbent body, have `"helper": true`. They're never seen, aren't checked for gaps, and are left out of ready-made versions. Don't hide them with `show`.

Fit things to the unbent body, not the bent one, and bend each of them once. Teeth fitted to a body that is already bent would be moved twice.

**Using poses:** in the adjustable file, each pose is in the Asset Browser. A ready-made version or an assembly inside this one names the poses it takes, for each rig: `"pose": {"rig": ["Sitting", "Left fist"]}`. Later ones are added on top, and replace the angles of the bones they share. Poses can be changed by hand afterwards. A control can't pick a pose yet. From 1.11.0 a pose can also be written as angles for some bones, in degrees: `"pose": {"rig": ["Standing", "Right grip", {"forearm.R": [7, 0, 0]}]}`.

Ready-made versions are already posed. They have no skeleton, and `motion_lost` names the rig.

**Poses that fit a size:** new in 1.11.0. `sizes` puts some poses in order of what they fit, such as grips from thin to wide:

```json
"sizes": {"Right grip": {"from": "hand.R", "to": "middle 1.R", "poses": {"Right thin grip": 0.11, "Right grip": 0.427, "Right can grip": 0.9}}}
```

Each number is a share of the distance between where the two bones start. Asking for `{"pose": "Right grip", "size": 0.024}`, in metres, measures the body and takes a pose between the two nearest. A size outside the range is refused. It's worked out when the file is built, so build again after changing the age or height.

**Places that go with a bone:** new in 1.11.0. A place with `follows` moves with a bone, so a figure can offer a place in each hand:

```json
{"name": "right grip", "follows": {"rig": "rig", "bone": "hand.R", "from": "middle 1.R", "to": "middle 1.R"}, "at": [0, -0.28, "=0.7-0.004*bend_R"]}
```

Give a place a name that no piece has, or Blender renames one of them. `at` counts from the start of the bone, along its own axes. With `from`, it counts from the start of that bone instead. Its formulas can use the rig's `angles`, so a place can move out as a hand opens. With `to`, it's in shares of the distance between where the two bones start, so it grows with the body. Without `to`, it's in metres. A ready-made version keeps the place where the pose put it.

### An assembly inside an assembly

```json
{"name": "door", "from": "plank-door/Plank door", "at": ["=door_x", 0, 0], "settings": {"Width": "=E", "Open": "=A"}}
```

It's linked, and all of its controls can still be reached. `settings`, `show`, `on` and the position work as they do for a piece.

**A scene inside a scene:** from 1.11.0, an assembly can hold assemblies that hold others, to any depth. Before that, only ready-made versions could. Changes to an inner asset's pieces arrive when the outer file is opened. If pieces were added or removed, build the outer file again.

**Holding things:** new in 1.11.0. A piece or an assembly can go on a place in another assembly, which has to come first:

```json
{"name": "woman", "from": "human-figure/Human figure", "pose": {"rig": ["Standing", {"pose": "Right grip", "size": 0.024}, "Right holding out"]}},
{"name": "candlestick", "from": "candlestick/Candlestick", "on": {"assembly": "woman", "place": "right grip"}, "at": [0, 0, -0.078]}
```

It moves with that place, and is hidden when that assembly is. `at` says which part of the object is held: here, 78 mm above its foot.

**Sitting, and reaching for things:** new in 1.12.0. `by` puts an assembly down by a place of its own, and turns with what it's on. `reach` picks the pose that gets there:

```json
{"name": "chair", "from": "windsor-chair/Windsor chair"},
{"name": "woman", "from": "human-figure/Human figure", "on": {"assembly": "chair", "place": "sitting place", "by": "seat"},
 "pose": {"rig": [{"pose": "Sitting", "reach": {"assembly": "chair", "place": "sitting place"}, "with": "seat"}]}}
```

`pose` names one of the rig's `sizes`. The compiler tries poses along it until the place named by `with` is as high as the one in `reach`. `at` moves that point, in metres along the place's own axes, such as from a grip to the tip of a pencil: `{"pose": "Right writing", "reach": {"assembly": "desk", "place": "top front"}, "with": "right pen grip", "at": [-0.033, 0, 0]}`.

- Poses are taken in order, so sit first, then hold the pencil, then write.
- The height is matched, at the desk top under the hand. If the top slopes, the hand follows it. Where a hand lands across the desk depends on where the chair is. `up_to`, below, puts the chair at the right distance.
- When `with` is also `by`, heights count from the floor that the chair stands on, so the feet stay on it.
- If no pose gets there, the build stops and gives the heights that would work. `sizes` can also name a pose for anything higher, `"above": "Sitting, feet hanging"`. The build says when it takes it.
- It's worked out when the file is built, so build again after changing the chair, the age or the height.

Two things are set once, in the figure's own recipe, and then work on every chair:

```json
"sizes": {"Sitting": {"from": "shin.L", "to": "foot.L", "poses": {...}, "settle": [{"with": "left fingertip", "onto": "body", "turn": {"forearm.L": [-19, 0, 0]}}]}}
{"name": "seat", "follows": {...}, "keeps": {"calf": "seat front"}}
```

- `settle` turns some bones a little more, until a place rests on a piece of the same figure. `turn` is the furthest it may go, in degrees, either way. `with` can be a list, and then the lowest one counts. Steps are taken in order, so a hand can come down, roll if the thumb has sunk in, and come down again. `"lift": true` is for that roll: it only acts on something below the surface. It measures the real surface. It only works with `reach`.
- `keeps` moves the figure forward until its own place, `calf`, is clear of the other one, `seat front`. Someone with short legs then sits further forward. It does nothing if the chair has no such place.

**Chairs at desks:** new in 1.14.0. `up_to` puts a chair at a desk, in place of `at` and `turn`:

```json
{"name": "table", "from": "work-table/Work table", "at": [0, 0, 0], "turn": [0, 0, 0.4]},
{"name": "chair", "from": "windsor-chair/Windsor chair", "up_to": {"assembly": "table", "place": "top front", "for": "woman"}},
{"name": "woman", "from": "human-figure/Human figure", "on": {"assembly": "chair", "place": "sitting place", "by": "seat"}}
```

The chair turns to face the desk, and stops when the body of whoever is named in `for` is 30 mm from the edge. `gap` changes that distance, and `along` moves the chair along the edge, both in metres. The desk comes first, then the chair, then the person.

**To make your own desk work,** give it one place on the front edge of its top, with -Y pointing out of the desk. A chair needs the two places described above. Nothing else is made for one desk or chair.

Two entries are set once, in the figure's own recipe:

- `clears`, on the place it sits by, says which piece stays clear of the edge, and the two bones it lies between: `"clears": {"piece": "body", "between": ["upper arm.L", "upper arm.R"]}`.
- `rests`, on a piece, names a setting of its part that takes a collection. It gets each assembly that the figure's hands `reach` for, so hair lies on the desk.

**Looking at things:** new in 1.13.0. `look` turns a figure's eyes, neck and head to what it names:

```json
{"name": "woman", "from": "human-figure/Human figure", "look": {"assembly": "man"}},
{"name": "man", "from": "human-figure/Human figure", "at": [0.3, -1.1, 0], "turn": [0, 0, 3.141593], "look": {"assembly": "woman"}}
```

| `look` | What it looks at |
| --- | --- |
| `{"assembly": "man"}` | Another figure's eyes |
| `{"assembly": "woman", "place": "right pen grip", "at": [-0.033, 0, 0]}` | A place in an assembly, here the tip of her own pencil. `at` is optional |
| `{"piece": "candle", "at": [0, 0, 0.2]}` | A piece of this recipe |
| `{"point": [1, -2, 1.5]}` | A point in this recipe |

It's done last, on top of any pose, and worked out when the file is built. Two figures can look at each other. If something is too far round, the figure turns as far as it can, and the build says how much is missing.

A figure's own rig says how, with `looks`: which pieces are its eyes, which controls turn them, how much of a turn they do, and the furthest each bone turns. [Human figure](https://github.com/StoryUniverseStudio/human-figure) has an example.

### Building on another recipe

New in 1.9.0. When one assembly is another one with something added, such as a person with a skeleton, don't repeat the first recipe. Build on it, and write down only what's different.

```json
"extends": "shelf/Shelf",
"uses": {"shelf": "github:someone/shelf"},
"copy": {"back shelf": {"of": "top", "at": [0, 0.3, 0]}},
"without": {"pieces": ["foot"]},
"change": {"pieces": {"top": {"settings": {"Length": "=W"}, "then_add": [{"part": "Worn edge"}]}}},
"pieces": [{"name": "wheel", "part": "Wheel"}]
```

| Entry | What it does |
| --- | --- |
| `extends` | The recipe to build on: repository/Recipe, without `.json`. Its repository has to be in `uses` |
| `controls`, `parts`, `pieces` and the other lists | What's new. It goes after what the other recipe has. A name that's already there is a fault |
| `copy` | New pieces that start as a copy of one of its pieces, as that piece was before any changes |
| `change` | What's different in something it has, by list and then by name |
| `without` | Names of things to leave out. To replace a piece completely, leave it out and add a new one with the same name |

- **In `change` and `copy`,** give only the fields that differ. `settings`, `properties` and `materials` change one value at a time. `null` takes something away. `then_add` puts steps on the end. To put a step anywhere else, give the whole `then`.
- **`name`, `size`, `prefix` and `ready_made` are never taken from the other recipe.** Give your own.
- **Every file name counts from the library,** as everywhere else in a recipe, so it means the same in both.
- **Parts are always the latest, and so is the other recipe.** If it renames or drops something that you change, or adds a name you already use, the check stops and says which recipe to look in. Rebuild and compare after it has a new release.
- **A recipe can build on one that builds on another.** Each has only one that it builds on directly.
- **To see it in full,** run `python3 asset-format/recipe.py show RECIPE`. Programs that read recipes should use this, or `whole` in `recipe.py`.
- **Releases pin it.** The other recipe is in the file list with its checksum, and in the `build` dependencies.

Use `assemblies` when the other thing stays whole, such as a desk in a room. Use `extends` when something has to go between its pieces.

### Clothes

New in 1.15.0. `wears` dresses whoever a recipe builds on:

```json
"extends": "human-figure/Human figure",
"uses": {"human-figure": "github:StoryUniverseStudio/human-figure", "t-shirt": "github:someone/t-shirt", "trousers": "github:someone/trousers", "cotton": "github:someone/cotton"},
"materials": {"Green cotton": "cotton/Cotton"},
"wears": [
  {"name": "trousers", "from": "trousers/Trousers", "materials": {"Cloth": "Green cotton"}},
  {"name": "t-shirt", "from": "t-shirt/T-shirt", "settings": {"Fits the wearer": 0}}
]
```

- **The order is from the skin outwards.** Put the T-shirt before the trousers and it's tucked in.
- **`from`** is repository/Garment. Its repository has to be in `uses`. `materials` and `settings` are for what the garment offers, and can be left out.
- **An outfit can build on another.** What it `wears` goes on top. `"without": {"wears": ["t-shirt"]}` takes something off, and `"change": {"wears": {"t-shirt": {"settings": {...}}}}` changes it. Everything is put together first, and the person is dressed once, at the end.
- **`change`, `copy` and `without` can also name what garments bring,** such as their controls and pieces, and `skin`, the part of the body that shows. A change to the body itself reaches both.
- **Taking a garment off also drops the changes made to it** and the copies made of it, for good. A new garment with the same name starts afresh.
- **In a scene,** a dressed person is an assembly like any other.
- **To see it written out,** run `recipe.py show`.

**To make a person who can be dressed,** add `wearer` to their recipe. It names the piece that is the whole body, and the same body before it's posed, each point in the same order. An outfit turns `body` into a hidden helper that hair, desks and clothes go by, and adds `skin`, a copy with the covered parts taken away:

```json
"wearer": {"body": "body", "unbent": "unbent fitting mesh"}
```

**To make a garment,** put a small file beside its Blender file, such as `T-shirt.garment.json`:

| Entry | What it is |
| --- | --- |
| `garment`, `name` | 1, and its name |
| `uses`, `parts` | As in a recipe |
| `materials` | Its slots, each with the material it has if nobody chooses: `{"Cloth": {"from": "cotton/Cotton", "name": "Grey jersey"}}` |
| `settings` | What an outfit can set, each with its usual value. A formula can use `controls` |
| `controls` | Controls for the person's list. Garments share one if they describe it alike, whatever its default |
| `pieces` | Its pieces, as in a recipe |
| `covers` | Steps for `skin`, which take away what's out of sight |
| `outside` | The piece that the next layer goes over. Without it, the next layer goes over the one before |
| `wearer` | Controls of the person that it needs to be at least this much, such as the height of a sole: `{"Sole height": 0.016}` |

List it in the repository's `asset.json`: `"garments": ["T-shirt.garment.json"]`. `describe --write` then fills in what it needs, so `fetch` brings that too.

Inside `pieces`, `covers` and `outside`, these are filled in:

| Written | Becomes |
| --- | --- |
| `{name}` in any text | The name the outfit gives it. Use it in every piece's name, so that it can be worn twice |
| `{"wearer": "body"}`, `{"wearer": "unbent"}` | That piece of the person |
| `{"below": true}` | What's already on. The setting is left out if nothing is |
| `{"slot": "Cloth"}` | The material chosen for that slot |
| `{"setting": "Ease"}` | The value of that setting |

### Repeats

`repeat` makes several entries from one. It works in `pieces`, `places` and `assemblies`, and in a rig's `turns_with` and `limits`.

- `{"count": 12}` makes 12. `{n}` is 1, 2, 3 and so on.
- `{"each": ["x", "seed"], "rows": [[0.1, 4], [0.35, 9]]}` makes one for each row, for things that are placed one by one. `{n}` works here too.

Text in braces is worked out first, anywhere in the entry, and can hold a sum: `"nail {n+1}"`. If the text is only the braces, the result is a number. The number of repeats can't change with a control. Give the most that could be needed, and hide the spare ones with `show`.

In `worked_out`, write `"gap_{n}": {"repeat": {"count": 4}, "value": "=W/4*{n}"}`.

### Formulas

Text that starts with `=` is a formula. It can use `+ - * /`, brackets, `< > <= >= == !=`, `a if b else c`, and `sin cos tan asin acos atan atan2 sqrt floor ceil pow radians degrees abs min max`. It's never run as code.

In the adjustable file, formulas become drivers. Blender allows 255 characters in each, so split long ones with `worked_out`.

### Numbers stored on a part

Some positions depend on a part's own shape, such as where the eyes sit in a face. The part's file carries those numbers as custom properties on its marked object, and its authoring script updates them. The recipe reads them:

```json
"read": {"eye_x": {"from": "some-head/Some head", "object": "Some head", "property": "Eye left", "index": 0}}
```

`eye_x` then works in any formula. `index` picks one number from a list. They're read when the recipe is compiled, so compile again after changing the part.

## Names are a promise

Everything uses the latest version of its parts, so a new version must never break what already uses it. Keep the names of assets, pieces, controls, settings, slots, attributes and collections. Keep the starting values, and never tighten limits or renumber choices. Give every new control and setting a default that changes nothing.

`asset_tool.py check` compares each asset with its last release, and fails if something was lost. If a part really has to work differently, add a setting that starts off, or make it a new asset. It can't see a changed look or origin, so rebuild and look at what uses the part.

## What a version needs

`python3 recipe.py files <recipe> --make "Dorm desk:Standard"` lists every file that version needs, with its release, size and SHA-256. Without `--make` it lists every version. Files and recipes are named from the library folder, such as `dorm-desk/Dorm desk.json`, and `build_first` uses the same names. `repositories` gives the commit each release is pinned to, and `uses` says where each folder comes from.

Each version needs only its own material files: Standard uses the ` - 4K` file, Background the ` - 1K` file, and both use the full one if there's no smaller one. Checking, listing and building all follow the same rule.

Use `--strict` before publishing. It stops unless every file is exactly what a tagged release holds.

## In a repository

- **The recipe goes in the top folder,** with the name of its assembly, such as `dorm-desk/Dorm desk.json`. The adjustable file, `Dorm desk.blend`, goes beside it.
- **List it in `asset.json`:** `"recipes": ["Dorm desk.json"]`, with `$schema` pointing to v1.6.0 or later.
- **`dependencies` is written for you** from `uses` by `asset_tool.py describe --write`, with the version of each part beside it. Update those folders to the latest first.
- **`asset_tool.py check`** checks the recipe, those lists, and that the adjustable file has the same controls.
- **Two builds of the same recipe differ in their bytes,** because Blender saves them differently each time. Compare them with `compare.py`.

## What has been tried

48 assemblies have been built with it and compared with their older files, in Blender 5.3 on macOS. Other systems haven't been tried.

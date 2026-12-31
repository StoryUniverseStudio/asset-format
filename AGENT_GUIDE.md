# Working with any of our assets

For AI agents. This is what all the asset repositories share. Each repository's `AGENTS.md` holds only what is special about that asset, and links here.

## Get an asset ready

Run `python3 asset_tool.py fetch ../<asset>`. It puts the asset's parts in folders beside it. Keep those folder names, because the files link to each other by them. To see what an asset offers, read `interface` in its `asset.json`.

If the asset has a recipe, build it with Blender. The files appear beside the recipe:

```
blender -b --factory-startup --python-exit-code 1 -P compile.py -- "../<asset>/<File>.json" --make adjustable
```

Leave out `--make` to build every ready-made version too.

## Use an assembly

Link its collection, then make a library override so its settings can change and are kept:

```python
import bpy

scene, view = bpy.context.scene, bpy.context.view_layer
with bpy.data.libraries.load("Dorm desk.blend", link=True) as (src, dst):
    dst.collections = ["Dorm desk"]
linked = dst.collections[0]
scene.collection.children.link(linked)
linked.override_hierarchy_create(scene, view, do_fully_editable=True)
scene.collection.children.unlink(linked)
desk = next(o for o in scene.objects if o.override_library and "Shown" in o.keys())
desk["Width"] = 1.3
desk.update_tag()
```

- Call `update_tag()` after setting values from a script, or nothing moves.
- `Shown` at 0 hides the whole assembly.
- A setting with named choices is a number in Blender. `interface` lists the names in order, starting from `min`, and so does its tooltip.
- In ready-made versions, whatever can open has a `motion` property that says which way and how far. [RECIPES.md](RECIPES.md#what-controls-mean) explains it.
- Drivers added to its other pieces are lost when the file is saved. Drive its control object instead.

## Use a base model

Add its node group to an object as a Geometry Nodes modifier. Find inputs by name, because their numbers can change:

```python
modifier.node_group = group
ids = {s.name: s.identifier for s in group.interface.items_tree if s.item_type == "SOCKET" and s.in_out == "INPUT"}
getattr(modifier.properties.inputs, ids["Length"]).value = 1.2
```

In Blender 5.3 the older `modifier["Socket_2"]` way fails. Units are metres and radians.

Its common sizes are `presets` in its `asset.json`. To make one into a fixed shape:

```
blender -b --factory-startup --python-exit-code 1 -P compile.py -- "../<asset>/asset.json" --make "<preset id>:Hero"
```

A `motion_lost` property on a fixed shape lists settings that opened, turned or bent something. Use the adjustable file if you need them.

If an asset has `needs`, run `python3 asset_tool.py fits ../<asset> ../<other>...`. It exits with 1 if something is missing. Never swap in something else without saying so.

## Change an asset

1. Change a shape in the base model's Blender file. The scripts that make our base models are all in [asset-authoring](https://github.com/StoryUniverseStudio/asset-authoring), so their repositories have none. Change what goes where in the recipe. Never edit a generated file.
2. Follow [RECIPES.md](RECIPES.md), then run `python3 recipe.py check <recipe>`.
3. Build it, look at a render, and check the smallest and largest settings.
4. Never break what uses it. Keep names, settings, starting values, slots and origins the same, and add new settings switched off.
5. Build with the latest version of every part, then run `python3 asset_tool.py describe <folder> --write`.
6. Run `python3 asset_tool.py check <folder>`.

## Rules

- Keep everything CC0. Only add textures or models that are CC0 themselves, and link each one in the readme.
- Say in the readme that AI was used, and name the model.
- No personal details, private project names or folder paths in any file. Blender writes your folder path into files it saves, so check the uncompressed file.
- No scripts inside Blender files.
- Keep each file under 100 MB, which is GitHub's limit.
- For each release, add a line to **Versions** in the readme, set `version` in `asset.json`, and tag it to match. Keep the rest of `asset.json` true.

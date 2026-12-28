# Asset format

A small file, `asset.json`, that says what a 3D asset repository is and which other repositories it needs. There's also a tool that checks it and downloads what's missing.

It's made for the Blender assets by [StoryUniverseStudio](https://github.com/StoryUniverseStudio), but anyone can use it.

## Get an asset with everything it needs

You need [git](https://git-scm.com/) and Python 3.9 or later.

```
git clone https://github.com/StoryUniverseStudio/asset-format.git
git clone https://github.com/StoryUniverseStudio/strongbox.git
python3 asset-format/asset_tool.py fetch strongbox
```

This puts the repositories that Strongbox needs in folders beside it, at the exact versions it was made with. It never changes a folder that is already there. If one has a different version, it tells you.

| Command | What it does |
|---|---|
| `fetch FOLDER` | Downloads what the asset needs to open |
| `fetch FOLDER --build` | Also downloads what it needs to be rebuilt from its scripts |
| `tree FOLDER` | Shows what it needs, without downloading anything. Takes `--build` too |
| `check FOLDER...` | Checks `asset.json` against the format, the git tags, the Blender files and the build scripts |

## The file

`asset.json` goes in the top folder of the repository:

```json
{
  "$schema": "https://raw.githubusercontent.com/StoryUniverseStudio/asset-format/v1.2.0/asset.schema.json",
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
| `type` | Yes | `model`, `material`, `effect` or `assembly`. An assembly is made of separate objects from other assets |
| `license` | Yes | An [SPDX identifier](https://spdx.org/licenses/) |
| `repository` | Yes | Its GitHub address |
| `tags` | No | Words to find it by, explained below. New in 1.2.0 |
| `thumbnail` | No | A small square picture, explained below. New in 1.2.0 |
| `blender` | No | `tested` is the version it was made and tested in |
| `dependencies` | No | `open` and `build`, explained below |
| `release_files` | No | Files too big for git, explained below. New in 1.1.0 |
| `sources` | No | Other people's work that is included, such as textures, with `title`, `url` and `license`, and optionally `author` and `download` |
| `x-` anything | No | Your own additions. Tools ignore them |

The exact rules are in [asset.schema.json](asset.schema.json), a [JSON Schema](https://json-schema.org/).

## Dependencies

- **`open`** is needed to open the files properly, such as a material that is linked and not copied.
- **`build`** is only needed to rebuild the files from their scripts. Most people never need it.
- **Something can be in both,** with the same version.
- **Versions are exact.** Each is the version that was really used, so a newer one might work but isn't promised to.
- **List direct dependencies only.** Tools follow the `open` lists of whatever they find. They don't follow `build` lists any further, because parts come ready-made.
- **All the repositories go side by side,** in folders with their own names.

Only GitHub repositories are supported for now.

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

- **1.2.0:** adds `tags` and `thumbnail`
- **1.1.0:** adds `release_files`, for files too big for git
- **1.0.1:** `check` no longer fails a part because `fetch` downloaded only one version of it
- **1.0.0:** first version

---
name: house-walkthrough
description: Turn a floor plan, sketch or list of rooms and sizes into a furnished 3D house you can walk through in a web browser, at real dimensions, on a laptop or phone. Draws a 2D plan for approval first, checks that every room can be walked into and the furniture fits, bakes realistic light in Blender and produces a static website ready to host. Handles one or two floors, stairs, a terrace, English and Indian toilets. Use when someone wants to see their house design in 3D, walk through a house plan, check whether rooms feel spacious, or share a house tour as a link.
---

# House walkthrough

A plan goes in; a website comes out where the owner walks through their house at its real size.

`SKILL_DIR` below is the folder holding this file. Work in the user's project folder, never inside `SKILL_DIR`.

## What it needs

- Python 3.9+ (standard library only for the layout)
- Blender 4.5 LTS (`blender --version`). Version 5 changed the compositor API this uses.
- About 150 MB of free CC0 textures and models, fetched once: `python3 SKILL_DIR/scripts/fetch_assets.py`
- Optional, for the automatic test: Node 18+, Google Chrome, and `npm install puppeteer-core`

Check these first and tell the user what is missing before asking them design questions.

## Steps

Follow them in order. The slow step comes last so that changes stay cheap.

### 1. Ask

Only what you cannot read from what they gave you:

- Plot width and depth, and which side the street is on
- One or two floors
- Rooms wanted, with sizes if they have them
- For each bathroom: English (western) or Indian toilet
- Anything fixed: kitchen position, stair position, terrace, verandah, garden

If they share a sketch or a photo, read the sizes from it and repeat them back before going on.

### 2. Write `plan.json`

Read `SKILL_DIR/references/plan-format.md`. Start from the closest file in `SKILL_DIR/examples/`.

### 3. Check and draw

```sh
python3 SKILL_DIR/scripts/layout.py plan.json build
```

Fix every `ERROR`. Read every `WARNING`: it means a piece of furniture was left out, so tell the user or make the room bigger.

Show the user `build/drawing.svg` (as an image if you can render it) with the room sizes, and **wait for their approval**. Do not build in 3D before they agree. When they ask for a change, edit `plan.json` and draw again.

If the rooms they want cannot fit the plot, say so with the numbers and offer options. Do not silently shrink rooms.

### 4. Quick 3D preview

```sh
blender -b -t 8 --factory-startup --python-exit-code 1 -P SKILL_DIR/scripts/build.py -- build/layout.json site --bake draft
python3 -m http.server -d site 8000
```

Use `-t` with the number of cores you can spare. Run Blender's output into a log file and check the exit code.

### 5. Test it and look at it

```sh
PUPPETEER_DIR=<folder with node_modules> node SKILL_DIR/scripts/test_walk.mjs site build/shots --tour
```

It must report `route clashes []` and `problems 0`. Then **open the screenshots and look at every one**: furniture in the wrong place, something floating, a dark ceiling or a blocked window will not show up as an error. Fix before going on.

### 6. Final light

```sh
blender -b -t 8 --factory-startup --python-exit-code 1 -P SKILL_DIR/scripts/build.py -- build/layout.json site --bake full
```

This ray traces the light and is much slower than the draft: from several minutes to an hour, depending on the house and the computer. Tell the user before starting and run it in the background. With a supported graphics card set `HOUSE_GPU=OPTIX` (NVIDIA), `HIP` (AMD), `METAL` (Apple) or `ONEAPI` (Intel). Test again afterwards.

To make the download smaller for phones (needs Node; run it once per build):

```sh
npx --yes @gltf-transform/cli meshopt site/assets/house.glb site/assets/house.small.glb --level medium --quantize-texcoord 14
mv site/assets/house.small.glb site/assets/house.glb
```

### 7. Share

`site/` is a plain static website: `index.html`, scripts, the model and a `render.yaml`. Opening `index.html` directly from disk does not work; it needs a server. Any static host will do.

For Render: put the contents of `site/` at the root of a git repository on GitHub and push it. Then in the Render dashboard choose **New > Static Site**, pick the repository, set **Publish directory** to `.` and leave **Build command** empty. The user signs in to Render and creates the site themselves.

Publishing puts the plan of someone's home on the public internet. Ask before you push or deploy anything.

## Limits, say them when they matter

- Rooms are rectangles. No slanted or curved walls.
- One or two floors, one U-shaped stair.
- It is for seeing and feeling a design. It is not a construction drawing, a structural check or a building-rules check.

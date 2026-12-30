# House walkthrough: a floor plan into a 3D house you can walk through

A [Claude Code](https://claude.com/claude-code) skill. Tell Claude your plot and rooms, or show it a sketch. It draws a 2D plan for your approval, then builds a furnished 3D house at real dimensions and gives you a website you can walk through on a laptop or phone.

**[Try a live demo](https://house-plan-claude.onrender.com/)**: two real-size house plans you can walk through. It was built with the earlier code that this skill grew out of, so it looks a little different from the screenshots below. The first load downloads about 35 MB.

![Living room](docs/living.png)
![Bedroom](docs/bedroom.png)

The plan you approve first:

![2D plan](docs/drawing.svg)

## Install

**In the Claude Code terminal**, run these one at a time:

```
/plugin marketplace add 04sohail/3d-house-skill-sk
/plugin install house-walkthrough@04sohail
```

**In VS Code**, send `/plugin` on its own. In the window that opens, go to **Marketplaces**, add `04sohail/3d-house-skill-sk`, then install **house-walkthrough** from the **Plugins** tab.

Start a new conversation after installing.

Then ask, for example:

> I have a 10 x 14 metre plot. I want 2 bedrooms, a kitchen, a living room, one English and one Indian toilet. Show me in 3D.

## What you get

- A 2D drawing with every room's clear size, before anything is built
- Checks that each room can be walked into and the furniture fits
- One or two floors, stairs, terrace, verandah, gate
- English (western) and Indian toilets
- Guided tour, room buttons, mini-map, full screen, phone controls
- A plain static website (HTML) that you can host anywhere, with a `render.yaml` for Render

## Put your house online (Render)

The skill builds a `site` folder: `index.html`, the 3D model and a `render.yaml`.

1. Put the contents of `site` in its own GitHub repository (you can ask Claude to do this).
2. In [Render](https://dashboard.render.com), choose **New > Static Site** and pick that repository.
3. Set **Publish directory** to `.` and leave **Build command** empty.
4. Click **Create**. Render gives you a link you can open on any phone.

Anyone with that link can see your house plan.

## Requirements

| Needed | For |
|---|---|
| Python 3.9+ | layout and drawing |
| [Blender 4.5 LTS](https://www.blender.org/download/lts/4-5/) | the 3D build and lighting |
| About 150 MB | free textures and models, downloaded once |
| Node 18+ and Chrome (optional) | automatic testing and smaller downloads |

Built and tested on Linux. macOS and Windows have not been tested yet.

## Limits

Rectangular rooms, up to two floors. It helps you see a design; it is not a construction drawing and does not check structure or building rules.

## Licence

MIT. See [NOTICE.md](NOTICE.md) for credits.

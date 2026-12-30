#!/usr/bin/env python3
"""Download the few CC0 textures and models the builder uses from polyhaven.com (skips what is already there)."""
import json
import os
import sys
import urllib.request

ASSETS = os.environ.get("HOUSE_ASSETS", os.path.join(os.path.expanduser("~"), ".cache", "house-walkthrough", "assets"))
TEXTURES = ["marble_01", "long_white_tiles", "oak_veneer_01", "black_walnut_veneer_01", "rough_linen",
            "granite_tile", "leafy_grass", "interlocking_concrete_pavers"]
MODELS = ["potted_plant_02", "ceiling_fan", "ceramic_vase_01"]
HEADERS = {"User-Agent": "house-walkthrough-skill"}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=120).read()


def save(url, path):
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = get(url)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)


def safe(folder, name):
    """a file name from the server must stay inside its folder"""
    path = os.path.normpath(os.path.join(folder, name))
    if not path.startswith(os.path.normpath(folder) + os.sep):
        sys.exit(f"refusing path outside the asset folder: {name}")
    return path


def main():
    for asset in TEXTURES + MODELS:
        folder = os.path.join(ASSETS, asset)
        done = os.path.join(folder, "done")
        if os.path.exists(done):
            continue
        print("fetching", asset, flush=True)
        files = json.loads(get(f"https://api.polyhaven.com/files/{asset}"))
        if asset in MODELS:
            entry = files["gltf"]["1k"]["gltf"]
            save(entry["url"], os.path.join(folder, "model.gltf"))
            for name, extra in entry.get("include", {}).items():
                save(extra["url"], safe(folder, name))
        else:
            for keys, name in ((("Diffuse", "col_1", "col1"), "diffuse.jpg"), (("nor_gl",), "normal.jpg")):
                key = next((k for k in keys if k in files), None)
                if not key:
                    sys.exit(f"{asset}: no {keys[0]} map")
                save(files[key]["1k"]["jpg"]["url"], os.path.join(folder, name))
        open(done, "w").close()
    print("assets ready in", ASSETS)


if __name__ == "__main__":
    main()

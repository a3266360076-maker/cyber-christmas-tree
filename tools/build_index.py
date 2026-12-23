#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build web/index.html: inject src/_photos.json into src/_tpl.html.

Usage:
    python tools/build_index.py            # uses src/_photos.json
    (first run tools/make_demo_photos.py to (re)generate demo photos)
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
TPL = os.path.join(ROOT, "src", "_tpl.html")
PHOTOS = os.path.join(ROOT, "src", "_photos.json")
OUT = os.path.join(ROOT, "index.html")

MARK = "__PHOTOS_JSON__"


def main():
    with open(TPL, "r", encoding="utf-8") as f:
        tpl = f.read()
    with open(PHOTOS, "r", encoding="utf-8") as f:
        photos = f.read().strip()
    if MARK not in tpl:
        raise SystemExit("placeholder %s not found in template" % MARK)
    out = tpl.replace(MARK, photos)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(out)
    print("built %s  (%d bytes, %d embedded photos)"
          % (OUT, len(out), len(__import__("json").loads(photos))))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Save the recursive file listing of the RoboCup 2D log archive, one text file per year.

Only directory listings are fetched, never the logs themselves.
Usage: crawl_listings.py            (all years found, skips years already saved)
"""
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request

HOST = "https://archive.robocup.info"
# name -> root listing; "todo" is the archive's unsorted tree, which holds 1996-2003.
ROOTS = {
    "main": "/Soccer/Simulation/2D/logs/RoboCup/",
    "todo": "/TODO/Soccer/Simulation/2D/logs/RoboCup/",
    "todo-misc": "/TODO/Soccer/Simulation/2D/misc/",
}
OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "listings"
HREF = re.compile(r'<a href="(/[^"]+)"')


def links(path):
    req = urllib.request.Request(HOST + urllib.parse.quote(path), headers={"User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            html = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
            break
        except OSError as err:
            if attempt == 2:
                raise
            print(f"  retry {path}: {err}", file=sys.stderr)
            time.sleep(3)
    time.sleep(0.2)  # be polite to the archive
    found = (urllib.parse.unquote(h) for h in HREF.findall(html))
    # children only: h5ai also links the parent and its own assets
    return sorted({h for h in found if h.startswith(path) and h != path})


def walk(path):
    for child in links(path):
        if child.endswith("/"):
            yield from walk(child)
        else:
            yield child


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, root in ROOTS.items():
        for sub in links(root):
            if not sub.endswith("/"):
                continue
            out = OUT / f"{name}-{sub.rstrip('/').rsplit('/', 1)[1]}.txt"
            if out.exists():
                continue
            files = list(walk(sub))
            out.write_text("".join(f + "\n" for f in files))
            print(f"{out.name}: {len(files)} files", flush=True)


if __name__ == "__main__":
    main()

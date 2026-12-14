"""Capture an overlapping MapLibre walkthrough planned from every overlay edge."""
import argparse
import asyncio
import json
import math
from pathlib import Path

from playwright.async_api import async_playwright

VIEW = {"width": 1280, "height": 800}
STEP_X, STEP_Y = 500, 510
RADIUS = 256 / math.pi


def project(point, zoom):
    lon, lat = point
    scale = RADIUS * 2 ** zoom
    return ((math.radians(lon) + math.pi) * scale,
            (math.pi - math.asinh(math.tan(math.radians(lat)))) * scale)


def unproject(x, y, zoom):
    scale = RADIUS * 2 ** zoom
    return math.degrees(x / scale - math.pi), math.degrees(math.atan(math.sinh(math.pi - y / scale)))


def plan(features, zoom, selected=None):
    tiles = {}
    for i, feature in enumerate(features):
        if selected is not None and i not in selected:
            continue
        coords = feature["geometry"]["coordinates"]
        for start, end in zip(coords, coords[1:]):
            x, y = project(start, zoom)
            ex, ey = project(end, zoom)
            steps = max(1, math.ceil(math.hypot(ex - x, ey - y) / 95))
            for step in range(steps + 1):
                t = step / steps
                key = math.floor((x + t * (ex - x)) / STEP_X), math.floor((y + t * (ey - y)) / STEP_Y)
                tiles.setdefault(key, set()).add(i)
    return tiles


async def capture(args):
    data = json.loads(args.overlay.read_bytes())
    for i, feature in enumerate(data["features"]):
        feature["properties"]["audit_feature"] = i
    args.destination.mkdir(parents=True, exist_ok=True)
    jobs = []
    for zoom in args.zoom:
        for key, ids in sorted(plan(data["features"], zoom, set(args.feature) if args.feature else None).items()):
            jobs.append((zoom, key, ids))
    print(f"Planned {len(jobs)} captures", flush=True)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
        work = asyncio.Queue()
        for job in jobs:
            work.put_nowait(job)
        results = []

        async def worker():
            page = await browser.new_page(viewport=VIEW)
            async def app(route):
                response = await route.fetch()
                js = (await response.text()).replace("map.addControl(new maplibregl.NavigationControl",
                    "window.auditMap = map; map.addControl(new maplibregl.NavigationControl")
                await route.fulfill(body=js, content_type="application/javascript")

            await page.route("**/app.js?*", app)
            await page.route("**/service-corridors.geojson", lambda route: route.fulfill(json=data))
            if not args.basemap:
                style = {"version": 8, "sources": {},
                         "layers": [{"id": "canvas", "type": "background",
                                     "paint": {"background-color": "#f1ede6"}}]}
                await page.route("**/styles/*", lambda route: route.fulfill(json=style))
            await page.goto(args.url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_function("window.auditMap?.getLayer('lines-color')", timeout=45000)
            await page.evaluate("() => {state.lines = new Set(catalog.map(entry => entry.code)); applyMap(); map.setPadding({left:0});}")
            while not work.empty():
                zoom, (x, y), planned = work.get_nowait()
                center = unproject((x + 0.5) * STEP_X, (y + 0.5) * STEP_Y, zoom)
                await page.evaluate("""([center, zoom]) => {
                    auditMap.jumpTo({center, zoom});
                }""", [center, zoom])
                await page.wait_for_function("auditMap.loaded() && auditMap.areTilesLoaded()", timeout=45000)
                ids = await page.evaluate("""() => [...new Set(
                    auditMap.queryRenderedFeatures({layers: ["lines-color","lines-dash"]})
                    .map(f => f.properties.audit_feature).filter(i => i !== undefined))]""")
                filename = f"z{zoom}-{x}-{y}.jpg"
                await page.locator(".maplibregl-canvas").screenshot(path=args.destination / filename, type="jpeg", quality=78)
                results.append({"image": filename, "center": center, "zoom": zoom,
                                "planned": sorted(planned), "visible": sorted(ids)})
                if len(results) % 25 == 0:
                    print(f"Captured {len(results)}/{len(jobs)}", flush=True)
            await page.close()

        await asyncio.gather(*(worker() for _ in range(args.workers)))
        await browser.close()
    (args.destination / "index.json").write_text(json.dumps(sorted(results, key=lambda r: r["image"])), encoding="utf-8")
    for zoom in args.zoom:
        entries = [r for r in results if r["zoom"] == zoom]
        visible = set().union(*(set(r["visible"]) for r in entries))
        print(f"Zoom {zoom}: {len(entries)} captures, {len(visible)}/{len(data['features'])} features returned by MapLibre", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("overlay", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--zoom", type=int, action="append", required=True)
    parser.add_argument("--feature", type=int, action="append")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--basemap", action="store_true")
    parser.add_argument("--url", default="http://127.0.0.1:18787/")
    asyncio.run(capture(parser.parse_args()))

"""Capture and measure rendered stroke centres on fixed cross sections."""
import argparse
import asyncio
import io
import json
import math
from pathlib import Path
import subprocess
from statistics import median

from PIL import Image
from playwright.async_api import async_playwright

COLORS = {"T1": "#F99D1C", "BMT": "#F6A81B", "T2": "#0098CD", "T3": "#F36F21"}
SECTIONS = ((151.087, -33.86699615), (151.089, -33.86812561), (151.091, -33.869094))


def measure(im, center, normal):
    hits = {line: [] for line in COLORS}
    rgb = {line: bytes.fromhex(color[1:]) for line, color in COLORS.items()}
    for i in range(-440, 441):
        t = i / 2
        x, y = [round(a + t * b) for a, b in zip(center, normal)]
        if not (0 <= x < im.width and 0 <= y < im.height):
            continue
        pix = im.getpixel((x, y))
        line = min(rgb, key=lambda k: math.dist(pix[:3], rgb[k]))
        if math.dist(pix[:3], rgb[line]) < 24:
            hits[line].append(t)
    centres = {line: median(values) for line, values in hits.items() if values}
    def separation(a, b):
        return abs(centres[a] - centres[b]) if a in centres and b in centres else None
    return centres, separation("T1", "BMT"), separation("T2", "T3")


async def run(args):
    args.output.mkdir(parents=True, exist_ok=True)
    report = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
        page = await browser.new_page(viewport={"width": 1250, "height": 820})
        async def app(route):
            if args.ref:
                js = subprocess.check_output(["git", "show", f"{args.ref}:public/app.js"], encoding="utf-8")
            else:
                js = await (await route.fetch()).text()
            js = js.replace("map.addControl(new maplibregl.NavigationControl",
                "window.auditMap = map; map.addControl(new maplibregl.NavigationControl")
            await route.fulfill(body=js, content_type="application/javascript")
        await page.route("**/app.js?*", app)
        if args.ref:
            data = subprocess.check_output(["git", "show", f"{args.ref}:public/service-corridors.geojson"])
            await page.route("**/service-corridors.geojson", lambda r: r.fulfill(body=data))
        if args.neutral:
            neutral = {"version": 8, "sources": {}, "layers": [
                {"id": "background", "type": "background", "paint": {"background-color": "#f1ede6"}}
            ]}
            await page.route("**/styles/*", lambda route: route.fulfill(json=neutral))
        await page.goto(args.url, wait_until="domcontentloaded")
        await page.wait_for_function("window.auditMap?.getLayer('lines-color')", timeout=45000)
        for zoom in (15, 16, 17, 18):
            for i, center in enumerate(SECTIONS):
                if args.section is not None and i+1 != args.section:
                    continue
                await page.evaluate("([center, zoom]) => auditMap.jumpTo({center, zoom})", [center, zoom])
                await page.wait_for_function("auditMap.loaded() && auditMap.areTilesLoaded()", timeout=35000)
                coords = await page.evaluate("""center => {
                    const p = auditMap.project(center);
                    const q = auditMap.project([center[0]+0.0001, center[1]-0.000057]);
                    const box = auditMap.getCanvas().getBoundingClientRect();
                    const len = Math.hypot(q.x-p.x,q.y-p.y);
                    return [[p.x+box.left,p.y+box.top],[-(q.y-p.y)/len,(q.x-p.x)/len]];
                }""", center)
                png = await page.screenshot(path=args.output / f"zoom-{zoom}-section-{i+1}.png")
                centres, gold, local = measure(Image.open(io.BytesIO(png)), *coords)
                report.append({"zoom": zoom, "section": i+1, "center": center, "centres": centres,
                               "T1-BMT_px": gold, "T2-T3_px": local})
        await browser.close()
    (args.output/"measurements.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--ref")
    parser.add_argument("--neutral", action="store_true")
    parser.add_argument("--section", choices=(1, 2, 3), type=int)
    parser.add_argument("--url", default="http://127.0.0.1:18787/")
    asyncio.run(run(parser.parse_args()))

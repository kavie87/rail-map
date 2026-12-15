import argparse
import asyncio
import subprocess
from pathlib import Path
from playwright.async_api import async_playwright

LOCATIONS = {
    "stanmore": (151.1642, -33.8943),
    "newtown-red-fork": (151.189248, -33.895501),
    "hornsby-red-fork": (151.0987, -33.7019),
    "regents-park-freight": (151.0221, -33.8886),
    "redfern-reversal": (151.198713, -33.891758),
    "light-rail-reversal": (151.205308, -33.879699),
    "granville-south": (151.007147, -33.825184),
    "burwood": (151.1038, -33.8771), "homebush": (151.0862, -33.8678),
    "flemington": (151.0695, -33.8641), "strathfield": (151.0935, -33.8717),
    "seven-hills": (150.9359, -33.7758), "blacktown": (150.9083, -33.7686),
    "emu-plains": (150.6728, -33.7460), "bathurst": (149.5827, -33.4266),
    "campbelltown": (150.81355, -34.0643), "granville-harris-park": (151.0099, -33.8314),
    "homebush-west": (151.059, -33.862), "church-street": (151.0052, -33.81765),
    "town-hall": (151.207, -33.873),
    "arncliffe": (151.1478, -33.9362), "wolli-creek": (151.1524, -33.9305),
    "hurstville": (151.1015, -33.9678), "airport": (151.1662, -33.9341),
    "richmond": (150.75321, -33.59911), "clarendon": (150.7914, -33.6098),
    "windsor": (150.814, -33.613), "glenfield": (150.8934, -33.9722),
    "leppington": (150.8081, -33.9544), "ingleburn": (150.8644, -33.9975),
    "macarthur": (150.7967, -34.072), "olympic-park": (151.0701, -33.8476),
    "milsons-point": (151.2127, -33.8490), "harbour-bridge": (151.2105, -33.852),
    "central": (151.2058, -33.8853), "redfern": (151.199, -33.8916),
    "sydenham": (151.1658, -33.915), "cronulla": (151.15154, -34.05625),
    "metro-epping": (151.081, -33.772), "light-rail-randwick": (151.2407, -33.9176),
}

HIGH_ZOOM = {"flemington", "strathfield", "blacktown", "cronulla", "campbelltown", "macarthur", "granville-harris-park",
             "homebush-west", "church-street", "town-hall", "olympic-park", "stanmore", "regents-park-freight"}


async def verify_slot_ramp(page):
    result = await page.evaluate("""() => {
        const end = [151, -34];
        const make = (points, slot, route_ids = []) => ({
            properties: {line: "T1", color: "#F99D1C", slot, route_ids},
            geometry: {type: "LineString", coordinates: points}
        });
        const a = make([[150.998, -34], end], 0);
        const b = make([end, [151.002, -34]], 1);
        const ramps = smoothServiceJoins([a, b]);
        const joins = ramps.filter(f => f.geometry.coordinates[0] === end ||
            f.geometry.coordinates[f.geometry.coordinates.length - 1] === end);
        const crossing = make([end, [151, -33.998]], 1);
        const trunk = make(a.geometry.coordinates, 0.5, ["trunk", "branch"]);
        const onward = make(b.geometry.coordinates, 0.5, ["trunk"]);
        const branch = make([end, [151.002, -33.9998]], 0, ["branch"]);
        const fork = smoothServiceJoins([trunk, onward, branch]);
        const join = fork.find(f => f.geometry.coordinates[0] === end && f.properties.route_ids[0] === "branch");
        return [joins.map(f => f.properties.slot), smoothServiceJoins([a, crossing]).length,
            fork.includes(trunk) && fork.includes(onward), join.properties.slot];
    }""")
    if result != [[0.5, 0.5], 2, True, 0.5]:
        raise AssertionError(f"Unexpected lane transition: {result}")
    print("Verified a shared endpoint uses the same lane slot on both sides.", flush=True)


async def verify_gold_filter(page):
    await page.evaluate("auditMap.jumpTo({center: [151.089, -33.86812561], zoom: 17})")
    await page.wait_for_function("auditMap.loaded() && auditMap.areTilesLoaded()")
    await page.evaluate("""() => {
        if (!["T1", "BMT"].every(code => catalog.some(entry => entry.code === code))) {
            throw new Error("T1 and BMT must keep separate legend entries");
        }
    }""")
    for selected in (["T1"], ["BMT"], ["T1", "BMT"], []):
        await page.evaluate("selected => { state.lines = new Set(selected); applyMap(); }", selected)
        await page.wait_for_function("""selected => {
            const shared = auditMap.queryRenderedFeatures({layers: ["lines-color"]})
                .filter(feature => feature.properties.shared_gold);
            return Boolean(shared.length) === Boolean(selected.length);
        }""", arg=selected, timeout=15000)
        colour = await page.evaluate("auditMap.getPaintProperty('lines-color', 'line-color')")
        if selected and colour[2] != "#F99D1C":
            raise AssertionError(f"Shared gold changed under selection {selected}: {colour}")
    print("Verified shared gold under T1 and BMT filters and separate legend entries.", flush=True)


async def verify_shared_filter(page):
    await page.evaluate("auditMap.jumpTo({center: [151.1478, -33.9362], zoom: 16})")
    await page.wait_for_function("auditMap.loaded() && auditMap.areTilesLoaded()")
    for selected in (["T4"], ["SCO"], ["T4", "SCO"], []):
        await page.evaluate("selected => { state.lines = new Set(selected); applyMap(); }", selected)
        await page.wait_for_function("""selected => {
            const rendered = auditMap.queryRenderedFeatures({layers: ["lines-color"]});
            const membership = [...new Set(rendered.map(feature => feature.properties.routes))];
            return selected.length ? membership.length === 1 && membership[0] === "T4,SCO" : !membership.length;
        }""", arg=selected, timeout=10000)
    await page.evaluate("setBasemap('dark')")
    await page.wait_for_function("""auditMap.getLayer('lines-color') && auditMap.loaded() &&
        auditMap.getSource('trains') && state.basemap === 'dark'""", timeout=30000)
    print("Verified T4/SCO selection and dark basemap reload.", flush=True)


async def route_local_files(page, url):
    public = Path(__file__).resolve().parents[1] / "public"

    async def static(route):
        path = route.request.url.removeprefix(url).split("?", 1)[0] or "index.html"
        file = public.parent / "data/lines.geojson" if path == "lines.geojson" else public / path
        if file.is_file():
            await route.fulfill(path=file)
        else:
            await route.fulfill(status=404, json={})

    await page.route(f"{url}**", static)


async def run(phase, destination, url, baseline, sites, neutral=False):
    destination.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
        page = await browser.new_page(viewport={"width": 1200, "height": 850})
        warnings = set()
        page.on("console", lambda message: warnings.add(message.text) if message.type in {"error", "warning"} else None)
        page.on("pageerror", lambda error: warnings.add(str(error)))

        async def instrument(route):
            if phase == "before":
                js = subprocess.check_output(
                    ["git", "show", f"{baseline}:public/app.js"], encoding="utf-8"
                )
            elif neutral:
                js = (Path(__file__).resolve().parents[1] / "public/app.js").read_text(encoding="utf-8")
            else:
                response = await route.fetch()
                js = await response.text()
            js = js.replace('map.addControl(new maplibregl.NavigationControl',
                            'window.auditMap = map;\n  map.addControl(new maplibregl.NavigationControl')
            await route.fulfill(body=js, content_type="application/javascript")

        if neutral:
            await route_local_files(page, url)
        await page.route("**/app.js?*", instrument)
        if phase == "before" and baseline != "c38e1466fd3ba757ff5cbb946d64a2bd5c603b6e":
            data = subprocess.check_output(["git", "show", f"{baseline}:public/service-corridors.geojson"])
            await page.route("**/service-corridors.geojson", lambda route: route.fulfill(
                body=data, content_type="application/geo+json"))
        if neutral:
            style = {"version": 8, "sources": {}, "layers": [
                {"id": "canvas", "type": "background", "paint": {"background-color": "#f1ede6"}}
            ]}
            await page.route("**/styles/*", lambda route: route.fulfill(json=style))
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_function("window.auditMap?.getLayer('lines-color')", timeout=45000)
        print(await page.evaluate("""() => {
            const layers = auditMap.getStyle().layers;
            const overlay = layers.findIndex(layer => layer.id === "lines-color");
            return {
                railwayAboveStreetGeometry: layers.every((layer, index) =>
                    !/(bridge|building)/.test(layer.id) || layer.type === "symbol" || index < overlay),
                railwayAboveLineLabels: layers.every((layer, index) =>
                    !["line", "line-center"].includes(layer.layout?.["symbol-placement"]) || index < overlay),
                buildingHeight: auditMap.getLayer("building-3d")
                    ? auditMap.getPaintProperty("building-3d", "fill-extrusion-height") : null,
            };
        }"""), flush=True)
        for name in sites:
            lon, lat = LOCATIONS[name]
            zoom_levels = (15, 16, 17, 18) if name in {"burwood", "homebush", "granville-south", "redfern-reversal", "light-rail-reversal"} else ((13, 16, 18) if name in HIGH_ZOOM else (13, 16))
            for zoom in zoom_levels:
                await page.evaluate("""([lon, lat, zoom]) => {
                    window.auditMap.jumpTo({center: [lon, lat], zoom});
                }""", [lon, lat, zoom])
                await page.wait_for_function("auditMap.loaded() && auditMap.areTilesLoaded()", timeout=20000)
                result = await page.evaluate("""() => {
                    const map = auditMap;
                    const features = map.queryRenderedFeatures({layers: ['lines-color', 'lines-dash']});
                    return [...new Set(features.map(f => f.properties.routes || f.properties.line))].sort();
                }""")
                if not result:
                    print(f"No rendered rail features at {name} zoom {zoom}", flush=True)
                await page.screenshot(path=str(destination / f"{name}-z{zoom}.png"))
                print(name, zoom, result, flush=True)
        if phase == "after":
            await verify_gold_filter(page)
            await verify_slot_ramp(page)
            if "stanmore" in sites:
                await page.evaluate("auditMap.jumpTo({center: [151.1642, -33.8943], zoom: 18})")
                for selection in (["T9"], ["CCN"], ["T9", "CCN"], []):
                    await page.evaluate("selected => {state.lines = new Set(selected); applyMap();}", selection)
                    await page.wait_for_function("""enabled => {
                        const box = auditMap.getCanvas();
                        const center = [box.clientWidth / 2, box.clientHeight / 2];
                        const strokes = auditMap.queryRenderedFeatures(
                          [[center[0] - 20, center[1] - 20], [center[0] + 20, center[1] + 20]],
                          {layers: ["lines-color"]}
                        );
                        return enabled ? strokes.length > 0 && strokes.every(f => f.properties.routes === "T9,CCN")
                          : strokes.length === 0;
                    }""", arg=bool(selection), timeout=10000)
                print("Verified the Stanmore stroke under either filter, both filters, and neither filter.", flush=True)
            badge = await page.evaluate("""() => {
                state.hasKey = true;
                state.vehicles = Array.from({length: 354}, () => ({}));
                setStatus();
                return [$("status").textContent, $("status").classList.contains("live")];
            }""")
            assert badge == ["Live 354", True], badge
            print("Verified live badge formatting with a simulated count.", flush=True)
            if not neutral:
                await verify_shared_filter(page)
        print("Browser warnings:", *sorted(warnings), sep="\n", flush=True)
        await browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["before", "after"])
    parser.add_argument("destination", type=Path)
    parser.add_argument("--baseline", default="c38e1466fd3ba757ff5cbb946d64a2bd5c603b6e")
    parser.add_argument("--url", default="http://127.0.0.1:18787/")
    parser.add_argument("--site", choices=LOCATIONS, action="append")
    parser.add_argument("--neutral", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.phase, args.destination, args.url, args.baseline, args.site or LOCATIONS, args.neutral))

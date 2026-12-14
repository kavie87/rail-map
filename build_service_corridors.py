"""Conservative first-stage service overlay; preserves every input alignment."""
import argparse
import json
from collections import defaultdict


def build(data):
    groups = defaultdict(list)
    for f in data['features']:
        p = f['properties']
        coords = tuple(map(tuple, f['geometry']['coordinates']))
        key = (min(coords, coords[::-1]), p['color'].upper(), p.get('cover', ''), p.get('dash', 0), p.get('group', ''))
        groups[key].append(f)
    output = []
    for (coords, color, cover, dash, group), fs in groups.items():
        p = dict(fs[0]['properties'])
        p['service_ids'] = sorted({f['properties']['line'] for f in fs})
        p['color'] = color
        # Preserve the chosen feature's orientation and offset; reversing a
        # line would also reverse the physical meaning of its offset.
        output.append({'type': 'Feature', 'properties': p, 'geometry': fs[0]['geometry']})
    return {'type': 'FeatureCollection', 'features': output}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input')
    parser.add_argument('output')
    args = parser.parse_args()
    with open(args.input) as f:
        data = json.load(f)
    result = build(data)
    with open(args.output, 'w') as f:
        json.dump(result, f, separators=(',', ':'))
    print(f"{len(data['features'])} -> {len(result['features'])} features")

"""Convert a downloaded OSM PBF extract to the city importer's Overpass JSON format."""
import argparse
import json
import math
from pathlib import Path
from prepare_city_data import BOUNDS, parse_osm, atomic_json


def collect(path, osmium):
    class Collector(osmium.SimpleHandler):
        def __init__(self):
            super().__init__()
            self.elements = {}

        def add(self, obj, kind, oid, locations):
            if obj.tags.get('amenity') not in ('parking', 'fuel'):
                return
            points = [(p.lat, p.lon) for p in locations if p.valid()]
            if not points:
                return
            lat = (min(p[0] for p in points) + max(p[0] for p in points)) / 2
            lon = (min(p[1] for p in points) + max(p[1] for p in points)) / 2
            if not math.isfinite(lat) or not math.isfinite(lon):
                return
            item = {'type': kind, 'id': int(oid), 'tags': dict(obj.tags)}
            if kind == 'node':
                item.update(lat=lat, lon=lon)
            else:
                item['center'] = {'lat': lat, 'lon': lon}
            self.elements[(kind, int(oid))] = item

        def node(self, n):
            self.add(n, 'node', n.id, [n.location])

        def way(self, w):
            self.add(w, 'way', w.id, (n.location for n in w.nodes))

        def area(self, a):
            if not a.from_way():
                self.add(a, 'relation', a.orig_id(),
                         (n.location for ring in a.outer_rings() for n in ring))

    handler = Collector()
    handler.apply_file(str(path), locations=True, idx='flex_mem')
    return {'elements': list(handler.elements.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pbf', type=Path)
    parser.add_argument('--city', choices=BOUNDS, default='toronto')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not args.pbf.is_file():
        parser.error('PBF file not found; download the city extract first.')
    try:
        import osmium
    except ImportError:
        parser.error('Install osmium in the data virtual environment first.')
    print('Reading local map extract ...', flush=True)
    payload = collect(args.pbf, osmium)
    parking, gas = parse_osm(payload, [args.city])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(args.output, payload)
    print(f'Validated {len(parking)} parking facilities and {len(gas)} fuel stations within {args.city} bounds.')
    print(f'Converted map data: {args.output}')


if __name__ == '__main__':
    main()

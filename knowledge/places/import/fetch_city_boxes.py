"""Generate GCJ-02 bounding boxes for the eight expansion cities from Amap's district API."""
import json
import os
import sys
from tempfile import NamedTemporaryFile

import amap
import placelib

DISTRICT_PATH = '/v3/config/district'


def city_box(fetch, adcode):
    params = {'keywords': adcode, 'subdistrict': '0', 'extensions': 'all'}
    districts = amap._check(fetch(DISTRICT_PATH, params), DISTRICT_PATH).get('districts')
    if type(districts) is not list or len(districts) != 1 or type(districts[0]) is not dict:
        raise amap.AmapError(f'{adcode}: expected one administrative district')
    district = districts[0]
    outline = district.get('polyline')
    if district.get('adcode') != adcode or district.get('level') != 'city' or not isinstance(outline, str):
        raise amap.AmapError(f'{adcode}: missing the requested city outline')

    points = [amap._point(pair) for ring in outline.split('|') for pair in ring.split(';')]
    if any(p is None or not (-90 <= p[0] <= 90 and -180 <= p[1] <= 180) for p in points):
        raise amap.AmapError(f'{adcode}: malformed administrative outline')
    latitudes, longitudes = zip(*points)
    south, north = min(latitudes), max(latitudes)
    west, east = min(longitudes), max(longitudes)
    if south == north or west == east:
        raise amap.AmapError(f'{adcode}: empty administrative extent')
    return [south, north, west, east]


def main():
    key = os.environ.get('CJ_AMAP_WEB_KEY')
    if not key:
        print('Amap city boxes skipped: CJ_AMAP_WEB_KEY is unavailable', file=sys.stderr)
        return 2
    fetch = amap.make_fetch(key)
    try:
        boxes = {city: city_box(fetch, adcode) for city, adcode in placelib.NEW_CITY_ADCODES.items()}
    except amap.AmapError as error:
        print(f'FAIL: {amap.scrub(str(error), key)}', file=sys.stderr)
        return 1

    output = placelib.CITY_BOXES_PATH
    with NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent, delete=False) as handle:
        temporary = output.parent / os.path.basename(handle.name)
        try:
            handle.write(placelib.dumps(boxes))
            handle.close()
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)
    print(f'Wrote {len(boxes)} city boxes to {output.name}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

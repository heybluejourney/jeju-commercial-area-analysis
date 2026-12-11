"""sub1 지도 모양(frontend/js/sub1/jejuMap.js)을 행정동 경계 데이터에서 만든다.

입력: data/raw/sub1/HangJeongDong_ver20261001.geojson
      출처 vuski/admdongkor (https://github.com/vuski/admdongkor), CC BY 4.0. 화면에 출처를 표시한다.
      받는 법: https://raw.githubusercontent.com/vuski/admdongkor/master/ver20261001/HangJeongDong_ver20261001.geojson
출력: frontend/js/sub1/jejuMap.js (읍면동 43곳의 SVG 경로, 구역 중심점·이름표 위치)

처리
- 제주(sido 50) 43곳만 골라 공통 코드표(region.csv)의 행정동 코드와 맞는지 확인한다.
- 경도·위도를 평면으로 펼친다(위도 33.4도 기준 경도 축소). 지도 하나를 그리는 데는 충분히 정확하다.
- 선을 단순화(Douglas-Peucker, 0.5px)해 파일을 줄인다.
- 추자도는 본섬에서 약 45km 북쪽이라 왼쪽 위 작은 상자(인셋)에 같은 축척으로 그린다.
- 구역(app/models/sub1.py 의 ZONES)마다 중심점을 구하고, 이름표는 바다 쪽에 놓고 선으로 잇는다(LABELS).

실행: 저장소 루트에서 python backend/collectors/sub1/build_map.py
"""

import csv
import json
import math
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT_DIR / 'backend'))
from app.models.sub1 import ZONES  # noqa: E402  구역 정의는 백엔드 한 곳에만 둔다

GEOJSON_PATH = ROOT_DIR / 'data' / 'raw' / 'sub1' / 'HangJeongDong_ver20261001.geojson'
REGION_PATH = ROOT_DIR / 'backend' / 'collectors' / 'common' / 'region.csv'
OUT_PATH = ROOT_DIR / 'frontend' / 'js' / 'sub1' / 'jejuMap.js'
SOURCE = '행정동 경계: vuski/admdongkor ver20261001 (CC BY 4.0)'

WIDTH, HEIGHT = 760, 560          # viewBox
ISLAND_WIDTH = 600                # 본섬(우도 포함) 가로 폭(px)
TOP, LEFT = 108, 80               # 본섬 왼쪽 위 위치
INSET = {'x': 8, 'y': 8, 'w': 104, 'h': 96}   # 추자도 상자
NORTH_LAT = 33.8                  # 이보다 북쪽 = 추자도
COS = math.cos(math.radians(33.4))
TOLERANCE = 0.5
HALLASAN = (126.5332, 33.3617)    # 한라산 백록담 (위치 표시용, 데이터 아님)

# 구역 이름표 위치(viewBox 좌표). 해안 구역은 바다 쪽, 중산간은 산 쪽, 부속 섬은 우도 옆.
LABELS = {
    '북서부 해안': (176, 76),
    '제주 시내': (306, 40),
    '제주 중산간': (446, 40),
    '북동부 해안': (604, 76),
    '부속 섬': (700, 214),
    '남동부 해안': (636, 456),
    '서귀포 시내': (404, 512),
    '남서부 해안': (88, 470),
}


def simplify(points, tol):
    """Douglas-Peucker. points: [(x, y), ...] 닫힌 고리도 그대로 넣는다."""
    if len(points) < 4:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = points[a]
        bx, by = points[b]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy) or 1e-9
        best, index = 0.0, None
        for k in range(a + 1, b):
            px, py = points[k]
            dist = abs(dy * (px - ax) - dx * (py - ay)) / norm if (dx or dy) else math.hypot(px - ax, py - ay)
            if dist > best:
                best, index = dist, k
        if index is not None and best > tol:
            keep[index] = True
            stack += [(a, index), (index, b)]
    return [p for p, k in zip(points, keep) if k]


def ring_area_centroid(points):
    area = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        cross = x1 * y2 - x2 * y1
        area += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    area /= 2
    if abs(area) < 1e-9:
        return 0.0, points[0]
    return abs(area), (cx / (6 * area), cy / (6 * area))


def main():
    with REGION_PATH.open(encoding='utf-8-sig', newline='') as f:
        regions = {row['adm_dong_code']: row['emd_name'] for row in csv.DictReader(f)}
    geo = json.loads(GEOJSON_PATH.read_text(encoding='utf-8'))
    features = [f for f in geo['features'] if f['properties']['sido'] == '50']
    codes = {f['properties']['adm_cd2'] for f in features}
    if codes != set(regions):
        raise SystemExit(f'경계 데이터와 공통 코드표가 다릅니다: 없음 {set(regions) - codes}, 남음 {codes - set(regions)}')

    # 본섬 범위(추자도 제외)로 축척을 정한다
    main_pts = [c for f in features for poly in f['geometry']['coordinates'] for ring in poly for c in ring if c[1] < NORTH_LAT]
    min_lon = min(c[0] for c in main_pts)
    max_lon = max(c[0] for c in main_pts)
    max_lat = max(c[1] for c in main_pts)
    scale = ISLAND_WIDTH / ((max_lon - min_lon) * COS)

    north_pts = [c for f in features for poly in f['geometry']['coordinates'] for ring in poly for c in ring if c[1] >= NORTH_LAT]
    n_min_lon, n_max_lon = min(c[0] for c in north_pts), max(c[0] for c in north_pts)
    n_min_lat, n_max_lat = min(c[1] for c in north_pts), max(c[1] for c in north_pts)
    n_w, n_h = (n_max_lon - n_min_lon) * COS * scale, (n_max_lat - n_min_lat) * scale
    n_left = INSET['x'] + (INSET['w'] - n_w) / 2
    n_top = INSET['y'] + 14 + (INSET['h'] - 14 - n_h) / 2

    def project(lon, lat):
        if lat >= NORTH_LAT:
            return n_left + (lon - n_min_lon) * COS * scale, n_top + (n_max_lat - lat) * scale
        return LEFT + (lon - min_lon) * COS * scale, TOP + (max_lat - lat) * scale

    dongs, centroids = {}, {}
    total_points = 0
    for feature in features:
        name = regions[feature['properties']['adm_cd2']]
        parts, weighted = [], []
        for poly in feature['geometry']['coordinates']:
            for ring_index, ring in enumerate(poly):
                pts = simplify([project(lon, lat) for lon, lat in ring], TOLERANCE)
                if len(pts) < 4:
                    continue
                total_points += len(pts)
                parts.append('M' + 'L'.join(f'{x:.1f},{y:.1f}' for x, y in pts[:-1]) + 'Z')
                if ring_index == 0 and pts[0][1] > INSET['y'] + INSET['h']:   # 인셋(추자도)은 중심점 계산에서 뺀다
                    weighted.append(ring_area_centroid(pts[:-1]))
        dongs[name] = ''.join(parts)
        if weighted:
            area = sum(a for a, _ in weighted)
            centroids[name] = (sum(a * c[0] for a, c in weighted), sum(a * c[1] for a, c in weighted), area)

    zones = {}
    for zone_name, kind, members in ZONES:
        present = [centroids[m] for m in members if m in centroids]
        area = sum(a for _, _, a in present)
        anchor = (sum(x for x, _, _ in present) / area, sum(y for _, y, _ in present) / area)
        if zone_name == '부속 섬':
            anchor = (centroids['우도면'][0] / centroids['우도면'][2], centroids['우도면'][1] / centroids['우도면'][2])
        zones[zone_name] = {'kind': kind, 'anchor': [round(anchor[0], 1), round(anchor[1], 1)], 'label': list(LABELS[zone_name])}

    data = {
        'source': SOURCE,
        'viewBox': [WIDTH, HEIGHT],
        'inset': {**INSET, 'label': '추자도'},
        'hallasan': [round(v, 1) for v in project(*HALLASAN)],
        'dongs': dongs,
        'zones': zones,
    }
    OUT_PATH.write_text(
        '// sub1 지도 모양. backend/collectors/sub1/build_map.py 가 만든 파일이다. 직접 고치지 말 것.\n'
        f'// {SOURCE}\n'
        f'export const JEJU_MAP = {json.dumps(data, ensure_ascii=False, separators=(",", ":"))};\n',
        encoding='utf-8',
    )
    print(f'읍면동 {len(dongs)}곳 · 점 {total_points:,}개 · {OUT_PATH.stat().st_size:,}바이트')
    for name, zone in zones.items():
        print(f'  {name}: 중심 {zone["anchor"]} 이름표 {zone["label"]}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()

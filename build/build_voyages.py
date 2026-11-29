#!/usr/bin/env python3
"""Build data/voyages.js from the source records.

    python3 build/build_voyages.py

Inputs (the only files anyone should edit by hand):
  transcriptions/engagements.csv  William's engagements, copied from his CRS10 cards
  transcriptions/cards.csv        one row per Lloyd's Voyage Record Card image
  transcriptions/IMG_*.csv        the dated entries transcribed from each card
  data/ports.csv                  port names, abbreviations and coordinates
  data/vessels.csv                ship facts and photos
  data/corrections.csv            documented fixes to obvious slips in the register
  data/notes.csv                  short background notes, each with its basis

Every point on the map is given an evidence level:
  card      the ship's own voyage card records it in port on that date
  register  only the CRS10 register names the place (where he joined or left)
  inferred  nothing records a port in this window; this is the ship's last
            port on its card before he joined (only used within 45 days)

The lines between ports are always modelled with searoute (a shipping-lane
network). They show a plausible sea path, not the track the ship sailed.

Needs: pip install searoute
"""
import csv, glob, json, os, re, sys
from datetime import date, timedelta

import searoute

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
RAW = 'https://raw.githubusercontent.com/pushpingeo/rushton/refs/heads/main/'

CARRY_FORWARD_DAYS = 45
ROUTE_TYPES = {'arrival', 'sailing', 'transit', 'engaged', 'discharged'}


def read(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def parse_date(s):
    s = (s or '').strip()
    m = re.fullmatch(r'(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})', s)
    if not m:
        return None
    d, mo, y = int(m[1]), int(m[2]), int(m[3])
    if y < 100:
        y += 1900
    return date(y, mo, d)


def fmt(d):
    return f'{d.day} {d:%b %Y}' if d else None


def slug(s):
    return re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-')


def ship_key(name):
    """'City of Chester (Motor) (Br)' -> 'city of chester'."""
    return re.sub(r'\s*\(.*?\)', '', name or '').strip().lower()


# ── Ports ────────────────────────────────────────────────────────────────
ports = {}          # port_id -> {name, lon, lat}
lookup = {}         # lower-case code / name / alias -> port_id
for r in read(P('data', 'ports.csv')):
    pid = r['port_id']
    if r['lon'] and r['lat'] and pid not in ports:
        ports[pid] = {'name': r['name'], 'lon': float(r['lon']), 'lat': float(r['lat'])}
    keys = [r['code'], r['name']] + (r['aliases'] or '').split(';')
    for k in keys:
        k = k.strip().lower()
        if k:
            lookup.setdefault(k, pid)


def resolve_place(raw):
    """Register places are free text ('Liverpool', 'Unknown (Tilby)', '150').
    Only accept an exact match to a known port name, code or alias."""
    raw = (raw or '').strip()
    if not raw:
        return None
    inner = re.fullmatch(r'Unknown \((.+)\)', raw)
    cand = inner[1] if inner else raw
    pid = lookup.get(cand.lower())
    if pid and pid in ports:
        return pid, bool(inner)
    return None


# ── Cards ────────────────────────────────────────────────────────────────
cards = {r['image_filename']: r for r in read(P('transcriptions', 'cards.csv'))}
entries_by_ship = {}
for path in sorted(glob.glob(P('transcriptions', 'IMG_*.csv'))):
    img = os.path.basename(path).replace('.csv', '.jpeg')
    if img not in cards:
        continue
    for r in read(path):
        d = None
        try:
            d = date.fromisoformat(r['date'])
        except (ValueError, TypeError):
            pass
        e = {'img': img, 'seq': int(r['seq']) if r['seq'].isdigit() else None,
             'date': d, 'date_raw': r['date_raw'], 'type': r['type'],
             'port_id': r['port_id'], 'port_raw': r['port_raw'],
             'uncertain': 'uncertain' in (r['notes'] or '').lower(),
             'inferred': (r['port_inferred'] or '').upper() == 'TRUE', 'note': r['notes'] or ''}
        entries_by_ship.setdefault(ship_key(cards[img]['ship_name']), []).append(e)
for es in entries_by_ship.values():
    es.sort(key=lambda e: (e['date'] or date.max, e['img'], e['seq'] or 0))


# ── Optional highlight boxes: where each entry sits on its card photo ──
# data/card_boxes.csv: image,seq,x,y,w,h as fractions of the image (0-1).
boxes = {}
if os.path.exists(P('data', 'card_boxes.csv')):
    for b in read(P('data', 'card_boxes.csv')):
        boxes[(b['image'], int(b['seq']))] = [round(float(b[k]), 4) for k in ('x', 'y', 'w', 'h')]


# ── Register, corrections, vessels, notes ───────────────────────────────
register = read(P('transcriptions', 'engagements.csv'))
corrections = {}
for c in read(P('data', 'corrections.csv')):
    corrections.setdefault(int(c['register_row']), []).append(c)
vessels = {r['ship_no']: r for r in read(P('data', 'vessels.csv'))}
notes = {}
if os.path.exists(P('data', 'notes.csv')):
    for n in read(P('data', 'notes.csv')):
        notes.setdefault(n['voyage_id'], []).append({'text': n['text'], 'basis': n['basis']})


def route_legs(points):
    legs = []
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        A, B = [a['lon'], a['lat']], [b['lon'], b['lat']]
        if A == B:
            continue
        method, coords = 'searoute', None
        try:
            g = searoute.searoute(A, B)['geometry']['coordinates']
            if len(g) >= 2:
                coords = [A] + [[round(x, 4), round(y, 4)] for x, y in g] + [B]
        except Exception:
            pass
        if not coords:
            method, coords = 'straight', [A, B]
        # Keep longitudes continuous across the 180° meridian, otherwise a
        # Pacific crossing is drawn the long way round the world.
        for k in range(1, len(coords)):
            while coords[k][0] - coords[k - 1][0] > 180:
                coords[k] = [coords[k][0] - 360, coords[k][1]]
            while coords[k][0] - coords[k - 1][0] < -180:
                coords[k] = [coords[k][0] + 360, coords[k][1]]
        legs.append({'from': i, 'to': i + 1, 'method': method, 'coords': coords})
    return legs


def group_visits(entries):
    """Consecutive entries at the same port become one waypoint with several visits."""
    pts = []
    for e in entries:
        p = ports[e['port_id']]
        visit = {'type': e['type'], 'date': e['date'].isoformat(), 'date_raw': e['date_raw'],
                 'card': e['img'], 'seq': e['seq']}
        if e['uncertain']:
            visit['uncertain'] = True
        if pts and pts[-1]['port_id'] == e['port_id']:
            pts[-1]['visits'].append(visit)
        else:
            pts.append({'port': p['name'], 'port_id': e['port_id'], 'lon': p['lon'], 'lat': p['lat'],
                        'evidence': 'card', 'visits': [visit]})
    return pts


voyages, ids = [], {}
for row_no, r in enumerate(register, start=1):
    ship = r['Ship Name'].strip()
    fixes = []
    eng_raw, dis_raw = r['Engagement Date'], r['Discharge Date']
    for c in corrections.get(row_no, []):
        if c['field'] == 'engagement_date' and eng_raw.strip() == c['register_value']:
            eng_raw = c['corrected_value']
        elif c['field'] == 'discharge_date' and dis_raw.strip() == c['register_value']:
            dis_raw = c['corrected_value']
        else:
            sys.exit(f'correction for row {row_no} no longer matches the register: {c}')
        fixes.append({'field': c['field'], 'register_value': c['register_value'],
                      'corrected_value': c['corrected_value'], 'reason': c['reason']})
    eng, dis = parse_date(eng_raw), parse_date(dis_raw)

    # A discharge date equal to the next engagement date is a placeholder
    # written by whoever compiled the register, not a recorded discharge.
    nxt = parse_date(register[row_no]['Engagement Date']) if row_no < len(register) else None
    if not dis:
        dis_status = 'missing'
    elif nxt and dis == nxt:
        dis_status = 'placeholder'
    else:
        dis_status = 'recorded'

    year = (eng or dis).year
    base = f'{slug(ship)}-{year}'
    ids[base] = ids.get(base, 0) + 1
    vid = base if ids[base] == 1 else f'{base}-{ids[base]}'

    # Card entries William was aboard for.
    all_entries = entries_by_ship.get(ship_key(ship), [])
    in_window = [e for e in all_entries if eng and dis and e['date'] and eng <= e['date'] <= dis]
    routable = [e for e in in_window if e['type'] in ROUTE_TYPES and e['port_id'] in ports]
    unreadable = [e for e in in_window if e['type'] == 'unknown']

    points, basis = group_visits(routable), 'card'
    if not points:
        basis = 'register'
        for raw, role in ((r['Engagement Place'], 'joined'), (r['Discharge Place'], 'left')):
            res = resolve_place(raw)
            if not res:
                continue
            pid, guessed = res
            if points and points[-1]['port_id'] == pid:
                points[-1]['visits'].append({'type': role, 'register_text': raw.strip()})
                continue
            p = ports[pid]
            points.append({'port': p['name'], 'port_id': pid, 'lon': p['lon'], 'lat': p['lat'],
                           'evidence': 'register',
                           'visits': [{'type': role, 'register_text': raw.strip()}]})
    if not points and eng:
        before = [e for e in all_entries if e['date'] and e['port_id'] in ports and e['type'] in ROUTE_TYPES
                  and eng - timedelta(days=CARRY_FORWARD_DAYS) <= e['date'] < eng]
        if before:
            e, basis = before[-1], 'inferred'
            p = ports[e['port_id']]
            points.append({'port': p['name'], 'port_id': e['port_id'], 'lon': p['lon'], 'lat': p['lat'],
                           'evidence': 'inferred',
                           'visits': [{'type': e['type'], 'date': e['date'].isoformat(),
                                       'date_raw': e['date_raw'], 'card': e['img'], 'seq': e['seq']}]})
    if not points:
        basis = 'none'

    # Every transcribed line on the ship's cards while he was aboard, including
    # the ones that don't go on the map (unreadable entries, blue-ink notes,
    # sightings at sea), so the Data view can show exactly what was left out.
    # Undated lines are included when they sit between in-window lines on a card.
    span = {}
    for e in in_window:
        if e['seq'] is not None:
            lo, hi = span.get(e['img'], (e['seq'], e['seq']))
            span[e['img']] = (min(lo, e['seq']), max(hi, e['seq']))
    card_lines = []
    for e in all_entries:
        if e['img'] not in span or e['seq'] is None:
            continue
        lo, hi = span[e['img']]
        if not (lo <= e['seq'] <= hi):
            continue
        mapped = e['type'] in ROUTE_TYPES and e['port_id'] in ports
        line = {'card': e['img'], 'seq': e['seq'], 'date': e['date'].isoformat() if e['date'] else None,
                'date_raw': e['date_raw'], 'type': e['type'], 'port_raw': e['port_raw'],
                'port': ports[e['port_id']]['name'] if e['port_id'] in ports else '',
                'inferred_port': e['inferred'], 'note': e['note'], 'on_map': mapped and e in in_window}
        if (e['img'], e['seq']) in boxes:
            line['box'] = boxes[(e['img'], e['seq'])]
        card_lines.append(line)
    card_lines.sort(key=lambda l: (l['card'], l['seq']))

    imgs = sorted({e['img'] for e in in_window})
    if basis == 'inferred':
        imgs = sorted({v['card'] for p in points for v in p['visits']})
    vessel = vessels.get(r['Ship Number'].strip(), {})
    tons = vessel.get('tons', '')
    card_tons = [cards[i]['net_tonnage'] for i in imgs if cards[i].get('net_tonnage')]
    if card_tons and not tons:
        tons = f'{int(card_tons[0]):,} net tons (voyage card)'

    voyages.append({
        'id': vid,
        'register_row': row_no,
        'ship': ship,
        'ship_no': r['Ship Number'].strip(),
        'line': vessel.get('line', ''),
        'built': vessel.get('built', ''),
        'tons': tons,
        'vessel_img': RAW + vessel['image'] if vessel.get('image') else None,
        'rank': r['Rank'].strip(),
        'trade': {'F': 'Foreign-going', 'H': 'Home trade', 'HT': 'Home trade'}.get(r['F or H'].strip(), ''),
        'engagement_date': eng.isoformat() if eng else None,
        'engagement_place': r['Engagement Place'].strip(),
        'discharge_date': dis.isoformat() if dis else None,
        'discharge_place': r['Discharge Place'].strip(),
        'discharge_status': dis_status,
        'immigration_note': r['USA Immigration Notes'].strip(),
        'register_check': r['card_verification'].strip(),
        'register': {k: (r[k] or '').strip() for k in r if k},
        'corrections': fixes,
        'route_basis': basis,
        'card_images': [{'src': RAW + 'voyagecards/' + i, 'file': i,
                         'card': cards[i]['card_number'], 'side': cards[i]['card_side']} for i in imgs],
        'unreadable_entries': len(unreadable),
        'notes': notes.get(vid, []),
        'card_lines': card_lines,
        'waypoints': points,
        'legs': route_legs(points),
    })

meta = {
    'built': date.today().isoformat(),
    'voyages': len(voyages),
    'card_entries': sum(len(v) for v in entries_by_ship.values()),
}
header = ('// GENERATED by build/build_voyages.py, do not edit by hand.\n'
          '// Edit the CSVs in transcriptions/ and data/, then re-run the build.\n')
with open(P('data', 'voyages.js'), 'w', encoding='utf-8') as f:
    f.write(header)
    f.write('const VOYAGES_META = ' + json.dumps(meta) + ';\n')
    f.write('const VOYAGES = ' + json.dumps(voyages, ensure_ascii=False, separators=(',', ':')) + ';\n')

counts = {}
for v in voyages:
    counts[v['route_basis']] = counts.get(v['route_basis'], 0) + 1
print(f"{len(voyages)} voyages written to data/voyages.js; route basis: {counts}")

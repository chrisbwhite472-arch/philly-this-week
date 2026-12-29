#!/usr/bin/env python3
"""Merge a monthly calendar capture into data/events.json.

Usage (run from the repository root):
  python3 tools/update_events.py captured.json          merge a capture, then print the summary
  python3 tools/update_events.py --check                 print the summary of the file as it is
  python3 tools/update_events.py captured.json --force   merge even if many events would disappear

captured.json looks like this:
{
  "captured_on": "2027-01-01",
  "venues_read": ["Xfinity Mobile Arena", "The Met"],
  "events": [
    {"title": "Sixers vs. Hawks", "venue": "Xfinity Mobile Arena", "start": "2027-01-04", "end": "2027-01-04"},
    {"title": "Some Show", "venue": "The Met", "start": "2027-02-01", "end": "2027-02-03", "days": ["2027-02-01", "2027-02-03"]}
  ],
  "holidays": [{"title": "Easter", "start": "2027-03-28", "end": "2027-03-28"}]
}

Rules:
- A venue listed in venues_read was read in full this run. Its events that start on or after captured_on
  are REPLACED by what the capture holds for it, so cancelled or moved events disappear.
  If its page really listed nothing, list it in venues_read with no events.
- A venue not in venues_read keeps what the file already has; captured events for it are only added.
- Events that ended more than 14 days before captured_on are dropped.
- "days" is only for an event that does not run every day between start and end.
- Nothing is written unless every captured row is valid.
"""
import json, sys, datetime as dt, re, os

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'events.json')
LEFT_OUT = [  # Idris, 2026-12-24: never read these and never name them as event venues
    'world cafe live', 'dell music center', 'cira centre', 'cira green', 'the bellevue',
    'convene', 'crystal tea room', 'union league', 'steinberg conference center',
    'academy of natural sciences', 'live! casino',
]

def day(s):
    return dt.date.fromisoformat(s)

def norm(s):
    return re.sub(r'[^a-z0-9]+', ' ', str(s).lower()).strip()

def key(e):
    return (norm(e.get('venue', '')), norm(e['title']), e['start'])

def check_row(e, kind, errors, i):
    where = '%s #%d (%s)' % (kind, i + 1, str(e.get('title', ''))[:40])
    for f in ('title', 'start', 'end') + (('venue',) if kind == 'event' else ()):
        if not str(e.get(f, '')).strip():
            errors.append('%s: missing %s' % (where, f)); return
    try:
        s, en = day(e['start']), day(e['end'])
    except ValueError:
        errors.append('%s: dates must look like 2027-01-31' % where); return
    if s > en:
        errors.append('%s: start is after end' % where)
    if (en - s).days > 400:
        errors.append('%s: runs longer than 400 days' % where)
    for d in e.get('days') or []:
        try:
            if not (s <= day(d) <= en):
                errors.append('%s: a day in "days" is outside start to end' % where)
        except ValueError:
            errors.append('%s: bad date in "days"' % where)
    if '$' in str(e.get('title', '')):
        errors.append('%s: a title must not carry a price' % where)
    v = norm(e.get('venue', ''))
    if kind == 'event' and any(norm(x) in v for x in LEFT_OUT):
        errors.append('%s: venue is on the left-out list' % where)

def clean(e, kind):
    out = {'title': str(e['title']).strip()}
    if str(e.get('venue', '')).strip():
        out['venue'] = str(e['venue']).strip()
    out['start'], out['end'] = e['start'], e['end']
    if e.get('days'):
        out['days'] = sorted(set(e['days']))
    return out

def summary(data, today):
    ev = data['events']
    future = [e for e in ev if e['end'] >= today.isoformat()]
    print('events in file: %d (%d still to come), holidays: %d, captured: %s' % (
        len(ev), len(future), len(data.get('holidays', [])), data.get('calendar_captured')))
    if future:
        print('latest event starts: %s' % max(e['start'] for e in future))
    sunday = today + dt.timedelta(days=(6 - today.weekday()) % 7)  # the coming Sunday (today if Sunday)
    thin = []
    for w in range(10):
        a = sunday + dt.timedelta(days=7 * w); b = a + dt.timedelta(days=6)
        n = sum(1 for e in ev if e['start'] <= b.isoformat() and e['end'] >= a.isoformat())
        print('  week of %s: %d events' % (a.isoformat(), n))
        if n < 5: thin.append(a.isoformat())
    if thin:
        print('THIN WEEKS (fewer than 5 events): ' + ', '.join(thin))
    return thin

def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    flags = [a for a in sys.argv[1:] if a.startswith('--')]
    data = json.load(open(PATH, encoding='utf-8'))
    if '--check' in flags or not args:
        summary(data, dt.date.today()); return 0
    cap = json.load(open(args[0], encoding='utf-8'))
    try:
        on = day(cap['captured_on'])
    except Exception:
        print('captured_on is missing or not a date like 2027-01-01'); return 1
    errors = []
    for i, e in enumerate(cap.get('events', [])): check_row(e, 'event', errors, i)
    for i, h in enumerate(cap.get('holidays', [])): check_row(h, 'holiday', errors, i)
    if errors:
        print('NOTHING WRITTEN. Fix these %d rows:' % len(errors))
        for x in errors[:60]: print('  ' + x)
        return 1
    read = set(norm(v) for v in cap.get('venues_read', []))
    cutoff = (on - dt.timedelta(days=14)).isoformat()
    before_future = sum(1 for e in data['events'] if e['start'] >= on.isoformat())
    kept, dropped_old, replaced = [], 0, 0
    for e in data['events']:
        if e['end'] < cutoff: dropped_old += 1; continue
        if norm(e.get('venue', '')) in read and e['start'] >= on.isoformat(): replaced += 1; continue
        kept.append(e)
    seen = set(key(e) for e in kept)
    added = 0
    for e in cap.get('events', []):
        c = clean(e, 'event')
        if c['end'] < cutoff or key(c) in seen: continue
        seen.add(key(c)); kept.append(c); added += 1
    kept.sort(key=lambda e: (e['start'], e['end'], norm(e.get('venue', '')), norm(e['title'])))
    hol = [h for h in data.get('holidays', []) if h['end'] >= cutoff]
    hseen = set((norm(h['title']), h['start']) for h in hol)
    for h in cap.get('holidays', []):
        c = clean(h, 'holiday')
        if c['end'] >= cutoff and (norm(c['title']), c['start']) not in hseen:
            hseen.add((norm(c['title']), c['start'])); hol.append(c)
    hol.sort(key=lambda h: h['start'])
    after_future = sum(1 for e in kept if e['start'] >= on.isoformat())
    if after_future < before_future * 0.5 and '--force' not in flags:
        print('NOTHING WRITTEN. Events still to come would fall from %d to %d. '
              'If that is really right, run again with --force.' % (before_future, after_future))
        return 1
    data['events'], data['holidays'], data['calendar_captured'] = kept, hol, on.isoformat()
    json.dump(data, open(PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('WRITTEN. added %d, replaced %d from re-read venues, dropped %d old.' % (added, replaced, dropped_old))
    summary(data, on)
    return 0

if __name__ == '__main__':
    sys.exit(main())

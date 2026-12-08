#!/usr/bin/env python3
"""Build the OSRS music library from the OSRS Wiki.

  python3 scripts/fetch.py list            # write tracks.json from the wiki
  python3 scripts/fetch.py audio --limit 10  # download + convert that many tracks
  python3 scripts/fetch.py audio           # all tracks, 4 at a time (skips ones already done)

Track info comes from each page's {{Infobox Music}}. Audio is the wiki's
.ogg, converted to 192 kbps MP3 with ffmpeg and tagged.
"""
import argparse, concurrent.futures, json, threading, re, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

API = 'https://oldschool.runescape.wiki/api.php'
UA = {'User-Agent': 'osrs-music-library/0.1 (fan project; contact via skelspanels.com)'}
ROOT = Path(__file__).resolve().parent.parent
TRACKS = ROOT / 'tracks.json'
MP3_DIR = ROOT / 'mp3'
CACHE = ROOT / '.cache' / 'ogg'
DELAY = 1.0  # seconds between wiki requests


def api(**params):
    params.setdefault('format', 'json')
    url = API + '?' + urllib.parse.urlencode(params)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except Exception as e:  # network hiccup or rate limit
            wait = 5 * (attempt + 1)
            print(f'  api retry in {wait}s ({e})', file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError('wiki API kept failing')


def category_pages():
    titles, cont = [], {}
    while True:
        d = api(action='query', list='categorymembers', cmtitle='Category:Music tracks',
                cmnamespace=0, cmlimit=500, **cont)
        titles += [m['title'] for m in d['query']['categorymembers']]
        if 'continue' not in d:
            return titles
        cont = d['continue']
        time.sleep(DELAY)


def strip_wiki(s):
    s = re.sub(r'<ref[^>]*>.*?</ref>|<ref[^>]*/>', '', s, flags=re.S)
    s = re.sub(r'\{\{[^{}]*\}\}', '', s)
    s = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', s)
    s = re.sub(r"'{2,}", '', s)
    s = re.sub(r'<[^>]+>', '', s)
    return re.sub(r'\s+', ' ', s).strip()


def ucfirst(s):
    # MediaWiki file names always start with a capital letter
    return s[:1].upper() + s[1:]


def parse_infobox(text):
    m = re.search(r'\{\{Infobox Music(.*?)\n\}\}', text, flags=re.S)
    if not m:
        return None
    fields = {}
    for line in m.group(1).split('\n|'):
        if '=' in line:
            k, v = line.split('=', 1)
            fields[k.strip().lstrip('|').strip()] = v.strip()
    return fields


def build_list():
    titles = category_pages()
    print(f'{len(titles)} pages in Category:Music tracks')
    tracks = []
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        d = api(action='query', prop='revisions', rvprop='content', rvslots='main',
                titles='|'.join(batch))
        for p in d['query']['pages'].values():
            if 'revisions' not in p:
                continue
            f = parse_infobox(p['revisions'][0]['slots']['main']['*'])
            if not f:
                continue
            fm = re.search(r'File:([^\]|]+\.ogg)', f.get('file', ''), flags=re.I)
            if not fm:
                continue
            tracks.append({
                'name': strip_wiki(f.get('name') or p['title']),
                'page': p['title'],
                'file': ucfirst(fm.group(1).strip().replace(' ', '_')),
                'number': strip_wiki(f.get('number', '')),
                'members': strip_wiki(f.get('members', '')),
                'quest': strip_wiki(f.get('quest', '')),
                'location': strip_wiki(f.get('location', '')),
                'hint': strip_wiki(f.get('hint', '')),
                'unlock': strip_wiki(f.get('unlockdetail', '')),
                'duration': strip_wiki(f.get('duration', '')),
                'composer': strip_wiki(f.get('composer', '')),
                'release': strip_wiki(f.get('release', '')),
                'sort': strip_wiki(f.get('sortname') or f.get('name') or p['title']),
            })
        print(f'  {min(i + 50, len(titles))}/{len(titles)}')
        time.sleep(DELAY)
    tracks.sort(key=lambda t: t['sort'].lower())
    TRACKS.write_text(json.dumps(tracks, indent=1, ensure_ascii=False) + '\n')
    print(f'wrote {len(tracks)} tracks to {TRACKS.name}')


def slug(name):
    return re.sub(r'[^A-Za-z0-9]+', '_', name).strip('_')


def audio(limit, jobs=1):
    tracks = json.loads(TRACKS.read_text())
    MP3_DIR.mkdir(exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    todo = [t for t in tracks if not (MP3_DIR / (slug(t['name']) + '.mp3')).exists()]
    if limit:
        todo = todo[:limit]
    print(f'{len(todo)} to do, {jobs} at a time')
    done = [0]
    lock = threading.Lock()

    def one(t):
        mp3 = MP3_DIR / (slug(t['name']) + '.mp3')
        ogg = CACHE / t['file']
        try:
            if not ogg.exists():
                url = 'https://oldschool.runescape.wiki/images/' + urllib.parse.quote(t['file'])
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                    part = ogg.with_suffix('.part')
                    part.write_bytes(r.read())
                    part.rename(ogg)
                time.sleep(DELAY)
            tmp = mp3.with_suffix('.part.mp3')
            subprocess.run([
                'ffmpeg', '-v', 'error', '-y', '-i', str(ogg), '-map', '0:a',
                '-codec:a', 'libmp3lame', '-b:a', '192k',
                '-metadata', f"title={t['name']}",
                '-metadata', f"artist={t['composer'] or 'Jagex'}",
                '-metadata', 'album=Old School RuneScape',
                '-metadata', f"track={t['number']}",
                '-metadata', 'copyright=Jagex Ltd',
                str(tmp)], check=True)
            tmp.rename(mp3)  # only finished files get the real name
            msg = f'{t["name"]} -> {mp3.name} ({mp3.stat().st_size // 1024} KB)'
        except Exception as e:
            msg = f'{t["name"]}: failed ({e}), skipped'
        with lock:
            done[0] += 1
            print(f'  [{done[0]}/{len(todo)}] {msg}', flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(one, todo))

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['list', 'audio'])
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--jobs', type=int, default=4, help='tracks to work on at once')
    a = ap.parse_args()
    build_list() if a.cmd == 'list' else audio(a.limit, a.jobs)

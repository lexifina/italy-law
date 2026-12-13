"""Back-fill acts missing from italy-law with every version Normattiva publishes, as commits on top of a given base.

Reuses tools/build.py of origin/main (copied in upstream/): the same parser and renderer (read_version), the same
crediting of each change to an amending act (build_act), the same commit plan (one commit per amending act per day,
then the labelled commits by Normattiva (IPZS)) and the same messages and author identities (message). Only the
writing differs: the commits go on top of the existing history (git fast-import, `from <base>`), the act folders are
under normativa/ (the 2026-11-17 layout, data/paths.json), and each commit is labelled as a correction (an earlier
version found later), with Corrects, Reason, Source-SHA256 and, on each act's first commit, Found-Via.

    python3 -P backfill.py --repo ~/italy/repo --base origin/main --ref refs/heads/main [--committed 2026-12-13T20:00:00Z]
"""
import argparse
import base64
import datetime as dt
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'upstream' if (HERE / 'upstream').exists() else HERE.parent))
sys.path.insert(0, str(HERE))
import build  # noqa: E402
from fetch import SOURCES, OUT  # noqa: E402

build.ZIPS = OUT
build.CACHE = OUT
FOUND_VIA = {'dpr-633-1972': 'VKappaKV/Lupo', 'dpr-917-1986': 'VKappaKV/Lupo',
             'dlgs-446-1997': 'lexifina/tax-calculator-search'}
FOUND_VIA_DEFAULT = 'ls-lorenzo97/lean-italian-law'   # the 'Codici' row: every code of Normattiva's collection
NOTE = ["Correzione (versioni precedenti trovate dopo): l'atto mancava nel registro; questa versione e' aggiunta in cima",
        "alla storia con il giorno di entrata in vigore nel trailer In-force, da cui tools/vigente.py la applica.",
        'Correction (earlier versions found later): the act was not in the record; this version is added on top of the',
        'history, and tools/vigente.py applies it from its In-force day.', '']


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def json_zip(jp: Path) -> Path:
    """The JSON export, or (if some members are base64 text rather than JSON, as in one D.P.R. 495/1992 version) a
    derived copy in derived/ with those members decoded. The JSON only feeds the crediting; the text is the AKN."""
    fixed = {}
    with zipfile.ZipFile(jp) as z:
        for n in z.namelist():
            if not n.endswith('.json'):
                continue
            b = z.read(n)
            try:
                json.loads(b)
            except ValueError:
                d = base64.b64decode(b, validate=False)
                json.loads(d)
                fixed[n] = d
        if not fixed:
            return jp
        out = OUT / 'derived' / jp.name
        if not out.exists():
            out.parent.mkdir(exist_ok=True)
            with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as w:
                for n in z.namelist():
                    w.writestr(n, fixed.get(n) or z.read(n))
            (out.parent / (jp.name + '.decoded.txt')).write_text('\n'.join(sorted(fixed)) + '\n')
    return out


def load(today: str):
    tasks, where = [], []
    zsha = {}
    for src in SOURCES:
        zp, jp = OUT / f'{src["id"]}.zip', OUT / f'{src["id"]}-json.zip'
        if not (zp.exists() and jp.exists()):
            print(f'warning: {src["id"]} not fetched, left out', file=sys.stderr)
            continue
        zsha[src['id']] = sha(zp)
        with zipfile.ZipFile(zp) as z:
            members = [n for n in z.namelist() if n.endswith('.xml')]
        jp = json_zip(jp)
        with zipfile.ZipFile(jp) as z:
            jm = {n[:-5]: n for n in z.namelist() if n.endswith('.json')}
        for n in sorted(members, key=lambda n: int(re.search(r'_V(\d+)\.xml$', n).group(1))):
            tasks.append((str(zp), n, str(jp) if n[:-4] in jm else None, jm.get(n[:-4])))
            where.append((src['id'], n.split('/')[0]))
    with Pool(min(8, os.cpu_count() or 2)) as pool:
        parsed = list(pool.imap(build.read_version, tasks, chunksize=4))
    groups = {}
    for w, p in zip(where, parsed):
        groups.setdefault(w, []).append(p)
    built = []
    for (sid, folder), vs in groups.items():
        b = build.build_act(folder, vs, today)
        b['act']['path'] = 'normativa/' + b['act']['path']
        b['src'] = sid
        b['zip_sha'] = zsha[sid]
        built.append(b)
    built.sort(key=lambda b: b['act']['path'])
    return built


def ends(built, today):
    """act path -> {start day of a version: last day it applies (or '' if it is the text in force today)}."""
    out = {}
    for b in built:
        days = [v['from'] for v in b['versions'] if v['from'] <= today]
        out[b['act']['path']] = {d: (dt.date.fromisoformat(n) - dt.timedelta(days=1)).isoformat() if n else ''
                                 for d, n in zip(days, days[1:] + [None])}
    return out


def stream_for(built, base: str, ref: str, today: str, committed: int):
    """The fast-import stream and the list of planned commits (day, kind, author, subject, files)."""
    span = ends(built, today)
    first_seen = set()
    s = io.BytesIO()
    log = []
    seq = [0]

    def data(b: bytes):
        s.write(f'data {len(b)}\n'.encode() + b + b'\n')
    mark = 0
    for c in build.plan(built, today):
        day = c['day']
        if day > today:
            continue
        author, msg, trailers, files = build.message(c, built)
        when = build.commit_date(day, seq).lstrip('@')
        acts = []
        for b, ch, keys in files:
            if b not in acts:
                acts.append(b)
        extra = ['Kind: correction']
        basis = []
        for b in acts:
            end = span[b['act']['path']][day]
            extra_c = f'Corrects: {b["act"]["path"]} {day}..{end}'
            if extra_c not in basis:
                basis.append(extra_c)
        tail = basis + ['Reason: the act was not in the record; every version Normattiva publishes is added, each on '
                        'its In-force day (earlier versions found later)']
        tail += [f'Source-SHA256: {b["zip_sha"]}' for b in acts]
        for b in acts:
            if b['act']['path'] not in first_seen:
                first_seen.add(b['act']['path'])
                if FOUND_VIA.get(b['src'], FOUND_VIA_DEFAULT):
                    tail.append(f'Found-Via: {FOUND_VIA.get(b["src"], FOUND_VIA_DEFAULT)}')
        # Before 1970: build.commit_date gives 1970-01-01T00:00Z plus one second per commit, and build.message adds the
        # note; the real day is In-force (corpus.json "dates", REPRODUCE.md "How the history is made").
        text = '\n'.join(msg).rstrip('\n') + '\n\n' + '\n'.join(NOTE).rstrip('\n') + '\n\n' + \
            '\n'.join(extra + trailers + tail) + '\n'
        mark += 1
        committed += 1
        s.write(f'commit {ref}\nmark :{mark}\n'.encode())
        s.write(f'author {author[0]} <{author[1]}> {when}\n'.encode())
        s.write(f'committer {build.COMMITTER[0]} <{build.COMMITTER[1]}> {committed} +0000\n'.encode())
        data(text.encode('utf-8'))
        s.write(f'from {base}\n'.encode() if mark == 1 else f'from :{mark - 1}\n'.encode())
        for b, ch, keys in files:
            units = b['versions'][0]['units'] if ch is None else ch['cur']['units']
            prev_units = {} if ch is None else ch['prev']['units']
            # A path the version still uses is never deleted: when Normattiva renames a unit's key ('64-bis' ->
            # '64 bis') the old key's deletion and the new key's text can fall in different commits of the same day,
            # and build.py's writer would delete the new text. (A fix to the writer; the files are the same.)
            occupied = {x['path'] for x in units.values()}
            for k in keys:
                u, old = units.get(k), prev_units.get(k)
                if u is None:
                    if old['path'] not in occupied:
                        s.write(f'D {b["act"]["path"]}/{old["path"]}\n'.encode())
                else:
                    if old is not None and old['path'] != u['path'] and old['path'] not in occupied:
                        s.write(f'D {b["act"]["path"]}/{old["path"]}\n'.encode())
                    s.write(f'M 100644 inline {b["act"]["path"]}/{u["path"]}\n'.encode())
                    data(u['text'].encode('utf-8'))
        s.write(b'\n')
        log.append({'mark': mark, 'day': day, 'kind': c['kind'], 'author': author[0], 'subject': msg[0],
                    'acts': [b['act']['path'] for b in acts]})
    return s.getvalue(), log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True)
    ap.add_argument('--base', default='origin/main')
    ap.add_argument('--ref', default='refs/heads/backfill')
    ap.add_argument('--today', default=dt.date.today().isoformat())
    ap.add_argument('--committed', default=None, help='UTC time of the first commit (ISO); one second apart after it')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    repo = Path(a.repo).expanduser()
    base = subprocess.run(['git', 'rev-parse', '--verify', a.base + '^{commit}'], cwd=repo, capture_output=True,
                          text=True, check=True).stdout.strip()
    t0 = dt.datetime.fromisoformat(a.committed.replace('Z', '+00:00')) if a.committed else dt.datetime.now(dt.timezone.utc)
    built = load(a.today)
    for b in built:
        exists = subprocess.run(['git', 'cat-file', '-e', f'{base}:{b["act"]["path"]}'], cwd=repo, stderr=subprocess.DEVNULL).returncode == 0
        if exists:
            raise SystemExit(f'{b["act"]["path"]} already exists at {base}: this script only adds missing acts')
    data, log = stream_for(built, base, a.ref, a.today, int(t0.timestamp()) - 1)
    meta = {'base': base, 'ref': a.ref, 'today': a.today, 'commits': len(log),
            'acts': {b['act']['path']: {'versions': len([v for v in b['versions'] if v['from'] <= a.today]),
                                        'future': [v['from'] for v in b['versions'] if v['from'] > a.today],
                                        'problems': b['problems']} for b in built}}
    (HERE / 'plan.json').write_text(json.dumps({'meta': meta, 'log': log}, indent=1, ensure_ascii=False) + '\n')
    print(json.dumps(meta, indent=1, ensure_ascii=False)[:3000])
    if a.dry_run:
        return
    marks = HERE / 'marks.txt'
    out = subprocess.run(['git', 'fast-import', '--quiet', '--date-format=raw', f'--export-marks={marks}'],
                         cwd=repo, input=data, capture_output=True)
    if out.returncode:
        raise SystemExit(f'fast-import: {out.stderr.decode(errors="replace")}')
    print(subprocess.run(['git', 'rev-parse', a.ref], cwd=repo, capture_output=True, text=True).stdout.strip())


if __name__ == '__main__':
    main()

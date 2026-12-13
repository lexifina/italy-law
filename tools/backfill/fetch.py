"""Fetch the multivigente exports (AKN and JSON) of the acts back-filled in this job, with the repository's own
method (tools/build.py fetch_zip: the documented Normattiva Open Data async export, one request at a time, polls every
10 seconds). Raw zips and their SHA-256 go to ~/out/italy/sources/.

    python3 -I fetch.py [source-id ...]
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'upstream' if (HERE / 'upstream').exists() else HERE.parent))
import build  # noqa: E402  (tools/build.py of origin/main)

OUT = Path(os.environ.get('BACKFILL_SOURCES', str(Path.home() / 'out' / 'italy' / 'sources')))
build.ZIPS = OUT
build.CACHE = OUT

SOURCES = [
    {'id': 'dpr-633-1972', 'kind': 'async', 'params': build._q('DECRETO DEL PRESIDENTE DELLA REPUBBLICA', 633, 1972)},
    {'id': 'dpr-917-1986', 'kind': 'async', 'params': build._q('DECRETO DEL PRESIDENTE DELLA REPUBBLICA', 917, 1986)},
    {'id': 'dlgs-446-1997', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 446, 1997)},
    # the codes of Normattiva's 'Codici' collection that the record lacks
    {'id': 'dpr-156-1973', 'kind': 'async', 'params': build._q('DECRETO DEL PRESIDENTE DELLA REPUBBLICA', 156, 1973)},
    {'id': 'dpr-495-1992', 'kind': 'async', 'params': build._q('DECRETO DEL PRESIDENTE DELLA REPUBBLICA', 495, 1992)},
    {'id': 'dlgs-271-1989', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 271, 1989)},
    {'id': 'dlgs-285-1992', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 285, 1992)},
    {'id': 'dlgs-546-1992', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 546, 1992)},
    {'id': 'dlgs-42-2004', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 42, 2004)},
    {'id': 'dlgs-206-2005', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 206, 2005)},
    {'id': 'dlgs-209-2005', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 209, 2005)},
    {'id': 'dlgs-152-2006', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 152, 2006)},
    {'id': 'dlgs-104-2010', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 104, 2010)},
    {'id': 'dlgs-50-2016', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 50, 2016)},
    {'id': 'dlgs-14-2019', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 14, 2019)},
    {'id': 'dlgs-36-2023', 'kind': 'async', 'params': build._q('DECRETO LEGISLATIVO', 36, 2023)},
    {'id': 'rd-318-1942', 'kind': 'async', 'params': build._q('REGIO DECRETO', 318, 1942)},
]


def main():
    want = set(sys.argv[1:])
    for src in SOURCES:
        if want and src['id'] not in want:
            continue
        for fmt in ('AKN', 'JSON'):
            for attempt in range(3):
                try:
                    p = build.fetch_zip(src, fmt, offline=False)
                    break
                except (SystemExit, RuntimeError) as e:
                    print(f'{src["id"]} {fmt}: attempt {attempt + 1} failed: {e}', file=sys.stderr)
                    time.sleep(30 * (attempt + 1))
            else:
                raise SystemExit(f'{src["id"]} {fmt}: gave up')
            print(p.name, p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest(), flush=True)
            time.sleep(2)
    lines = [f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}' for p in sorted(OUT.glob('*.zip'))]
    (OUT / 'SHA256SUMS').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()

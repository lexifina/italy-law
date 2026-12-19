"""Prints an act, or one provision of it, as it stood on a given day, from this repository's history.

    python tools/vigente.py 2000-01-01 costituzione 117          # art. 117 of the Constitution on 1 January 2000
    python tools/vigente.py 2023-01-01 costituzione              # the whole Constitution on 1 January 2023
    python tools/vigente.py 2015-06-01 normativa/decreto-legislativo/2003/196 13    # art. 13 of the privacy code
    python tools/vigente.py 2015-06-01 normativa/legge/1990/241 art-021-quater.md   # a file by name

Each commit carries the day its change took effect in an `In-force:` trailer (git cannot store dates before 1970, so
the trailer, not the commit date, is the source of truth). The text in force on a day is the file as of the last
commit on main whose In-force day is on or before it. A path that is a folder prints every file in it. Standard
library only.

A commit's day can be corrected later without rewriting history: by Lexifina's `Redates: <commit> <day>` line, or by
a correction commit (Kind: correction) that changes no file and names the commit in `Supersedes:`, whose In-force
day then replaces the superseded commit's. So a read does not scan four million commits for them, they are listed in
data/redates.tsv, complete through the commit its first line names; only commits after that one are scanned.
`python tools/vigente.py --index` rewrites it.
"""
import json
import re
import subprocess
import sys

INDEX = 'data/redates.tsv'
REDATES = re.compile(r'^Redates:\s*([0-9a-f]{7,40})\s+(\d{4}-\d{2}-\d{2})\s*$', re.M)


def git(*args: str) -> str:
    return subprocess.run(['git', *args], capture_output=True, text=True, encoding='utf-8', check=True).stdout


def scan_redates(span: str) -> list[tuple[str, str, str]]:
    """(commit or prefix, day, by commit) for the Redates: lines and date-only Supersedes corrections in `span`,
    oldest first."""
    out = git('log', '--no-merges', '--reverse', '--author=Lexifina', '--grep=^Redates:', '--grep=^Supersedes:',
              '--format=%H%x1e%T%x1e%P%x1e%(trailers:key=Kind,valueonly,separator=%x1f)%x1e'
              '%(trailers:key=In-force,valueonly,separator=)%x1e%(trailers:only,unfold)%x1d', span)
    rows = []
    for rec in out.split('\x1d'):
        h, tree, parents, kind, day, block = (rec.strip('\n').split('\x1e') + [''] * 5)[:6]
        if not h:
            continue
        rows += [(t, d, h) for t, d in REDATES.findall(block)]
        if 'correction' in kind and day.strip() and parents.split()[:1] and \
                git('rev-parse', f'{parents.split()[0]}^{{tree}}').strip() == tree:
            rows += [(t, day.strip(), h) for t in re.findall(r'^Supersedes:\s*([0-9a-f]{7,40})\s*$', block, re.M)]
    return rows


def write_index() -> None:
    tip = git('rev-parse', 'main').strip()
    rows = scan_redates('main')
    with open(INDEX, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(f'# complete through {tip}\ncommit\tday\tby\n')
        fh.writelines('\t'.join(r) + '\n' for r in rows)
    print(f'{INDEX}: {len(rows)} row(s), through {tip[:12]}')


def redates() -> dict[str, str]:
    """{commit or prefix: day}: data/redates.tsv, then the commits after the one it is complete through. With no
    usable index, the whole history is scanned (about a minute)."""
    rows = None
    if has(f'main:{INDEX}'):
        lines = git('show', f'main:{INDEX}').splitlines()
        tip = lines[0].split()[-1] if lines and lines[0].startswith('# complete through ') else ''
        if tip and subprocess.run(['git', 'merge-base', '--is-ancestor', tip, 'main'], capture_output=True).returncode == 0:
            rows = [tuple(l.split('\t')) for l in lines[2:] if l.strip()] + scan_redates(f'{tip}..main')
    if rows is None:
        rows = scan_redates('main')
    return {r[0]: r[1] for r in rows}


def redated(red: dict, h: str, d: str) -> str:
    if h in red:
        return red[h]
    return next((v for k, v in red.items() if len(k) < 40 and h.startswith(k)), d)


def commit_on(day: str, *paths: str) -> str:
    out = git('log', '--first-parent', '--format=%H%x09%(trailers:key=In-force,valueonly,separator=)', 'main', '--',
              *dict.fromkeys(paths))
    red = redates()
    for line in out.splitlines():
        h, _, d = line.partition('\t')
        d = redated(red, h, d.strip())
        if d and d <= day:
            return h
    return ''


def has(spec: str) -> bool:
    return subprocess.run(['git', 'cat-file', '-e', spec], capture_output=True).returncode == 0


def file_for(act: str, key: str) -> str:
    """'117' -> art-117.md, '21-quater' -> art-021-quater.md; anything else is a file name in the act's folder."""
    m = re.fullmatch(r'(\d+)(?:[- ]?([a-z]+))?', key)
    if m:
        return f'art-{int(m.group(1)):03d}' + (f'-{m.group(2)}' if m.group(2) else '') + '.md'
    return key if key.endswith('.md') else f'{key}.md'


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:] == ['--index']:
        return write_index()
    if len(sys.argv) < 3 or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', sys.argv[1]):
        sys.exit(__doc__)
    day, path = sys.argv[1], sys.argv[2].strip('/')
    if len(sys.argv) > 3:
        path = f'{path}/{file_for(path, sys.argv[3])}'
    # 2026-11-17 layout move (data/paths.json): act-type folders moved into normativa/, parliament into parlamento/.
    # Old paths are accepted, and the history before the move is read under the old path.
    # Later single moves ("moved": path then -> path now, e.g. a question filed under a year its source mistyped) are
    # followed the same way, one after another.
    doc = json.loads(git('show', 'main:data/paths.json')) if has('main:data/paths.json') else {}
    moved, later = doc.get('paths', {}), doc.get('moved', {})
    head = path.split('/', 1)[0]
    if head in moved:
        path = moved[head] + path[len(head):]
    path = later.get(path, path)
    names = [path]
    for m in (later, moved):
        for n in list(names):
            names += [k + n[len(v):] for k, v in m.items() if (n == v or n.startswith(v + '/')) and k + n[len(v):] not in names]
    commit = commit_on(day, *names)
    if not commit:
        sys.exit(f'{path} is not in the record on {day}.')
    path = next((n for n in names if has(f'{commit}:{n}')), path)
    try:
        kind = git('cat-file', '-t', f'{commit}:{path}').strip()
    except subprocess.CalledProcessError:
        sys.exit(f'{path} was not in the text on {day} (repealed or not yet inserted).')
    if kind == 'blob':
        sys.stdout.write(git('show', f'{commit}:{path}'))
        return
    files = [f for f in git('ls-tree', '-r', '--name-only', commit, '--', f'{path}/').split('\n')
             if f.endswith('.md') and not f.endswith('README.md')]
    for f in files:
        sys.stdout.write(f'==> {f} <==\n' + git('show', f'{commit}:{f}') + '\n')


if __name__ == '__main__':
    main()

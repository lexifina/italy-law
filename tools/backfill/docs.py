"""The Kind: documentation commit after the back-fill: a README per new act, data/versioni.json and data/atti.csv rows,
the counts in README.md, README.en.md and normativa/README.md, and a REPRODUCE.md section. Written with a temporary
index (no working tree is touched), on top of --ref, by Lexifina.

    python3 -P docs.py --repo ~/italy/repo --ref refs/heads/main [--committed ISO]
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'upstream' if (HERE / 'upstream').exists() else HERE.parent))
sys.path.insert(0, str(HERE))
import backfill  # noqa: E402
import build  # noqa: E402
from fetch import SOURCES  # noqa: E402

TAX = ('dpr-633-1972', 'dpr-917-1986', 'dlgs-446-1997')


def git(repo, *a, env=None, input=None) -> str:
    out = subprocess.run(['git', *a], cwd=repo, capture_output=True, env=env, input=input)
    if out.returncode:
        raise SystemExit(f'git {a}: {out.stderr.decode(errors="replace")}')
    return out.stdout.decode('utf-8')


def show(repo, ref, path) -> str:
    return git(repo, 'show', f'{ref}:{path}')


def replace(text: str, old: str, new: str, what: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f'{what}: expected one "{old[:60]}", found {text.count(old)}')
    return text.replace(old, new)


def act_readme(b, today) -> str:
    vs = [v for v in b['versions'] if v['from'] <= today]
    last = vs[-1]
    counts, lastday = {}, {}
    for ch in b['changes']:
        if ch['from'] > today:
            continue
        for keys in ch['groups'].values():
            for k in keys:
                counts[k] = counts.get(k, 0) + 1
                lastday[k] = ch['from']
    head = b['self']['cite'] if b['self'] else b['act']['short']
    out = [f'# {b["act"]["short"]}', '', head, '',
           f'{len(vs)} versioni in Normattiva, dal {vs[0]["from"]} al {last["from"]} (ultima versione).', '',
           '| Disposizione | File | Modifiche | Ultima modifica |', '| --- | --- | ---: | --- |']
    for k in last['order']:
        u = last['units'][k]
        out.append(f'| {u["label"]} | [{u["path"]}]({u["path"]}) | {counts.get(k, 0)} | {lastday.get(k, "")} |')
    return '\n'.join(out) + '\n'


def atti_rows(built, today):
    rows = []
    for b in built:
        if b['self']:
            rows.append({'atto': b['self']['label'], 'citazione': b['self']['cite'], 'pubblicato': b['self']['gu'],
                         'in_vigore': b['versions'][0]['from'], 'modifica': b['act']['short'],
                         'disposizioni': len(b['versions'][0]['units']), 'tipo': 'testo originario',
                         'fonte': b['self'].get('url') or ''})
        for ch in b['changes']:
            for g, keys in ch['groups'].items():
                if g in ('editorial', 'candidates', 'unexplained'):
                    rows.append({'atto': build.PUBLISHER[0], 'citazione': '', 'pubblicato': '', 'in_vigore': ch['from'],
                                 'modifica': b['act']['short'], 'disposizioni': len(keys),
                                 'tipo': {'editorial': 'redazionale', 'candidates': 'atto non determinato',
                                          'unexplained': 'senza atto'}[g], 'fonte': ''})
                else:
                    l = ch['laws'][g]
                    rows.append({'atto': l['label'], 'citazione': l['cite'], 'pubblicato': l['gu'],
                                 'in_vigore': ch['from'], 'modifica': b['act']['short'], 'disposizioni': len(keys),
                                 'tipo': 'correzione' if l['kind'] == 'correction' else 'modifica',
                                 'fonte': l.get('url') or ''})
    return [r for r in rows if r['in_vigore'] <= today]


def fmt_it(n: int) -> str:
    return f'{n:,}'.replace(',', '.')


def files(repo, ref, built, plan_meta, today) -> dict:
    out = {}
    for b in built:
        out[b['act']['path'] + '/README.md'] = act_readme(b, today)
    # data/versioni.json: the versions used, as reproduce.write_manifest writes them
    vj = json.loads(show(repo, ref, 'data/versioni.json'))
    have = {a['path'] for a in vj['acts']}
    for b in built:
        if b['act']['path'] in have:
            raise SystemExit(f'{b["act"]["path"]} already in data/versioni.json')
        vj['acts'].append({'path': b['act']['path'], 'act': b['act']['short'],
                           'citation': b['self']['cite'] if b['self'] else '',
                           'versions': [{'from': v['from'], 'file': v['member'], 'sha256': v['sha256'],
                                         'eli': f'https://www.normattiva.it/{v["eli"]}' if v['eli'] else None}
                                        for v in b['versions'] if v['from'] <= today]})
    out['data/versioni.json'] = json.dumps(vj, ensure_ascii=False, indent=1) + '\n'
    # data/atti.csv: the rows of the new acts, merged in the build's order
    old = show(repo, ref, 'data/atti.csv')
    rows = list(csv.DictReader(io.StringIO(old)))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    if buf.getvalue() != old:
        raise SystemExit('data/atti.csv does not round-trip; not rewriting it')
    rows += [{k: str(v) for k, v in r.items()} for r in atti_rows(built, today)]
    rows.sort(key=lambda r: (r['in_vigore'], r['modifica'], r['atto']))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    out['data/atti.csv'] = buf.getvalue()
    # counts
    n_new = len(built)
    n_codes = sum(1 for b in built if b['src'] not in TAX)
    t = show(repo, ref, 'README.md')
    t = replace(t, 'la Costituzione e 58 atti con tutte le versioni', f'la Costituzione e {58 + n_new} atti con tutte le versioni', 'README.md')
    t = replace(t, 'quattro leggi e i quattro codici principali.',
                "quattro leggi, i quattro codici principali, " + (f"altri {n_codes} codici della raccolta \u00abCodici\u00bb di "
                "Normattiva " if n_codes else "") + "e tre atti tributari (IVA, D.P.R. 633/1972; TUIR, D.P.R. "
                "917/1986; IRAP, D.Lgs. 446/1997).", 'README.md')
    out['README.md'] = t
    t = show(repo, ref, 'README.en.md')
    t = replace(t, 'the Constitution and 58 acts with every version', f'the Constitution and {58 + n_new} acts with every version', 'README.en.md')
    t = replace(t, 'four statutes and the four main codes.',
                'four statutes, the four main codes, ' + (f"{n_codes} other codes of Normattiva's \"Codici\" collection " if n_codes else '') + 'and three tax acts (VAT, D.P.R. 633/1972; the income tax code TUIR, '
                'D.P.R. 917/1986; IRAP, D.Lgs. 446/1997).', 'README.en.md')
    out['README.en.md'] = t
    t = show(repo, ref, 'normativa/README.md')
    add = {}
    for b in built:
        k = b['act']['path'].split('/')[1]
        add[k] = add.get(k, 0) + 1
    for k, n in add.items():
        lines = [l for l in t.splitlines() if l.startswith(f'| [`{k}/`]({k}/) | ')]
        if len(lines) != 2:
            raise SystemExit(f'normativa/README.md: {len(lines)} rows for {k}')
        for l in lines:                       # the Italian table writes 44.826, the English one 44,826
            cur = l.split('|')[2].strip()
            sep = '.' if '.' in cur else ','
            new = f'{int(cur.replace(sep, "")) + n:,}'.replace(',', sep)
            t = replace(t, l, l.replace(f'| {cur} |', f'| {new} |'), f'normativa/README.md {k}')
    out['normativa/README.md'] = t
    out['REPRODUCE.md'] = reproduce_section(show(repo, ref, 'REPRODUCE.md'), built, plan_meta, today)
    return out


def verify_line() -> str:
    p = HERE / 'verify.json'
    if not p.exists():
        return 'see the report of the run'
    v = json.loads(p.read_text())
    ok = sum(a['checks_ok'] for a in v['acts'].values())
    bad = sum(a['checks_bad'] for a in v['acts'].values())
    n = sum(a['versions'] for a in v['acts'].values())
    return f'{n} versions, {ok} day checks passed, {bad} failed, {len(v["problems"])} problems'


def reproduce_section(text, built, meta, today) -> str:
    rows = []
    for b in built:
        vs = [v for v in b['versions'] if v['from'] <= today]
        rows.append(f'| {b["act"]["short"]} | `{b["act"]["path"]}/` | {len(vs)} | {vs[0]["from"]} | '
                    f'{len(vs[-1]["units"])} |')
    anchor = '| Legge 241/1990 | `normativa/legge/1990/241/` |'
    if anchor not in text:
        anchor = '| Legge 241/1990 | `legge/1990/241/` |'
    line = next(l for l in text.splitlines() if l.startswith(anchor))
    text = replace(text, line + '\n', line + '\n' + '\n'.join(rows) + '\n', 'REPRODUCE.md acts table')
    src = []
    for s in SOURCES:
        for suffix in ('', '-json'):
            p = backfill.OUT / f'{s["id"]}{suffix}.zip'
            m = json.loads(p.with_suffix('.json').read_text())
            src.append(f'| `{p.name}` | {m["retrieved"]} | {m["bytes"]} | `{m["sha256"]}` |')
    kinds = {}
    for e in meta['log']:
        kinds[e['kind']] = kinds.get(e['kind'], 0) + 1
    future = '; '.join(f'{p}: {", ".join(a["future"])}' for p, a in meta['meta']['acts'].items() if a['future'])
    sec = ['## Acts added later (back-fill of 13 December 2026)', '',
           'D.P.R. 633/1972 (IVA), D.P.R. 917/1986 (TUIR), D.Lgs. 446/1997 (IRAP) and the codes of Normattiva\'s '
           '"Codici" collection that were missing (' + ', '.join(b['act']['short'] for b in built if b['src'] not in TAX)
           + ') were not in the record. They were '
           'fetched with the method above (the async export with `richiestaExport: "M"`, one request at a time) and '
           'rendered and credited by `tools/build.py` unchanged; `tools/backfill/` holds the scripts. Their commits are '
           f'on top of the history (base `{meta["meta"]["base"]}`), in the order the versions took effect, one per '
           'amending act per day as above, by the same authors, each with `Kind: correction`, `Corrects: <folder> '
           '<first day>..<last day>`, a `Reason:`, the `Source-SHA256:` of the export and, on each act\'s first commit, '
           'a `Found-Via:` naming a public repository that cites the act. No file that existed before is changed, so no '
           'restore of the tip is needed: today\'s text of every other act is the same as before.', '',
           'Two differences from `tools/build.py`, neither of which changes a word: (1) where Normattiva renames a '
           'unit\'s key but keeps its file (D.Lgs. 271/1989 and 152/2006, e.g. "64-bis" to "64 bis"), the old key\'s '
           'deletion and the new key\'s text can fall in different commits of one day, and build.py\'s writer would '
           'delete the new text; the back-fill never deletes a path the version still uses. (2) One member of the JSON '
           'export of D.P.R. 495/1992 (`..._VIGENZA_2019-06-29_V63.json`) is base64 text, not JSON; it is decoded '
           '(the JSON is used only for crediting, the text is the AKN). `tools/backfill/verify.py` checks every version '
           'of every new act, on the day before it and on its day, byte for byte with the rendered AKN and word for word '
           'with the XML: ' + verify_line() + '.', '',
           '| File | Retrieved | Bytes | sha256 |', '| --- | --- | ---: | --- |', *src, '',
           f'Commits: {len(meta["log"])} ({", ".join(f"{n} {k}" for k, n in sorted(kinds.items()))}). Versions that '
           f'start after the build day are left out: {future or "none"}.', '',
           '```sh',
           'python3 tools/backfill/fetch.py                     # the exports, into $BACKFILL_SOURCES',
           'python3 tools/backfill/backfill.py --repo . --base <base> --ref refs/heads/main --today 2026-12-13',
           'python3 tools/backfill/docs.py --repo . --ref refs/heads/main --today 2026-12-13',
           'python3 tools/backfill/verify.py --repo . --base <base> --ref main  # every version, the day before and the day of',
           '```', '']
    return replace(text, '## Checks\n', '\n'.join(sec) + '\n## Checks\n', 'REPRODUCE.md section')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True)
    ap.add_argument('--ref', default='refs/heads/main')
    ap.add_argument('--today', default='2026-12-13')
    ap.add_argument('--committed', default=None)
    a = ap.parse_args()
    repo = Path(a.repo).expanduser()
    meta = json.loads((HERE / 'plan.json').read_text())
    built = backfill.load(a.today)
    new = files(repo, a.ref, built, meta, a.today)
    for name in ('fetch.py', 'backfill.py', 'docs.py', 'verify.py'):
        new[f'tools/backfill/{name}'] = (HERE / name).read_text(encoding='utf-8')
    parent = git(repo, 'rev-parse', a.ref).strip()
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, 'GIT_INDEX_FILE': str(Path(tmp) / 'index')}
        git(repo, 'read-tree', parent, env=env)
        info = ''
        for path, text in sorted(new.items()):
            blob = git(repo, 'hash-object', '-w', '--stdin', input=text.encode('utf-8')).strip()
            info += f'100644 {blob}\t{path}\n'
        git(repo, 'update-index', '--index-info', env=env, input=info.encode('utf-8'))
        tree = git(repo, 'write-tree', env=env).strip()
    t = dt.datetime.fromisoformat(a.committed.replace('Z', '+00:00')) if a.committed else dt.datetime.now(dt.timezone.utc)
    when = f'{int(t.timestamp())} +0000'
    n = len(built)
    msg = [f'Documentation: {n} acts added with every version (IVA, TUIR, IRAP and {n - 3} codes): READMEs, data, '
           'REPRODUCE.md', '']
    for b in built:
        vs = [v for v in b['versions'] if v['from'] <= a.today]
        msg.append(f'- {b["act"]["path"]}/README.md: {b["act"]["short"]}, {len(vs)} versions, in force from '
                   f'{vs[0]["from"]}; back-filled as corrections on top of the history.')
    msg += ['- README.md, README.en.md: the acts held with every version are now ' f'{58 + n}' ', naming the three tax acts and counting the codes.',
            '- normativa/README.md: the counts of dpr/, decreto-legislativo/ and regio-decreto/.',
            '- data/versioni.json, data/atti.csv: the versions used and the acts credited, for the new acts.',
            '- REPRODUCE.md: the new acts in the table of acts, and how they were added (sources, sha256, commands).',
            '- tools/backfill/: the scripts that fetch, build, document and check the back-fill.', '', 'Kind: documentation']
    env = {**os.environ, 'GIT_AUTHOR_NAME': build.COMMITTER[0], 'GIT_AUTHOR_EMAIL': build.COMMITTER[1],
           'GIT_AUTHOR_DATE': when, 'GIT_COMMITTER_NAME': build.COMMITTER[0],
           'GIT_COMMITTER_EMAIL': build.COMMITTER[1], 'GIT_COMMITTER_DATE': when}
    c = git(repo, 'commit-tree', tree, '-p', parent, env=env, input=('\n'.join(msg) + '\n').encode()).strip()
    git(repo, 'update-ref', a.ref, c, parent)
    print(c)


if __name__ == '__main__':
    main()

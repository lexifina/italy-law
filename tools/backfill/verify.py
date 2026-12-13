"""Check the back-filled acts against the fetched official exports, as tools/check_repo.py does, on the day before and
the day of every version, using tools/vigente.py's rule (the newest first-parent commit touching the act whose
In-force day is on or before the day). Also: the tip outside the new act folders equals the base.

    python3 -P verify.py --repo ~/italy/repo --base origin/main --ref main
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'upstream' if (HERE / 'upstream').exists() else HERE.parent))
sys.path.insert(0, str(HERE))
import backfill  # noqa: E402
import check_repo  # noqa: E402


def git(repo, *a) -> str:
    return subprocess.run(['git', *a], cwd=repo, capture_output=True, text=True, encoding='utf-8', check=True).stdout


def words_task(args):
    return check_repo.official_words(*args)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--repo', required=True)
    ap.add_argument('--base', default='origin/main')
    ap.add_argument('--ref', default='main')
    ap.add_argument('--today', default='2026-12-13')
    a = ap.parse_args()
    repo = Path(a.repo).expanduser()
    built = backfill.load(a.today)
    report = {'acts': {}, 'problems': []}
    for b in built:
        path = b['act']['path']
        rows = git(repo, 'log', '--first-parent', '--format=%H%x09%(trailers:key=In-force,valueonly,separator=)',
                   f'{a.base}..{a.ref}', '--', path).splitlines()
        commits = [(r.split('\t')[0], r.split('\t')[1].strip()) for r in rows if r]

        def on(day):
            return next((h for h, d in commits if d and d <= day), None)
        vs = [v for v in b['versions'] if v['from'] <= a.today]
        with Pool(8) as pool:
            official = pool.map(words_task, [(str(backfill.OUT / f'{b["src"]}.zip'), v['member']) for v in vs])
        n_ok = n_bad = 0
        prev_want = {}
        for v, off in zip(vs, official):
            want = {u['path']: u['text'] for u in v['units'].values()}
            before = (dt.date.fromisoformat(v['from']) - dt.timedelta(days=1)).isoformat()
            for label, day, exp in (('day before', before, prev_want), ('day of', v['from'], want)):
                h = on(day)
                have = check_repo.files_at(repo, h, path) if h else {}
                have.pop('README.md', None)
                bad = sorted(p for p in set(have) | set(exp) if have.get(p) != exp.get(p))
                if bad:
                    n_bad += 1
                    report['problems'].append(f'{path} {label} {v["from"]} ({day}): {len(bad)} files differ, e.g. {bad[:3]}')
                else:
                    n_ok += 1
            h = on(v['from'])
            have = check_repo.files_at(repo, h, path) if h else {}
            ours = ' '.join(have.get(v['units'][k]['path'], '') for k in v['order'] if k != 'struttura').split()
            if ours != off:
                report['problems'].append(f'{path} {v["from"]}: words differ ({len(ours)} against {len(off)})')
            prev_want = want
        report['acts'][path] = {'versions': len(vs), 'commits': len(commits), 'checks_ok': n_ok, 'checks_bad': n_bad,
                                'files_now': len(prev_want), 'first': vs[0]['from'], 'last': vs[-1]['from'],
                                'words_checked': len(vs)}
    # The tip: nothing outside the new act folders and the documentation files changed.
    st = git(repo, '-c', 'core.quotePath=false', 'diff', '--no-renames', '--name-status', a.base, a.ref).splitlines()
    new = tuple(b['act']['path'] + '/' for b in built)
    law_changed = [l for l in st if not l.split('\t')[1].startswith(new) and not check_repo_doc(l.split('\t')[1])]
    added_outside = [l for l in st if l.split('\t')[1].startswith(new) and not l.startswith('A')]
    report['tip'] = {'changed_paths': len(st), 'law_text_changed_outside_new_acts': law_changed[:20],
                     'non_additions_in_new_acts': added_outside[:20]}
    print(json.dumps(report, indent=1, ensure_ascii=False))
    raise SystemExit(1 if report['problems'] or law_changed or added_outside else 0)


def check_repo_doc(p: str) -> bool:
    sys.path.insert(0, str(HERE / 'upstream' if (HERE / 'upstream').exists() else HERE.parent))
    import test_repo
    return test_repo.is_doc_file(p)


if __name__ == '__main__':
    main()

"""Recreate costituzione/notes.json: the status of the transitional and final provisions that a constitutional law
declares spent.

    python -X utf8 tools/constitution/append.py

Reads, from this repository, normativa/legge-costituzionale/2002/1/art-001.md (Legge costituzionale 23 ottobre
2002, n. 1, from Normattiva) and costituzione/allegati/allegato-xiii.md, checks that the quoted sentence occurs in
both (whitespace normalised; "N/N"), and writes notes.json: XIII disposizione transitoria e finale, commi primo e
secondo, spent ("esauriscono i loro effetti") from 2002-11-10, the law's entry into force as Normattiva dates it.
The other transitional provisions (I-XII) are not listed: no instrument declares them spent. Adds one line about
notes.json to costituzione/README.md. Standard library only; git is used to read the two files from HEAD.
Commit with Kind: documentation.
"""
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QUOTE = ('I commi primo e secondo della XIII disposizione transitoria e finale della Costituzione esauriscono i loro '
         'effetti a decorrere dalla data di entrata in vigore della presente legge costituzionale.')
LC = 'https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:legge.costituzionale:2002-10-23;1'
LINE = ('Status of the transitional and final provisions declared spent (XIII, commi 1-2, by Legge costituzionale '
        '1/2002): [notes.json](notes.json).')


def show(path):
    return subprocess.run(['git', '-C', str(ROOT), 'show', 'HEAD:' + path], capture_output=True, check=True
                          ).stdout.decode('utf-8')


def flat(s):
    return re.sub(r'\s+', ' ', s).strip()


def main():
    srcs = [show('normativa/legge-costituzionale/2002/1/art-001.md'), show('costituzione/allegati/allegato-xiii.md')]
    ok = sum(1 for s in srcs if QUOTE.rstrip('.') in flat(s))
    print('%d/%d sources carry the quoted sentence' % (ok, len(srcs)))
    if ok != len(srcs):
        raise SystemExit(1)
    data = {'status': [{'provision': 'XIII disposizione transitoria e finale, commi primo e secondo', 'state': 'spent',
                        'by': 'Legge costituzionale 23 ottobre 2002, n. 1, art. 1, comma 1', 'date': '2002-11-10',
                        'source': LC}],
            'notes': [{'provision': 'XIII disposizione transitoria e finale, commi primo e secondo',
                       'note': 'L. cost. 23 ottobre 2002, n. 1, art. 1, comma 1: "' + QUOTE + '"', 'source': LC}]}
    (ROOT / 'costituzione' / 'notes.json').write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n',
                                                      encoding='utf-8', newline='\n')
    readme = ROOT / 'costituzione' / 'README.md'
    s = readme.read_text(encoding='utf-8')
    if LINE not in s:
        readme.write_text(s.rstrip('\n') + '\n\n' + LINE + '\n', encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()

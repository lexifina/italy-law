"""Legge 27 maggio 1929, n. 810 (Patti lateranensi: Trattato, quattro allegati, Concordato) from Normattiva.

    python -X utf8 tools/constitution/lateranensi.py SRC_DIR OUT_DIR [--download]

--download opens the act on www.normattiva.it (for the session cookie), reads its list of articles and fetches each
article (`/atto/caricaArticolo?...`, the text in force) into SRC_DIR/NN.html with SRC_DIR/urls.txt. The script then
writes OUT_DIR as the repository lays out a law with annexed agreements (see normativa/legge/1985/121):
art-001.md .. art-004.md for the law, allegati/trattato/art-001.md .. art-027.md, allegati/allegato-i.md ..
allegato-iii.md, allegati/allegato-iv/art-001.md .. art-003.md and allegati/concordato/art-001.md .. art-045.md:
the text of Normattiva's `bodyTesto` block, one line per paragraph, with its AGGIORNAMENTO notes. It checks that
every file holds all the letters and digits of its source block, in order, and prints "N/N match".
"""
import html, os, re, sys, time, urllib.request, http.cookiejar

ACT = 'https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:legge:1929-05-27;810'
ROMAN = {1: 'i', 2: 'ii', 3: 'iii', 4: 'iv'}


def download(src):
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    op.addheaders = [('User-Agent', 'Mozilla/5.0')]
    page = op.open(ACT, timeout=60).read().decode('utf-8', 'replace')
    seen = {}
    for u in re.findall(r"showArticle\('(/atto/caricaArticolo\?[^']*)'", page):
        if 'imUpdate' in u:
            continue
        k = tuple(re.search(p + r'=(\d+)', u).group(1) for p in ('flagTipoArticolo', 'idArticolo', 'idSottoArticolo'))
        seen.setdefault(k, html.unescape(u))
    os.makedirs(src, exist_ok=True)
    open(os.path.join(src, 'urls.txt'), 'w').write('\n'.join(seen.values()))
    for i, u in enumerate(seen.values()):
        open(os.path.join(src, f'{i:02d}.html'), 'wb').write(op.open('https://www.normattiva.it' + u, timeout=60).read())
        time.sleep(0.5)


def body(s):
    i = s.index('<div class="bodyTesto">')
    j = s.index('<div class="d-flex justify-content-between px-5 my-2">', i)
    return s[i:j]


def to_text(b):
    b = re.sub(r'<div class="art_aggiornamento_separator-akn">[^<]*</div>', '\n-----------------\n', b)
    b = re.sub(r'(?i)<br\s*/?>|</div>|</h2>|</p>', '\n', b)
    t = html.unescape(re.sub(r'<[^>]+>', '', b)).replace('\xa0', ' ')
    return [' '.join(l.split()) for l in t.split('\n') if l.strip()]


def target(flag, art):
    flag, art = int(flag), int(art)
    if flag == 0:
        return f'art-{art:03d}.md'
    if flag == 1:
        return f'allegati/trattato/art-{art:03d}.md'
    if flag in (2, 3, 4):
        return f'allegati/allegato-{ROMAN[flag - 1]}.md'
    if flag == 5:
        return f'allegati/allegato-iv/art-{art:03d}.md'
    if flag == 6:
        return f'allegati/concordato/art-{art:03d}.md'
    raise ValueError(flag)


def build(src, out):
    urls = open(os.path.join(src, 'urls.txt')).read().split('\n')
    keep = lambda s: re.sub(r'\W', '', s)
    ok = 0
    for i, u in enumerate(urls):
        flag = re.search(r'flagTipoArticolo=(\d+)', u).group(1)
        art = re.search(r'idArticolo=(\d+)', u).group(1)
        b = body(open(os.path.join(src, f'{i:02d}.html'), encoding='utf-8').read())
        lines = to_text(b)
        p = os.path.join(out, target(flag, art))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        assert not os.path.exists(p), p
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n\n'.join(lines) + '\n')
        ok += keep(open(p, encoding='utf-8').read()) == keep(html.unescape(re.sub(r'<[^>]+>', '', b)))
    print(f'{ok}/{len(urls)} match')


if __name__ == '__main__':
    if '--download' in sys.argv:
        download(sys.argv[1])
    build(sys.argv[1], sys.argv[2])

#!/usr/bin/env python3
"""Merge list-ips*.txt + sources-ips.txt into all-ips.txt, and the same for hostnames.
Then merge the third-party lists named in list-consolidation.txt into
consolidated-hostnames.txt and consolidated-ips.txt (separate UniFi lists).

Usage: build.py <repo dir> <out dir>
Drops blanks, comments (# or !) and invalid entries; removes duplicates; sorts.
Fails (exit 1) if a sources-*.txt URL can't be fetched, so the last good dist stays.
A list-consolidation.txt URL that fails is skipped with a warning; the build
fails only if more than a quarter of them fail.
"""
import glob, ipaddress, os, re, sys, urllib.request

repo, out = sys.argv[1], sys.argv[2]
LABEL = re.compile(r'^(?!-)[a-z0-9-]{1,63}(?<!-)$')

def lines(text):
    for raw in text.splitlines():
        s = raw.strip()
        if s and not s.startswith(('#', '!')):
            yield s

def gather(kind):
    texts = {}
    for path in sorted(glob.glob(os.path.join(repo, f'list-{kind}*.txt'))):
        texts[os.path.basename(path)] = open(path, encoding='utf-8').read()
    src = os.path.join(repo, f'sources-{kind}.txt')
    if os.path.exists(src):
        for url in lines(open(src, encoding='utf-8').read()):
            texts[url] = fetch(url)
    return texts

def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'blocklist-build'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read().decode('utf-8', errors='replace')

def ip_key(s):
    n = ipaddress.ip_network(s, strict=False)
    return (n.version, int(n.network_address), n.prefixlen)

def write(outname, keep, key):
    items = sorted(keep, key=key)
    with open(os.path.join(out, outname), 'w', encoding='utf-8') as f:
        f.write('\n'.join(items) + '\n')
    return len(items)

def build(kind, check, key, outname):
    keep, bad = set(), []
    for name, text in gather(kind).items():
        n = 0
        for s in lines(text):
            v = check(s)
            if v:
                keep.add(v); n += 1
            else:
                bad.append(f'{name}: {s}')
        print(f'{outname}: {n} from {name}')
    print(f'{outname}: {write(outname, keep, key)} unique, {len(bad)} dropped')
    for b in bad:
        print(f'  dropped {b}')

def check_ip(s):
    try:
        n = ipaddress.ip_network(s, strict=False)
    except ValueError:
        return None
    # UniFi drops "x.x.x.x/32": write single hosts as a bare address.
    return str(n.network_address) if n.prefixlen == n.max_prefixlen else str(n)

def check_host(s):
    h = s.lower().rstrip('.')
    return h if '.' in h and all(LABEL.match(x) for x in h.split('.')) else None

SINK = {'0.0.0.0', '127.0.0.1', '::', '::1'}
NOT_HOSTS = {'localhost.localdomain', 'local', 'broadcasthost', 'ip6-localhost', 'ip6-loopback'}
ADBLOCK = re.compile(r'^\|\|([a-z0-9.-]+)\^?$', re.I)

def entry(s):
    """One line of a third-party list -> ('ip'|'host', value) or None.
    Reads plain names/IPs, hosts files (0.0.0.0 name), adblock (||name^) and RPZ (name CNAME .)."""
    s = s.split('#', 1)[0].strip()
    if not s or s[0] in '!;[$@':   # comments, [Adblock Plus], RPZ header, @@ exceptions
        return None
    p = s.split()
    if s.startswith('||'):
        m = ADBLOCK.match(s)       # rules with $options or paths aren't plain domain blocks
        s = m.group(1) if m else None
    elif len(p) >= 2 and p[0] in SINK:
        s = p[1]
    elif len(p) >= 3 and p[1].upper() == 'CNAME':
        s = p[0]
    elif len(p) > 1:
        s = None
    if not s:
        return None
    v = check_ip(s)
    if v:
        return None if v in SINK else ('ip', v)
    h = check_host(s)
    return ('host', h) if h and h not in NOT_HOSTS else None

def consolidate():
    src = os.path.join(repo, 'list-consolidation.txt')
    urls = list(lines(open(src, encoding='utf-8').read())) if os.path.exists(src) else []
    hosts, ips, failed = set(), set(), []
    for url in urls:
        try:
            text = fetch(url)
        except Exception as e:
            failed.append(url)
            print(f'::warning::consolidation: skipped {url}: {e}')
            continue
        n = 0
        for s in lines(text):
            e = entry(s)
            if e:
                (ips if e[0] == 'ip' else hosts).add(e[1]); n += 1
        print(f'consolidated: {n} from {url}')
        if n == 0:
            print(f'::warning::consolidation: nothing usable in {url}')
    print(f'consolidated-hostnames.txt: {write("consolidated-hostnames.txt", hosts, lambda h: h)} unique')
    print(f'consolidated-ips.txt: {write("consolidated-ips.txt", ips, ip_key)} unique')
    if len(failed) * 4 > len(urls):
        sys.exit(f'consolidation: {len(failed)} of {len(urls)} sources failed; dist not updated')

os.makedirs(out, exist_ok=True)
build('ips', check_ip, ip_key, 'all-ips.txt')
build('hostnames', check_host, lambda h: h, 'all-hostnames.txt')
consolidate()

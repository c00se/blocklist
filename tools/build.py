#!/usr/bin/env python3
"""Merge list-ips*.txt + sources-ips.txt into all-ips.txt, and the same for hostnames.

Usage: build.py <repo dir> <out dir>
Drops blanks, comments (# or !) and invalid entries; removes duplicates; sorts.
Fails (exit 1) if a remote source can't be fetched, so the last good dist stays.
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
            with urllib.request.urlopen(url, timeout=60) as r:
                texts[url] = r.read().decode('utf-8')
    return texts

def ip_key(s):
    n = ipaddress.ip_network(s, strict=False)
    return (n.version, int(n.network_address), n.prefixlen)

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
    items = sorted(keep, key=key)
    with open(os.path.join(out, outname), 'w', encoding='utf-8') as f:
        f.write('\n'.join(items) + '\n')
    print(f'{outname}: {len(items)} unique, {len(bad)} dropped')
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

os.makedirs(out, exist_ok=True)
build('ips', check_ip, ip_key, 'all-ips.txt')
build('hostnames', check_host, lambda h: h, 'all-hostnames.txt')

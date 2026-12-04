#!/usr/bin/env python3
"""Build the UniFi block lists.

Usage: build.py <repo dir> <out dir>

Writes to <out dir>:
  all-ips.txt, all-hostnames.txt   the current live lists (fixed lists + sources-*.txt), unchanged
  ips-01.txt ...                   every IP, combined and split
  hostnames-01.txt ...             every hostname, combined and split
  summary.txt                      what went into which file

Combined lists, in priority order (an entry is kept at its first appearance):
  1. list-ips*.txt / list-hostnames*.txt   (fixed lists)
  2. URLs in sources-ips.txt / sources-hostnames.txt
  3. URLs in list-consolidation.txt        (any format; IPs and names sorted into the right list)
Duplicates are removed across all of them, names on c00se/whitelist are removed,
names on shared hosting platforms (shared-hosting.txt) are removed from every list,
and the result is split into files of at most SHARD entries. Earlier files hold the
higher-priority entries, so if UniFi can't take every file, attach them in order.

all-hostnames.txt and hostnames-01.txt (the file UniFi reads) also drop names that resolve
into a shared CDN's published ranges (Cloudflare, CloudFront, S3, Fastly, Google front ends):
UniFi blocks a name by its IPs, so one such name blocks every site on that CDN IP (Docker Hub,
2026-12-04). hostnames-01 is refilled from the next names in priority order, so it stays
full. Files 02 onwards aren't looked up (too many names). The names dropped are listed in
cdn-dropped.txt. Akamai publishes no ranges, so it isn't covered.

The whitelist is read from $WHITELIST_FILE when set (the Action checks out the private
c00se/whitelist there, Q6.1 B), else fetched from WHITELIST.

Fails (exit 1) if a sources-*.txt URL, the whitelist or a CDN range list can't be fetched,
so the last good dist stays. A list-consolidation.txt URL that fails is skipped with a warning; the build
fails only if more than a quarter of them fail.
"""
import glob, ipaddress, json, os, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

SHARD = 95_000   # UniFi: ~100k per list reported (unofficial); 5k margin
WHITELIST = 'https://raw.githubusercontent.com/c00se/whitelist/refs/heads/main/whitelist.txt'

repo, out = sys.argv[1], sys.argv[2]
LABEL = re.compile(r'^(?!-)[a-z0-9-]{1,63}(?<!-)$')
SINK = {'0.0.0.0', '127.0.0.1', '::', '::1'}
NOT_HOSTS = {'localhost', 'localhost.localdomain', 'local', 'broadcasthost', 'ip6-localhost', 'ip6-loopback'}
ADBLOCK = re.compile(r'^\|\|([a-z0-9.-]+)\^?$', re.I)

def lines(text):
    for raw in text.splitlines():
        s = raw.strip()
        if s and not s.startswith(('#', '!')):
            yield s

def read(path):
    return open(path, encoding='utf-8').read() if os.path.exists(path) else ''

def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'blocklist-build'})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read().decode('utf-8', errors='replace')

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

def ip_key(s):
    n = ipaddress.ip_network(s, strict=False)
    return (n.version, int(n.network_address), n.prefixlen)

def entry(s):
    """One line of any list -> ('ip'|'host', value) or None.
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

def shared_suffixes():
    return {x.split('#', 1)[0].strip().lower() for x in lines(read(os.path.join(repo, 'shared-hosting.txt')))} - {''}

SHARED = None

def is_shared(h):
    parts = h.split('.')
    return any('.'.join(parts[i:]) in SHARED for i in range(len(parts) - 1))

# ---- shared CDN ranges (published by each vendor) ----

DOH = 'https://cloudflare-dns.com/dns-query?type=A&name='
LOOKUP_THREADS = 64

def cdn_ranges():
    """[(cdn, network)] from the vendors' own lists. Google: goog.json minus cloud.json,
    i.e. Google's shared front ends, not customers' dedicated Cloud IPs."""
    nets = [('Cloudflare', s) for s in json.loads(fetch('https://api.cloudflare.com/client/v4/ips'))['result']['ipv4_cidrs']]
    aws = json.loads(fetch('https://ip-ranges.amazonaws.com/ip-ranges.json'))
    nets += [('CloudFront', p['ip_prefix']) for p in aws['prefixes'] if p['service'] == 'CLOUDFRONT']
    nets += [('S3', p['ip_prefix']) for p in aws['prefixes'] if p['service'] == 'S3']
    nets += [('Fastly', s) for s in json.loads(fetch('https://api.fastly.com/public-ip-list'))['addresses']]
    v4 = lambda url: [p['ipv4Prefix'] for p in json.loads(fetch(url))['prefixes'] if 'ipv4Prefix' in p]
    nets += [('Google', s) for s in v4('https://www.gstatic.com/ipranges/goog.json')]
    span = lambda s: (int((n := ipaddress.ip_network(s)).network_address), int(n.broadcast_address))
    nets = [(k, *span(n)) for k, n in nets if ':' not in n]
    cloud = [span(s) for s in v4('https://www.gstatic.com/ipranges/cloud.json')]
    return nets, cloud

def resolve(h):
    """IPv4 addresses for h, [] if none, None if the lookup failed."""
    req = urllib.request.Request(DOH + urllib.parse.quote(h), headers={'accept': 'application/dns-json'})
    for _ in range(2):
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.load(r)
            return [a['data'] for a in d.get('Answer', []) if a.get('type') == 1]
        except Exception:
            pass
    return None

def cdn_of(ips, ranges):
    nets, cloud = ranges
    for ip in ips:
        try:
            a = int(ipaddress.IPv4Address(ip))
        except ValueError:
            continue
        for k, lo, hi in nets:
            if lo <= a <= hi and not (k == 'Google' and any(c0 <= a <= c1 for c0, c1 in cloud)):
                return k, ip
    return None

def drop_cdn(names, ranges):
    """-> (names kept, {name: 'CDN ip'} dropped, lookups failed)."""
    with ThreadPoolExecutor(LOOKUP_THREADS) as ex:
        answers = dict(zip(names, ex.map(resolve, names)))
    dropped, failed = {}, 0
    for h, ips in answers.items():
        if ips is None:
            failed += 1          # can't tell: keep blocking it, as before
        elif (hit := cdn_of(ips, ranges)):
            dropped[h] = f'{hit[0]} {hit[1]}'
    return [h for h in names if h not in dropped], dropped, failed

def cdn_fill(items, ranges):
    """Look names up in priority order until SHARD of them are off CDNs, so file 01 stays
    full. -> (items with those CDN names removed, dropped, lookups failed). Names past
    the first file are returned unchecked."""
    kept, dropped, failed, i = [], {}, 0, 0
    while len(kept) < SHARD and i < len(items):
        batch = items[i:i + SHARD - len(kept) + 2_000]
        i += len(batch)
        k, d, f = drop_cdn(batch, ranges)
        kept += k; dropped.update(d); failed += f
    return kept + items[i:], dropped, failed

def write(name, items):
    with open(os.path.join(out, name), 'w', encoding='utf-8') as f:
        f.write('\n'.join(items) + '\n')

# ---- live lists: unchanged behaviour (UniFi syncs these today) ----

def gather(kind):
    texts = {}
    for path in sorted(glob.glob(os.path.join(repo, f'list-{kind}*.txt'))):
        texts[os.path.basename(path)] = read(path)
    for url in lines(read(os.path.join(repo, f'sources-{kind}.txt'))):
        texts[url] = fetch(url)
    return texts

def build_live(texts, check, key, outname, cdn=None):
    keep, bad, shared = set(), [], 0
    for name, text in texts.items():
        n = 0
        for s in lines(text):
            v = check(s)
            if v and check is check_host and is_shared(v):
                shared += 1
            elif v:
                keep.add(v); n += 1
            else:
                bad.append(f'{name}: {s}')
        print(f'{outname}: {n} from {name}')
    items, dropped = sorted(keep, key=key), {}
    if cdn is not None:
        items, dropped, failed = drop_cdn(items, cdn)
        print(f'{outname}: {len(dropped)} on shared CDN IPs dropped (cdn-dropped.txt), {failed} lookups failed (kept)')
    write(outname, items)
    print(f'{outname}: {len(items)} unique, {len(bad)} dropped, {shared} on shared hosting dropped')
    for b in bad:
        print(f'  dropped {b}')
    return dropped

# ---- combined, de-duplicated, split lists ----

class Combined:
    def __init__(self):
        self.order = {'ip': {}, 'host': {}}   # value -> source; dict keeps first-seen order
        self.added = []                       # (source, ips added, hosts added)

    def add(self, source, text, check=None):
        n = {'ip': 0, 'host': 0}
        for s in lines(text):
            e = entry(s)
            if not e or (check and e[0] != check):
                continue
            if e[1] not in self.order[e[0]]:
                self.order[e[0]][e[1]] = source; n[e[0]] += 1
        self.added.append((source, n['ip'], n['host']))
        print(f'combined: +{n["ip"]} ips, +{n["host"]} hostnames from {source}')

    def split(self, kind, prefix, key, drop=frozenset(), items=None):
        if items is None:
            items = [v for v in self.order[kind] if v not in drop]
        files = []
        for i in range(0, max(len(items), 1), SHARD):
            chunk = items[i:i + SHARD]
            name = f'{prefix}-{len(files) + 1:02d}.txt'
            write(name, sorted(chunk, key=key))
            files.append((name, len(chunk), self.order[kind][chunk[0]] if chunk else '-',
                          self.order[kind][chunk[-1]] if chunk else '-'))
        return len(items), files

SHARED = shared_suffixes()
os.makedirs(out, exist_ok=True)
ips_texts, host_texts = gather('ips'), gather('hostnames')
build_live(ips_texts, check_ip, ip_key, 'all-ips.txt')
CDN = cdn_ranges()
cdn_dropped = build_live(host_texts, check_host, lambda h: h, 'all-hostnames.txt', CDN)

c = Combined()
for name, text in ips_texts.items():
    c.add(name, text, 'ip')
for name, text in host_texts.items():
    c.add(name, text, 'host')

urls = list(lines(read(os.path.join(repo, 'list-consolidation.txt'))))
failed = []
for url in urls:
    try:
        text = fetch(url)
    except Exception as e:
        failed.append(url)
        print(f'::warning::consolidation: skipped {url}: {e}')
        continue
    c.add(url, text)
    if c.added[-1][1] + c.added[-1][2] == 0:
        print(f'::warning::consolidation: nothing new in {url}')
if len(failed) * 4 > len(urls):
    sys.exit(f'consolidation: {len(failed)} of {len(urls)} sources failed; dist not updated')

wl_file = os.environ.get('WHITELIST_FILE')
wl_text = open(wl_file, encoding='utf-8').read() if wl_file else fetch(WHITELIST)
allow = {h for h in (check_host(s) for s in lines(wl_text)) if h}
removed = [h for h in c.order['host'] if h in allow]
shared = {h for h in c.order['host'] if is_shared(h)}
for old in glob.glob(os.path.join(out, 'ips-*.txt')) + glob.glob(os.path.join(out, 'hostnames-*.txt')):
    os.remove(old)
n_ip, ip_files = c.split('ip', 'ips', ip_key)
hosts, cdn01, cdn_failed = cdn_fill([h for h in c.order['host'] if h not in allow and h not in shared], CDN)
cdn_dropped.update(cdn01)
write('cdn-dropped.txt', [f'{h}\t{v}' for h, v in sorted(cdn_dropped.items())])
print(f'hostnames-01: {len(cdn01):,} on shared CDN IPs dropped, {cdn_failed} lookups failed (kept)')
n_host, host_files = c.split('host', 'hostnames', lambda h: h, items=hosts)

summary = [f'Combined lists, at most {SHARD:,} entries per file. Attach files in order.', '',
           'file\tentries\tfirst source\tlast source']
summary += [f'{f}\t{n}\t{a}\t{b}' for f, n, a, b in ip_files + host_files]
summary += ['', f'ips: {n_ip:,} unique in {len(ip_files)} file(s)',
            f'hostnames: {n_host:,} unique in {len(host_files)} file(s); '
            f'{len(removed)} removed because whitelisted, {len(shared):,} because on shared hosting, '
            f'{len(cdn01):,} from file 01 because on a shared CDN IP (cdn-dropped.txt)', '',
            'source\tnew ips\tnew hostnames']
summary += [f'{s}\t{i}\t{h}' for s, i, h in c.added]
summary += [f'{u}\tSKIPPED (fetch failed)\t' for u in failed]
write('summary.txt', summary)
print('\n'.join(summary[:len(ip_files) + len(host_files) + 6]))

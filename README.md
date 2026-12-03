# blocklist

IP and hostname block lists for the UniFi gateway (UCG Fiber). UniFi blocks them from every internal network. [c00se/whitelist](https://github.com/c00se/whitelist) holds the exceptions.

| Contents | |
|---|---|
| [1](#1) | Links in use |
| [2](#2) | How it works |
| [3](#3) | Adding to a list |
| [4](#4) | File format |
| [5](#5) | Limits and known problems |
| [6](#6) | Run the build locally |

&nbsp;

## 1

**Links in use.** UniFi syncs these three URLs every 24 h, as Dynamic Network Lists.

| UniFi list | URL UniFi syncs | Used by |
|---|---|---|
| `IP-BLOCKLIST` (IPv4) | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/all-ips.txt | E-03a: block |
| `DOM-BLOCKLIST` (Domain) | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/all-hostnames.txt | E-03b: block |
| `DOM-WHITELIST` (Domain) | https://raw.githubusercontent.com/c00se/whitelist/refs/heads/main/whitelist.txt | E-00: allow |

The build also publishes two consolidated lists. They are **not in UniFi yet**: see [5](#5) before adding them.

| UniFi list (to make) | URL | Contents on 2026-12-03 |
|---|---|---|
| `DOM-CONSOLIDATED` (Domain) | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/consolidated-hostnames.txt | 1,370,849 hostnames, 29 MB |
| `IP-CONSOLIDATED` (IPv4) | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/consolidated-ips.txt | 7 IPs |

Don't edit the `dist` branch: the build overwrites it.

&nbsp;

## 2

**How it works.**

```mermaid
flowchart LR
  A["main: list-ips*.txt<br/>+ URLs in sources-ips.txt"] --> B["build Action<br/>tools/build.py"]
  C["main: list-hostnames*.txt<br/>+ URLs in sources-hostnames.txt"] --> B
  B --> D["dist: all-ips.txt"]
  B --> E["dist: all-hostnames.txt"]
  D -->|every 24 h| F["UniFi IP-BLOCKLIST"]
  E -->|every 24 h| G["UniFi DOM-BLOCKLIST"]
  W["c00se/whitelist<br/>whitelist.txt"] -->|every 24 h| H["UniFi DOM-WHITELIST"]
  K["main: URLs in<br/>list-consolidation.txt"] --> B
  B --> X["dist: consolidated-hostnames.txt<br/>+ consolidated-ips.txt"]
```

| Step | What happens |
|---|---|
| Build | `tools/build.py` merges every `list-ips*.txt` with the raw URLs in `sources-ips.txt` (today houseofbugs `udm-ips.txt`), and the same for hostnames. It drops blank lines, comments (`#`, `!`), invalid lines and duplicates, sorts, and writes single IPs without `/32` (UniFi drops that form). The run log lists every dropped line |
| Consolidate | The same run fetches every URL in `list-consolidation.txt` and reads any common format: plain names or IPs, hosts files (`0.0.0.0 name`), adblock (`\|\|name^`) and RPZ (`name CNAME .`). Names go to `consolidated-hostnames.txt`, IPs to `consolidated-ips.txt`. A URL that fails is skipped with a warning (that list's entries drop out until it works again); if more than a quarter fail, the run fails and `dist` keeps the last good build |
| When | On every push to `main`, daily at 02:17 AWST, and on demand (Actions → build → Run workflow). If a remote source can't be fetched, the run fails and `dist` keeps the last good build |
| UniFi | Each Dynamic list re-reads its URL every 24 h. To pull now: Settings → Networks → Network Lists → the list → **Update Now**. raw.githubusercontent.com caches files for about 5 minutes, so wait that long after a change |
| Policies | One policy per internal zone, because UniFi takes one source zone and one list per policy: 13 zones × 3 = 39. In each zone the order is the zone's own rules, then E-00 (allow `DOM-WHITELIST`), E-03a (block `IP-BLOCKLIST`), E-03b (block `DOM-BLOCKLIST`), then the zone default. New policies land at the bottom; reorder them under Policy Engine → Zones → the zone's External cell → Reorder |

Zones covered: Internal, Vpn, Agents, Cameras, Hardware, IoT, Kids, Media, Mgmt, Retired, Services, Trusted, Untrusted. The full rules and change records are in `c00se/projects`: `network/unifi/3-reference/firewall-rules.md`, and the Task 6 record for 2026-12-03.

&nbsp;

## 3

**Adding to a list.**

| To | Do |
|---|---|
| Block an IP or range | Add it to any `list-ips*.txt` (or make a new `list-ips-<name>.txt`) |
| Block a hostname | Add it to any `list-hostnames*.txt` (or make a new `list-hostnames-<name>.txt`) |
| Pull in someone else's list | Add its raw URL to `sources-ips.txt` or `sources-hostnames.txt` (goes into the live lists), or to `list-consolidation.txt` (goes into the consolidated lists). Use the raw URL, not a `github.com/.../blob/` page |
| Unblock something | Add a hostname to [c00se/whitelist](https://github.com/c00se/whitelist) `whitelist.txt` |

Nothing changes in UniFi. Only files whose names start with `list-ips` or `list-hostnames` are merged into the live lists. `list-consolidation.txt` is a list of URLs, merged only into the consolidated lists.

&nbsp;

## 4

**File format.** One entry per line.

| List | Accepted | Dropped |
|---|---|---|
| IPs | IPv4 address or CIDR (`1.2.3.0/24`) | Ranges (`a-b`), hostnames. IPv6 passes the build, but `IP-BLOCKLIST` is IPv4 |
| Hostnames | Plain name (`ads.example.com`) | Wildcards, `0.0.0.0 host` lines, adblock syntax (`\|\|x^`), names with `_` (UniFi rejects them) |

&nbsp;

## 5

**Limits and known problems.**

- **The hostname block works by IP.** UniFi adds the IPs a blocked name resolves to, so **every site on a shared CDN IP is blocked too**. On 2026-12-03, `analytics.plex.tv` took out `clients.plex.tv` and Plex's metadata servers (same Cloudflare IPs); iCloud, Google Play and the 7plus CDN broke the same way. The fix is to whitelist a name on that IP. With about 49k names, expect more of these.
- Both domain lists learn IPs only from lookups made through the gateway. DNS over HTTPS, or a device's cached answer, gets past them.
- E-00 only allows an IP once a whitelisted name has resolved to it, so a whitelisted site works only after its name has been looked up recently.
- **The consolidated hostname list is 28× the live one** (1.37M names against 49k). UniFi may refuse it, and the CDN problem above scales with it. The biggest parts are RPiList-Malware (762k) and hagezi TIF mini (167k); without those it is about 541k. Add it as its own list and policy (E-03c, below E-03b) so it can be turned off on its own.
- **`consolidated-ips.txt` holds shared IPs.** All 7 come from SpotifyAdBlock, including `151.101.38.248` (Fastly) and `172.217.20.98` (Google). Blocking them by IP blocks every site on them.
- `urlhaus.abuse.ch` hostfile is commented out in `list-consolidation.txt`: it returns 410 since 2026-10-21 and now needs an abuse.ch Auth-Key.
- Sizes on 2026-12-03: 9,500 IPs and 49,172 hostnames (UniFi accepted both). The largest size UniFi will take is untested.

&nbsp;

## 6

**Run the build locally.**

```bash
python3 tools/build.py . /tmp/blocklist-dist
```

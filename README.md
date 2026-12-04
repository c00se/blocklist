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
| `DOM-BLOCKLIST` (Domain) | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/hostnames-01.txt | E-03b: block (since 2026-12-04 03:55 UTC; was `all-hostnames.txt`) |
| `DOM-WHITELIST` (Domain) | https://raw.githubusercontent.com/c00se/whitelist/refs/heads/main/whitelist.txt | E-00: allow |

**Moving to `c00se/unifi-lists` (Q6.1 B, 2026-12-04).** This repo and `c00se/whitelist` go private; the build pushes only the files UniFi reads to the public, output-only [c00se/unifi-lists](https://github.com/c00se/unifi-lists) (`summary.txt` and `cdn-dropped.txt` stay here). Same file names, new base URL: `https://raw.githubusercontent.com/c00se/unifi-lists/refs/heads/main/<file>`, `whitelist.txt` included. It runs once the `UNIFI_LISTS_TOKEN` secret is set; until then the URLs above stay live. Steps: [Task 6, Q6.1](https://github.com/c00se/projects/blob/main/00-TO-DO/01-dev/06-unifi-network/README.md#questions).

The build also publishes **combined lists**: the fixed lists, `sources-*.txt` and every URL in `list-consolidation.txt`, merged into one set, de-duplicated, minus the whitelist, then split into files of at most 95,000 entries. They are **not in UniFi yet**: see [5](#5).

| Files on `dist` | URL pattern | On 2026-12-03 |
|---|---|---|
| `ips-01.txt` … | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/ips-01.txt | 9,507 IPs in 1 file |
| `hostnames-01.txt` … | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/hostnames-01.txt | 1,370,811 names in 15 files |
| `summary.txt` | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/summary.txt | Which sources landed in which file, and what each source added |
| `cdn-dropped.txt` | https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/cdn-dropped.txt | Names left out of `all-hostnames.txt` and `hostnames-01.txt` because they resolve to a shared CDN IP, with the CDN and IP ([5](#5)) |

Files are filled in priority order (your fixed lists, then `sources-*.txt`, then `list-consolidation.txt` top to bottom), so `-01` always holds the most important entries. Attach them in order, as many as UniFi will take. A name appears in exactly one file.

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
  W -->|names removed| B
  B --> X["dist: ips-NN.txt + hostnames-NN.txt<br/>(combined, split at 95k)"]
```

| Step | What happens |
|---|---|
| Build | `tools/build.py` merges every `list-ips*.txt` with the raw URLs in `sources-ips.txt` (today houseofbugs `udm-ips.txt`), and the same for hostnames. It drops blank lines, comments (`#`, `!`), invalid lines and duplicates, sorts, and writes single IPs without `/32` (UniFi drops that form). The run log lists every dropped line |
| Combine | The same run reads every source again into one ordered set: fixed lists, then `sources-*.txt`, then each URL in `list-consolidation.txt`. Any common format is read: plain names or IPs, hosts files (`0.0.0.0 name`), adblock (`\|\|name^`), RPZ (`name CNAME .`). IPs and names go to their own list wherever they came from. Each entry is kept once, at its first appearance; whitelisted names are removed; the result is split into `-01`, `-02` … of at most 95,000. A consolidation URL that fails is skipped with a warning (its entries drop out until it works again); if more than a quarter fail, or a `sources-*.txt` URL or the whitelist fails, the run fails and `dist` keeps the last good build |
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
| Pull in someone else's list | Add its raw URL to `sources-ips.txt` or `sources-hostnames.txt` (goes into the live lists), or to `list-consolidation.txt` (goes into the combined lists only; its position in the file sets its priority). Use the raw URL, not a `github.com/.../blob/` page |
| Unblock something | Add a hostname to [c00se/whitelist](https://github.com/c00se/whitelist) `whitelist.txt` |

Nothing changes in UniFi. Only files whose names start with `list-ips` or `list-hostnames` are merged into the live lists. `list-consolidation.txt` is a list of URLs, merged only into the combined lists.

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
- **Names on shared CDN IPs are left out of `all-hostnames.txt` and `hostnames-01.txt`** (2026-12-04, after `*.cloudfront.net` names took out Docker Hub's downloads on `13.35.147.x`, the same IPs as `unifi.ui.com`). The build looks up each name (Cloudflare DoH, IPv4) and drops it if an address is in a range the CDN publishes: Cloudflare, CloudFront, S3, Fastly, Google front ends (`goog.json` minus `cloud.json`). `hostnames-01` is refilled from the next names in priority order, so it stays at 95,000. The first build with it (2026-12-04) dropped 22,495 names while filling `hostnames-01`: Cloudflare 18,500, CloudFront 2,869, Google 675, S3 263, Fastly 190. A scan that day found about 570 names in the old `hostnames-01` on the same IP as Docker Hub, UniFi's cloud login, Google APIs, Tailscale's site or Debian mirrors. The list is in `cdn-dropped.txt` on `dist`. **Not covered:** Akamai (no published list), names that move onto a CDN between builds (the daily build catches them), and `hostnames-02` onwards (too many names to look up; not in UniFi). A name whose lookup fails stays blocked.
- Both domain lists learn IPs only from lookups made through the gateway. DNS over HTTPS, or a device's cached answer, gets past them.
- E-00 only allows an IP once a whitelisted name has resolved to it, so a whitelisted site works only after its name has been looked up recently.
- **UniFi can't take every combined file.** Reported limits (community and feed vendors, not Ubiquiti, untested here): about 100,000 entries per list and 500,000 across all lists on the gateway. That fits about 4 hostname files next to `ips-01` and the whitelist; files 05–15 (including all of RPiList-Malware, 702k names) won't fit. Over the limit, reports differ: truncated with a warning, or an error.
- **Moving to the combined lists:** `hostnames-01` already contains everything in `DOM-BLOCKLIST` (minus whitelisted names), and `ips-01` everything in `IP-BLOCKLIST`. Repoint those two lists at `-01` rather than adding them alongside, or the same entries count twice against the 500k. Each extra hostname file needs its own list and 13 policies (E-03c, E-03d …, below E-03b).
- **The CDN problem above scales with the number of names attached.**
- **Shared hosting platforms are never blocked by name.** `shared-hosting.txt` lists platforms whose sites share a few IPs (GitHub Pages, Cloudflare Pages/Workers, Vercel, Netlify, Firebase, Blogger, Weebly …). Any name under them is dropped from every list, live and combined: blocking one `*.github.io` phishing page by IP blocks all of GitHub Pages. 2026-12-03: 41,295 names dropped from the combined lists, 24 from the live list. Add a platform there when a block takes out a whole platform. 2026-12-04: also CloudFront (`cloudfront.net`, 123 names in `hostnames-01`; they blocked Docker Hub and share IPs with `unifi.ui.com`) and services this network depends on: GitHub, Docker, Anthropic (their telemetry names sit on the service's own IPs).
- **`ips-01` includes 7 IPs from list-consolidation sources** (SpotifyAdBlock, RedFoxAU), among them `151.101.38.248` (Fastly) and `172.217.20.98` (Google). Blocking them by IP blocks every site on them.
- `urlhaus.abuse.ch` hostfile is commented out in `list-consolidation.txt`: it returns 410 since 2026-10-21 and now needs an abuse.ch Auth-Key.
- Sizes on 2026-12-03: 9,500 IPs and 49,172 hostnames (UniFi accepted both). The largest size UniFi will take is untested.

&nbsp;

## 6

**Run the build locally.**

```bash
python3 tools/build.py . /tmp/blocklist-dist
```

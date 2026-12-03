# blocklist

IP and hostname block lists for the UniFi gateway. UniFi syncs the combined files every 24 h as Dynamic Network Lists.

| You edit | Built into (on the `dist` branch) | UniFi list |
|---|---|---|
| `list-ips*.txt`, URLs in `sources-ips.txt` | [`all-ips.txt`](https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/all-ips.txt) | `IP-BLOCKLIST` |
| `list-hostnames*.txt`, URLs in `sources-hostnames.txt` | [`all-hostnames.txt`](https://raw.githubusercontent.com/c00se/blocklist/refs/heads/dist/all-hostnames.txt) | `DOM-BLOCKLIST` |

&nbsp;

## How it works

The `build` Action runs `tools/build.py` on every push to `main`, daily at 02:17 AWST, and on demand (Actions → build → Run workflow). It merges the files, drops blanks, comments (`#`, `!`), invalid entries and duplicates, sorts, and force-pushes the two files to `dist`. The run log lists every dropped line. If a remote source can't be fetched, the run fails and `dist` keeps the last good build.

So a new file or source needs no change in UniFi: name it `list-ips-<anything>.txt` or `list-hostnames-<anything>.txt`, or add a raw URL to the `sources-*.txt` file.

&nbsp;

## Format

| List | One per line | Not accepted |
|---|---|---|
| IPs | IPv4 or IPv6 address, or CIDR (`1.2.3.0/24`) | Ranges (`a-b`), hostnames |
| Hostnames | Plain name (`ads.example.com`); covers that name only | Wildcards, `0.0.0.0 host` lines, adblock syntax (`\|\|x^`), underscores (UniFi drops them) |

UniFi blocks these from every internal zone (policies `E-03a`/`E-03b` in `c00se/projects`, Task 6).

&nbsp;

## Run locally

```bash
python3 tools/build.py . /tmp/blocklist-dist
```

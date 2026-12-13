#!/usr/bin/env python3
"""Daily ALL Stars guide finder.

Reads channels-without-epg.tsv, downloads the free guide files, and for each channel looks for a
guide that is certainly the same channel in the same country (or a world-wide streaming service):
  0. a guide found by hand (hints.tsv) or grabbed today with the iptv-org/epg grabber (grab/), or
  1. the channel's tvg-id matches the guide's channel id (same name and same country), or
  2. the channel's name matches exactly one channel name in that country's guides.
The guide must also have programmes for it in the next 24 hours. Anything less certain is skipped,
because a channel with no guide is better than one showing the wrong times.

Matches are added to guide-map.tsv (the lines already there are never changed) and the channel is
taken off channels-without-epg.tsv. A short summary goes to report.md.
"""
import gzip
import io
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

MAP = "guide-map.tsv"
WANT = "channels-without-epg.tsv"
REPORT = "report.md"
HINTS = "hints.tsv"
# The guide the iptv-org/epg grabber made today (see grab/), and where the apps download it
GRABBED = "guides/grabbed.xml.gz"
GRABBED_URL = "https://raw.githubusercontent.com/olnetuk-beep/allstars-epg/guides/grabbed.xml.gz"
UA = {"User-Agent": "ALL Stars guide finder"}

EPGSHARE = "https://epgshare01.online/epgshare01/"
EPGPW = "https://epg.pw/xmltv/"
MJH = "https://i.mjh.nz/"
# Matt Huisman's guides, by country (codes as in channels-without-epg.tsv)
MJH_BY_COUNTRY = {
    "US": ["Roku/all", "PlutoTV/us", "SamsungTVPlus/us", "Plex/us", "PBS/all"],
    "UK": ["PlutoTV/gb", "SamsungTVPlus/gb", "Plex/gb"],
    "CA": ["PlutoTV/ca", "SamsungTVPlus/ca", "Plex/ca"],
    "AU": ["au/all/epg", "Plex/au", "SamsungTVPlus/au"],
    "NZ": ["nz/epg", "Plex/nz"],
    "IN": ["SamsungTVPlus/in"],
}
# epgshare01 files that are not one country (streaming services shown the same everywhere)
NOT_COUNTRY = {"DUMMY"}
# epg.pw uses GB for the UK
EPGPW_CODE = {"UK": "GB"}


def fetch(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(5)
    print(f"  could not download {url}: {err}", file=sys.stderr)
    return None


def plain(s):
    """'BBC Two HD' and 'BBC.Two.HD' both become 'bbctwo'."""
    s = s.lower().replace("&", "and")
    s = s.replace(".", " ")
    s = re.sub(r"\b(hd|sd|fhd|uhd|4k)\b", " ", s)
    return re.sub(r"[^a-z0-9+]", "", s)


def split_id(tvg):
    """'CPACEnglish.ca@SD' -> ('cpacenglish', 'ca'); ids without a 2-letter end -> (plain, '')."""
    tvg = tvg.split("@")[0]
    m = re.match(r"^(.*)\.([A-Za-z]{2})$", tvg)
    if m:
        return plain(m.group(1)), m.group(2).lower()
    return plain(tvg), ""


def read_guide(url, soon_from, soon_until):
    """Channel id -> (display names, has programmes in the next 24 hours)."""
    if url == GRABBED_URL:
        data = open(GRABBED, "rb").read() if os.path.exists(GRABBED) else None
    else:
        data = fetch(url)
    if not data:
        return None
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    chans, live = {}, set()
    try:
        for _, el in ET.iterparse(io.BytesIO(data), events=("end",)):
            if el.tag == "channel":
                cid = el.get("id", "")
                chans[cid] = [d.text.strip() for d in el.findall("display-name") if d.text]
                el.clear()
            elif el.tag == "programme":
                cid = el.get("channel", "")
                if cid not in live:
                    try:
                        start = datetime.strptime(el.get("start", ""), "%Y%m%d%H%M%S %z")
                        stop = datetime.strptime(el.get("stop", ""), "%Y%m%d%H%M%S %z")
                        if stop > soon_from and start < soon_until:
                            live.add(cid)
                    except ValueError:
                        pass
                el.clear()
    except ET.ParseError as e:
        print(f"  bad guide {url}: {e}", file=sys.stderr)
        return None
    return {cid: (names, cid in live) for cid, names in chans.items()}


def main():
    now = datetime.now(timezone.utc)
    soon = now + timedelta(hours=24)

    want_lines = open(WANT, encoding="utf-8").read().splitlines()
    head = [line for line in want_lines if line.startswith("#")]
    want = [line.split("\t") for line in want_lines if line and not line.startswith("#")]
    countries = sorted({w[2].upper() for w in want if len(w) > 2 and w[2]})

    map_lines = open(MAP, encoding="utf-8").read().splitlines()
    mapped = {tuple(line.split("\t")[:2]) for line in map_lines if line and not line.startswith("#")}

    hints = {}
    if os.path.exists(HINTS):
        for line in open(HINTS, encoding="utf-8"):
            f = line.rstrip("\n").split("\t")
            if len(f) >= 4 and not line.startswith("#"):
                hints.setdefault((f[0], f[1]), []).append((f[2], f[3]))

    # Which guide files to read: country -> urls, plus the world-wide ones
    listing = (fetch(EPGSHARE) or b"").decode("utf-8", "replace")
    by_country, world = {}, []
    for name in sorted(set(re.findall(r"epg_ripper_([A-Za-z0-9_]+)\.xml\.gz", listing))):
        code = re.sub(r"[0-9]+$", "", name).split("_")[0].upper()
        url = f"{EPGSHARE}epg_ripper_{name}.xml.gz"
        if code in NOT_COUNTRY:
            continue
        if len(code) == 2:
            by_country.setdefault(code, []).append(url)
        else:
            world.append(url)
    pw_listing = (fetch(EPGPW.rstrip("/").rsplit("/", 1)[0] + "/xmltv.html") or b"").decode("utf-8", "replace")
    pw_codes = set(re.findall(r"epg_([A-Z]{2})\.xml\.gz", pw_listing))
    for c in countries:
        code = EPGPW_CODE.get(c, c)
        if code in pw_codes:
            by_country.setdefault(c, []).append(f"{EPGPW}epg_{code}.xml.gz")
        for path in MJH_BY_COUNTRY.get(c, []):
            by_country.setdefault(c, []).append(f"{MJH}{path}.xml.gz")

    guides = {}

    def guide(url):
        """The guide's live channels, indexed by (id, country) and by plain name."""
        if url not in guides:
            print(f"reading {url}", flush=True)
            by_id, by_name, ids = {}, {}, set()
            for cid, (names, live) in (read_guide(url, now, soon) or {}).items():
                if not live:
                    continue
                ids.add(cid)
                by_id.setdefault(split_id(cid), cid)
                for n in set(plain(n) for n in names + [cid]):
                    by_name.setdefault(n, set()).add(cid)
            guides[url] = (by_id, by_name, ids)
        return guides[url]

    added, still = [], []
    for w in want:
        group, channel = w[0], w[1]
        country = w[2].upper() if len(w) > 2 else ""
        tvg = w[3] if len(w) > 3 else ""
        if (group, channel) in mapped:
            continue  # already has a guide
        id_base, id_cc = split_id(tvg) if tvg else ("", "")
        name = plain(channel)
        found = None

        # 0. A guide found by hand (hints.tsv), or today's grabbed guide has this exact tvg-id
        for url, cid in hints.get((group, channel), []):
            if cid in guide(url)[2]:
                found = (url, cid)
                break
        if not found and tvg and tvg in guide(GRABBED_URL)[2]:
            found = (GRABBED_URL, tvg)

        # 1. Same id and same country, in that country's guides or a world-wide one. A regional
        #    feed (AngelTV.in@Africa, FUELTV.pt@AU) can run other times, so only the main feed counts.
        feed = tvg.split("@")[1].lower() if "@" in tvg else ""
        main_feed = feed in ("", "sd", "hd", id_cc)
        if id_base and id_cc and main_feed:
            for url in by_country.get(country, []) + world:
                cid = guide(url)[0].get((id_base, id_cc))
                if cid:
                    found = (url, cid)
                    break

        # 2. The name matches exactly one live channel in this country's guides
        if not found and len(name) >= 4:
            hits = set()
            for url in by_country.get(country, []):
                for cid in guide(url)[1].get(name, ()):
                    hits.add((url, cid))
            # the same channel listed in several files is fine; different channels are not
            if hits and len({cid for _, cid in hits}) == 1:
                found = sorted(hits)[0]

        if found:
            added.append(f"{group}\t{channel}\t{found[0]}\t{found[1]}")
        else:
            still.append(w)

    if added:
        stamp = now.strftime("%d %b %Y")
        with open(MAP, "a", encoding="utf-8") as f:
            f.write(f"# Added by the daily job, {stamp}\n")
            f.write("\n".join(added) + "\n")
        with open(WANT, "w", encoding="utf-8") as f:
            f.write("\n".join(head + ["\t".join(w) for w in still]) + "\n")

    total = sum(1 for line in open(MAP, encoding="utf-8") if line.strip() and not line.startswith("#"))
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(f"# Daily guide check, {now:%d %b %Y %H:%M} UTC\n\n")
        f.write(f"- Channels with a guide in guide-map.tsv: {total}\n")
        f.write(f"- Found today: {len(added)}\n")
        f.write(f"- Still without a guide: {len(still)}\n")
        f.write(f"- Guide files read: {len(guides)} ({sum(1 for g in guides.values() if not g[0])} empty or could not be read)\n")
        if added:
            f.write("\n## Found today\n\n")
            f.writelines(f"- {a.split(chr(9))[0]} / {a.split(chr(9))[1]}\n" for a in added)
    print(f"found {len(added)}, still without {len(still)}")


if __name__ == "__main__":
    main()

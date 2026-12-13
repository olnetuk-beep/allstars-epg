#!/usr/bin/env python3
"""Daily schedule scraper for ALL Stars channels that no guide file covers.

Reads scrape/sources.tsv and downloads each channel's own published schedule:
  cablecast  <host> <channel id>  the public Cablecast API that many US town channels run on
  adultswim  <stream slug>        the schedule in the adultswim.com/streams/<slug> page
Writes guides/scraped.xml.gz (2 days ahead). A channel that got programmes today is added to
guide-map.tsv (lines already there are never changed) and taken off channels-without-epg.tsv.
A channel whose schedule can't be read today is simply left out, never guessed.
"""
import gzip
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape, quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SOURCES = os.path.join(HERE, "sources.tsv")
OUT = os.path.join(ROOT, "guides", "scraped.xml.gz")
MAP = os.path.join(ROOT, "guide-map.tsv")
WANT = os.path.join(ROOT, "channels-without-epg.tsv")
URL = "https://raw.githubusercontent.com/olnetuk-beep/allstars-epg/guides/scraped.xml.gz"
UA = {"User-Agent": "Mozilla/5.0 (ALL Stars guide)"}
DAYS = 2


def fetch(url):
    err = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(3)
    print(f"  could not download {url}: {err}", file=sys.stderr)
    return None


def cablecast(where, start, end):
    host, chan = where.split()
    base = f"https://{host}/cablecastapi/v1/scheduleitems"
    q = f"?channel={chan}&start={start:%Y-%m-%dT%H:%M:%S}Z&end={end:%Y-%m-%dT%H:%M:%S}Z&include=show"
    raw = fetch(base + q)
    if not raw:
        return []
    d = json.loads(raw)
    shows = {s["id"]: (s.get("cgTitle") or s.get("title") or "").strip() for s in d.get("shows", [])}
    items = [i for i in d.get("scheduleItems", []) if not i.get("deleted")]
    items.sort(key=lambda i: i["runDateTime"])
    progs = []
    for n, i in enumerate(items):
        t0 = datetime.fromisoformat(i["runDateTime"]).astimezone(timezone.utc)
        if n + 1 < len(items):
            t1 = datetime.fromisoformat(items[n + 1]["runDateTime"]).astimezone(timezone.utc)
        else:
            t1 = t0 + timedelta(minutes=30)
        title = shows.get(i.get("show"), "")
        # Skip the short bumpers, idents and PSAs between programmes
        if not title or i.get("runBump") or (t1 - t0) < timedelta(minutes=2):
            continue
        progs.append((t0, t1, title, ""))
    return progs


def adultswim(slug, start, end):
    raw = fetch(f"https://www.adultswim.com/streams/{slug}")
    if not raw:
        return []
    m = re.search(rb'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', raw, re.S)
    if not m:
        return []
    state = json.loads(m.group(1))["props"]["__REDUX_STATE__"]
    if slug not in {s.get("id") for s in state.get("streams", [])}:
        return []  # the site shows a different stream when it doesn't know this one
    marathon = state.get("marathon", {})
    if len(marathon) != 1:
        return []  # not sure which list is this stream's, so show nothing
    progs = []
    for e in next(iter(marathon.values())):
        t0 = datetime.fromtimestamp(e["startTime"] / 1000, timezone.utc)
        t1 = t0 + timedelta(seconds=float(e.get("duration") or 0))
        title = (e.get("seriesName") or "").strip()
        sub = (e.get("episodeName") or "").strip()
        if e.get("seasonNumber") and e.get("episodeNumber"):
            sub = f"S{e['seasonNumber']} E{e['episodeNumber']} {sub}".strip()
        if title and t1 > t0:
            progs.append((t0, t1, title, sub))
    return progs


METHODS = {"cablecast": cablecast, "adultswim": adultswim}


def chan_id(group, name):
    return "scr." + re.sub(r"[^a-z0-9]+", "-", f"{group} {name}".lower()).strip("-")


def main():
    now = datetime.now(timezone.utc)
    start, end = now - timedelta(hours=6), now + timedelta(days=DAYS)
    rows = [l.rstrip("\n").split("\t") for l in open(SOURCES, encoding="utf-8")
            if l.strip() and not l.startswith("#")]
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv generator-info-name="ALL Stars scraper">']
    got = []
    for group, name, method, where in rows:
        try:
            progs = METHODS[method](where, start, end)
        except Exception as e:  # noqa: BLE001
            print(f"  {name}: {e}", file=sys.stderr)
            progs = []
        progs = [p for p in progs if p[1] > start and p[0] < end]
        soon = [p for p in progs if p[0] < now + timedelta(hours=24) and p[1] > now]
        print(f"{name}: {len(progs)} programmes")
        if not soon:
            continue
        cid = chan_id(group, name)
        got.append((group, name, cid))
        xml.append(f"<channel id={quoteattr(cid)}><display-name>{escape(name)}</display-name></channel>")
        for t0, t1, title, sub in progs:
            xml.append(f"<programme start=\"{t0:%Y%m%d%H%M%S} +0000\" stop=\"{t1:%Y%m%d%H%M%S} +0000\" "
                       f"channel={quoteattr(cid)}><title>{escape(title)}</title>"
                       + (f"<sub-title>{escape(sub)}</sub-title>" if sub else "") + "</programme>")
    xml.append("</tv>")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8") as f:
        f.write("\n".join(xml) + "\n")

    # Point the apps at it: add new channels to guide-map.tsv, take them off channels-without-epg.tsv
    lines = open(MAP, encoding="utf-8").read().splitlines()
    have = {tuple(l.split("\t")[:2]) for l in lines if not l.startswith("#")}
    new = [f"{g}\t{n}\t{URL}\t{c}" for g, n, c in got if (g, n) not in have]
    if new:
        with open(MAP, "a", encoding="utf-8") as f:
            f.write("\n".join(new) + "\n")
    added = {(g, n) for g, n, _ in got}
    if os.path.exists(WANT):
        want = open(WANT, encoding="utf-8").read().splitlines()
        keep = [l for l in want if l.startswith("#") or tuple(l.split("\t")[:2]) not in added]
        if len(keep) != len(want):
            with open(WANT, "w", encoding="utf-8") as f:
                f.write("\n".join(keep) + "\n")
    print(f"scraped {len(got)} of {len(rows)} channels, {len(new)} new in guide-map.tsv")


if __name__ == "__main__":
    main()

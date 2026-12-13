#!/usr/bin/env python3
"""Makes grab/channels.xml for the iptv-org/epg grabber from grab/wanted.tsv.

Usage: make_channels.py <path to iptv-org/epg checkout>
Each channel's language and exact name are taken from that site's own channel list, so a site_id
the site no longer has is left out (and listed) instead of giving an empty or wrong guide.
"""
import glob
import os
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

epg = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
wanted = [l.rstrip("\n").split("\t") for l in open(os.path.join(here, "wanted.tsv"), encoding="utf-8")
          if l.strip() and not l.startswith("#")]

sites = {}
for tvg, site, site_id, name in wanted:
    if site not in sites:
        known = {}
        for path in glob.glob(os.path.join(epg, "sites", site, "*.channels.xml")):
            for ch in ET.parse(path).getroot().iter("channel"):
                known.setdefault(ch.get("site_id"), ch)
        sites[site] = known

out, missing = [], []
for tvg, site, site_id, name in wanted:
    ch = sites[site].get(site_id)
    if ch is None:
        missing.append(f"{site} {site_id} ({name})")
        continue
    out.append(f'  <channel site={quoteattr(site)} lang={quoteattr(ch.get("lang") or "en")} '
               f'xmltv_id={quoteattr(tvg)} site_id={quoteattr(site_id)}>{escape(ch.text or name)}</channel>')

with open(os.path.join(here, "channels.xml"), "w", encoding="utf-8") as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?>\n<channels>\n' + "\n".join(out) + "\n</channels>\n")
print(f"{len(out)} channels to grab, {len(missing)} no longer on their site")
for m in missing:
    print("  missing:", m)

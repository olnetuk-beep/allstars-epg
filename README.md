# ALL Stars TV guide list

TV guides for the ALL Stars channels that the usual guides miss.

- `guide-map.tsv`: which guide file, and which channel in it, gives the programmes for a channel.
  Columns: group, channel, guide file, channel id in it. The apps download this file.
- `channels-without-epg.tsv`: ALL Stars channels that still have no guide.
- `grab/wanted.tsv`: channels whose programmes are downloaded every day from TV listings sites with the
  [iptv-org/epg](https://github.com/iptv-org/epg) grabber (3 days ahead). The result is
  `grabbed.xml.gz` on the `guides` branch.
- `scrape/sources.tsv`: channels whose own published schedule is read every day by `scrape/scrape.py`
  (Cablecast town channels, Adult Swim streams). The result is `scraped.xml.gz` on the `guides` branch.
- `hints.tsv`: guides found by hand, added once they have programmes.
- `report.md`: what the last daily check found.

Every day a GitHub Action (`.github/workflows/daily.yml`) grabs the listings, then runs `update.py`, which
downloads the free guides (epgshare01.online, epg.pw, i.mjh.nz) and adds a channel to `guide-map.tsv`
only when the guide is certainly the same channel in the same country and has programmes for the next
day. A channel with no guide is better than one with the wrong times. Lines already in `guide-map.tsv`
are never changed.

Files for the apps:
- `https://raw.githubusercontent.com/olnetuk-beep/allstars-epg/main/guide-map.tsv`
- `https://raw.githubusercontent.com/olnetuk-beep/allstars-epg/guides/grabbed.xml.gz`
- `https://raw.githubusercontent.com/olnetuk-beep/allstars-epg/guides/scraped.xml.gz`

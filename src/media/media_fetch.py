#!/usr/bin/env python3
"""media_fetch.py - free, commercially usable stock media with a licence record for every asset.

Sources (licence written per asset to <outdir>/credits.json):
  video   Pixabay videos        Pixabay Content License (commercial OK, attribution not required)   needs PIXABAY_API_KEY
  photo   Pixabay photos        same licence                                                        needs PIXABAY_API_KEY
  sfx     Freesound             CC0 or CC BY only (never NC / Sampling+)                            needs FREESOUND_API_KEY
  wiki    Wikimedia Commons     PD / CC0 / CC BY / CC BY-SA only                                    no key
  nasa    NASA image library    public domain (NASA media guidelines)                               no key

Searches only queue files in <outdir>/pending.json; `fetch` downloads the queue in parallel straight from the CDN.

usage:
  python media_fetch.py video   "<query>" <outdir> [n]
  python media_fetch.py photo   "<query>" <outdir> [n] [horizontal|vertical|all]
  python media_fetch.py sfx     "<query>" <outdir> [n] [max_seconds]
  python media_fetch.py wiki    "<query>" <outdir> [n] [bitmap|video]
  python media_fetch.py nasa    "<query>" <outdir> [n] [image|video]
  python media_fetch.py fetch   <outdir>
  python media_fetch.py credits <outdir>     # description-ready credit block
Every asset gets {file, source, page, author, license, license_url, commercial_ok, attribution}.
Pixabay rules: cache what you use, no mass download, stay under 100 requests / 60 s.
"""
import json, os, re, subprocess, sys, urllib.parse, urllib.request

UA = {"User-Agent": os.environ.get("MEDIA_USER_AGENT", "ai-content-pipeline/1.0")}
OK_LIC = re.compile(r"(public domain|pd|cc0|cc[- ]by(-sa)?[- ]?[1-4]\.0|cc[- ]by(-sa)?$)", re.I)
FS_LIC = {"http://creativecommons.org/publicdomain/zero/1.0/": "CC0 1.0",
          "https://creativecommons.org/publicdomain/zero/1.0/": "CC0 1.0",
          "http://creativecommons.org/licenses/by/4.0/": "CC BY 4.0",
          "https://creativecommons.org/licenses/by/4.0/": "CC BY 4.0",
          "http://creativecommons.org/licenses/by/3.0/": "CC BY 3.0",
          "https://creativecommons.org/licenses/by/3.0/": "CC BY 3.0"}


def _key(name):
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(f"{name} is not set (export it or put it in your local .env)")
    return v


def _get(url, headers=None, raw=False):
    r = urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **(headers or {})}), timeout=60).read()
    return r if raw else json.loads(r)


def _pend(outdir, fn, url):
    p = os.path.join(outdir, "pending.json"); cur = json.load(open(p)) if os.path.exists(p) else {}
    cur[fn] = url; json.dump(cur, open(p, "w"), indent=1)


def _credit(outdir, rec):
    p = os.path.join(outdir, "credits.json"); cur = json.load(open(p)) if os.path.exists(p) else []
    cur = [c for c in cur if c["file"] != rec["file"]] + [rec]; json.dump(cur, open(p, "w"), indent=1)


def _dl(url, path):
    url = urllib.parse.quote(url, safe=":/~?&=%")
    if not (os.path.exists(path) and os.path.getsize(path) > 0):
        subprocess.run(["curl", "-sL", "--max-time", "300", "-A", UA["User-Agent"], "-o", path, url])
    return path


def fetch(outdir):
    p = os.path.join(outdir, "pending.json"); cur = json.load(open(p)) if os.path.exists(p) else {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda kv: _dl(kv[1], os.path.join(outdir, kv[0])), cur.items()))
    return {fn: os.path.getsize(os.path.join(outdir, fn)) if os.path.exists(os.path.join(outdir, fn)) else 0 for fn in sorted(cur)}


def video(q, outdir, n=3, min_dur=4):
    url = ("https://pixabay.com/api/videos/?key=" + _key("PIXABAY_API_KEY") + "&q=" + urllib.parse.quote_plus(q)
           + "&per_page=20&safesearch=true")
    got = []
    for h in _get(url).get("hits", []):
        if h["duration"] < min_dur: continue
        v = h["videos"].get("large") or h["videos"]["medium"]
        if not v.get("url"): v = h["videos"]["medium"]
        fn = f"pxb_{h['id']}.mp4"; _pend(outdir, fn, v["url"])
        _credit(outdir, dict(file=fn, source="Pixabay", query=q, page=h["pageURL"], author=h.get("user"),
                             license="Pixabay Content License", license_url="https://pixabay.com/service/license-summary/",
                             commercial_ok=True, attribution="not required", w=v["width"], h=v["height"], dur=h["duration"]))
        got.append(fn)
        if len(got) >= n: break
    return got


def photo(q, outdir, n=3, orientation="horizontal"):
    url = ("https://pixabay.com/api/?key=" + _key("PIXABAY_API_KEY") + "&image_type=photo&safesearch=true&per_page=20&orientation="
           + orientation + "&q=" + urllib.parse.quote_plus(q))
    got = []
    for h in _get(url).get("hits", []):
        src = h.get("largeImageURL") or h.get("webformatURL")
        if not src: continue
        fn = f"pxbimg_{h['id']}" + (os.path.splitext(src.split('?')[0])[1] or ".jpg")
        _pend(outdir, fn, src)
        _credit(outdir, dict(file=fn, source="Pixabay", query=q, page=h["pageURL"], author=h.get("user"),
                             license="Pixabay Content License", license_url="https://pixabay.com/service/license-summary/",
                             commercial_ok=True, attribution="not required (credit 'Pixabay' anyway)",
                             w=h.get("imageWidth"), h=h.get("imageHeight")))
        got.append(fn)
        if len(got) >= n: break
    return got


def sfx(q, outdir, n=3, max_s=15):
    filt = 'license:("Creative Commons 0" OR "Attribution") duration:[0 TO %s]' % max_s
    url = "https://freesound.org/apiv2/search/text/?" + urllib.parse.urlencode(dict(
        query=q, filter=filt, sort="rating_desc", page_size=20,
        fields="id,name,url,username,license,duration,previews,avg_rating,num_downloads"))
    got = []
    for r in _get(url, headers={"Authorization": "Token " + _key("FREESOUND_API_KEY")}).get("results", []):
        lic = FS_LIC.get(r["license"])
        if not lic: continue  # unknown / NC / Sampling+ -> skip
        fn = f"fs_{r['id']}.mp3"
        _pend(outdir, fn, r["previews"]["preview-hq-mp3"])
        _credit(outdir, dict(file=fn, source="Freesound", query=q, page=r["url"], author=r["username"], title=r["name"],
                             license=lic, license_url=r["license"], commercial_ok=True, dur=r["duration"],
                             attribution="not required (CC0)" if lic.startswith("CC0") else f'"{r["name"]}" by {r["username"]} ({r["url"]}), {lic}'))
        got.append(fn)
        if len(got) >= n: break
    return got


def wiki(q, outdir, n=3, kind="bitmap"):
    s = _get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(dict(
        action="query", format="json", generator="search", gsrnamespace=6, gsrsearch=f"{q} filetype:{kind}", gsrlimit=25,
        prop="imageinfo", iiprop="url|extmetadata|size|mime", iiurlwidth=2000)))
    got = []
    for p in sorted(s.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0)):
        ii = p["imageinfo"][0]; md = ii.get("extmetadata", {})
        lic = md.get("LicenseShortName", {}).get("value", "")
        if not OK_LIC.search(lic) or "nc" in lic.lower() or "nd" in lic.lower(): continue
        url = ii.get("thumburl") if kind == "bitmap" and ii.get("thumburl") else ii["url"]
        ext = os.path.splitext(url.split("?")[0])[1].lower() or ".bin"
        fn = "wm_" + re.sub(r"[^A-Za-z0-9]+", "_", p["title"][5:])[:60] + ext; _pend(outdir, fn, url)
        author = re.sub("<[^>]+>", "", md.get("Artist", {}).get("value", "unknown")).strip()
        _credit(outdir, dict(file=fn, source="Wikimedia Commons", query=q, page=ii.get("descriptionurl"), author=author, license=lic,
                             license_url=md.get("LicenseUrl", {}).get("value", ""), commercial_ok=True,
                             attribution="not required" if re.search("public domain|cc0|pd", lic, re.I) else f"{author} / {lic} / Wikimedia Commons"))
        got.append(fn)
        if len(got) >= n: break
    return got


def nasa(q, outdir, n=2, kind="video"):
    s = _get("https://images-api.nasa.gov/search?" + urllib.parse.urlencode(dict(q=q, media_type=kind)))
    got = []
    for it in s["collection"]["items"]:
        d = it["data"][0]; files = _get(urllib.parse.quote(it["href"], safe=":/~"))
        if kind == "video":
            pick = ([f for f in files if f.endswith(".mp4") and "~orig" in f] or [f for f in files if f.endswith(".mp4") and "~large" in f]
                    or [f for f in files if f.endswith(".mp4")])
        else:
            pick = [f for f in files if "~large" in f] or [f for f in files if f.endswith(".jpg")]
        if not pick: continue
        url = pick[0].replace("http://", "https://")
        fn = "nasa_" + re.sub(r"[^A-Za-z0-9-]+", "_", d["nasa_id"][:50]) + os.path.splitext(url)[1]
        _pend(outdir, fn, url)
        _credit(outdir, dict(file=fn, source="NASA Image and Video Library", query=q, page=f"https://images.nasa.gov/details/{d['nasa_id']}",
                             author=d.get("center", "NASA"), license="Public domain (NASA media guidelines)",
                             license_url="https://www.nasa.gov/nasa-brand-center/images-and-media/", commercial_ok=True,
                             attribution="courtesy NASA (credit given, no endorsement implied)", title=d.get("title")))
        got.append(fn)
        if len(got) >= n: break
    return got


def credits_text(outdir):
    """Description-ready credit block (CC BY lines are required, the rest are courtesy)."""
    cur = json.load(open(os.path.join(outdir, "credits.json")))
    req = sorted({c["attribution"] for c in cur if c["attribution"] and not c["attribution"].startswith("not required")})
    srcs = sorted({c["source"] for c in cur})
    return "\n".join(["Footage/sound: " + ", ".join(srcs)] + req)


if __name__ == "__main__":
    if len(sys.argv) < 3: sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "fetch": print(fetch(sys.argv[2])); sys.exit()
    if cmd == "credits": print(credits_text(sys.argv[2])); sys.exit()
    q, out = sys.argv[2], sys.argv[3]; n = int(sys.argv[4]) if len(sys.argv) > 4 else 3
    extra = sys.argv[5:6]
    os.makedirs(out, exist_ok=True)
    f = dict(video=video, photo=photo, sfx=sfx, wiki=wiki, nasa=nasa)[cmd]
    if cmd == "sfx" and extra: extra = [float(extra[0])]
    try: print(f(q, out, n, *extra))
    except Exception as e: print("ERR", cmd, q, repr(e)[:300])

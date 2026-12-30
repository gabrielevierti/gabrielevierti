#!/usr/bin/env python3
"""Builds the profile (README.md and assets/) from projects.toml and what GitHub and the App Store say today.

Repositories are followed by id, so a rename changes nothing here: names, links and Pages addresses
are read again at every run. Only the Python standard library is needed (3.11 or later).
"""
import fnmatch, html, json, os, re, sys, tomllib, urllib.error, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "generator" / "art"
ASSETS = ROOT / "assets"
STATE = ROOT / "generator" / "state.json"
API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
ITUNES = os.environ.get("ITUNES_URL", "https://itunes.apple.com").rstrip("/")

THEMES = {
    "dark": dict(accent="#58a6ff", muted="#8b949e", text="#e6edf3", bg="#161b22", border="#30363d",
                 dim="#484f58", amber="#d29922", orange="#ff8a3d", glow=".13"),
    "light": dict(accent="#0969da", muted="#59636e", text="#1f2328", bg="#f6f8fa", border="#d0d7de",
                  dim="#afb8c1", amber="#bc4c00", orange="#d4560f", glow=".07"),
}


# ---------- reading GitHub and the App Store ----------

class Gone(Exception):
    """The address answers, and says there is nothing there."""


def fetch(url, accept=None, raw=False):
    headers = {"User-Agent": "profile-builder"}
    if accept:
        headers["Accept"] = accept
    if url.startswith(API) and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    last = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=25) as r:
                body = r.read().decode("utf-8", "replace")
                return body if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code in (404, 410, 451):
                raise Gone(url)
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:
            last = e
    raise RuntimeError(f"{url}: {last}")


def heading(repo):
    """The project's own name: the first heading of its README, or the first words of its banner."""
    try:
        md = fetch(f"{API}/repos/{repo['full_name']}/readme", "application/vnd.github.raw+json", raw=True)
    except Gone:
        return None, ""
    fenced, found = False, None
    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced else re.match(r"#\s+(.+)", line)
        if m:
            found = m.group(1)
            break
    if not found:
        m = re.search(r'alt="([^":.]+)[:.]', md[:3000])
        found = m.group(1) if m else ""
    found = re.sub(r"<[^>]+>|[*_`]", "", found)
    return (shorten(found) or None), md


def shorten(name):
    name = re.split(r"\s+[–—-]\s+|:\s", name)[0]
    return re.sub(r"\s+v?\d+(\.\d+)+$", "", name).strip()


def pretty(repo_name):
    words = re.sub(r"[-_]+", " ", repo_name).strip()
    return words[:1].upper() + words[1:] if words.islower() else words


def summary(repo, md):
    """For repositories nobody described yet: the About line on GitHub, or the README's first sentence."""
    text = (repo.get("description") or "").strip()
    if not text:
        for block in re.split(r"\n\s*\n", re.sub(r"```.*?```|<!--.*?-->", "", md, flags=re.S)):
            b = block.strip()
            if b and not re.match(r"[#<>!|\[\-*+]|\d+\.", b):
                text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", re.sub(r"[*_`]", "", " ".join(b.split())))
                text = re.split(r"(?<=[.!?])\s", text)[0]
                break
    text = text.rstrip(".")
    return text if len(text) <= 150 else text[:147].rsplit(" ", 1)[0] + "…"


def exists(url):
    try:
        fetch(url, raw=True)
        return True
    except Gone:
        return False
    except RuntimeError:
        return True   # the network is having a bad day, which says nothing about the page


# ---------- drawing ----------

def width(s, size):
    n = 0
    for c in s:
        n += (.25 if c in "iljI.,:;'|!·" else .32 if c in "ftr ()-/" else .86 if c in "mwMW" else .68 if c.isupper() else .56)
    return n * size


def fill(text, size, room):
    lines, line = [], ""
    for word in text.split():
        longer = f"{line} {word}".strip()
        if line and width(longer, size) > room:
            lines.append(line)
            line = word
        else:
            line = longer
    return lines + [line]


def wrap(text, size, room, most):
    lines = fill(text, size, room)
    while room > 80 and len(fill(text, size, room - 4)) == len(lines):   # even lines, no word left alone at the end
        room -= 4
    lines = fill(text, size, room)
    if len(lines) > most:
        print(f"note: text too long for its card, cut: {text}")
        lines = lines[:most]
        lines[-1] = lines[-1].rstrip(".,") + "…"
    return lines


def t(x, y, size, s, fill, weight=400, extra=""):
    w = f' font-weight="{weight}"' if weight != 400 else ""
    return f'<text x="{x}" y="{y}" class="sans" font-size="{size}"{w} fill="{{{fill}}}"{extra}>{html.escape(s, quote=False)}</text>'


RULES = {"sans": "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif",
         "mono": "font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace",
         "hair": "fill:none;stroke:{accent};stroke-width:1.2;stroke-linecap:round;stroke-linejoin:round",
         "dimline": "fill:none;stroke:{dim};stroke-width:1;stroke-linecap:round"}


def style(body):
    css = "".join(f".{k}{{{v}}}" for k, v in RULES.items() if re.search(rf'class="[^"]*\b{k}\b', body))
    if "animation:" in body:
        css += "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
    return f"<style>{css}</style>"


def frame(w, h, r, label, body, gx, gy, gr, glow="accent"):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{html.escape(label)}">'
            f'{style(body)}<defs><radialGradient id="glow" gradientUnits="userSpaceOnUse" cx="{gx}" cy="{gy}" r="{gr}"><stop stop-color="{{{glow}}}" stop-opacity="{{glow}}"/>'
            f'<stop offset="1" stop-color="{{{glow}}}" stop-opacity="0"/></radialGradient></defs>'
            f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="{r}" fill="{{bg}}" stroke="{{border}}" stroke-opacity=".7"/>'
            f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="{r-.5}" fill="url(#glow)"/>{body}</svg>')


def art(name):
    f = ART / f"{name}.svg"
    return f.read_text() if f.exists() else ""


def card(p):
    label, body = f"{p['title']}: {p['text']}", ""
    if p["card"] == "wide":
        body += t(48, 66, 14, p.get("label", ""), "muted") + t(46, 122, 50, p["title"], "text", 700, ' letter-spacing="-1.2"')
        for i, line in enumerate(wrap(p["text"], 18.5, 520, 2)):
            body += t(48, 160 + i * 25, 18.5, line, "muted")
        x = 48
        for i, tag in enumerate(p.get("tags", [])):
            w = round(width(tag, 11.5) + 26)
            body += (f'<rect x="{x}" y="214" width="{w}" height="24" rx="12" fill="none" stroke="{{{"orange" if i == 0 else "border"}}}"/>'
                     + t(x + w / 2, 230, 11.5, tag, "orange" if i == 0 else "muted", 600, ' text-anchor="middle"'))
            x += w + 8
        return frame(960, 260, 22, label, body + art(p["art"]), 800, 130, 300, "orange")
    body += t(28, 45, 12.5, p.get("label", ""), "muted")
    size = min(27, 27 * 262 / max(1, width(p["title"], 27)))
    body += t(27, 80, round(size, 1), p["title"], "text", 700, ' letter-spacing="-.5"')
    has_art = art(p["art"])
    for i, line in enumerate(wrap(p["text"], 14.5, 252 if has_art else 420, 3)):
        body += t(28, 109 + i * 20, 14.5, line, "muted")
    body += t(28, 196, 12.5, p["go"] + " →", "accent", 600)
    return frame(480, 220, 18, label, body + has_art, 386, 108, 170)


def header(h):
    n = len(h["lines"])
    each = 100 / n
    css = (f'<style>@keyframes tl{{0%{{opacity:0;transform:translateY(6px)}}3%,{each-3:.0f}%{{opacity:1;transform:none}}{each:.0f}%,100%{{opacity:0;transform:translateY(-6px)}}}}'
           f'.tl{{opacity:0;animation:tl {4*n}s ease-in-out infinite}}@media (prefers-reduced-motion:reduce){{.t0{{opacity:1}}}}</style>')
    body = css + t(47, 100, 54, h["name"], "text", 700, ' letter-spacing="-1.4"') + t(50, 138, 18, h["role"], "muted")
    for i, line in enumerate(h["lines"]):
        body += f'<g class="tl t{i}" style="animation-delay:{4*i-1}s">' + t(50, 186, 17, line, "accent", 600) + "</g>"
    return frame(960, 230, 22, f'{h["name"]}. {h["role"]}. ' + ". ".join(h["lines"]), body + art("header"), 780, 115, 330)


def save(name, svg):
    for theme, colours in THEMES.items():
        out = re.sub(r"\{(" + "|".join(colours) + r")\}", lambda m: colours[m.group(1)], svg)
        (ASSETS / f"{name}-{theme}.svg").write_text(out)
    return {f"{name}-{theme}.svg" for theme in THEMES}


def picture(name, alt, w):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">'
            f'<img src="assets/{name}-light.svg" width="{w}" alt="{html.escape(alt)}"></picture>')


# ---------- putting it together ----------

def main():
    cfg = tomllib.loads((ROOT / "projects.toml").read_text())
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    known, owner = state.setdefault("repos", {}), cfg["owner"]
    pages = os.environ.get("PAGES_URL", f"https://{owner.lower()}.github.io").rstrip("/")
    hidden = lambda name: any(fnmatch.fnmatch(name.lower(), h.lower()) for h in cfg.get("hide", []))

    listed, page = [], 1
    while True:
        batch = fetch(f"{API}/users/{owner}/repos?per_page=100&page={page}")
        listed += batch
        if len(batch) < 100:
            break
        page += 1
    by_id = {r["id"]: r for r in listed}

    try:
        apps = [{"id": a["trackId"], "bundle": a.get("bundleId"), "title": shorten(a["trackName"]),
                 "url": a["trackViewUrl"].split("?")[0], "text": (a.get("description") or "").strip().split("\n")[0]}
                for a in fetch(f"{ITUNES}/lookup?id={cfg['app_store_developer']}&entity=software&limit=200&country={cfg['app_store_country']}")["results"]
                if a.get("trackId")]
        if apps:
            state["apps"] = apps
    except (Gone, RuntimeError, KeyError) as e:
        print("App Store not reachable, using what it said last time:", e)
    apps = state.get("apps", [])

    def name_of(key, repo, override=None):
        """Follows a rename even when the README still carries the old name."""
        seen = known.setdefault(key, {})
        head, md = heading(repo)
        if seen.get("name") not in (None, repo["name"]) and head == seen.get("heading"):
            seen["outdated"] = head
        if head != seen.get("outdated"):
            seen.pop("outdated", None)
        seen.update(id=repo["id"], name=repo["name"], heading=head)
        if override and repo["name"] == key:
            return override, md
        return (pretty(repo["name"]) if not head or "outdated" in seen else head), md

    def resolve(p):
        p = dict(p)
        if "app" in p:
            a = next((a for a in apps if p["app"] in (a["id"], a["bundle"])), None)
            p["art"] = p.get("art", "")
            if a:
                p.update(title=a["title"], main=a["url"], go="App Store", app_id=a["id"])
                p.pop("link", None)
            elif p.get("title"):
                p.update(main=p.get("link"), go="Soon", note="coming to the App Store", card=False)
            else:
                return None
            return p
        key = p["repo"]
        seen = known.get(key, {}).get("id")
        try:   # by id once we know it; the first time by name, which GitHub redirects if it has changed since
            repo = by_id.get(seen) or fetch(f"{API}/repositories/{seen}" if seen else f"{API}/repos/{owner}/{key}")
        except Gone:
            print("gone or private, left out:", key)
            return None
        if repo.get("private"):
            return None
        p["title"], _ = name_of(key, repo, p.get("title"))
        p["id"], p["code"], p["name"] = repo["id"], repo["html_url"], repo["name"]
        p["art"] = p.get("art", key)
        live = p.get("link")
        if not live and "site" in p:
            live = f"{pages}/{repo['name']}/{p['site']}"
            if not exists(live):
                print("site not found, linking the code instead:", live)
                live = None
        p["main"] = live or p["code"]
        p["go"] = ("Open in the browser" if live else f"{owner}/{repo['name']}")
        p["live"] = bool(live)
        return p

    sections = [(s, [q for q in map(resolve, s["project"]) if q]) for s in cfg["section"]]
    shown = {q["id"] for _, ps in sections for q in ps if "id" in q}
    shown_apps = {q["app_id"] for _, ps in sections for q in ps if "app_id" in q}

    for s, ps in sections:
        if s.get("apps"):
            ps += [dict(title=a["title"], main=a["url"], text=a["text"][:150].rstrip("."), card=False) for a in apps if a["id"] not in shown_apps]
    fresh = []
    for r in sorted(listed, key=lambda r: r.get("created_at") or "", reverse=True):
        if r["id"] in shown or r.get("fork") or r.get("archived") or r.get("private") or hidden(r["name"]):
            continue
        title, md = name_of(r["name"], r)
        fresh.append(dict(title=title, main=r["html_url"], text=summary(r, md), card=False))

    # everything has been read: only now touch the files
    ASSETS.mkdir(exist_ok=True)
    used = save("header", header(cfg["header"]))
    alt = f'{cfg["header"]["name"]}. {cfg["header"]["role"]}. ' + ". ".join(cfg["header"]["lines"]) + "."
    out = ["<!-- Generated by generator/build.py from projects.toml: edit that file, not this one. -->\n",
           f'<div align="center">\n  {picture("header", alt, "100%")}\n</div>\n', "<br>\n", cfg["intro"].strip() + "\n"]

    titles = {q["id"]: q["title"] for _, ps in sections for q in ps if "id" in q}
    lately = [r for r in sorted(listed, key=lambda r: r.get("pushed_at") or "", reverse=True) if r["id"] in titles][:3]
    if lately:
        out.append("Lately I have been working on " + ", ".join(f'[{titles[r["id"]]}]({r["html_url"]})' for r in lately[:-1])
                   + (" and " if len(lately) > 1 else "") + f'[{titles[lately[-1]["id"]]}]({lately[-1]["html_url"]}).\n')

    def line(q):
        text = f'- **[{q["title"]}]({q["main"]})**' if q.get("main") else f'- **{q["title"]}**'
        text += f': {q["text"]}' if q.get("text") else ""
        extra = [q["note"]] if q.get("note") else []
        extra += [f'[code]({q["code"]})'] if q.get("live") else []
        return text + (f' · {" · ".join(extra)}' if extra else "")

    for s, ps in sections:
        if not ps:
            continue
        out.append(f'## {s["title"]}\n')
        cards = [q for q in ps if q.get("card")]
        rows, half = [], []
        for q in cards:
            slug = "app-" + q["art"] if "app" in q else re.sub(r"[^a-z0-9-]", "-", q["repo"].lower())
            used |= save(slug, card(q))
            wide = q["card"] == "wide"
            pic = f'  <a href="{html.escape(q["main"])}">{picture(slug, q["title"] + ": " + q["text"], "98.5%" if wide else "49%")}</a>'
            rows.append([pic]) if wide else half.append(pic)
        rows += [half[i:i + 2] for i in range(0, len(half), 2)]
        out += ["<p>\n" + "\n".join(r) + "\n</p>\n" for r in rows]
        code = [f'[{q["name"]}]({q["code"]})' for q in cards if q.get("live")]
        if code:
            out.append(f'<sub>Code: {" · ".join(code)}</sub>\n')
        lines = [line(q) for q in ps if not q.get("card")]
        if lines:
            out.append("\n".join(lines) + "\n")
    if fresh:
        out.append("## New\n")
        out.append("\n".join(map(line, fresh)) + "\n")

    for f in ASSETS.glob("*.svg"):
        if f.name not in used:
            f.unlink()
    (ROOT / "README.md").write_text("\n".join(out))
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"done: {sum(len(ps) for _, ps in sections) + len(fresh)} projects, {len(used) // 2} images")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        sys.exit(f"Nothing changed, a source did not answer: {e}")

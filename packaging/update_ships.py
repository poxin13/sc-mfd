"""Makes scmfd/ships.json from the Star Citizen Wiki's API (api.star-citizen.wiki): each ship's class, usual name, maker
and ejection seats. Run it after a game patch, or let GitHub do it every week (.github/workflows/ships.yml).

  python packaging/update_ships.py            says what would change
  python packaging/update_ships.py --write    and writes scmfd/ships.json

It asks for the whole list, a page at a time (about 20 MB in all), so it's for making the app's copy, never for the app
itself: the app only ever fetches the small file this makes. It needs nothing but Python."""
import collections
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "scmfd" / "ships.json"
API = "https://api.star-citizen.wiki/api/vehicles?page%5Bsize%5D=50&page%5Bnumber%5D={page}"
USER_AGENT = "scmfd-ships/1.0"


def page(number):
    req = urllib.request.Request(API.format(page=number), headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as reply:
        return json.loads(reply.read().decode("utf-8"))


def everything():
    """Every vehicle the wiki has, as it gives them."""
    first = page(1)
    out, pages = list(first["data"]), int(first["meta"]["last_page"])
    for number in range(2, pages + 1):
        time.sleep(1.0)              # it's a community service: one page a second is plenty
        out += page(number)["data"]
    return out


def compact(vehicles):
    """Just what the app uses. A suit isn't a ship, and an entry without a class or a name can't be looked up."""
    ships, versions = {}, collections.Counter()
    for v in vehicles:
        cls, name = v.get("class_name"), v.get("name")
        if not isinstance(cls, str) or not isinstance(name, str) or not cls or not name or v.get("is_power_suit"):
            continue
        seats = (v.get("seating") or {}).get("ejection_seats")
        maker = (v.get("manufacturer") or {}).get("code")
        ships[cls.casefold()] = {"class": cls, "name": " ".join(name.split()), "maker": maker if isinstance(maker, str) else "",
                                 "eject": seats if type(seats) is int else None}
        if isinstance(v.get("version"), str):
            versions[v["version"].split(".")[0] + "." + ".".join(v["version"].split(".")[1:3]).split("-")[0]
                     + ("-" + v["version"].split("-")[1].split(".")[0] if "-" in v["version"] else "")] += 1
    game = versions.most_common(1)[0][0] if versions else ""
    return {"format": 1, "made": time.strftime("%Y-%m-%d"), "game": game, "source": "api.star-citizen.wiki",
            "ships": sorted(ships.values(), key=lambda s: s["class"].casefold())}


def main(argv):
    sys.path.insert(0, str(ROOT))
    from scmfd import ships as S

    new = compact(everything())
    checked = S.clean(new)           # the same check the app does
    if len(checked["ships"]) != len(new["ships"]):
        print(f"{len(new['ships']) - len(checked['ships'])} entries can't be used by the app, and are left out")
    new["ships"] = checked["ships"]
    old = S.read(OUT) if OUT.exists() else None
    was = {s["class"]: s for s in old["ships"]} if old else {}
    now = {s["class"]: s for s in new["ships"]}
    added, gone = sorted(set(now) - set(was)), sorted(set(was) - set(now))
    changed = sorted(c for c in set(now) & set(was) if now[c] != was[c])
    print(f"{len(now)} ships for {new['game'] or 'an unknown version'}: {len(added)} new, {len(changed)} changed, {len(gone)} gone")
    for c in added[:40]:
        print(f"  new: {S.title(now[c])} ({c})")
    for c in changed[:40]:
        print(f"  changed: {c}: {was[c]} -> {now[c]}")
    for c in gone[:40]:
        print(f"  gone: {c}")
    if old and not (added or changed or gone):
        print("Nothing has changed, so the file is left as it is.")
        return 0
    if "--write" not in argv:
        print("Nothing was written. Run it again with --write to update scmfd/ships.json.")
        return 0
    OUT.write_text(json.dumps(new, indent=0, ensure_ascii=False).replace("\n", "").replace('{"class"', '\n{"class"') + "\n", encoding="utf-8")
    print(f"scmfd/ships.json written ({OUT.stat().st_size} bytes).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""For the author: make the panel a new setup starts with the same as the one you use.

  python packaging/update_example.py            says what's different
  python packaging/update_example.py --write    and changes scmfd/example_panel.json to match

It reads the first panel on switch position 1 of your own my-setup folder, and nothing else. Your keys go with it, as
they always have in the example panel. A new setup still gets blank panels on positions 2 and 3."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scmfd import panel as P  # noqa: E402


def main(argv):
    store = P.Store(ROOT / "my-setup")
    ids = store.ids()
    if not ids:
        sys.exit("There are no panels in my-setup yet.")
    first = store.switch(ids)["1"][0]
    mine, problem = store.load(first)
    if mine is None or problem:
        sys.exit(f"Your panel couldn't be read: {problem}")
    shipped = P.clean(json.loads(P.EXAMPLE.read_text(encoding="utf-8")))
    if mine == shipped:
        print(f"The example panel is already the same as yours ({mine['name']}).")
        return 0
    for part in ("name", "groups", "colors", "style", "widgets"):
        if mine[part] != shipped[part]:
            print(f"different: {part}")
    for key in sorted(set(mine["buttons"]) | set(shipped["buttons"]), key=lambda k: (k.startswith("i"), int(k.lstrip("i")))):
        a, b = shipped["buttons"].get(key), mine["buttons"].get(key)
        if a != b:
            print(f"different: {P.place(key)}: {P.title(key, a) if a else 'empty'} -> {P.title(key, b) if b else 'empty'}")
    if "--write" not in argv:
        print("Nothing was changed. Run it again with --write to make the example panel match yours.")
        return 1
    P.EXAMPLE.write_text(json.dumps(mine, indent=2) + "\n", encoding="utf-8")
    print(f"scmfd/example_panel.json is now your panel ({mine['name']}). Run python tests/run_all.py before you publish it.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

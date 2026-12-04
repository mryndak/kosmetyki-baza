#!/usr/bin/env python3
"""
Przenosi rekordy Douglas z logu sesji Claude Code do data/sklepy/douglas_przegladarka.jsonl.

Rekordy muszą być wcześniej wyświetlone na stronie i odczytane narzędziem tekstu strony
(docs/pozyskiwanie.md). Dzięki temu składów nie trzeba przepisywać ręcznie.

Użycie:  python scripts/douglas_z_sesji.py [plik_logu.jsonl]
Bez argumentu przegląda wszystkie logi sesji tego projektu (od najstarszego).
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sklepy" / "douglas_przegladarka.jsonl"
# nazwa katalogu logów powstaje ze ścieżki projektu
LOGI = pathlib.Path.home() / ".claude" / "projects" / "".join(c if c.isalnum() else "-" for c in str(ROOT))


def wyniki_narzedzi(o):
    """Teksty wyników narzędzi zapisane w jednym wpisie logu."""
    if isinstance(o, dict):
        if o.get("type") == "tool_result":
            c = o.get("content")
            for czesc in c if isinstance(c, list) else [{"text": c}]:
                if isinstance(czesc, dict) and isinstance(czesc.get("text"), str):
                    yield czesc["text"]
        else:
            for v in o.values():
                yield from wyniki_narzedzi(v)
    elif isinstance(o, list):
        for v in o:
            yield from wyniki_narzedzi(v)


def main():
    pliki = [pathlib.Path(a) for a in sys.argv[1:]] or sorted(LOGI.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    rekordy = {}
    if OUT.exists():
        for linia in OUT.read_text("utf-8").splitlines():
            r = json.loads(linia)
            rekordy[r["id"]] = r
    przed = len(rekordy)
    for plik in pliki:
        for linia in plik.read_text("utf-8", errors="replace").splitlines():
            if "data_pobrania" not in linia:
                continue
            for tekst in wyniki_narzedzi(json.loads(linia)):
                for w in tekst.split("\n"):
                    if not (w.startswith('{"id":"') and w.endswith("}")):
                        continue
                    try:
                        r = json.loads(w)
                    except ValueError:
                        continue
                    if "naglowek" not in r or "data_pobrania" not in r:
                        continue
                    stary = rekordy.get(r["id"], {})
                    # puste pola nowego odczytu nie kasują wcześniejszych
                    rekordy[r["id"]] = {**stary, **{k: v for k, v in r.items() if v or k not in stary}}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rekordy.values()), "utf-8")
    print(f"rekordy: {len(rekordy)} (nowe: {len(rekordy) - przed}), "
          f"ze składem: {sum(bool(r.get('sklad')) for r in rekordy.values())}, "
          f"z EAN: {sum(bool(r.get('ean')) for r in rekordy.values())}")


if __name__ == "__main__":
    main()

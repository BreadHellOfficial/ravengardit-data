"""Merges Ravengardit data pasted into a GitHub issue into data/recipes.json, data/salvages.json and data/items.json.

Rules (so nobody can wipe or spam the shared list):
- only adds: new items, new salvage results, new recipes; nothing is ever deleted
- salvage counts take the higher of shared/submitted (re-sending the same data doesn't inflate them)
- recipes: personal "have" counts are dropped; a recipe is replaced only by a newer sighting
- strict size and format limits; anything odd is skipped
"""
import json, os, re

MAX_ITEMS = 5000
MAX_STR = 80
NAME_OK = re.compile(r"^[\w' \-().,:+]{1,80}$", re.UNICODE)


def out(key, value):
    with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a", encoding="utf-8") as f:
        f.write(f"{key}={value}\n")


def clean(s):
    if not isinstance(s, str):
        return None
    s = s.strip()
    if not s or len(s) > MAX_STR or not NAME_OK.match(s):
        return None
    return s


def key(name):
    k = re.sub(r"[^\w\s'\-]", " ", name.lower(), flags=re.UNICODE)
    k = re.sub(r"\s+", " ", k).strip()
    k = re.sub(r"^\d+\s*x\s+", "", k)
    k = re.sub(r"\s+x\s*\d+$", "", k)
    return k


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def extract(body):
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", body or "", re.S)
    text = m.group(1) if m else (body or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no data found - use Share my data in the mod and paste it")
    return json.loads(text[start:end + 1])


def main():
    try:
        sub = extract(os.environ.get("ISSUE_BODY", ""))
        if not isinstance(sub, dict) or not str(sub.get("format", "")).startswith("ravengardit-data"):
            raise ValueError("that isn't Ravengardit data")
    except Exception as e:
        out("ok", "false"); out("changed", "false"); out("summary", str(e).replace("\n", " ")[:200])
        return

    salv = load("data/salvages.json")
    reci = load("data/recipes.json")
    items = load("data/items.json")
    new_items = new_results = new_recipes = new_details = 0

    for entry in list((sub.get("salvages") or {}).values())[:MAX_ITEMS]:
        if not isinstance(entry, dict):
            continue
        name = clean(entry.get("name"))
        outcomes = entry.get("outcomes")
        if not name or not isinstance(outcomes, dict):
            continue
        k = key(name)
        cur = salv.get(k)
        if cur is None:
            cur = {"name": name, "times": 0, "lastSeen": 0, "outcomes": {}}
            salv[k] = cur
            new_items += 1
        for res, cnt in list(outcomes.items())[:20]:
            if not isinstance(res, str) or len(res) > 200 or not isinstance(cnt, int) or cnt < 1:
                continue
            parts = [p.strip() for p in res.split(",")]
            if not all(clean(p) for p in parts):
                continue
            cnt = min(cnt, 1000)
            if res not in cur["outcomes"]:
                new_results += 1
            cur["outcomes"][res] = max(cur["outcomes"].get(res, 0), cnt)
        cur["times"] = sum(cur["outcomes"].values())
        cur["lastSeen"] = max(int(cur.get("lastSeen", 0)), int(entry.get("lastSeen", 0) or 0))

    for r in list((sub.get("recipes") or {}).values())[:MAX_ITEMS]:
        if not isinstance(r, dict):
            continue
        name = clean(r.get("name"))
        mats = r.get("materials")
        if not name or not isinstance(mats, list) or not mats:
            continue
        clean_mats = []
        for m in mats[:12]:
            if isinstance(m, dict) and clean(m.get("name")) and isinstance(m.get("need"), int) and 0 < m["need"] < 10000:
                clean_mats.append({"name": clean(m["name"]), "need": m["need"], "have": 0})
        if len(clean_mats) != len(mats[:12]):
            continue
        k = key(name)
        seen = int(r.get("lastSeen", 0) or 0)
        cur = reci.get(k)
        if cur is None or seen > int(cur.get("lastSeen", 0)):
            if cur is None:
                new_recipes += 1
            reci[k] = {
                "name": name,
                "rarity": clean(r.get("rarity")) if r.get("rarity") else None,
                "classTag": clean(r.get("classTag")) if r.get("classTag") else None,
                "crowns": int(r.get("crowns", 0) or 0) if 0 <= int(r.get("crowns", 0) or 0) < 10**7 else 0,
                "materials": clean_mats,
                "lastSeen": seen,
                "notEnough": False,
            }

    # item details: type, classes, rarity, main stat. Only facts about items; fills blanks, never overwrites.
    KINDS = {"WEAPON", "ARMOR", "ACCESSORY", "MATERIAL", "OTHER"}
    CLASS_OK = re.compile(r"^[A-Z]{3,16}$")
    for it in list((sub.get("items") or {}).values())[:MAX_ITEMS]:
        if not isinstance(it, dict):
            continue
        name = clean(it.get("name"))
        if not name:
            continue
        kind = it.get("kind") if it.get("kind") in KINDS else None
        classes = [c for c in (it.get("classes") or [])[:4] if isinstance(c, str) and CLASS_OK.match(c)]
        rarity = it.get("rarity") if isinstance(it.get("rarity"), str) and CLASS_OK.match(it.get("rarity")) else None
        try:
            stat = float(it.get("mainStat") or 0)
        except (TypeError, ValueError):
            stat = 0
        stat = stat if 0 < stat < 100000 else 0
        stat_kind = it.get("statKind") if it.get("statKind") in ("damage", "defense") else None
        k = key(name)
        cur = items.get(k)
        if cur is None:
            items[k] = {"name": name, "kind": kind, "classes": classes, "rarity": rarity,
                        "mainStat": stat, "statKind": stat_kind if stat else None}
            new_details += 1
            continue
        filled = False
        if (not cur.get("kind") or cur.get("kind") == "OTHER") and kind and kind != "OTHER":
            cur["kind"] = kind; filled = True
        if not cur.get("classes") and classes:
            cur["classes"] = classes; filled = True
        if not cur.get("rarity") and rarity:
            cur["rarity"] = rarity; filled = True
        if not cur.get("mainStat") and stat:
            cur["mainStat"] = stat; cur["statKind"] = stat_kind; filled = True
        if filled:
            new_details += 1

    changed = new_items or new_results or new_recipes or new_details
    if changed:
        with open("data/salvages.json", "w", encoding="utf-8") as f:
            json.dump(dict(sorted(salv.items())), f, indent=1, ensure_ascii=False)
        with open("data/recipes.json", "w", encoding="utf-8") as f:
            json.dump(dict(sorted(reci.items())), f, indent=1, ensure_ascii=False)
        with open("data/items.json", "w", encoding="utf-8") as f:
            json.dump(dict(sorted(items.items())), f, indent=1, ensure_ascii=False)
    out("ok", "true")
    out("changed", "true" if changed else "false")
    out("summary", f"added {new_items} new items, {new_results} new salvage results, {new_recipes} new recipes and {new_details} item details."
        if changed else "nothing new this time - the shared list already had all of it.")


if __name__ == "__main__":
    main()

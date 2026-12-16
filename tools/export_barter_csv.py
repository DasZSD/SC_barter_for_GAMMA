#!/usr/bin/env python3
"""Export the barter offers to two CSV files.

* ``barter_weapons.csv`` -- every weapon offer with its caliber, taken from
  the ``ammo_class`` of the matching GAMMA weapon config.
* ``barter_armor.csv``   -- every outfit offer with its full cost breakdown.

Both files keep the barter tier (1 = Novice, 2 = Experienced, 3 = Veteran)
exactly as defined in ``barter_generated.ltx``.

Usage
-----
    python tools/export_barter_csv.py --gamma "F:\\RayLinkGames\\GAMMA\\game\\gamedata"
"""

from __future__ import annotations

import argparse
import os
import re
import csv
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GEN_FILE = os.path.join(
    ROOT, "gamedata", "configs", "items", "barter", "barter_generated.ltx"
)
OUT_WEAPONS = os.path.join(ROOT, "docs", "barter_weapons.csv")
OUT_ARMOR = os.path.join(ROOT, "docs", "barter_armor.csv")

TIER_NAMES = {1: "Novice", 2: "Experienced", 3: "Veteran"}
CLASS_NAMES = {
    "pistol": "Pistol",
    "smg": "SMG",
    "rifle": "Assault Rifle",
    "shotgun": "Shotgun",
    "sniper": "Sniper Rifle",
    "mg": "Machine Gun",
    "grenade": "Grenade Launcher",
    "melee": "Melee",
    "armor_combat": "Combat Armor",
    "armor_combined": "Combined Armor",
    "armor_scientific": "Scientific Suit",
}

SECTION_RE = re.compile(r"^!?\[([^\]]+)\]\s*(?::\s*(.*))?$")

# suffixes stripped from an ammo section name to obtain the caliber token
AMMO_QUALITY = re.compile(r"_(bad|verybad|_?ap|fmj|hp|ss190|buck|7h1|7h14|p|pp|ps|pab|pe|bp|fmj_bad)$")

# sections that do not follow the "<caliber>x<length>" pattern
AMMO_SPECIAL = {
    "pkm_100": "7.62x54",   # PKM belt link ammo (same caliber as 7.62x54)
    "357_hp_mag": "357",    # .357 Magnum
}
# real calibers look like "5.56x45", "9x18", "12x70" ...
CALIBER_RE = re.compile(r"\d+(?:\.\d+)?x\d+")

# Weapons whose config only exists inside the packed GAMMA archives; the
# vanilla section is commented out so no ammo_class can be resolved.
# Derived from the silenced PB variant of the APS -> 9x18.
AMMO_FALLBACK = {"wpn_apb": ["9x18"]}


def parse_ltx(path, into=None):
    into = into if into is not None else {}
    cur = None
    try:
        fh = open(path, "r", encoding="utf-8-sig", errors="replace")
    except OSError:
        return into
    with fh:
        for raw in fh:
            line = raw.split(";", 1)[0].strip()
            if not line:
                continue
            m = SECTION_RE.match(line)
            if m:
                cur = into.setdefault(m.group(1).strip(), {})
                parent = (m.group(2) or "").strip()
                if parent:
                    cur.setdefault("#parent", parent)
                continue
            if cur is None or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            if key.startswith("!"):
                key = key[1:].strip()
            if key:
                cur.setdefault(key, val.strip())
    return into


def parse_tree(root, into=None):
    into = into if into is not None else {}
    if not os.path.isdir(root):
        return into
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in ("upgrades", "magazines2", "sound_layers")]
        for name in filenames:
            if name.lower().endswith(".ltx"):
                parse_ltx(os.path.join(dirpath, name), into)
    return into


def inherit(data, section, key, _depth=0):
    if _depth > 32:
        return None
    keys = data.get(section)
    if not keys:
        return None
    if key in keys:
        return keys[key]
    parents = keys.get("#parent") or keys.get("parent_section")
    if not parents:
        return None
    for parent in (p.strip() for p in parents.split(",")):
        if not parent or parent == section:
            continue
        found = inherit(data, parent, key, _depth + 1)
        if found is not None:
            return found
    return None


def ammo_calibers(ammo_class):
    """Turn an ``ammo_class`` value into a list of distinct calibers."""
    calibers = []
    for part in ammo_class.split(","):
        part = part.strip()
        if not part:
            continue
        bare = part[len("ammo_"):] if part.startswith("ammo_") else part
        for _ in range(2):
            if bare.endswith("_verybad"):
                bare = bare[:-8]
            elif bare.endswith("_bad"):
                bare = bare[:-4]
            else:
                break
        m = CALIBER_RE.search(bare)
        if m:
            cal = m.group(0)
        elif bare in AMMO_SPECIAL:
            cal = AMMO_SPECIAL[bare]
        else:
            cal = bare
        if cal and cal not in calibers:
            calibers.append(cal)
    return calibers


def load_names(dirs):
    """section-name -> english display name from the text files."""
    names = {}
    text_re = re.compile(r'<string id="([^"]+)"[^>]*>(.*?)</string>', re.S)
    tag_re = re.compile(r"<[^>]+>")
    ents = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'"}
    for text_dir in dirs:
        if not os.path.isdir(text_dir):
            continue
        for dirpath, _d, files in os.walk(text_dir):
            for f in files:
                if not f.lower().endswith(".xml"):
                    continue
                try:
                    with open(os.path.join(dirpath, f), "r", encoding="utf-8-sig", errors="replace") as fh:
                        content = fh.read()
                except OSError:
                    continue
                for sid, val in text_re.findall(content):
                    val = tag_re.sub("", val).strip()
                    for k, v in ents.items():
                        val = val.replace(k, v)
                    if sid not in names and val:
                        names[sid] = val
    return names


def resolve_name(names, idata, item):
    """Display name for an item section via its inv_name string id.

    DLTX scope/attachment variants inherit from a scope base (``:ps01_s``)
    that has no inv_name, so fall back to progressively stripped section
    names (wpn_bizon_ps01 -> wpn_bizon) the same way the generator does.
    """
    candidates = []
    inv = inherit(idata, item, "inv_name")
    if inv:
        candidates.append(inv)
    name = item
    while name:
        candidates.append("st_" + name)
        candidates.append(name + "_name")
        cut = name.rfind("_")
        if cut <= 0:
            break
        name = name[:cut]
    for sid in candidates:
        found = names.get(sid)
        if found:
            return found
    return item


def parse_barter(path):
    entries = []
    cur = None
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        for raw in fh:
            line = raw.split(";", 1)[0].strip()
            m = SECTION_RE.match(line)
            if m:
                cur = {"item": m.group(1).strip()}
                if cur["item"].startswith("barter_"):
                    cur["item"] = cur["item"][len("barter_"):]
                entries.append(cur)
                continue
            if cur is None or "=" not in line:
                continue
            key, val = line.split("=", 1)
            cur[key.strip()] = val.strip()
    return entries


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gamma", default=r"F:\RayLinkGames\GAMMA\game\gamedata")
    args = ap.parse_args()

    if not os.path.isfile(GEN_FILE):
        sys.exit("! barter_generated.ltx not found: %s" % GEN_FILE)

    entries = parse_barter(GEN_FILE)
    weapons = [e for e in entries if e["item"].startswith("wpn_")]
    armors = [e for e in entries if e["item"].endswith("_outfit")]

    # Weapon configs.  First source wins: GAMMA loose overrides (mod_system_*
    # DLTX files, Items\Weapons, magazine defs) shadow the vanilla Anomaly
    # sections unpacked from configs.db0.
    wdata = {}
    for extra in ("Items\\Weapons", "magazines\\weapons"):
        parse_tree(os.path.join(args.gamma, "configs", extra), wdata)
    for f in os.listdir(os.path.join(args.gamma, "configs")):
        if f.startswith("mod_system_") and f.endswith(".ltx"):
            parse_ltx(os.path.join(args.gamma, "configs", f), wdata)
    vanilla = os.environ.get(
        "ANOMALY_UNPACKED",
        r"C:\Users\zsd\AppData\Local\Temp\opencode\anomaly_unpack\configs",
    )
    parse_tree(os.path.join(vanilla, "items", "weapons"), wdata)

    # item configs (weapons + outfits) for inv_name lookup; GAMMA overrides win
    idata = {}
    for f in os.listdir(os.path.join(args.gamma, "configs")):
        if f.startswith("mod_system_") and f.endswith(".ltx"):
            parse_ltx(os.path.join(args.gamma, "configs", f), idata)
    parse_tree(os.path.join(args.gamma, "configs", "Items"), idata)
    parse_tree(os.path.join(vanilla, "items"), idata)
    parse_tree(os.path.join(vanilla, "misc"), idata)

    # vanilla text first, then the GAMMA text overrides on top
    names = load_names([
        os.path.join(vanilla, "text", "eng"),
        os.path.join(args.gamma, "configs", "text", "eng"),
    ])

    unknown = []
    wrows = []
    for e in weapons:
        ammo = inherit(wdata, e["item"], "ammo_class")
        if ammo:
            calibers = " / ".join(ammo_calibers(ammo))
        elif e["item"] in AMMO_FALLBACK:
            calibers = " / ".join(AMMO_FALLBACK[e["item"]])
        else:
            calibers = ""
            unknown.append(e["item"])
        name = resolve_name(names, idata, e["item"])
        wrows.append([
            TIER_NAMES.get(int(e.get("tier", 0)), e.get("tier", "?")),
            CLASS_NAMES.get(e.get("class", ""), e.get("class", "")),
            name,
            e["item"],
            calibers,
            e.get("tokens", ""),
            e.get("patches", ""),
            e.get("parts", ""),
        ])

    arows = []
    for e in armors:
        name = resolve_name(names, idata, e["item"])
        arows.append([
            TIER_NAMES.get(int(e.get("tier", 0)), e.get("tier", "?")),
            CLASS_NAMES.get(e.get("class", ""), e.get("class", "")),
            name,
            e["item"],
            e.get("tokens", ""),
            e.get("patches", ""),
            e.get("parts", ""),
            e.get("artifacts", "0"),
            e.get("artifact_tier", "0"),
        ])

    os.makedirs(os.path.dirname(OUT_WEAPONS), exist_ok=True)
    with open(OUT_WEAPONS, "w", encoding="utf-8-sig", newline="") as fh:
        csv.writer(fh).writerows([
            ["tier", "class", "name", "item", "caliber", "tokens", "patches", "parts"],
        ] + wrows)

    with open(OUT_ARMOR, "w", encoding="utf-8-sig", newline="") as fh:
        csv.writer(fh).writerows([
            ["tier", "class", "name", "item", "tokens", "patches", "parts", "artifacts", "artifact_tier"],
        ] + arows)

    print("weapons: %d -> %s" % (len(wrows), OUT_WEAPONS))
    print("armor:   %d -> %s" % (len(arows), OUT_ARMOR))
    if unknown:
        print("weapons without ammo_class (%d): %s" % (len(unknown), ", ".join(unknown)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

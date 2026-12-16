#!/usr/bin/env python3
"""Generate the barter item tables for the GAMMA tiered-barter addon.

The generator reads a *real* GAMMA / Anomaly 1.5.3 installation and emits a
single LTX file with one section per barter entry.  Nothing here is hardcoded
to an item name: sections, tiers and weapon kinds all come from the install.

Sources
-------
* ``configs/Items/settings/grok_items_tier.ltx``
      section -> tier (1..5).  This is the file GAMMA itself uses to rank
      weapons / outfits / artefacts for the stash overhaul, so it is already
      kept up to date by the GAMMA team.
* ``configs/Items/Weapons/**/*.ltx``
      ``kind`` (w_pistol, w_rifle, ...) used to derive the weapon class tab.
* ``configs/Items/items/items_artefacts.ltx``
      artefact ``kind`` (i_arty / i_arty_junk) and tier used by the Yanov
      artefact -> token exchange.

Tier mapping (documented in docs/barter_design.md)::

    grok tier 1, 2  ->  barter tier 1 (Novice)
    grok tier 3     ->  barter tier 2 (Experienced)
    grok tier 4, 5  ->  barter tier 3 (Veteran)

Token cost inside a barter tier is spread linearly over the items of that
tier/class so the weakest item costs 2 tokens (1-2 quests) and the strongest
costs 10 tokens (5-10 quests), as required by the design brief.

Usage
-----
    python tools/generate_barter_data.py --gamma "F:\\RayLinkGames\\GAMMA\\game\\gamedata"
    python tools/generate_barter_data.py --check          # verify, no write
"""

from __future__ import annotations

import argparse
import collections
import os
import re
import sys

DEFAULT_GAMMA = os.environ.get("GAMMA_GAMEDATA", r"F:\RayLinkGames\GAMMA\game\gamedata")
OUT_FILE = os.path.join("gamedata", "configs", "items", "barter", "barter_generated.ltx")
ART_OUT_FILE = os.path.join("gamedata", "configs", "items", "barter", "barter_artifacts.ltx")

TIER_MAP = {1: 1, 2: 1, 3: 2, 4: 3, 5: 3}

# weapon ``kind`` -> barter class tab
KIND_TO_CLASS = {
    "w_pistol": "pistol",
    "w_smg": "smg",
    "w_rifle": "rifle",
    "w_shotgun": "shotgun",
    "w_sniper": "sniper",
    "w_melee": "melee",
}

# name heuristics used only when GAMMA reports a generic kind (w_rifle etc.)
MACHINE_GUN_RE = re.compile(
    r"(^|_)(pkm|pk|rpk|rpd|m249|m60|m240|pecheneg|minigun|mg3|mg42|mg34|"
    r"kpvt|dshk|nsv|gatling|sao|stg44|vz61?)(_|$)"
)
GRENADE_LAUNCHER_RE = re.compile(
    r"(^|_)(rgm|rg_?6|gm94|m79|ags|gp25|gp30|m203|m320|rpg|wpn_rg)(\d*|\w*)"
)

TOKEN_MIN = 2
TOKEN_MAX = 10
REQ_MIN = 1
REQ_MAX = 3

# Attachment / optic suffixes GAMMA appends to a weapon section.  They are
# naming conventions, not item names: collapsing them keeps one barter offer
# per weapon instead of one per scope combination.
VARIANT_SUFFIXES = (
    "ac10632", "acog", "eot", "eotech", "kobra", "ps01", "1p29", "pso1m21",
    "c-more", "cmore", "aimpoint", "tac", "siber", "rwap", "docter",
)


def strip_variant(section):
    name = section
    changed = True
    while changed:
        changed = False
        for suffix in VARIANT_SUFFIXES:
            tail = "_" + suffix
            if name.endswith(tail) and len(name) > len(tail):
                name = name[: -len(tail)]
                changed = True
    return name



# --------------------------------------------------------------------------
# LTX parsing
# --------------------------------------------------------------------------
SECTION_RE = re.compile(r"^\[([^\]]+)\]\s*(?::\s*(.*))?$")


def parse_ltx(path, into=None):
    """Parse one LTX file into ``{section: {key: value}}``.

    Only the first occurrence of a key inside a section is kept, which mirrors
    the engine behaviour for plain (non-DLTX) overrides.  The parent section
    of a ``[child]:parent`` declaration is stored under the pseudo-key
    ``#parent`` so inheritance can be resolved later on.
    """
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
                name = m.group(1).strip()
                parent = (m.group(2) or "").strip()
                cur = into.setdefault(name, {})
                if parent:
                    cur.setdefault("#parent", parent)
                continue
            if line.startswith("#include") or line.startswith("#include_if_exists"):
                continue
            if cur is None or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            if key.startswith("!"):
                continue
            cur.setdefault(key, val.strip())
    return into


def parse_tree(root, into=None):
    into = into if into is not None else {}
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            if name.lower().endswith(".ltx"):
                parse_ltx(os.path.join(dirpath, name), into)
    return into


def inherit(data, section, key, _depth=0):
    """Walk the ``[child]:parent1,parent2,...`` chain looking for ``key``."""
    if _depth > 32:
        return None
    keys = data.get(section)
    if not keys:
        return None
    if key in keys:
        return keys[key]
    parents = keys.get("#parent")
    if not parents:
        return None
    for parent in (p.strip() for p in parents.split(",")):
        if not parent or parent == section:
            continue
        found = inherit(data, parent, key, _depth + 1)
        if found is not None:
            return found
    return None


def inherit_kind(data, section):
    """``kind`` of ``section``, falling back to the closest named ancestor."""
    kind = inherit(data, section, "kind")
    if kind:
        return kind
    # DLTX-generated variants (wpn_ak101_camo_acog) have no loose section of
    # their own; strip the variant suffixes until a known section is reached.
    name = section
    for _ in range(5):
        idx = name.rfind("_")
        if idx <= 0:
            break
        name = name[:idx]
        kind = inherit(data, name, "kind")
        if kind:
            return kind
    return None


# --------------------------------------------------------------------------
# Classification
# --------------------------------------------------------------------------
def grok_tiers(gamma):
    path = os.path.join(gamma, "configs", "Items", "settings", "grok_items_tier.ltx")
    if not os.path.isfile(path):
        sys.exit("! grok_items_tier.ltx not found at %s" % path)
    data = parse_ltx(path)
    out = {}
    for sec in data:
        t = inherit(data, sec, "tier")
        try:
            ti = int(float(t))
        except (TypeError, ValueError):
            continue
        if ti in TIER_MAP:
            out[sec] = ti
    return out


def weapon_kinds(gamma):
    base = os.path.join(gamma, "configs", "Items", "Weapons")
    skip = {"upgrades", "magazines2", "sound_layers"}
    data = {}
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d.lower() not in skip]
        for name in filenames:
            if name.lower().endswith(".ltx"):
                parse_ltx(os.path.join(dirpath, name), data)
    out = {}
    for sec in data:
        if not sec.startswith("wpn_"):
            continue
        kind = inherit_kind(data, sec)
        if kind:
            out[sec] = kind
    return out


def weapon_class(section, kind):
    if kind in KIND_TO_CLASS:
        cls = KIND_TO_CLASS[kind]
    elif kind in ("w_explosive", "w_misc", "w_ammo"):
        return None
    else:
        cls = "rifle"
    # refine generic rifle kind with name heuristics
    if cls in ("rifle", "sniper"):
        if MACHINE_GUN_RE.search(section):
            return "mg"
        if GRENADE_LAUNCHER_RE.search(section):
            return "grenade"
    return cls


SCI_RE = re.compile(r"(scientific|_sci_|^sci_|ecolog_outfit|hybrid|seva)")
COMBAT_RE = re.compile(
    r"(exo|nosorog|proto|specops|pantsir|military|army_outfit|"
    r"heavy|assault|light_(dolg|freedom|isg|loner|merc|monolit|voen)_outfit)"
)


def grok_groups(gamma):
    """Map every section of grok_items_tier.ltx to its preceding ``;--`` header.

    GAMMA groups the file exactly the way the design brief groups the barter
    tabs (Pistols, SMG, Shotgun, Rifles/AR's, Sniper, Heavy, Explosives and
    the suit classes), so the header is the most reliable classifier we have
    for sections whose ``kind`` lives inside the packed game archives.
    """
    path = os.path.join(gamma, "configs", "Items", "settings", "grok_items_tier.ltx")
    out = {}
    header = ""
    if not os.path.isfile(path):
        return out
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if line.startswith(";--"):
                text = line[3:].strip()
                if text:
                    header = text
                continue
            m = SECTION_RE.match(line)
            if m and header:
                out.setdefault(m.group(1).strip(), header)
    return out


WEAPON_HEADERS = (
    ("pistol", "pistol"),
    ("smg", "smg"),
    ("shotgun", "shotgun"),
    ("sniper", "sniper"),
    ("rifle", "rifle"),
    ("heavy", "mg"),
    ("explosive", "grenade"),
)

ARMOR_HEADERS = (
    ("scientific", "armor_scientific"),
    ("medium/heavy", "armor_combined"),
    ("exo", "armor_combat"),
    ("heavy/assault", "armor_combat"),
    ("heavy", "armor_combat"),
    ("medium", "armor_combined"),
    ("light", "armor_combined"),
    ("varied", "armor_combined"),
)


def class_from_weapon_header(header):
    if not header:
        return None
    low = header.lower()
    for needle, cls in WEAPON_HEADERS:
        if needle in low:
            return cls
    return None


def class_from_armor_header(header):
    if not header:
        return None
    low = header.lower()
    for needle, cls in ARMOR_HEADERS:
        if needle in low:
            return cls
    return None


def weapon_class(section, kind):
    if kind in KIND_TO_CLASS:
        cls = KIND_TO_CLASS[kind]
    elif kind == "w_explosive":
        return "grenade"
    elif kind in ("w_misc", "w_ammo"):
        return None
    else:
        cls = "rifle"
    # refine generic rifle kind with name heuristics
    if cls in ("rifle", "sniper"):
        if MACHINE_GUN_RE.search(section):
            return "mg"
        if GRENADE_LAUNCHER_RE.search(section):
            return "grenade"
    return cls


# --------------------------------------------------------------------------
# Cost spread
# --------------------------------------------------------------------------
def spread(n, lo, hi):
    """Linear spread of values in [lo, hi] over ``n`` entries."""
    if n <= 0:
        return []
    if n == 1:
        return [lo]
    return [int(round(lo + (hi - lo) * i / (n - 1))) for i in range(n)]


def build_entries(gamma):
    tiers = grok_tiers(gamma)
    kinds = weapon_kinds(gamma)
    groups = grok_groups(gamma)

    entries = []
    missing_kind = 0
    for sec, gtier in sorted(tiers.items()):
        btier = TIER_MAP[gtier]
        if sec.startswith("wpn_"):
            cls = class_from_weapon_header(groups.get(sec))
            if cls is None:
                kind = kinds.get(sec)
                if kind is None:
                    missing_kind += 1
                    continue
                cls = weapon_class(sec, kind)
            if cls is None:
                continue
            entries.append({"item": sec, "tier": btier, "grok": gtier, "class": cls})
        elif sec.endswith("_outfit"):
            cls = class_from_armor_header(groups.get(sec))
            if cls is None:
                cls = armor_class(sec)
            entries.append(
                {"item": sec, "tier": btier, "grok": gtier, "class": cls}
            )

    # collapse optic/attachment variants onto their base weapon
    families = {}
    for e in entries:
        if e["class"].startswith("armor"):
            families[("armor", e["item"])] = e
            continue
        fam = strip_variant(e["item"])
        key = ("weapon", fam)
        cur = families.get(key)
        if cur is None or (e["tier"], e["grok"], e["item"]) < (
            cur["tier"],
            cur["grok"],
            cur["item"],
        ):
            families[key] = e
    entries = list(families.values())

    # spread costs inside every (class, tier) bucket
    buckets = collections.defaultdict(list)
    for e in entries:
        buckets[(e["class"], e["tier"])].append(e)

    for (_cls, _tier), group in buckets.items():
        group.sort(key=lambda e: (e["grok"], e["item"]))
        toks = spread(len(group), TOKEN_MIN, TOKEN_MAX)
        reqs = spread(len(group), REQ_MIN, REQ_MAX)
        for e, tk, rq in zip(group, toks, reqs):
            e["tokens"] = tk
            e["patches"] = rq
            e["parts"] = rq
            if e["class"] == "armor_scientific":
                # 1-3 distinct artefacts, tier scaled; veteran wants tier 3
                e["artifacts"] = e["tier"]
                e["artifact_tier"] = e["tier"]
            else:
                e["artifacts"] = 0
                e["artifact_tier"] = 0

    entries.sort(key=lambda e: (e["class"], e["tier"], e["tokens"], e["item"]))
    return entries, missing_kind


def crafted_artifacts(gamma):
    """Artefact sections that are produced by a workshop recipe.

    GAMMA lists artefact recipes in ``configs/Items/settings/craft.ltx`` as
    ``x_af_<output> = <level>, <recipe>, <ingredients...>``.
    """
    path = os.path.join(gamma, "configs", "Items", "settings", "craft.ltx")
    out = set()
    if not os.path.isfile(path):
        return out
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        for raw in fh:
            line = raw.split(";", 1)[0].strip()
            if not line.startswith("x_af_") or "=" not in line:
                continue
            out.add(line.split("=", 1)[0].strip()[2:])
    return out


def build_artifacts(gamma):
    path = os.path.join(gamma, "configs", "Items", "items", "items_artefacts.ltx")
    data = parse_ltx(path) if os.path.isfile(path) else {}
    tiers = grok_tiers(gamma)
    crafted = crafted_artifacts(gamma)
    out = []
    for sec in sorted(data):
        kind = inherit(data, sec, "kind") or ""
        if not kind.startswith("i_arty"):
            continue
        if sec.endswith("_absorbation") or sec.startswith("af_activation"):
            continue
        if kind == "i_arty_junk":
            continue
        # only real artefacts: no story halves, markers or unique quest items
        if not sec.startswith("af_") or "quest" in sec.lower():
            continue
        try:
            tier = int(float(inherit(data, sec, "tier") or tiers.get(sec) or 0))
        except (TypeError, ValueError):
            tier = 0
        if tier not in TIER_MAP:
            continue
        out.append(
            {
                "item": sec,
                "tier": TIER_MAP[tier],
                "grok": tier,
                "crafted": 1 if sec in crafted else 0,
            }
        )
    return out


# --------------------------------------------------------------------------
# Emit
# --------------------------------------------------------------------------
HEADER = """\
;-- ==========================================================================
;-- barter_generated.ltx -- GENERATED FILE, DO NOT EDIT BY HAND
;--   generated by tools/generate_barter_data.py
;--   from %(gamma)s
;-- ==========================================================================
;-- Every section describes one barter offer:
;--   item          section name of the item handed out
;--   tier          1 = Novice, 2 = Experienced, 3 = Veteran
;--   class         tab the entry is shown under
;--   tokens        quest tokens of the matching tier consumed
;--   patches       faction patches (any from the tier pool)
;--   parts         mutant parts (any from the tier pool)
;--   artifacts     distinct artefacts required (scientific suits only)
;--   artifact_tier required artefact tier, 0 = no artefact needed
;-- ==========================================================================
"""


def write_entries(path, entries, gamma):
    lines = [HEADER % {"gamma": gamma}]
    for e in entries:
        lines.append("[barter_%s]" % e["item"])
        lines.append("\titem\t\t\t= %s" % e["item"])
        lines.append("\ttier\t\t\t= %d" % e["tier"])
        lines.append("\tclass\t\t\t= %s" % e["class"])
        lines.append("\ttokens\t\t\t= %d" % e["tokens"])
        lines.append("\tpatches\t\t\t= %d" % e["patches"])
        lines.append("\tparts\t\t\t= %d" % e["parts"])
        lines.append("\tartifacts\t\t= %d" % e["artifacts"])
        lines.append("\tartifact_tier\t\t= %d" % e["artifact_tier"])
        lines.append("")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


ART_HEADER = """\
;-- ==========================================================================
;-- barter_artifacts.ltx -- GENERATED FILE, DO NOT EDIT BY HAND
;--   artefacts accepted by the Yanov scientists exchange
;--   junk artefacts (kind i_arty_junk) are deliberately not listed
;-- ==========================================================================
;--   item    artefact section
;--   tier    token tier the artefact converts into
;--   crafted 1 = crafted artefact, needed for Veteran tokens
;-- ==========================================================================
"""


def write_artifacts(path, arts):
    lines = [ART_HEADER]
    for a in arts:
        lines.append("[barter_artifact_%s]" % a["item"])
        lines.append("\titem\t\t\t= %s" % a["item"])
        lines.append("\ttier\t\t\t= %d" % a["tier"])
        lines.append("\tcrafted\t\t\t= %d" % a["crafted"])
        lines.append("")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gamma", default=DEFAULT_GAMMA, help="path to gamedata/")
    ap.add_argument("--out", default=OUT_FILE)
    ap.add_argument("--check", action="store_true", help="validate inputs only")
    args = ap.parse_args(argv)

    if not os.path.isdir(args.gamma):
        sys.exit("! gamedata folder not found: %s" % args.gamma)

    entries, missing = build_entries(args.gamma)
    arts = build_artifacts(args.gamma)

    per_class = collections.Counter(e["class"] for e in entries)
    per_tier = collections.Counter(e["tier"] for e in entries)

    print("barter entries: %d" % len(entries))
    for cls in sorted(per_class):
        print("  %-18s %4d" % (cls, per_class[cls]))
    print("  tiers 1/2/3:   %d / %d / %d" % (
        per_tier[1], per_tier[2], per_tier[3]))
    print("artefacts accepted: %d (%d crafted)" % (
        len(arts), sum(a["crafted"] for a in arts)))
    if missing:
        print("weapons with a tier but no loose 'kind' (skipped): %d" % missing)

    if args.check:
        return 0 if entries else 1

    write_entries(args.out, entries, args.gamma)
    write_artifacts(ART_OUT_FILE, arts)
    print("wrote %s" % args.out)
    print("wrote %s" % ART_OUT_FILE)
    return 0


if __name__ == "__main__":
    sys.exit(main())

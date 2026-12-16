#!/usr/bin/env python3
"""Validator for the GAMMA tiered-barter addon.

Usage
-----
    python tools/validate_barter.py gamedata/configs/
    python tools/validate_barter.py --check-tiers
    python tools/validate_barter.py --audit-loot
    python tools/validate_barter.py --audit-loot --gamma "F:\\RayLinkGames\\GAMMA\\game\\gamedata"

With no flags every check runs: schema, tiers, ui/text and the loot audit.
With --check-tiers only the tier checks run, with --audit-loot only the loot
audit runs.  ``--gamma`` points at a GAMMA ``gamedata`` folder; when it is
present the validator cross-checks the addon against the live GAMMA configs
(``--no-gamma`` skips that).

Exit code is 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_GAMMA = os.environ.get("GAMMA_GAMEDATA", r"F:\RayLinkGames\GAMMA\game\gamedata")

TABS = [
    "pistol", "smg", "rifle", "shotgun", "sniper", "mg", "grenade", "melee",
    "armor_combat", "armor_combined", "armor_scientific",
]
WEAPON_TABS = {"pistol", "smg", "rifle", "shotgun", "sniper", "mg", "grenade", "melee"}
ARMOR_TABS = {"armor_combat", "armor_combined", "armor_scientific"}

TIER_RANKS = ["novice", "trainee", "experienced", "professional",
              "veteran", "expert", "master", "legend"]

WEAPON_KINDS = ["w_pistol", "w_shotgun", "w_rifle", "w_sniper", "w_melee"]
ARMOR_KINDS = ["o_light", "o_medium", "o_sci", "o_heavy"]
EQUIPMENT_KINDS = WEAPON_KINDS + ARMOR_KINDS

TOKEN_SECTIONS = ["barter_token_novice", "barter_token_experienced", "barter_token_veteran"]

# Matches [section], [section]:parent and the DLTX modifiers ![section] / @[section]
SECTION_RE = re.compile(r"^([!@]?)\[([^\]]+)\]\s*(?::\s*(.*))?$")


# ---------------------------------------------------------------------------
# reporting helpers
# ---------------------------------------------------------------------------
class Report:
    def __init__(self):
        self.errors = 0
        self.warnings = 0
        self.lines = []

    def ok(self, section, msg):
        self.lines.append(("ok", section, msg))

    def fail(self, section, msg):
        self.errors += 1
        self.lines.append(("FAIL", section, msg))

    def warn(self, section, msg):
        self.warnings += 1
        self.lines.append(("warn", section, msg))

    def info(self, section, msg):
        self.lines.append(("info", section, msg))

    def dump(self):
        for level, section, msg in self.lines:
            if level == "ok":
                print("  [ok]   %-14s %s" % (section, msg))
            elif level == "FAIL":
                print("  [FAIL] %-14s %s" % (section, msg))
            elif level == "warn":
                print("  [warn] %-14s %s" % (section, msg))
            else:
                print("  [info] %-14s %s" % (section, msg))


# ---------------------------------------------------------------------------
# LTX parsing
# ---------------------------------------------------------------------------
def parse_ltx(path):
    """Return {section: [(key, value), ...]} preserving line order.

    The section key carries the DLTX modifier prefix, so ``![dialogs]`` is
    stored unter ``"![dialogs]"`` and ``@[kind_tier_effect_common]`` under
    ``"@[kind_tier_effect_common]"``.  A ``[child]:parent`` declaration stores
    the parent name under the pseudo key ``#parent``.
    """
    data = {}
    cur = None
    try:
        fh = open(path, "r", encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    with fh:
        for raw in fh:
            line = raw.split(";", 1)[0].strip()
            if not line:
                continue
            m = SECTION_RE.match(line)
            if m:
                prefix, name, parent = m.group(1), m.group(2).strip(), (m.group(3) or "").strip()
                key_name = "%s[%s]" % (prefix, name) if prefix else name
                cur = data.setdefault(key_name, [])
                if parent:
                    cur.append(("#parent", parent))
                continue
            if line.startswith("#"):
                continue
            if cur is None:
                continue
            if "=" in line:
                key, val = line.split("=", 1)
                cur.append((key.strip(), val.strip()))
            else:
                cur.append((line.strip(), ""))
    return data


def sec_dict(pairs):
    out = {}
    for k, v in pairs or []:
        if k not in out:
            out[k] = v
    return out


def ltx_get(data, section, key, default=None):
    for k, v in data.get(section) or []:
        if k == key:
            return v
    return default


def inherit_get(data, section, key, _depth=0):
    """Resolve ``key`` on ``section`` walking [child]:parent1,parent2 chains."""
    if _depth > 16 or section not in data:
        return None
    val = ltx_get(data, section, key)
    if val is not None:
        return val
    parents = ltx_get(data, section, "#parent")
    if not parents:
        return None
    for parent in (p.strip() for p in parents.split(",")):
        if parent and parent != section:
            found = inherit_get(data, parent, key, _depth + 1)
            if found is not None:
                return found
    return None


def split_csv(value):
    return [p.strip() for p in (value or "").split(",") if p.strip()]


def parse_number(value, default=None):
    try:
        f = float(str(value).strip())
    except (TypeError, ValueError):
        return default
    return int(f) if f == int(f) else f


# ---------------------------------------------------------------------------
# loading the addon files
# ---------------------------------------------------------------------------
class Addon:
    def __init__(self, configs_dir):
        self.configs = configs_dir
        self.barter_dir = os.path.join(configs_dir, "items", "barter")
        self.config_path = os.path.join(self.barter_dir, "barter_config.ltx")
        self.items_path = os.path.join(self.barter_dir, "barter_generated.ltx")
        self.art_path = os.path.join(self.barter_dir, "barter_artifacts.ltx")
        self.mod_ltx_path = os.path.join(configs_dir, "mod_system_zzzz_barter.ltx")
        self.dialogs_path = os.path.join(configs_dir, "gameplay", "dialogs_barter.xml")
        self.ui_path = os.path.join(configs_dir, "ui", "ui_barter_menu.xml")
        self.stash_path = os.path.join(configs_dir, "items", "settings",
                                       "mod_grok_treasure_manager_barter.ltx")
        self.tier_patch_path = os.path.join(configs_dir, "items", "settings",
                                            "mod_grok_items_tier_barter.ltx")
        self.scripts_dir = os.path.join(os.path.dirname(configs_dir), "scripts")

        self.config = parse_ltx(self.config_path)
        self.items = parse_ltx(self.items_path)
        self.artifacts = parse_ltx(self.art_path)
        self.mod_ltx = parse_ltx(self.mod_ltx_path)
        self.stash_patch = parse_ltx(self.stash_path)
        self.tier_patch = parse_ltx(self.tier_patch_path)

    # -- helpers ----------------------------------------------------------
    def tiers(self):
        tiers = {}
        for i in (1, 2, 3):
            sec = "barter_tier_%d" % i
            if self.config and sec in self.config:
                d = sec_dict(self.config[sec])
                tiers[i] = {
                    "name": d.get("name"),
                    "token": d.get("token"),
                    "patches": split_csv(d.get("patches")),
                    "parts": split_csv(d.get("parts")),
                    "levels": split_csv(ltx_get(self.config, "barter_levels_%d" % i, "levels", "")),
                }
        return tiers

    def tabs(self):
        if not self.config or "barter_tabs" not in self.config:
            return []
        return split_csv(ltx_get(self.config, "barter_tabs", "list", ""))

    def default_tab(self):
        return ltx_get(self.config, "barter_tabs", "default", None) if self.config else None

    def corpse_tokens(self):
        out = {}
        if self.config and "barter_corpse_tokens" in self.config:
            for k, v in self.config["barter_corpse_tokens"]:
                parts = split_csv(v)
                if len(parts) >= 2:
                    out[k] = (parse_number(parts[0]), parse_number(parts[1]))
        return out

    def script_text(self, name):
        path = os.path.join(self.scripts_dir, name)
        try:
            return open(path, "r", encoding="utf-8", errors="replace").read()
        except OSError:
            return None

    def read_text(self, lang, name):
        path = os.path.join(self.configs, "text", lang, name)
        try:
            return open(path, "r", encoding="cp1251").read()
        except OSError:
            return None


def parse_text_xml(raw):
    """Return {id: text} from an Anomaly string table file, or None."""
    if raw is None:
        return None
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None
    out = {}
    for el in root.findall("string"):
        sid = el.get("id")
        text_el = el.find("text")
        if sid:
            out[sid] = (text_el.text or "") if text_el is not None else ""
    return out


# ---------------------------------------------------------------------------
# 1. schema checks
# ---------------------------------------------------------------------------
def check_schema(addon, rep):
    sec = "schema"
    if not addon.config:
        rep.fail(sec, "missing %s" % addon.config_path)
        return
    rep.ok(sec, "barter_config.ltx parsed (%d sections)" % len(addon.config))

    # required sections
    for name in ("barter_config", "barter_tabs", "barter_traders", "barter_corpse_tokens",
                 "barter_tier_1", "barter_tier_2", "barter_tier_3",
                 "barter_levels_1", "barter_levels_2", "barter_levels_3"):
        if name not in addon.config:
            rep.fail(sec, "section [%s] is missing from barter_config.ltx" % name)

    # balance knobs
    cfg_keys = {
        "tokens_per_task": (1, 5),
        "tokens_per_task_hard": (1, 10),
        "hard_task_rank": (0, 5),
        "stash_tokens_min": (2, 3),
        "stash_tokens_max": (2, 3),
        "trade_cooldown_ms": (0, 10000),
        "item_condition": (0.01, 1.0),
        "corpse_tokens_min": (1, 5),
        "corpse_tokens_max": (1, 5),
    }
    for key, (lo, hi) in cfg_keys.items():
        v = parse_number(ltx_get(addon.config, "barter_config", key))
        if v is None:
            rep.fail(sec, "barter_config: %s is missing" % key)
        elif not (lo <= v <= hi):
            rep.fail(sec, "barter_config: %s = %s is outside [%s, %s]" % (key, v, lo, hi))
    for key in ("strip_corpse_equipment", "strip_trader_equipment"):
        v = parse_number(ltx_get(addon.config, "barter_config", key))
        if v not in (0, 1):
            rep.fail(sec, "barter_config: %s must be 0 or 1" % key)
    smin = parse_number(ltx_get(addon.config, "barter_config", "stash_tokens_min"))
    smax = parse_number(ltx_get(addon.config, "barter_config", "stash_tokens_max"))
    if smin is not None and smax is not None and smin > smax:
        rep.fail(sec, "stash_tokens_min (%s) > stash_tokens_max (%s)" % (smin, smax))
    cmin = parse_number(ltx_get(addon.config, "barter_config", "corpse_tokens_min"))
    cmax = parse_number(ltx_get(addon.config, "barter_config", "corpse_tokens_max"))
    if cmin is not None and cmax is not None and cmin > cmax:
        rep.fail(sec, "corpse_tokens_min (%s) > corpse_tokens_max (%s)" % (cmin, cmax))

    # tabs
    tabs = addon.tabs()
    if tabs != TABS:
        missing = [t for t in TABS if t not in tabs]
        extra = [t for t in tabs if t not in TABS]
        if missing:
            rep.fail(sec, "barter_tabs is missing: %s" % ", ".join(missing))
        if extra:
            rep.fail(sec, "barter_tabs has unknown entries: %s" % ", ".join(extra))
        if not missing and not extra:
            rep.fail(sec, "barter_tabs order differs from the required left-to-right order")
    else:
        rep.ok(sec, "tabs present in order: %s" % ", ".join(tabs))
    if addon.default_tab() not in tabs:
        rep.fail(sec, "barter_tabs: default '%s' is not one of the tabs" % addon.default_tab())

    # tiers
    tiers = addon.tiers()
    if len(tiers) != 3:
        rep.fail(sec, "expected 3 tier sections, found %d" % len(tiers))
    seen_tokens, seen_levels, seen_patch_pools = {}, {}, {}
    for i in (1, 2, 3):
        t = tiers.get(i)
        if not t:
            continue
        if not t["token"]:
            rep.fail(sec, "barter_tier_%d: token is missing" % i)
        else:
            if t["token"] in seen_tokens:
                rep.fail(sec, "token %s is used by tier %d and tier %d" % (t["token"], seen_tokens[t["token"]], i))
            seen_tokens[t["token"]] = i
        if not t["patches"]:
            rep.fail(sec, "barter_tier_%d: patch pool is empty" % i)
        if not t["parts"]:
            rep.fail(sec, "barter_tier_%d: mutant part pool is empty" % i)
        if not t["levels"]:
            rep.fail(sec, "barter_levels_%d: level list is empty" % i)
        for lvl in t["levels"]:
            if lvl in seen_levels:
                rep.fail(sec, "level '%s' is listed in tier %d and tier %d" % (lvl, seen_levels[lvl], i))
            seen_levels[lvl] = i
        for pool_name in ("patches", "parts"):
            for item in t[pool_name]:
                key = (pool_name, item)
                if key in seen_patch_pools:
                    rep.fail(sec, "%s '%s' appears in the pools of tier %d and tier %d"
                             % (pool_name, item, seen_patch_pools[key], i))
                seen_patch_pools[key] = i
    if len(seen_tokens) == 3:
        rep.ok(sec, "three distinct token tiers, level lists disjoint (%d levels)" % len(seen_levels))

    # traders
    traders = sec_dict(addon.config.get("barter_traders"))
    barter_ids = split_csv(traders.get("barter"))
    exchange_ids = split_csv(traders.get("exchange"))
    if len(barter_ids) != 5:
        rep.fail(sec, "barter_traders: expected 5 barter traders, found %d (%s)"
                 % (len(barter_ids), ", ".join(barter_ids)))
    if len(exchange_ids) < 1:
        rep.fail(sec, "barter_traders: no exchange trader listed")
    overlap = set(barter_ids) & set(exchange_ids)
    if overlap:
        rep.fail(sec, "character ids listed as both barter and exchange traders: %s"
                 % ", ".join(sorted(overlap)))
    if barter_ids and exchange_ids:
        rep.ok(sec, "%d barter traders, %d exchange traders" % (len(barter_ids), len(exchange_ids)))

    # corpse token table
    corpse = addon.corpse_tokens()
    for rank in ("novice", "legend"):
        if rank not in corpse:
            rep.fail(sec, "barter_corpse_tokens: rank '%s' is missing" % rank)
    for rank, (tier, chance) in sorted(corpse.items()):
        if tier not in (1, 2, 3):
            rep.fail(sec, "barter_corpse_tokens: '%s' has invalid token tier %s" % (rank, tier))
        if chance is None or not (0 < chance <= 100):
            rep.fail(sec, "barter_corpse_tokens: '%s' has invalid chance %s" % (rank, chance))
    if len(corpse) >= 2:
        rep.ok(sec, "corpse token table covers %d ranks" % len(corpse))

    # mod_system file: dialogs + token items
    if not addon.mod_ltx:
        rep.fail(sec, "missing %s" % addon.mod_ltx_path)
    else:
        mod_name = os.path.basename(addon.mod_ltx_path).lower()
        if mod_name <= "mod_system_zzz_grok_armor_exchange.ltx":
            rep.fail(sec, "%s would be overridden by mod_system_zzz_grok_armor_exchange.ltx (name must sort after it)" % mod_name)
        files = ltx_get(addon.mod_ltx, "![dialogs]", "files", "")
        files_list = split_csv(files)
        if "dialogs_barter" not in files_list:
            rep.fail(sec, "![dialogs] files does not include dialogs_barter")
        elif "dialogs_grok_armor_exchange" not in files_list:
            rep.warn(sec, "![dialogs] files does not include dialogs_grok_armor_exchange (GAMMA baseline changed?)")
        else:
            rep.ok(sec, "![dialogs] registers dialogs_barter (%d files)" % len(files_list))
        for i, token in ((1, "barter_token_novice"), (2, "barter_token_experienced"),
                         (3, "barter_token_veteran")):
            if token not in addon.mod_ltx:
                rep.fail(sec, "token section [%s] is missing from mod_system_zzzz_barter.ltx" % token)
                continue
            for key in ("kind", "inv_name", "inv_name_short", "description", "inv_weight",
                        "icons_texture", "inv_grid_width", "inv_grid_height", "inv_grid_x", "inv_grid_y"):
                if inherit_get(addon.mod_ltx, token, key) is None:
                    rep.fail(sec, "%s: '%s' is missing" % (token, key))
            kind = inherit_get(addon.mod_ltx, token, "kind")
            if kind != "i_quest":
                rep.fail(sec, "%s: kind should be i_quest (stash kind), got %s" % (token, kind))
            for key in ("inv_name", "description"):
                sid = inherit_get(addon.mod_ltx, token, key)
                if sid and not sid.startswith("st_barter_"):
                    rep.fail(sec, "%s: %s '%s' does not use the st_barter_ prefix" % (token, key, sid))
        tier_tokens = [tiers[i]["token"] for i in (1, 2, 3) if tiers.get(i)]
        if tier_tokens and all(t in addon.mod_ltx for t in tier_tokens if t):
            rep.ok(sec, "token item sections defined: %s" % ", ".join(tier_tokens))


# ---------------------------------------------------------------------------
# 2. tier checks
# ---------------------------------------------------------------------------
def check_tiers(addon, rep):
    sec = "tiers"
    tiers = addon.tiers()
    tabs = set(addon.tabs())
    if not addon.items:
        rep.fail(sec, "missing %s" % addon.items_path)
        return
    if not addon.artifacts:
        rep.fail(sec, "missing %s" % addon.art_path)
    if not tiers:
        rep.fail(sec, "no tiers found in barter_config.ltx")
        return

    # artefact pools available per tier
    art_by_tier = {1: 0, 2: 0, 3: 0}
    art_crafted = {1: 0, 2: 0, 3: 0}
    offered = {}
    buckets = {}
    for sname, pairs in addon.items.items():
        if not sname.startswith("barter_"):
            rep.fail(sec, "[%s]: section name must be prefixed with barter_" % sname)
            continue
        d = sec_dict(pairs)
        required = ("item", "tier", "class", "tokens", "patches", "parts", "artifacts", "artifact_tier")
        missing = [k for k in required if k not in d]
        if missing:
            rep.fail(sec, "[%s]: missing keys: %s" % (sname, ", ".join(missing)))
            continue
        item = d["item"]
        if not item:
            rep.fail(sec, "[%s]: item is empty" % sname)
        if not (item.startswith("wpn_") or item.endswith("_outfit")):
            rep.fail(sec, "[%s]: item '%s' is neither a weapon (wpn_*) nor an outfit (*_outfit)" % (sname, item))
        tier = parse_number(d["tier"])
        if tier not in (1, 2, 3) or tier not in tiers:
            rep.fail(sec, "[%s]: invalid tier '%s'" % (sname, d["tier"]))
            continue
        klass = d["class"]
        if klass not in tabs:
            rep.fail(sec, "[%s]: class '%s' is not one of the tabs" % (sname, klass))
            continue
        tokens = parse_number(d["tokens"], -1)
        patches = parse_number(d["patches"], -1)
        parts = parse_number(d["parts"], -1)
        artifacts = parse_number(d["artifacts"], -1)
        artifact_tier = parse_number(d["artifact_tier"], -1)
        if tokens is None or tokens < 1:
            rep.fail(sec, "[%s]: tokens must be >= 1 (got %s)" % (sname, d["tokens"]))
            continue
        if tokens > 10:
            rep.fail(sec, "[%s]: tokens %d exceeds the 10 token ceiling" % (sname, tokens))
        if patches is None or patches < 1:
            rep.fail(sec, "[%s]: needs at least one faction patch from the tier pool" % sname)
        if parts is None or parts < 1:
            rep.fail(sec, "[%s]: needs at least one mutant part from the tier pool" % sname)
        if patches is not None and patches > 3:
            rep.fail(sec, "[%s]: patches %d exceeds the 1-3 range" % (sname, patches))
        if parts is not None and parts > 3:
            rep.fail(sec, "[%s]: parts %d exceeds the 1-3 range" % (sname, parts))
        if klass == "armor_scientific":
            if not (1 <= artifacts <= 3):
                rep.fail(sec, "[%s]: scientific suits need 1-3 distinct artifacts (got %s)"
                         % (sname, d["artifacts"]))
            if artifact_tier not in (1, 2, 3):
                rep.fail(sec, "[%s]: invalid artifact_tier '%s'" % (sname, d["artifact_tier"]))
            elif artifact_tier != tier:
                rep.fail(sec, "[%s]: artifact_tier %d must scale with the suit tier %d"
                         % (sname, artifact_tier, tier))
        else:
            if artifacts != 0 or artifact_tier != 0:
                rep.fail(sec, "[%s]: only scientific suits may require artifacts (got %s/%s)"
                         % (sname, d["artifacts"], d["artifact_tier"]))
        if item in offered:
            rep.fail(sec, "item '%s' is offered twice ([%s] and [%s])" % (item, offered[item], sname))
        offered[item] = sname

        # tier pool sanity: the tier that owns the offer must define its pools
        if not tiers[tier]["patches"] or not tiers[tier]["parts"] or not tiers[tier]["token"]:
            rep.fail(sec, "[%s]: tier %d pool/token is incomplete" % (sname, tier))
        buckets.setdefault((klass, tier), []).append((tokens, sname))
        offered[item] = sname

    # every tab must have at least one offer in at least one tier
    classes_seen = set(k[0] for k in buckets)
    missing_classes = [t for t in TABS if t not in classes_seen]
    if missing_classes:
        rep.fail(sec, "tabs without any barter offer: %s" % ", ".join(missing_classes))
    else:
        rep.ok(sec, "all %d tabs have offers" % len(TABS))

    # progression within each (class, tier) bucket
    for (klass, tier), rows in sorted(buckets.items()):
        rows_sorted = sorted(rows)
        vals = [r[0] for r in rows_sorted]
        if vals != sorted(vals):
            rep.fail(sec, "%s tier %d: offers are not sorted by token cost" % (klass, tier))
        if len(vals) >= 2:
            if min(vals) > 2:
                rep.fail(sec, "%s tier %d: weakest offer costs %d tokens (expected <= 2)" % (klass, tier, min(vals)))
            if max(vals) < 8:
                rep.fail(sec, "%s tier %d: strongest offer costs only %d tokens (expected >= 8)" % (klass, tier, max(vals)))
        else:
            if vals and vals[0] > 3:
                rep.fail(sec, "%s tier %d: single offer costs %d tokens (expected <= 3)" % (klass, tier, vals[0]))

    total = sum(len(v) for v in buckets.values())
    rep.ok(sec, "%d barter offers in %d (class, tier) buckets" % (total, len(buckets)))
    per_tier = {1: 0, 2: 0, 3: 0}
    for (_cls, t), rows in buckets.items():
        per_tier[t] += len(rows)
    if all(per_tier.values()):
        rep.ok(sec, "offers per tier: 1=%d, 2=%d, 3=%d" % (per_tier[1], per_tier[2], per_tier[3]))
    else:
        rep.fail(sec, "at least one tier has no offers: %s" % per_tier)

    # artefacts
    if addon.artifacts:
        art_seen = {}
        for sname, pairs in addon.artifacts.items():
            if not sname.startswith("barter_artifact_"):
                rep.fail(sec, "[%s]: artefact section must be prefixed with barter_artifact_" % sname)
                continue
            d = sec_dict(pairs)
            item = d.get("item", "")
            tier = parse_number(d.get("tier"), -1)
            crafted = parse_number(d.get("crafted"), -1)
            if not item.startswith("af_"):
                rep.fail(sec, "[%s]: item '%s' is not an artefact section" % (sname, item))
            if tier not in (1, 2, 3):
                rep.fail(sec, "[%s]: invalid artefact tier '%s'" % (sname, d.get("tier")))
                continue
            if crafted not in (0, 1):
                rep.fail(sec, "[%s]: crafted must be 0 or 1" % sname)
            if item in art_seen:
                rep.fail(sec, "artefact '%s' is listed twice" % item)
            art_seen[item] = sname
            art_by_tier[tier] += 1
            if crafted == 1:
                art_crafted[tier] += 1
            if "junk" in item:
                rep.fail(sec, "[%s]: junk artefact '%s' must not be accepted" % (sname, item))
        for t in (1, 2, 3):
            if art_by_tier[t] == 0:
                rep.fail(sec, "artefact exchange: no artefacts of tier %d" % t)
        if art_crafted[3] == 0:
            rep.fail(sec, "artefact exchange: tier 3 has no crafted artefacts, Veteran tokens are unobtainable")
        else:
            rep.ok(sec, "artefacts: %d accepted (%d crafted); per tier 1/2/3 = %d/%d/%d"
                   % (len(art_seen), sum(art_crafted.values()),
                      art_by_tier[1], art_by_tier[2], art_by_tier[3]))
        if art_crafted[3] and art_by_tier[3] > art_crafted[3]:
            rep.info(sec, "%d raw tier 3 artefacts are listed but pay no Veteran tokens (crafted only)"
                     % (art_by_tier[3] - art_crafted[3]))


# ---------------------------------------------------------------------------
# 3. dialogs, UI and text checks
# ---------------------------------------------------------------------------
def check_ui_text(addon, rep):
    sec = "ui/text"
    texts = {}
    for lang in ("rus", "eng"):
        raw = addon.read_text(lang, "ui_st_barter.xml")
        parsed = parse_text_xml(raw)
        if parsed is None:
            rep.fail(sec, "text/%s/ui_st_barter.xml is missing or not valid windows-1251 XML" % lang)
            parsed = {}
        texts[lang] = parsed
    if texts["rus"] and texts["eng"]:
        only_rus = sorted(set(texts["rus"]) - set(texts["eng"]))
        only_eng = sorted(set(texts["eng"]) - set(texts["rus"]))
        if only_rus:
            rep.fail(sec, "strings only in rus: %s" % ", ".join(only_rus))
        if only_eng:
            rep.fail(sec, "strings only in eng: %s" % ", ".join(only_eng))
        empty = sorted(k for k, v in list(texts["eng"].items()) + list(texts["rus"].items()) if not v.strip())
        if empty:
            rep.fail(sec, "empty strings: %s" % ", ".join(empty))
        if not only_rus and not only_eng and not empty:
            rep.ok(sec, "rus/eng string tables match: %d strings each" % len(texts["eng"]))

    known = set(texts.get("eng", {})) | set(texts.get("rus", {}))

    # all st_barter_* ids referenced anywhere must be translated
    used = set()
    for dirpath, _dirs, files in os.walk(addon.configs):
        for fn in files:
            if not fn.lower().endswith((".ltx", ".xml", ".script")):
                continue
            p = os.path.join(dirpath, fn)
            if p.endswith("ui_st_barter.xml"):
                continue
            try:
                raw = open(p, "r", encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            used.update(re.findall(r"st_barter_[a-z0-9_]*[a-z0-9](?![a-z0-9_])", raw))
    for fn in os.listdir(addon.scripts_dir) if os.path.isdir(addon.scripts_dir) else []:
        if fn.endswith(".script"):
            raw = addon.script_text(fn) or ""
            used.update(re.findall(r"st_barter_[a-z0-9_]*[a-z0-9](?![a-z0-9_])", raw))
    missing = sorted(u for u in used if u not in known)
    if missing:
        rep.fail(sec, "strings used but not translated: %s" % ", ".join(missing))
    else:
        rep.ok(sec, "all %d referenced st_barter_* ids are translated in both languages" % len(used))

    # dialog XML
    try:
        droot = ET.parse(addon.dialogs_path).getroot()
    except (OSError, ET.ParseError) as exc:
        rep.fail(sec, "dialogs_barter.xml is not valid: %s" % exc)
        droot = None
    if droot is not None:
        dialog_ids = [d.get("id") for d in droot.findall("dialog")]
        for need in ("barter_dialog", "barter_exchange_dialog"):
            if need not in dialog_ids:
                rep.fail(sec, "dialogs_barter.xml: dialog '%s' is missing" % need)
        for d in droot.findall("dialog"):
            did = d.get("id")
            phrases = d.findall("phrase_list/phrase")
            ids = [p.get("id") for p in phrases]
            if len(ids) != len(set(ids)):
                rep.fail(sec, "dialog %s has duplicate phrase ids" % did)
            by_id = {p.get("id"): p for p in phrases}
            for p in phrases:
                t = p.findtext("text")
                if not t or t not in known:
                    rep.fail(sec, "dialog %s phrase %s: text '%s' is not translated" % (did, p.get("id"), t))
                for nxt in p.findall("next"):
                    if (nxt.text or "").strip() not in by_id:
                        rep.fail(sec, "dialog %s phrase %s: next '%s' does not exist" % (did, p.get("id"), nxt.text))
                act = p.findtext("action")
                if act:
                    act = act.strip()
                    if "." not in act:
                        rep.fail(sec, "dialog %s phrase %s: action '%s' is not script.func" % (did, p.get("id"), act))
                    else:
                        script, func = act.split(".", 1)
                        src = addon.script_text(script + ".script")
                        if src is None:
                            rep.fail(sec, "dialog action '%s': script %s.script not found" % (act, script))
                        elif not re.search(r"(?m)^\s*function\s+%s\s*\(" % re.escape(func), src):
                            rep.fail(sec, "dialog action '%s': function %s not defined in %s.script" % (act, func, script))
        if dialog_ids:
            rep.ok(sec, "dialogs_barter.xml: %d dialogs, phrases and actions resolved" % len(dialog_ids))

    # UI XML
    try:
        uroot = ET.parse(addon.ui_path).getroot()
    except (OSError, ET.ParseError) as exc:
        rep.fail(sec, "ui_barter_menu.xml is not valid: %s" % exc)
        uroot = None
    if uroot is not None:
        ui_ids = set()
        for el in uroot.iter():
            if el.tag == "text" and el.text:
                txt = el.text.strip()
                # plain symbols (the ">" tier arrows) are not string ids
                if re.match(r"^[a-z_][a-z0-9_]+$", txt):
                    ui_ids.add(txt)
            for attr in ("caption", "hint"):
                if el.get(attr):
                    ui_ids.add(el.get(attr))
        missing_ui = sorted(i for i in ui_ids if i not in known)
        if missing_ui:
            rep.fail(sec, "ui_barter_menu.xml uses untranslated ids: %s" % ", ".join(missing_ui))
        # every control referenced from barter_ui.script must exist in the XML
        names = set(el.tag for el in uroot if isinstance(el.tag, str))
        ui_src = addon.script_text("barter_ui.script") or ""
        referenced = set(re.findall(r'xml:(?:Init3tButton|InitTextWnd|InitListBox|InitStatic)\("([a-z0-9_]+)"', ui_src))
        referenced.update(r.strip('"') for r in re.findall(r'"tab_[a-z_]+"', ui_src))
        referenced = set(r for r in referenced if not r.endswith("_"))
        missing_ctrl = sorted(r for r in referenced if r not in names)
        if missing_ctrl:
            rep.fail(sec, "barter_ui.script references controls missing from XML: %s" % ", ".join(missing_ctrl))
        elif not missing_ui:
            rep.ok(sec, "ui_barter_menu.xml: %d controls, %d strings resolved"
                   % (len(names), len(ui_ids)))

    # no hardcoded item sections in scripts
    hardcoded = []
    if os.path.isdir(addon.scripts_dir):
        for fn in sorted(os.listdir(addon.scripts_dir)):
            if not fn.endswith(".script"):
                continue
            src = addon.script_text(fn) or ""
            for m in re.finditer(r'["\']((?:wpn_|af_|mutant_part_|armor_)[a-z0-9_]+)["\']', src):
                hardcoded.append("%s: %s" % (fn, m.group(1)))
    if hardcoded:
        rep.fail(sec, "hardcoded item names in scripts: %s" % ", ".join(hardcoded))
    else:
        rep.ok(sec, "scripts contain no hardcoded weapon/artefact/part sections")


# ---------------------------------------------------------------------------
# 4. loot audit
# ---------------------------------------------------------------------------
def audit_loot(addon, rep, gamma):
    sec = "loot"

    # -- stash override ------------------------------------------------
    if not addon.stash_patch:
        rep.fail(sec, "missing %s" % addon.stash_path)
    else:
        orig_stash = None
        if gamma:
            orig_stash = parse_ltx(os.path.join(gamma, "configs", "Items", "settings",
                                                "grok_treasure_manager.ltx"))
        stash_ok = True
        for tbl in ("@[kind_tier_effect_common]", "@[kind_tier_effect_rare]"):
            if tbl not in addon.stash_patch:
                rep.fail(sec, "%s: section %s is missing" % (os.path.basename(addon.stash_path), tbl))
                stash_ok = False
                continue
            base = re.search(r"\[([^\]]+)\]", tbl).group(1)
            rows = dict(addon.stash_patch[tbl])
            for kind in EQUIPMENT_KINDS:
                if kind not in rows:
                    rep.fail(sec, "%s: kind %s is not zeroed" % (tbl, kind))
                    stash_ok = False
                    continue
                head = rows[kind].split(",", 1)[0].strip()
                chance = parse_number(head)
                if chance is None or chance != 0:
                    rep.fail(sec, "%s: kind %s still has chance %s (must be 0)" % (tbl, kind, head))
                    stash_ok = False
            if "i_quest" not in rows:
                rep.fail(sec, "%s: token kind i_quest is missing" % tbl)
                stash_ok = False
                continue
            token_chance = parse_number(rows["i_quest"].split(",", 1)[0])
            tool_chance = None
            if "i_tool" in rows:
                tool_chance = parse_number(rows["i_tool"].split(",", 1)[0])
            elif orig_stash:
                for k, v in orig_stash.get(base) or []:
                    if k == "i_tool":
                        tool_chance = parse_number(v.split(",", 1)[0])
            if tool_chance is not None and token_chance != tool_chance:
                rep.fail(sec, "%s: token chance (%s) does not match tool chance (%s)"
                         % (tbl, token_chance, tool_chance))
                stash_ok = False
            elif tool_chance is None:
                rep.info(sec, "%s: tool chance not available without GAMMA (--gamma), token chance is %s"
                         % (tbl, token_chance))
        # plain [section] on a section that already exists aborts the game
        # with "DLTX Duplicate section ... wasn't marked as an override"
        for existing in ("possible_items", "kind_tier_effect_common", "kind_tier_effect_rare"):
            if existing in addon.stash_patch:
                rep.fail(sec, "stash override uses plain [%s] on an existing section; DLTX will abort, use @[%s]"
                         % (existing, existing))
                stash_ok = False
        if "@[possible_items]" not in addon.stash_patch:
            rep.fail(sec, "stash override: @[possible_items] token additions are missing")
            stash_ok = False
        else:
            listed = set(k for k, _v in addon.stash_patch["@[possible_items]"])
            for tok in TOKEN_SECTIONS:
                if tok not in listed:
                    rep.fail(sec, "@[possible_items] does not list %s" % tok)
                    stash_ok = False
        if stash_ok:
            rep.ok(sec, "stash override: weapon/armour kinds zeroed, tokens listed, chance = tool chance")

    # -- tier override -------------------------------------------------
    if not addon.tier_patch:
        rep.fail(sec, "missing %s" % addon.tier_patch_path)
    else:
        want = {"barter_token_novice": 1, "barter_token_experienced": 2, "barter_token_veteran": 3}
        ok = True
        for tok, tier in want.items():
            if tok not in addon.tier_patch:
                rep.fail(sec, "mod_grok_items_tier_barter.ltx: section [%s] is missing" % tok)
                ok = False
                continue
            got = parse_number(ltx_get(addon.tier_patch, tok, "tier"))
            if got != tier:
                rep.fail(sec, "mod_grok_items_tier_barter.ltx: %s tier = %s (expected %d)" % (tok, got, tier))
                ok = False
        if ok:
            rep.ok(sec, "stash tiers: tokens mapped to tiers 1/2/3")

    # -- corpse / trader script ----------------------------------------
    src = addon.script_text("barter_loot.script")
    if src is None:
        rep.fail(sec, "scripts/barter_loot.script is missing")
    else:
        need = {
            "create_release_item": r"create_release_item",
            "try_spawn_treasure": r"try_spawn_treasure",
            "trader_on_restock": r'trader_on_restock',
            "ActorMenu_on_trade_started": r'ActorMenu_on_trade_started',
            "strip_equipment": r"function\s+strip_equipment",
            "corpse_token_roll": r"corpse_token_roll",
        }
        miss = [k for k, rx in need.items() if not re.search(rx, src)]
        if miss:
            rep.fail(sec, "barter_loot.script: missing hooks: %s" % ", ".join(miss))
        else:
            rep.ok(sec, "barter_loot.script hooks present (corpse strip + tokens, trader strip, stash bundle)")

    cfg = addon.config or {}
    if parse_number(ltx_get(cfg, "barter_config", "strip_corpse_equipment")) != 1:
        rep.fail(sec, "barter_config: strip_corpse_equipment must be 1 (corpse weapon/armour drops are not removed)")
    if parse_number(ltx_get(cfg, "barter_config", "strip_trader_equipment")) != 1:
        rep.fail(sec, "barter_config: strip_trader_equipment must be 1 (trader equipment stock is not removed)")
    corpse = addon.corpse_tokens()
    missing_ranks = [r for r in TIER_RANKS if r not in corpse]
    if missing_ranks:
        rep.fail(sec, "barter_corpse_tokens: missing ranks: %s" % ", ".join(missing_ranks))

    # -- cross-check against a real GAMMA install ----------------------
    if not gamma or not os.path.isdir(gamma):
        rep.info(sec, "no GAMMA gamedata folder given (--gamma), skipped live cross-check")
        return

    gcfg = os.path.join(gamma, "configs")
    orig = parse_ltx(os.path.join(gcfg, "Items", "settings", "grok_treasure_manager.ltx"))
    if orig:
        orig_lists = {
            "kind_tier_effect_common": dict(orig.get("kind_tier_effect_common") or []),
            "kind_tier_effect_rare": dict(orig.get("kind_tier_effect_rare") or []),
        }
        for tbl, rows in orig_lists.items():
            for kind in EQUIPMENT_KINDS:
                if kind not in rows:
                    rep.warn(sec, "GAMMA %s has no kind '%s' any more (update the override)" % (tbl, kind))
            tool = parse_number(rows.get("i_tool", "").split(",", 1)[0]) if rows.get("i_tool") else None
            ours = dict((addon.stash_patch or {}).get("@" + tbl, []))
            tok = parse_number(ours.get("i_quest", "").split(",", 1)[0]) if ours.get("i_quest") else None
            if tool is not None and tok is not None and tool != tok:
                rep.fail(sec, "GAMMA %s: i_tool chance %s != our i_quest chance %s" % (tbl, tool, tok))
                return
        rep.ok(sec, "GAMMA grok_treasure_manager.ltx: all weapon/armour kinds exist and are zeroed; token chance matches i_tool")
        # possible_items: tokens are new
        orig_items = set(k for k, _v in orig.get("possible_items") or [])
        clash = [t for t in TOKEN_SECTIONS if t in orig_items]
        if clash:
            rep.warn(sec, "GAMMA possible_items already lists %s" % ", ".join(clash))
    else:
        rep.warn(sec, "GAMMA grok_treasure_manager.ltx not found under %s" % gcfg)

    # junk artefacts must not be in the addon's exchange table
    junk = parse_ltx(os.path.join(gcfg, "Items", "items", "items_artefacts_junk.ltx"))
    if junk:
        junk_secs = set(k for k in junk if k.startswith("af_") and not k.endswith("_absorbation"))
        arts = set()
        for _s, pairs in (addon.artifacts or {}).items():
            for k, v in pairs:
                if k == "item":
                    arts.add(v)
        overlap = sorted(junk_secs & arts)
        if overlap:
            rep.fail(sec, "junk artefacts present in exchange table: %s" % ", ".join(overlap))
        else:
            rep.ok(sec, "%d junk artefacts from GAMMA are all excluded from the exchange" % len(junk_secs))

    # corpse drop tables: reported for the manual/runtime audit
    for name in ("death_items.ltx", "death_outfits.ltx"):
        path = os.path.join(gcfg, "Items", "settings", name)
        if not os.path.isfile(path):
            continue
        count = 0
        for raw in open(path, "r", encoding="utf-8", errors="replace"):
            line = raw.split(";", 1)[0]
            if "=" not in line:
                continue
            key = line.split("=", 1)[0].strip()
            if key.startswith("wpn_") or key.endswith("_outfit") or key.startswith("helm_"):
                count += 1
        rep.info(sec, "GAMMA %s lists %d weapon/outfit entries; barter_loot.script strips them from every corpse at runtime"
                 % (name, count))


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate the GAMMA tiered-barter addon.")
    ap.add_argument("configs", nargs="?", default=os.path.join(REPO, "gamedata", "configs"),
                    help="path to gamedata/configs (default: gamedata/configs in the repo)")
    ap.add_argument("--check-tiers", action="store_true", help="run the tier consistency checks")
    ap.add_argument("--audit-loot", action="store_true", help="audit corpse drops, stash spawns and trader stock")
    ap.add_argument("--gamma", default=DEFAULT_GAMMA,
                    help="path to a GAMMA gamedata folder for live cross-checks")
    ap.add_argument("--no-gamma", action="store_true", help="skip the live GAMMA cross-check")
    args = ap.parse_args(argv)

    configs = os.path.abspath(args.configs)
    if not os.path.isdir(configs):
        sys.exit("! configs folder not found: %s" % configs)

    addon = Addon(configs)
    rep = Report()

    run_schema = not (args.check_tiers or args.audit_loot)
    run_tiers = args.check_tiers or not args.audit_loot
    run_ui = not (args.check_tiers or args.audit_loot)
    run_loot = args.audit_loot or not (args.check_tiers or args.audit_loot)

    gamma = None if args.no_gamma else args.gamma

    if run_schema:
        print("== schema ==")
        before = len(rep.lines)
        check_schema(addon, rep)
        rep.dump()
        # drop lines so the next dump only shows new output
        del rep.lines[before:]
    if run_tiers:
        print("== tiers ==")
        before = len(rep.lines)
        check_tiers(addon, rep)
        rep.dump()
        del rep.lines[before:]
    if run_ui:
        print("== ui / text ==")
        before = len(rep.lines)
        check_ui_text(addon, rep)
        rep.dump()
        del rep.lines[before:]
    if run_loot:
        print("== loot audit ==")
        before = len(rep.lines)
        audit_loot(addon, rep, gamma)
        rep.dump()
        del rep.lines[before:]

    print("")
    if rep.errors:
        print("FAILED: %d error(s), %d warning(s)" % (rep.errors, rep.warnings))
        return 1
    print("OK: all checks passed (%d warning(s))" % rep.warnings)
    return 0


if __name__ == "__main__":
    sys.exit(main())

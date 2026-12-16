# Tiered Barter - design notes

This document describes how the addon is put together, where every piece of
data comes from and which decisions were made where the design brief left room
for interpretation.

## 1. Data model

All economy data lives in LTX under `gamedata/configs/items/barter/`.

### `barter_config.ltx` (hand written)

* `[barter_config]` - balance knobs (task token pay, stash bundle size, trade
  cooldown, bartered item condition, runtime strip switches, corpse token
  count).
* `[barter_tabs]` - ordered list of the 11 class tabs and the default tab.
* `[barter_tier_1..3]` - token section, faction patch pool and mutant part pool
  of each tier.
* `[barter_levels_1..3]` - map levels that award each token tier.
* `[barter_traders]` - character ids of the 5 barter traders and the 3 Yanov
  scientists.
* `[barter_corpse_tokens]` - rank -> `tier, chance %` table for tokens on
  dead stalkers.

### `barter_generated.ltx` (generated)

One section per offer:

```ini
[barter_wpn_ak74]
	item              = wpn_ak74
	tier              = 1
	class             = rifle
	tokens            = 6
	patches           = 2
	parts             = 2
	artifacts         = 0
	artifact_tier     = 0
```

Current output: **423 offers** in 26 `(class, tier)` buckets - tier 1: 78,
tier 2: 136, tier 3: 209.

### `barter_artifacts.ltx` (generated)

One section per artefact accepted by the Yanov exchange:

```ini
[barter_artifact_af_gravi]
	item              = af_gravi
	tier              = 2
	crafted           = 1
```

Current output: **39 artefacts**, 35 crafted; per tier 1/2/3 = 13/10/16.

## 2. How the tables are generated

`tools/generate_barter_data.py` reads a live GAMMA install:

* **tier source**: `configs/Items/settings/grok_items_tier.ltx` (`tier`
  1..5). Mapping to the three barter tiers:

  | GAMMA tier | Barter tier |
  |---|---|
  | 1, 2 | 1 Novice |
  | 3 | 2 Experienced |
  | 4, 5 | 3 Veteran |

* **weapon classification**: first the `;--` section header of the grok tier
  file (GAMMA groups the file the same way the tabs are named), then the
  weapon `kind` from `configs/Items/Weapons/**/*.ltx`, then name regexes for
  machine guns and grenade launchers. Weapons whose `kind` lives only inside
  packed archives and cannot be resolved are skipped (50 at the time of
  writing; the generator prints the count).
* **armour classification**: grok tier-file header (`scientific`,
  `medium/heavy`, `exo`, `heavy/assault`, ...) with a name fallback.
* **variants**: optic/attachment suffixes (`_acog`, `_eot`, `_kobra`, ...) are
  collapsed onto the base weapon so each weapon family is one offer.
* **costs**: inside each `(class, tier)` bucket sorted by (grok tier, name) the
  token cost is spread linearly over `[2, 10]` and patch/part counts over
  `[1, 3]`.
* **scientific suits**: require `tier` distinct artefacts of artefact tier
  `tier` (1-3), matching "artefact tier scales with suit tier".
* **artefacts**: `configs/Items/items/items_artefacts.ltx`, kind `i_arty*`,
  excluding junk artefacts (`items_artefacts_junk.ltx`, kind `i_arty_junk`),
  story halves, markers and quest artefacts. Only sections starting with
  `af_` are accepted. `crafted` is 1 when `configs/Items/settings/craft.ltx`
  has a recipe `x_af_<section>`.

Deliberate naming substitutions for the brief's pools (the brief's exact
names do not all exist as item sections in GAMMA):

* Novice "Boar Hoof" -> `mutant_part_boar_leg`; "Zombie Hand" ->
  `mutant_part_zombi_hand`.
* Experienced "Bloodsucker Tentacles" -> `mutant_part_krovosos_jaw` plus
  `mutant_part_dog_heart` to fill the six-part pool.
* Veteran "Chimera Claw" -> `mutant_part_chimera_claw` and
  `mutant_part_chimera_kogot`; "Controller Hand" ->
  `mutant_part_controller_hand` and `mutant_part_controller_glass`.
* Mercenaries patch -> `killer_patch`; Sin patch -> `greh_patch`; UNISG ->
  `isg_patch`.

## 3. Runtime scripts

| Script | Responsibility |
|---|---|
| `barter_core.script` | loads the LTX data once; counts/removes/gives inventory items; requirement report (`check`); `trade`; `convert_artifacts`; `corpse_token_roll` |
| `barter_ui.script` | `BarterDialog(CUIScriptWnd)`: tabs, 3 list columns, detail strip, trade/close buttons; refresh every 500 ms |
| `barter_dialogs.script` | `open_window()` dialog action: waits with `level.add_call` until the dialog has closed, then calls `barter_ui.open()` |
| `barter_tokens.script` | `actor_on_task_callback` -> `award_for_current_level()` |
| `barter_exchange.script` | dialog actions `convert_novice/experienced/veteran`, shows a news tip with the result |
| `barter_loot.script` | corpse, trader and stash hooks (see section 6) |
| `modxml_barter.script` | DXML `on_xml_read` -> `on_specific_character_dialog_list` adds `barter_dialog` / `barter_exchange_dialog` |

State and saving: no state is stored in vanilla save fields. `processed_corpses`
(a set of NPC ids already rolled) is in-memory only and reset on first update;
token counts are plain inventory items so they save with the actor inventory.
The trade cooldown map is also in-memory.

### Core transactions

`check(entry)` returns `ok, rows, missing` where rows describe tokens, patches
(any item in the tier pool), mutant parts (any item in the tier pool) and
distinct artefacts (one of each section in the matching artefact tier).
`trade(entry)` re-checks, removes the items (token items one by one, pools
from the first available section in pool order, artefacts one of each section),
then hands the item to the actor with GAMMA's `alife_create_item(section,
db.actor)`. A cooldown (`trade_cooldown_ms`) guards against double clicks.

### Quest token award

`barter_tokens.script` listens to `actor_on_task_callback` (installed by
`callbacks_gameobject.script`). Only `state == task.completed` counts. The tier
is resolved from `level.name()` via `barter_core.tier_for_level`; levels not
listed in the config fall back to an `l01..l04 -> 1`, `l05..l09 -> 2`,
`l10..l13/labx8 -> 3` heuristic and log a warning once. Rank-based hard-task
pay uses `tsk.rank` when the task object exposes it; a task section can define
`barter_tokens = <n>` to override the amount.

### Yanov exchange

`barter_core.convert_artifacts(tier)` removes every accepted artefact of that
tier from the actor and gives 1 token per artefact. For tier 3 only
`crafted = 1` entries are considered; raw high tier artefacts are skipped.
Junk artefacts never enter `barter_artifacts.ltx`.

## 4. UI

`ui_barter_menu.xml` is a 1024x768 layout:

* title bar + token summary line
* two rows of tab buttons (`tab_*`) - weapons first, suits second
* a single horizontal offer strip (`strip_layer`) instead of lists, with
  `btn_strip_left` / `btn_strip_right` paging buttons on its sides and three
  `strip_tier_hdr` captions spanning the matching tier groups
* detail strip: selected item name + tier, requirement line, status line
* `btn_trade`, `btn_close`

`barter_ui.script` creates the window controls as children of the root window
(`self`) so the XML coordinates are absolute. Text fields use `InitStatic`
(CUIStatic -> `TextControl()`) as in `laser_settings_ui.script`. Offers are
not `CUIListBoxItem` rows any more: for each class the script builds one cached
strip of offer cards (`GetClassStrip`) ordered by tier (1 -> 2 -> 3, cheapest
first inside a tier), so all tiers share one horizontal strip read left to
right from weak to strong. Four cards (`card_bg` template: 196x76 px, 20 px
gap, 76x44 px `card_icon` box, `card_name` to its right) fit in the 844 px
viewport; the strip scrolls by one card step via the side buttons, mouse drag
or the Left/Right arrow keys. The icon is cropped from the item's own
`icons_texture` / `inv_grid_*` cell via `utils_xml.get_item_axis` and scaled to
fit, exactly like the inventory and trader grids. `StyleCard` tints the card,
name and icon to mark selected, affordable (green) and locked (grey) offers;
the token price is shown only in the detail strip when an offer is selected.
Clicking a card selects it (a click is a mouse press/release that moved less
than 8 px; a longer drag scrolls the strip).

Hovering an offer card shows the same `utils_ui.UIInfoItem` tooltip the
inventory uses, called with `Update(nil, section)` so it renders the section's
name, weight, description, weapon/outfit stats and ammo types without needing
a spawned game object. The tooltip is attached as the last child of the window
so it draws on top; `UpdateHover` runs every frame while the 500 ms refresh of
the header/colours stays throttled. The window is registered with
`Register_UI("BarterDialog", "barter_ui")` / `Unregister_UI("BarterDialog")`.

## 5. Dialogs and DXML

`dialogs_barter.xml` defines two dialogs following the
`dialogs_grok_armor_exchange.xml` schema:

* `barter_dialog`: hello -> intro -> player options (open window / explanation
  / exit). Opening the window is an `<action>` with no `<next>`, so the dialog
  ends and the window appears right after the conversation.
* `barter_exchange_dialog`: hello -> intro -> one convert option per tier,
  explanation, exit.

Registration uses `![dialogs]` in `mod_system_zzzz_barter.ltx`, restating the
full file list (DLTX cannot append to a list key). The file name sorts after
`mod_system_zzz_grok_armor_exchange.ltx` (which also overrides `![dialogs]`)
so it wins in DLTX name order. `modxml_barter.script` uses DXML's
`on_specific_character_dialog_list` callback to append the dialogs to the
specific characters listed in `[barter_traders]`; no `character_desc_*.xml` is
overridden.

## 6. Loot, stash and trader hooks (`barter_loot.script`)

* **Corpse loot**: `death_manager.create_release_item` is wrapped on
  `actor_on_first_update` (after `haru_skills`, FDDA and co-op wrappers are
  installed). The wrapper notes whether the corpse was already dropped
  (`se_load_var(..., "death_dropped")`), calls the original, then releases
  every weapon/outfit/helmet item from the corpse (`IsWeapon`/`IsOutfit`/
  `IsHeadgear`, with a `kind` prefix fallback) and rolls
  `[barter_corpse_tokens]` once per corpse. Tokens are spawned on the corpse
  with `alife_create_item`, so looting the body hands them to the player.
* **Stash spawns**: DLTX patches for `grok_treasure_manager.ltx` and
  `grok_items_tier.ltx`:
  * weapon kinds (`w_pistol`, `w_shotgun`, `w_rifle`, `w_sniper`, `w_melee`)
    and armour kinds (`o_light`, `o_medium`, `o_sci`, `o_heavy`) get chance 0
    in `[kind_tier_effect_common]` and `[kind_tier_effect_rare]`;
  * a new kind `i_quest` is added with the same values as `i_tool`
    (chance 8, impact 200, identical multipliers), which makes the token roll
    chance equal to the tool chance;
  * the three tokens join `[possible_items]` through `@[possible_items]`
    (DLTX edit modifier; a plain `[possible_items]` header would abort the
    game with a duplicate-section error) and get stash tiers 1/2/3 in
    `grok_items_tier.ltx`.
  `treasure_manager.try_spawn_treasure` is wrapped: after the box is filled,
  a token of a tier is topped up to `stash_tokens_min..stash_tokens_max`
  (2-3) copies.
* **Trader stock**: weapons/outfits/helmets are released from trader inventory
  on `trader_on_restock` (sent by GAMMA's `trader_autoinject.timed_update`
  after a resupply) and on `ActorMenu_on_trade_started` (NPC from
  `mob_trade.GetTalkingNpc()`). Controlled by `strip_trader_equipment`.

Both the corpse and trader strips can be switched off independently in
`[barter_config]`.

## 7. Localization

`gamedata/configs/text/rus/ui_st_barter.xml` and `.../eng/ui_st_barter.xml`
are windows-1251 XML string tables with 50 `st_barter_*` ids each. The
validator checks that both languages cover every id referenced from XML, LTX
and scripts.

## 8. Validation

`tools/validate_barter.py` implements:

* **schema**: sections and knobs of `barter_config.ltx`, tab order, distinct
  tokens, disjoint level/pool lists, 5 barter traders + exchange traders,
  corpse ranks, token item definitions in `mod_system_zzzz_barter.ltx`,
  `![dialogs]` registration and file-name sort order.
* **tiers** (`--check-tiers`): every offer has a valid tier, class from the
  tabs, >= 1 token, >= 1 patch from the correct tier pool, >= 1 mutant part
  from the correct tier pool, scientific suits need 1-3 artefacts with matching
  artefact tier, other classes none; no duplicate items; all 11 tabs have
  offers; progression spread per bucket; artefact table integrity (tiers,
  crafted flags, no junk, at least one crafted tier 3 artefact).
* **ui/text**: rus/eng tables match and cover all referenced ids; dialog XML
  phrases/next/actions resolve to existing script functions; UI XML controls
  referenced by `barter_ui.script` exist; no hardcoded `wpn_`/`af_`/`outfit`
  section literals in scripts.
* **loot audit** (`--audit-loot`): stash override zeroes every weapon/armour
  kind, token kind chance equals tool chance, tokens listed in
  `[possible_items]`, stash tier patch, `barter_loot.script` hooks and strip
  switches, corpse ranks; with `--gamma` also cross-checks the live GAMMA
  files (kinds exist, tool chance, junk artefacts excluded, counts of
  weapon/outfit entries in the GAMMA death tables that the script strips at
  runtime).

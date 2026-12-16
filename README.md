# GAMMA Tiered Barter

A MO2 addon for **G.A.M.M.A.** (S.T.A.L.K.E.R. Anomaly 1.5.3 + Modded Exes / DLTX)
that replaces the vanilla equipment loop with a tiered, StalZone-style barter
economy.

Weapons and armour are no longer taken from corpses, stashes or trader stock.
They are earned at five safe-zone traders with three kinds of quest tokens,
faction patches and mutant parts. Scientific suits additionally need distinct
artefacts, and the Yanov scientists trade artefacts for tokens of the matching
tier.

---

## Installation

1. Copy this folder into `mods\` of your MO2 profile, e.g.
   `...\mods\GAMMA Tiered Barter\` (the folder contains `gamedata\` and `meta.ini`).
2. Enable it in MO2 and place it **above** all GAMMA mods so its files win.
3. Start a new game (or load a save; the addon stores no state in vanilla save
   fields, but existing corpses/stashes/trader stock keep whatever they already
   rolled).

No build step is needed; everything is LTX, XML and Lua.

---

## What the addon does

### Barter window

A dialog option at five safe-zone traders opens a custom window
(`ui_barter_menu.xml` + `barter_ui.script`):

| NPC | Character id |
|---|---|
| Sidorovich (Cordon) | `esc_2_12_stalker_trader` |
| Barman (Bar) | `bar_visitors_barman_stalker_trader` |
| Sakharov (Yantar) | `yan_stalker_sakharov` |
| Owl (Zaton) | `zat_b30_owl_stalker_trader` |
| Ashot (Jupiter) | `jup_a6_freedom_trader_ashot` |

The window has eleven class tabs and three tier columns rendered left to
right (Novice -> Experienced -> Veteran):

* weapon tabs: Pistol, SMG, Assault Rifle, Shotgun, Sniper Rifle,
  Machine Gun, Grenade Launcher, Melee
* armour tabs: Combat Armor, Combined Armor, Scientific Suit

Click an offer to see its price in the strip below the lists, then press
**Barter**. Green offers are affordable right now, grey ones are missing
something. The header shows how many tokens of each tier you carry.

### Tiers and requirements

| Tier | Token | Faction patches | Mutant parts |
|---|---|---|---|
| Novice | `barter_token_novice` | `stalker_patch`, `bandit_patch`, `csky_patch`, `army_patch` | `mutant_part_flesh_eye`, `mutant_part_tushkano_head`, `mutant_part_boar_leg`, `mutant_part_cat_tail`, `mutant_part_zombi_hand` |
| Experienced | `barter_token_experienced` | `freedom_patch`, `dolg_patch`, `ecolog_patch`, `killer_patch` | `mutant_part_snork_leg`, `mutant_part_pseudogigant_hand`, `mutant_part_psysucker_hand`, `mutant_part_krovosos_jaw`, `mutant_part_psevdodog_tail`, `mutant_part_dog_heart` |
| Veteran | `barter_token_veteran` | `monolith_patch`, `isg_patch`, `greh_patch` | `mutant_part_pseudogigant_eye`, `mutant_part_chimera_claw`, `mutant_part_chimera_kogot`, `mutant_part_burer_hand`, `mutant_part_controller_hand`, `mutant_part_controller_glass` |

* Any patch or part from the correct tier pool counts; the player never has to
  hand over one specific item.
* Within every (class, tier) bucket the token price is spread linearly from
  2 tokens (1-2 tasks) for the weakest item to 10 tokens (5-10 tasks) for the
  strongest. Patch and part counts run from 1 to 3 over the same bucket.
* Scientific suits additionally need 2 or 3 **distinct** artefacts; the
  artefact tier equals the suit tier (Experienced suits need 2 artefacts of
  artefact tier 2, Veteran suits need 3 of tier 3).
* Bartered items come with condition `item_condition` (1.0 = new).

### Quest tokens

Tokens are awarded on `actor_on_task_callback` when a task completes, based on
**the level the player is standing on when the task completes**:

* **Novice**: Cordon, Polyana, Dark Hollow, Swamps, Garbage, Dark Valley,
  Lab X-18
* **Experienced**: Agroprom (+ underground), Vehicle Graveyard, Bar,
  Wild Territory, Dead City, Army Warehouses, Yantar (+ brain lab)
* **Veteran**: Limansk, Red Forest, Radar, Zaton, Jupiter (+ underground),
  Pripyat Outskirts (`pripyat`), Abandoned Hospital, Pripyat Center
  (`l11_pripyat`), CNPP south/north/sarcophagus, Generators and the northern
  underground labs

A normal task pays `tokens_per_task` (1), a high-rank task pays
`tokens_per_task_hard` (2). A task section may override the amount with
`barter_tokens = <n>` in its own LTX section.

### Yanov scientists: artefacts for tokens

The three Yanov scientists (`jup_b6_scientist_nuclear_physicist`,
`jup_b6_scientist_tech`, `jup_b6_scientist_biochemist`) get a separate dialog
with one conversion option per tier. The artefact's tier decides the token
tier:

* junk artefacts (`items_artefacts_junk.ltx`, kind `i_arty_junk`) are not
  accepted at all;
* Veteran tokens are paid **only** for crafted ("cooked") artefacts (recipes
  `x_af_<artefact>` in `configs/Items/settings/craft.ltx`); raw high tier
  artefacts convert into nothing;
* each accepted artefact converts into 1 token of its tier.

### Loot, stashes and traders

* **Corpses** - `barter_loot.script` wraps `death_manager.create_release_item`.
  Right after GAMMA rolls the corpse loot, every weapon, outfit and helmet is
  released from the corpse and the dead stalker rolls the corpse token table
  (`[barter_corpse_tokens]` in `barter_config.ltx`, ranks Novice..Legend,
  1 % .. 4 %).
* **Stashes** - `mod_grok_treasure_manager_barter.ltx` sets the spawn chance of
  every weapon kind (`w_pistol`, `w_shotgun`, `w_rifle`, `w_sniper`, `w_melee`)
  and armour kind (`o_light`, `o_medium`, `o_sci`, `o_heavy`) to 0. Tools,
  repair materials and upgrade parts are kept. Quest tokens are added as kind
  `i_quest` with exactly the same chance and weights as the tool kind `i_tool`
  (8 %); their stash tier is 1/2/3 (`mod_grok_items_tier_barter.ltx`). When a
  stash token rolls, it is expanded to `stash_tokens_min..stash_tokens_max`
  (2-3) copies on opening.
* **Traders** - `barter_loot.script` strips weapons, outfits and helmets from
  trader inventory on GAMMA's `trader_on_restock` callback and again when
  `ActorMenu_on_trade_started` fires. Ammo, medicines, food, parts, tools and
  attachments stay on sale. Both strip switches can be disabled in
  `[barter_config]`.

---

## Configuration

All hand-editable knobs are in
`gamedata/configs/items/barter/barter_config.ltx`:

| Key | Meaning |
|---|---|
| `tokens_per_task`, `tokens_per_task_hard`, `hard_task_rank` | task token pay |
| `stash_tokens_min`, `stash_tokens_max` | token bundle size in a stash (2-3) |
| `trade_cooldown_ms` | double-click guard in the barter window |
| `item_condition` | condition of bartered items |
| `strip_corpse_equipment`, `strip_trader_equipment` | 1 = strip weapons/armour at runtime |
| `corpse_tokens_min`, `corpse_tokens_max` | tokens per successful corpse roll |
| `[barter_tabs]`, `[barter_tier_N]`, `[barter_levels_N]`, `[barter_traders]`, `[barter_corpse_tokens]` | tabs, tier pools, level mapping, NPC bindings, corpse token table |

The per-item offers live in `barter_generated.ltx` and `barter_artifacts.ltx`.
They are **generated** from a GAMMA install and committed to the repo:

```bash
python tools/generate_barter_data.py --gamma "F:\RayLinkGames\GAMMA\game\gamedata"
```

Re-run it after upgrading GAMMA so new weapons/outfits/artefacts join the
tables.

The token item sections and the dialog file registration are in
`gamedata/configs/mod_system_zzzz_barter.ltx`. **Keep the file name sorting
after `mod_system_zzz_grok_armor_exchange.ltx`**: both override `![dialogs]`
and the last file in DLTX name order wins.

---

## Validation

```bash
python tools/validate_barter.py gamedata/configs/     # schema, tiers, ui/text, loot audit
python tools/validate_barter.py --check-tiers         # tier consistency only
python tools/validate_barter.py --audit-loot          # corpse/spawn/trader audit only
python tools/validate_barter.py --audit-loot --gamma "F:\RayLinkGames\GAMMA\game\gamedata"
```

The loot audit cross-checks the DLTX stash override against the live GAMMA
`grok_treasure_manager.ltx` when `--gamma` is reachable, verifies that every
weapon/armour kind is zeroed, that the token chance equals the tool chance and
that junk artefacts are excluded from the exchange.

### Manual test checklist (in game)

1. Talk to each of the five traders: a barter dialog option appears; the
   window opens after the dialog closes; all 11 tabs render; offers are
   coloured by affordability.
2. Complete a task in a Novice area (e.g. Cordon), an Experienced area (Bar)
   and a Veteran area (Zaton): the tip shows the matching token.
3. Kill a stalker: no weapon/outfit on the corpse; the rank table is
   `[barter_corpse_tokens]`.
4. Open a stash: no weapons/outfits; tokens appear as 2-3 copies with the
   same frequency as tools.
5. Open trade with any trader: no weapons/outfits in stock.
6. Yanov scientists: junk artefacts are not converted; raw tier 3 artefacts
   yield nothing; crafted artefacts yield Veteran tokens; lower tiers yield
   their token tier.
7. Barter a scientific suit: it requires distinct artefacts of the matching
   tier.

---

## Repository layout

```
meta.ini                                     MO2 metadata
gamedata/
  configs/
    mod_system_zzzz_barter.ltx               dialogs registration + token items
    gameplay/dialogs_barter.xml              barter dialog + artefact exchange dialog
    ui/ui_barter_menu.xml                    barter window layout
    items/barter/barter_config.ltx           tiers, pools, levels, traders, knobs
    items/barter/barter_generated.ltx        generated barter offers (423)
    items/barter/barter_artifacts.ltx        generated artefact -> token table (39)
    items/settings/mod_grok_treasure_manager_barter.ltx   DLTX stash patch
    items/settings/mod_grok_items_tier_barter.ltx         DLTX stash tier patch
    text/{rus,eng}/ui_st_barter.xml          localization (cp1251)
  scripts/
    barter_core.script                       data model, inventory, trade, exchange
    barter_ui.script                         the window
    barter_dialogs.script                    dialog action -> open window
    barter_tokens.script                     task completion -> token award
    barter_exchange.script                   Yanov dialog actions
    barter_loot.script                       corpse / trader / stash hooks
    modxml_barter.script                     DXML: attach dialogs to NPCs
tools/
  generate_barter_data.py                    rebuilds the generated barter tables
  validate_barter.py                         validator (see above)
docs/barter_design.md                        design notes and data model
```

---

## Notes and known limitations

* The token icons reuse cells of the vanilla `ui\ui_icon_equipment` atlas as
  placeholders; replace `icons_texture` / `inv_grid_*` in
  `mod_system_zzzz_barter.ltx` when dedicated art is available.
* Corpse/trader stripping hooks GAMMA scripts (`death_manager`,
  `treasure_manager`, `mob_trade`, `trader_on_restock`). If a future GAMMA
  version renames them the hook degrades gracefully (a `[barter]` log line is
  printed and the config-based stash changes still apply).
* GAMMA has no Novice-tier scientific suit in its tier file, so the Scientific
  Suit tab starts at Experienced (2 artefacts required) and Veteran suits need
  3.
* Raw tier-3 artefacts are listed in the exchange table but intentionally pay
  no tokens (Veteran tokens are crafted-only).
* The `mod_grok_*_barter.ltx` stash overrides copy the GAMMA kind rows with the
  chance column zeroed; if GAMMA changes those rows re-check them with
  `--audit-loot --gamma`.

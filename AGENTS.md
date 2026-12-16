Project Overview
This repository contains a GAMMA (STALKER Anomaly) mod that replaces the vanilla equipment acquisition loop with a tiered barter system modeled after StalZone. Weapons and armor are no longer obtained from corpse drops, stashes, or trader inventories; they are earned exclusively through progressive barter at safe-zone traders. The system introduces three equipment tiers (Novice, Experienced, Veteran), three matching quest-token tiers, tier-gated mutant parts and faction patches, and a dedicated artifact-to-token exchange at the Yanov scientists.

The mod targets Anomaly 1.5.3 with GAMMA modpack and must be packaged as a MO2-compatible addon. Do not edit files directly in gamedata/; all changes belong in a dedicated mod folder loaded above GAMMA in MO2.

Repository Structure
text
gamedata/
  configs/
    traders/          # Trader barter dialogs and trade profiles
    items/            # Token items, barter requirement definitions
    creatures/        # Mutant part drop tables (modified)
  scripts/
    barter/           # Core barter logic, tier validation, dialog hooks
    quests/           # Quest reward token injection
    stash/            # Stash spawn overrides (weapons/armor removed, tokens added)
  text/               # Localization (ru/en)
tools/
  validate_barter.py  # Schema and tier-consistency checker
Build and Validation Commands
Validate barter configs: python tools/validate_barter.py gamedata/configs/

Check tier consistency: python tools/validate_barter.py --check-tiers

Verify no weapon/armor corpse drops: python tools/validate_barter.py --audit-loot

Package for MO2: Create a .zip or folder containing gamedata/ and meta.ini; no build step required.

There is no compilation step. All changes are LTX, XML, and Lua scripts loaded at runtime.

Architecture Constraints
Barter Menu Structure
Separate dialog option for barter at safe-zone traders only (not wandering NPCs, not hostile factions).

Branching progression tree rendered left-to-right, low tier to high tier, matching StalZone visual style.

Tabs separate weapon classes: Pistol, SMG, Assault Rifle, Shotgun, Sniper Rifle, Machine Gun, Grenade Launcher, Melee.

Armor tabs: Combat Armor, Combined Armor (medium bullet resistance + anomaly protection), Scientific Suit (low bullet resistance + rupture protection).

Scientific Suit barter additionally requires 1–3 distinct artifacts per item; artifact tier scales with suit tier.

Tier System
The mod defines three tiers. Each tier has its own equipment pool, quest token type, and dedicated pools of faction patches and mutant parts. Any patch or mutant part from the correct tier pool may be used in the required quantity — the player is never forced to use a specific patch or part.

Novice tier covers the weakest equipment. It consumes Novice Tokens, patches from Stalkers, Bandits, Clear Sky, and Military, and mutant parts drawn from Flesh Eye, Tushkano Head, Boar Hoof, Cat Tail, and Zombie Hand.

Experienced tier covers mid-range equipment. It consumes Experienced Tokens, patches from Freedom, Duty, Scientists, and Mercenaries, and mutant parts drawn from Chimera Tail, Snork Leg, Pseudogiant Hand, Psi-Bloodsucker Hand, Bloodsucker Tentacles, and Pseudodog Tail.

Veteran tier covers the strongest equipment. It consumes Veteran Tokens, patches from Monolith, UNISG, and Sin, and mutant parts drawn from Pseudogiant Eye, Chimera Claw, Pseudogiant Paw, Burer Hand, Controller Hand, and Chimera Horn.

Progression within a tier: the weakest item in a tier requires roughly 1–2 quest completions worth of tokens; the strongest item in that tier requires roughly 5–10 quest completions worth of tokens. Moving to the next tier changes the token type, the patch pool, and the mutant-part pool simultaneously.

Token Distribution Rules
Tokens are awarded based on the location where the quest objective is completed, not where the quest is accepted or turned in.

Novice Tokens are awarded for objectives completed in Cordon, Polyanka, Dark Hollow, Swamps, Garbage, and Dark Valley.

Experienced Tokens are awarded for objectives completed in Agroprom, Vehicle Graveyard, Bar, Wild Territory, Dead City, Army Warehouses, and Yantar.

Veteran Tokens are awarded for objectives completed in Limansk, Red Forest, Radar, Zaton, Jupiter, Pripyat Outskirts, Abandoned Hospital, Pripyat Center, and CNPP (North and South).

Loot and Spawn Changes
Corpse drops: weapon and armor drop chance is set to zero. Stalker corpses may rarely contain quest tokens based on rank (Novice through Legend).

Stashes: remove weapon and armor spawns entirely. Keep upgrade parts (rough, fine, calibration tools). Add tokens at 2–3 quest-completion quantities; token spawn chance must match tool spawn chance.

Trader inventories: do not rely on trader stock for equipment acquisition; barter is the sole source.

Yanov Scientists Exchange
A separate barter dialog at the Yanov scientists exchanges artifacts for tokens: the artifact tier determines the token tier received. Junk artifacts are excluded from this exchange. Veteran Tokens are exchanged only for crafted (cooked) artifacts, not raw artifacts.

Code Style and Conventions
Lua scripts: follow GAMMA/Anomaly conventions; use utils. helpers where available. No global state pollution; encapsulate barter logic in dedicated modules.

LTX configs: use tab indentation. Section names prefixed with barter_ for all new entries. Do not modify vanilla sections in-place; create overrides.

Dialog XML: match Anomaly dialog XML schema. New dialog nodes must be registered in the trader's dialog tree, not injected ad-hoc.

Localization: all new strings must have both ru and en entries in gamedata/text/. Use the existing string ID naming convention (st_barter_*).

No hardcoded item names: reference items by section name only. Never check item:section() == "wpn_ak74" directly; use tier/class lookup tables.

Testing Instructions
Tier validation: run python tools/validate_barter.py --check-tiers. Every barter entry must have a valid tier, at least one patch from the correct tier pool, and at least one mutant part from the correct tier pool.

Loot audit: run python tools/validate_barter.py --audit-loot. Confirm zero weapon/armor entries remain in corpse drop tables and stash spawn configs.

Token flow: spawn a test NPC at each location tier, complete a quest, verify the correct token tier is awarded.

Barter dialog: open barter at each safe-zone trader; verify the menu renders, tabs are present, and tier gating rejects insufficient items.

Yanov exchange: test artifact-to-token conversion for each tier; confirm junk artifacts are rejected and Veteran requires crafted artifacts.

Security and Safety Considerations
Save compatibility: do not modify existing save data structures. Token and barter state must be stored in new script-side tables, not injected into vanilla save fields.

MO2 conflicts: GAMMA uses MO2 with strict load order. Any override of gamedata/configs/ files must be minimal and documented. Do not overwrite entire trader configs; use additive overrides where possible.

No engine edits: this mod is script/config-only. Do not modify .exe files or engine binaries.

Commit and PR Guidelines
Prefix commits with barter: (e.g., barter: add veteran tier mutant part pools).

PRs must include: tier validation output, loot audit output, and a manual test note confirming dialog rendering at at least one trader per tier.

Do not commit .zip packages or MO2 profile exports.

References
Barter progression tree visual reference: StalZone mod UI (left-to-right tier flow).

Anomaly dialog XML schema: gamedata/configs/ui/dialog_*.xml in base Anomaly.

GAMMA mod packaging: MO2 addon folder structure, meta.ini with [General] section.

Quest token injection points: gamedata/scripts/generic_task.script and task_manager.script in Anomaly.
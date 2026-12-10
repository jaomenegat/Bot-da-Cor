"""Per-player catalogue/guide language, independent of combat and item IDs."""

def setup(db):
    db.execute("CREATE TABLE IF NOT EXISTS rpg_language(user TEXT PRIMARY KEY, language TEXT NOT NULL CHECK(language IN ('pt','en')))")
    db.commit()


def language(db, uid):
    row = db.execute('SELECT language FROM rpg_language WHERE user=?', (str(uid),)).fetchone()
    return row[0] if row else 'pt'


def set_language(db, uid, value):
    if value not in ('pt', 'en'):
        raise ValueError('Invalid language')
    with db:
        db.execute('INSERT INTO rpg_language(user,language) VALUES(?,?) ON CONFLICT(user) DO UPDATE SET language=excluded.language', (str(uid), value))


# Descriptive translations, not asserted to be official WWM localized names.
WEAPON_PT = {
    'nameless_sword': 'Espada Sem Nome', 'nameless_spear': 'Lança Sem Nome',
    'stormbreaker_spear': 'Lança Quebra-Tempestades', 'panacea_fan': 'Leque da Panaceia',
    'thundercry_blade': 'Lâmina do Trovão (Mo Blade)', 'heavenquaker_spear': 'Lança do Abalo Celestial',
    'infernal_twinblades': 'Lâminas Gêmeas Infernais', 'inkwell_fan': 'Leque do Tinteiro',
    'mortal_rope_dart': 'Dardo de Corda Mortal', 'vernal_umbrella': 'Guarda-chuva Primaveril',
    'strategic_sword': 'Espada Estratégica', 'soulshade_umbrella': 'Guarda-chuva da Sombra da Alma',
    'phalanxbane_blade': 'Lâmina Rompe-Falanges', 'snowparting_blade': 'Lâmina Corta-Neve',
}
BOSS_PT = {
    'lucky_seventeen': 'Dezessete Sortudo', 'heartseeker': 'Caçador de Corações',
    'the_void_king': 'Rei do Vazio', 'dao_lord': 'Senhor do Dao', 'river_master': 'Mestre do Rio',
    'five_remnants': 'Cinco Remanescentes', 'town_gate_roar': 'Rugido do Portão da Cidade',
    'god_of_avarice': 'Deus da Avareza',
}
DIFFICULTY_EN = ('🟢 Very easy','🟢 Very easy','🟢 Easy','🟢 Easy','🟡 Normal','🟡 Normal','🟡 Normal','🟠 Hard','🟠 Hard','🔴 Very hard','🔴 Very hard','🟣 Extreme','🟣 Extreme','💀 Infernal')


def boss_name(boss, lang):
    if lang != 'pt': return boss.name
    alias = BOSS_PT.get(boss.key.removeprefix('phantom_'))
    return f'{boss.name} ({alias})' if alias else boss.name


def difficulty(boss, lang):
    return DIFFICULTY_EN[boss.rank-1] if lang == 'en' else boss.difficulty


GUIDE_EN = [
    ('Getting started', '**Start here**\n1. `#perfil` — create your character.\n2. `#equipamentos` — claim your starter kit and equip two weapons.\n3. `#treino` — fight a solo camp.\n4. `#boss 1` — open your first expedition.\n\n`#perfil @member` shows another character. Customize your name and portrait in your profile. Boss victories have a 5% portrait drop chance.'),
    ('Combat and expeditions', '`#treino` — solo camp with three waves and 2–5 simultaneous enemies.\n`#grupo` — cooperative training for 2–10 players.\n`#boss` — catalogue and required levels.\n`#boss number` — open an expedition.\n\nTurns last 30 seconds. In groups, click Selecionar habilidade on the battle panel each turn to open your private in-channel menu (no DM). In camps, choose a skill and enemy directly on the panel, in either order. Untargeted skills execute immediately. HP, cooldowns and Ultimate usage carry across waves. Clear all three waves for coins and XP, without equipment drops. Cooperative training has no rewards. Any level can join an open expedition.\n`#exploracao` — Qinghe (15), Kaifeng (30), Hexi (45): three extreme waves, each with 4–5 enemies or a boss up to the region level. Solo or up to 10 players; level gate for creation only; 12h cooldown on start; 5 weapons after clearing all waves. Select an enemy in the private menu for attacks and poisons.'),
    ('Weapons and rarities', '`#inventario` — view items (20 slots).\n`#equipamentos` — equip, unequip or discard multiple weapons at once.\nYour main weapon determines your class; both contribute stats.\n\n**Rarities:** Common, Uncommon, Rare, Epic, Legendary and Mythic.\nA legendary or mythic main weapon grants a unique Ultimate, usable once per battle.'),
    ('Classes and skills', '**Tank:** taunts and team protection.\n**DPS:** damage, vulnerability and execution.\n**Healer:** targeted and group healing, cleansing and shields.\n\nEvery class can attack and defend. Special skills have turn-based cooldowns, with no energy system. Check skill descriptions in combat.'),
    ('Economy and trading', '`#daily` — 25 coins per day.\n`#carteira` — balance and GvG payments.\n`#mercado` — browse weapon and pet listings.\n`#vender` — list items (10% fee).\n`#leilao` — bids and pending claims.\n`#troca @member` — trade offer.\n`#comerciohistorico` — history.\nTrade notices are sent by DM when possible.\n`#loja` — buy consumables by tier.\n`#consumiveis` — view stock. Use Consumíveis in combat; shared three-turn cooldown, no action cost. Fortune and Wisdom must be used before the first turn resolves.'),
    ('Progression', '`#perfil` — level, XP and stats.\n`#ranking` — leaderboard.\n`#boss` — unlocks.\nBoss victories grant XP, coins and one guaranteed weapon. Exploration grants five. Use `#resgatarloot` to collect pending weapons after freeing inventory space. Maximum level: 70. Phantoms grant better rewards.'),
    ('GvG', '`#carteira` — view payments.\nGvG registration earns 100 coins per registered day, paid the following Monday at 00:01 Brasília time, subject to valid registration.'),
    ('Daily missions', '`#missoes` — view three daily objectives and claim coins. Resets at midnight Brasília time. Only victorious expeditions count.'),
    ('Boss catalogue', 'Open an expedition with `#boss number`. Names match the public combat panels.'),
]

GUIDE_EN.append(('Companions', '`#pet` — collect geese (XP), cats (coins) and horses (weapons). Rare, legendary and mythic. Independent drop: 0.5% per boss victory, 1% per completed exploration. Send one pet for 6h, claim and send again. Duplicates are not added. Trade pets in #mercado; companions on collection cannot be listed.'))

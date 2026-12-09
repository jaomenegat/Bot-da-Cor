from dataclasses import dataclass
@dataclass(frozen=True)
class Ultimate:
    name:str
    kind:str
    power:float
    description:str

# Values for legendary / mythic. Primary weapon determines the ultimate.
DATA={
'Nameless Sword':('Corte Celestial','strike',5,7),
'Nameless Spear':('Perfuração do Céu','pierce',4.5,6.5),
'Stormbreaker Spear':('Muralha da Tempestade','guard',1.5,2.5),
'Panacea Fan':('Florescimento Eterno','heal',2,3),
'Thundercry Blade (Mo Blade)':('Último Bastião','fort',3,5),
'Heavenquaker Spear':('Juízo Celestial','expose',4,6),
'Infernal Twinblades':('Dança Infernal','drain',5,7),
'Inkwell Fan':('Tempestade de Tinta','focus',4,6),
'Mortal Rope Dart':('Sentença Mortal','execute',5,7),
'Vernal Umbrella':('Véu Primaveril','shieldstrike',4,6),
'Strategic Sword':('Estratégia Divina','reset',4,6),
'Soulshade Umbrella':('Retorno da Alma','revive',.35,.60),
'Phalanxbane Blade':('Ruptura da Falange','expose',3.5,5.5),
'Snowparting Blade':('Bastião da Neve','shieldstrike',3,4.5),
}
def get_ultimate(weapon,rarity):
    if rarity not in (4,5) or weapon not in DATA: return None
    name,kind,l,m=DATA[weapon]; p=m if rarity==5 else l
    dmg=f'{p*100:g}% ATQ'
    desc={'strike':dmg,'pierce':dmg+'; ignora defesa','guard':f'Proteção coletiva e escudo de {p*100:g}% DEF; provoca','heal':f'Cura coletiva de {p*100:g}% e purifica','fort':dmg+'; provoca e Fortaleza por 2 turnos','expose':dmg+'; expõe por 3 turnos','drain':dmg+'; recupera 25% do dano','focus':dmg+'; concentração por 3 turnos','execute':dmg+'; +50% dano abaixo de 20% HP','shieldstrike':dmg+'; escudo próprio de 30% HP','reset':dmg+'; reduz recargas em 2 turnos','revive':f'Revive um aliado com {p*100:g}% HP ou cura essa fração do HP máximo'}[kind]
    return Ultimate(name+(' II' if rarity==5 else ''),kind,p,desc)

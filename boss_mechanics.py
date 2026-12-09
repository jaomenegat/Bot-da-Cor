"""Original RPG mechanics inspired by WWM; not official move names."""
from dataclasses import dataclass, replace
@dataclass(frozen=True)
class Move:
    name: str
    multiplier: float = 1.0
    area: bool = False
    poison: bool = False
    bypass: bool = False
    bleed: bool = False
    execute: bool = False
    armor: float = 1.0
    weak: bool = False
    adds: bool = False
    fury: bool = False
    @property
    def hint(self):
        return ' · '.join(s for yes,s in [(self.poison,'Veneno: purificação'),(self.bleed,'Sangramento: purificação'),(self.execute,'Dano maior contra alvos abaixo de 35% HP'),(self.armor<1,'Armadura: dano recebido reduzido'),(self.weak,'Brecha: dano recebido aumentado'),(self.adds,'Reforços: cause dano para interromper'),(self.fury,'Fúria crescente')] if yes)

PATTERNS = [
 (4, Move('Golpe pesado',1.6)),
 (4, Move('Investida blindada',1.6,armor=.65)),
 (3, Move('Ferida profunda',1.1,bleed=True)),
 (4, Move('Onda do vazio',.85,area=True)),
 (3, Move('Corte do meridiano',1.8,weak=True)),
 (3, Move('Maré tóxica',.65,area=True,poison=True)),
 (3, Move('Caçada implacável',1.4,bypass=True)),
 (3, Move('Tempestade de lâminas',.85,area=True,bleed=True)),
 (3, Move('Couraça corrosiva',1.3,poison=True,armor=.55)),
 (3, Move('Investida do comandante',1.6,adds=True)),
 (3, Move('Formação dos cinco',.95,area=True,adds=True)),
 (3, Move('Rugido da muralha',1.1,area=True,fury=True)),
 (3, Move('Execução sombria',1.45,bypass=True,execute=True)),
 (3, Move('Fúria da avareza',1.0,area=True,poison=True,fury=True)),
]
def intention(boss,turn,phase):
    if getattr(boss,'tier',None):
        # Visible rotation: two single-target turns then a group mechanic.
        index=(turn-1)%6
        rotation=(Move('Ataque básico'),Move('Golpe de ruptura',1.45,armor=.75),Move('Chuva de lâminas',.85,area=True,bleed=True),Move('Brecha na guarda',.8,weak=True),Move('Investida blindada',1.45,armor=.75),Move('Maré venenosa',.85,area=True,poison=True))
        special=rotation[index]
        if boss.tier>=2 and index==4: special=replace(special,name='Reforços do comandante',adds=True,armor=1)
        if boss.tier>=3 and index==1: special=replace(special,name='Golpe de execução',execute=True)
        return special
    cadence,special=PATTERNS[boss.rank-1]
    cadence=max(2,cadence-int(phase>=2)-int(boss.phantom))
    if turn%cadence==0:
        if boss.phantom: special=replace(special,name='Eco: '+special.name,multiplier=special.multiplier*1.10)
        return special
    if phase>=2 and boss.rank>=5 and turn%cadence==1:
        return Move('Brecha após ataque',.8,weak=True)
    return Move('Ataque básico')

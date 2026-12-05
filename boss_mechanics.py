"""Turn-based adaptations, not a reproduction of official boss moves."""
from dataclasses import dataclass
@dataclass(frozen=True)
class Move:
    name: str
    multiplier: float = 1.0
    area: bool = False
    poison: bool = False
    bypass: bool = False

# Each boss has its own special attack and cadence.
PATTERNS = [
    (4, Move('Golpe pesado',1.5)),
    (4, Move('Investida',1.7)),
    (3, Move('Ferida tóxica',1.2,poison=True)),
    (4, Move('Onda de impacto',.8,area=True)),
    (3, Move('Corte devastador',2)),
    (3, Move('Onda venenosa',.7,area=True,poison=True)),
    (3, Move('Ataque implacável',1.5,bypass=True)),
    (3, Move('Tempestade de golpes',1.1,area=True)),
    (3, Move('Golpe corrosivo',1.8,poison=True)),
    (3, Move('Investida esmagadora',2.2)),
    (3, Move('Ataque conjunto',1.25,area=True)),
    (3, Move('Rugido devastador',1.4,area=True)),
    (3, Move('Execução sombria',2.2,bypass=True)),
    (3, Move('Fúria da avareza',1.5,area=True,poison=True)),
]
def intention(boss,turn,phase):
    cadence,special=PATTERNS[boss.rank-1]
    cadence=max(2,cadence-int(phase==2)-int(boss.phantom))
    return special if turn%cadence==0 else Move('Ataque básico')

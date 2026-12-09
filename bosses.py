import random
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Boss:
    key: str
    name: str
    rank: int
    phantom: bool = False
    @property
    def difficulty(self):
        labels = ('🟢 Muito fácil','🟢 Muito fácil','🟢 Fácil','🟢 Fácil','🟡 Normal','🟡 Normal','🟡 Normal','🟠 Difícil','🟠 Difícil','🔴 Muito difícil','🔴 Muito difícil','🟣 Extremo','🟣 Extremo','💀 Infernal')
        return labels[self.rank-1]
    @property
    def image(self): return os.getenv("RPG_ASSET_BASE", "https://raw.githubusercontent.com/jaomenegat/Bot-da-Cor/main/assets").rstrip("/")+"/bosses/"+self.key+".webp"
    def health(self,players):
        if not 1<=players<=10: raise ValueError("Grupo inválido")
        return round((10000+2000*players+3000*max(0,players-3))*1.30**(self.rank-1)*1.06**max(0,self.rank-6)*(1.5 if self.phantom else 1))
    @property
    def attack(self): return round((125*1.47**(self.rank-1))*(1.3 if self.phantom else 1))
    @property
    def defense(self): return round((12*1.22**(self.rank-1))*(1.25 if self.phantom else 1))
    @property
    def coins(self): return round((20+5*self.rank)*(2 if self.key=="guo_xin" else 3 if self.key=="god_of_avarice" else 1)*(1.5 if self.phantom else 1))
    @property
    def weights(self):
        base=(65,25,9,.9,.1,0) if self.rank<=4 else (40,35,20,4.5,.45,.05) if self.rank<=8 else (20,30,35,13,1.8,.2) if self.rank<14 else (10,20,40,24,5,1)
        return tuple(w*(1.5 if i>=3 and self.phantom else 1) for i,w in enumerate(base))
    @property
    def drop_chance(self): return min(.85,.45+.025*(self.rank-1)+(.10 if self.phantom else 0))

BOSSES = {
    'lucky_seventeen': Boss('lucky_seventeen', 'Lucky Seventeen', 1, False),
    'ye_wanshan': Boss('ye_wanshan', 'Ye Wanshan', 2, False),
    'heartseeker': Boss('heartseeker', 'Heartseeker', 3, False),
    'the_void_king': Boss('the_void_king', 'The Void King', 4, False),
    'dao_lord': Boss('dao_lord', 'Dao Lord', 5, False),
    'river_master': Boss('river_master', 'River Master', 6, False),
    'qianye': Boss('qianye', 'Qianye', 7, False),
    'murong_yuan': Boss('murong_yuan', 'Murong Yuan', 8, False),
    'zheng_e': Boss('zheng_e', 'Zheng E', 9, False),
    'phantom_dao_lord': Boss('phantom_dao_lord', 'Phantom: Dao Lord', 5, True),
    'phantom_zheng_e': Boss('phantom_zheng_e', 'Phantom: Zheng E', 9, True),
    'phantom_river_master': Boss('phantom_river_master', 'Phantom: River Master', 6, True),
    'phantom_murong_yuan': Boss('phantom_murong_yuan', 'Phantom: Murong Yuan', 8, True),
    'guo_xin': Boss('guo_xin', 'Guo Xin', 10, False),
    'five_remnants': Boss('five_remnants', 'Five Remnants', 11, False),
    'town_gate_roar': Boss('town_gate_roar', 'Town Gate Roar', 12, False),
    'tian_ying': Boss('tian_ying', 'Tian Ying', 13, False),
    'god_of_avarice': Boss('god_of_avarice', 'God of Avarice', 14, False),
}
NORMAL = [b for b in BOSSES.values() if not b.phantom]
def roll(boss):
    variant=BOSSES.get("phantom_"+boss.key)
    return variant if variant and random.random()<.2 else boss

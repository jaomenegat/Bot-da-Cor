from boss_mechanics import intention
from dataclasses import dataclass, field
import random
SKILLS={'Tank':[('taunt','Provocação',3),('guard','Proteção coletiva',3),('fort','Fortaleza',4),('smash','Golpe devastador',5)],'DPS':[('precise','Golpe preciso',1),('expose','Expor fraqueza',4),('focus','Concentração',4),('execute','Execução',5)],'Healer':[('heal','Cura direcionada',1),('group','Cura coletiva',3),('cleanse','Purificação',4),('shield','Bênção protetora',5)]}
@dataclass
class Fighter:
    name:str
    role:str
    attack:int
    defense:int
    maximum:int
    cure:int=30
    hp:int=0
    cooldown:dict=field(default_factory=dict)
    effects:dict=field(default_factory=dict)
    shield:int=0
    rarity:int=0
    mythic_used:bool=False
    saved:bool=False
    defeated:bool=False
    specials:int=0
    def __post_init__(self): self.hp=self.maximum

class Battle:
    def __init__(self,team,boss=None):
        self.boss=boss; self.team=team; self.turn=1; self.hp=1200; self.maximum=1200; self.taunt=None; self.until=0; self.exposed=0; self.log=[]; self.done=False
        if boss: self.hp=self.maximum=boss.hp_per_player*len(team)
    @property
    def phase(self): return 2 if self.boss and self.boss.rank>=4 and self.hp*2<=self.maximum else 1
    def intent(self): return intention(self.boss,self.turn,self.phase) if self.boss else None
    def target(self, bypass=False):
        alive=[p for p in self.team if p.hp>0]
        if not bypass and self.taunt in alive and self.until>=self.turn: return self.taunt
        return min(alive,key=lambda p: (['Healer','DPS','Tank'].index(p.role),p.hp/p.maximum)) if alive else None
    def available(self,p):
        options=[('basic','Ataque básico'),('defend','Defender')]+[(k,n) for k,n,c in SKILLS[p.role] if p.cooldown.get(k,0)<=self.turn and p.effects.get('recovery',0)<self.turn]
        if p.rarity>=5 and not p.mythic_used and p.effects.get('recovery',0)<self.turn: options.append(('mythic',{'Tank':'Proteção suprema','DPS':'Golpe supremo','Healer':'Renascimento'}[p.role]))
        return options
    def resolve(self,actions,targets=None):
        if self.done: return
        t=self.turn; move=self.intent(); phase=self.phase; self.log=[]; collective=False; targets=targets or {}
        def heal(p,n):
            amount=min(p.maximum-p.hp,n); p.hp+=amount
            if healer.rarity>=4 and n>amount: p.shield=max(p.shield,(n-amount)//4); p.effects['shield']=t+1
            self.log.append(f'{p.name}: +{amount} HP')
        chosen=[]
        for p in self.team:
            if p.hp<=0: continue
            a=actions.get(p.name,'defend'); a=a if a in dict(self.available(p)) else 'defend'; chosen.append((p,a))
            if a not in ('basic','defend'): p.specials+=1
            if a=='mythic':
                p.mythic_used=True
                if p.role=='Tank': self.taunt=p; self.until=t+1; collective=True; p.effects['fort']=t+1
            for k,n,c in SKILLS[p.role]:
                if a==k: p.cooldown[k]=t+c+1
            if a=='taunt': self.taunt=p; self.until=t+1
            if a=='guard': collective=True
            if a=='fort': p.effects['fort']=t+1
            if a=='defend': p.effects['defend']=t
            if a=='focus': p.effects['focus']=t+1
            if a=='expose': self.exposed=t+1
            if a=='shield':
                for q in self.team:
                    if q.hp>0: q.shield=max(q.shield,int(p.cure*1.5)); q.effects['shield']=t+1
        for p,a in chosen:
            healer=p
            if a=='heal': heal(next((q for q in self.team if q.hp>0 and q.name==targets.get(p.name)),None) or min((q for q in self.team if q.hp>0),key=lambda q:q.hp/q.maximum),p.cure*2)
            if a=='mythic' and p.role=='Healer':
                q=next((q for q in self.team if not q.hp and q.name==targets.get(p.name)),None) or next((q for q in self.team if not q.hp),None)
                if q: q.hp=max(1,q.maximum*3//10); self.log.append(f'{q.name}: ressuscitado')
                else: heal(next((q for q in self.team if q.hp>0 and q.name==targets.get(p.name)),None) or min(self.team,key=lambda q:q.hp/q.maximum),p.cure*3)
            if a in ('group','cleanse'):
                for q in self.team:
                    if q.hp>0:
                        if a=='cleanse': q.effects.pop('poison',None)
                        heal(q,p.cure if a=='group' else p.cure//3)
            mult={'basic':1,'precise':1.8,'expose':1.2,'execute':4.5 if self.hp<=self.maximum*.2 else 3,'smash':5}.get(a,0)
            if a=='mythic' and p.role=='DPS': mult=5
            if a=='smash': p.effects['recovery']=t+2
            if mult:
                damage=round(p.attack*mult*(1.15 if self.exposed>=t else 1)*( (1.8 if p.role=='DPS' and p.rarity>=4 else 1.5) if random.random() < (.4 if p.effects.get('focus',0)>=t else .1) else 1)); damage=max(1,damage-self.boss.defense) if self.boss else damage; self.hp=max(0,self.hp-damage); self.log.append(f'{p.name}: {damage} de dano')
        if self.hp:
            target=self.target(bool(move and move.bypass))
            victims=[p for p in self.team if p.hp] if move and move.area else ([target] if target else [])
            if move and move.name!='Ataque básico': self.log.append(f'{self.boss.name}: {move.name}')
            for target in victims:
                power=(self.boss.attack if self.boss else 85)*(move.multiplier if move else 1)*(1.15 if phase==2 else 1)
                damage=max(1,round(power)-target.defense)
                damage=round(damage*(.6 if collective else 1)*(.3 if target.effects.get('fort',0)>=t else 1)*(.5 if target.effects.get('defend',0)>=t else 1))
                absorbed=min(target.shield,damage); target.shield-=absorbed; target.hp=max(0,target.hp-damage+absorbed)
                self.log.append(f'Inimigo → {target.name}: {damage-absorbed} de dano')
                if not target.hp and target.role=='Tank' and target.rarity>=4 and not target.saved:
                    target.hp=1; target.saved=True; self.log.append(f'{target.name}: sobreviveu com 1 HP')
                if not target.hp: target.defeated=True
                if target.hp and ((move and move.poison) or (not move and t%3==0)): target.effects['poison']=t+2
            for p in self.team:
                if p.hp and p.effects.get('poison',0)>=t: p.hp=max(0,p.hp-10); self.log.append(f'{p.name}: 10 de dano por veneno')
        for p in self.team:
            if not p.hp: p.defeated=True
            if p.effects.get('shield',0)<=t: p.shield=0
        if self.hp and phase==1 and self.phase==2: self.log.append("⚠️ Fase 2: inimigo intensifica os ataques!")
        self.done=not self.hp or not any(p.hp for p in self.team) or t>=30; self.turn+=1

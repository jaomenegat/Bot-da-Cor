from potion_effects import Effects
from ultimates import get_ultimate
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
    weapon:str=""
    mythic_used:bool=False
    saved:bool=False
    defeated:bool=False
    specials:int=0
    def __post_init__(self): self.hp=self.maximum

class Battle:
    def __init__(self,team,boss=None):
        self.boss=boss; self.team=team; self.turn=1; self.hp=1200; self.maximum=1200; self.taunt=None; self.until=0; self.exposed=0; self.log=[]; self.done=False
        self.potions=Effects()
        if boss: self.hp=self.maximum=boss.health(len(team))
    @property
    def phase(self):
        if self.boss and self.boss.rank>=10 and self.hp*4<=self.maximum: return 3
        return 2 if self.boss and self.boss.rank>=4 and self.hp*2<=self.maximum else 1
    def intent(self): return intention(self.boss,self.turn,self.phase) if self.boss else None
    def target(self, bypass=False):
        alive=[p for p in self.team if p.hp>0]
        if not bypass and self.taunt in alive and self.until>=self.turn: return self.taunt
        return min(alive,key=lambda p: (['Healer','DPS','Tank'].index(p.role),p.hp/p.maximum)) if alive else None
    def available(self,p):
        options=[('basic','Ataque básico'),('defend','Defender')]+[(k,n) for k,n,c in SKILLS[p.role] if p.cooldown.get(k,0)<=self.turn and p.effects.get('recovery',0)<self.turn]
        u=get_ultimate(p.weapon,p.rarity)
        if p.hp and u and not p.mythic_used and p.effects.get('recovery',0)<self.turn: options.append(('ultimate',u.name))
        return options
    def resolve(self,actions,targets=None):
        if self.done: return
        t=self.turn; move=self.intent(); phase=self.phase; self.log=self.potions.notices; self.potions.notices=[]; collective=False; targets=targets or {}
        def heal(p,n):
            n=self.potions.heal(healer,p,n,t)
            amount=min(p.maximum-p.hp,n); p.hp+=amount
            if healer.rarity>=4 and n>amount: p.shield=max(p.shield,(n-amount)//4); p.effects['shield']=t+1
            self.log.append(f'{p.name}: +{amount} HP')
        chosen=[]; dealt=0
        for p in self.team:
            if p.hp<=0: continue
            a=actions.get(p.name,'defend'); a=a if a in dict(self.available(p)) else 'defend'; chosen.append((p,a))
            if a not in ('basic','defend'): p.specials+=1
            if a=='ultimate':
                u=get_ultimate(p.weapon,p.rarity); p.mythic_used=True
                self.log.append(f'{p.name}: {u.name}!')
                if u.kind in ('guard','fort'): self.taunt=p; self.until=t+1
                if u.kind=='fort': p.effects['fort']=t+1
                if u.kind=='guard':
                    collective=True
                    for q in self.team:
                        if q.hp: q.shield=max(q.shield,round(p.defense*u.power)); q.effects['shield']=t+1
                if u.kind=='expose': self.exposed=max(self.exposed,t+2)
                if u.kind=='focus': p.effects['focus']=t+2
                if u.kind=='reset':
                    for k in p.cooldown: p.cooldown[k]=max(t+1,p.cooldown[k]-2)
                if u.kind=='shieldstrike': p.shield=max(p.shield,round(p.maximum*.3)); p.effects['shield']=t+1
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
            u=get_ultimate(p.weapon,p.rarity) if a=='ultimate' else None
            if u and u.kind=='revive':
                q=next((q for q in self.team if q.name==targets.get(p.name)),None) or min(self.team,key=lambda q:q.hp/q.maximum)
                if not q.hp: q.hp=max(1,round(q.maximum*u.power)); self.log.append(f'{q.name}: ressuscitado')
                else: heal(q,round(q.maximum*u.power))
            if u and u.kind=='heal':
                for q in self.team:
                    if q.hp:
                        for effect in ('poison','bleed'): q.effects.pop(effect,None)
                        heal(q,round(p.cure*u.power))
            if a in ('group','cleanse'):
                for q in self.team:
                    if q.hp>0:
                        if a=='cleanse':
                            for effect in ('poison','bleed'): q.effects.pop(effect,None)
                        heal(q,p.cure if a=='group' else p.cure//3)
            mult={'basic':1,'precise':1.8,'expose':1.2,'execute':4.5 if self.hp<=self.maximum*.2 else 3,'smash':5}.get(a,0)
            if u and u.kind not in ('guard','heal','revive'): mult=u.power*(1.5 if u.kind=='execute' and self.hp<=self.maximum*.2 else 1)
            if a=='smash': p.effects['recovery']=t+2
            if mult:
                damage,defense,_=self.potions.damage(p,self,mult*(1.15 if self.exposed>=t else 1),.4 if p.effects.get('focus',0)>=t else .1,1.8 if p.role=='DPS' and p.rarity>=4 else 1.5,self.boss.defense if self.boss and not (u and u.kind=='pierce') else 0,t,random.random())
                damage=max(1,damage-defense) if self.boss and not (u and u.kind=='pierce') else damage
                damage=max(1,round(damage*(move.armor if move else 1)*(1.25 if move and move.weak else 1)*self.potions.vulnerability(self,t)*self.potions.outgoing(p,t))); dealt+=damage; self.hp=max(0,self.hp-damage); self.log.append(f'{p.name}: {damage} de dano')
                if u and u.kind=='drain': heal(p,round(damage*.25))
        self.potions.tick_poison(self,t,self.log,'Inimigo')
        if self.hp:
            interrupted=bool(move and move.adds and dealt>=max(1,round(self.maximum*.035)))
            if move and move.adds: self.log.append('Reforços dispersados!' if interrupted else 'Reforços intensificam o ataque!')
            target=self.target(bool(move and move.bypass))
            victims=[p for p in self.team if p.hp] if move and move.area else ([target] if target else [])
            if move and move.name!='Ataque básico': self.log.append(f'{self.boss.name}: {move.name}')
            for target in victims:
                power=(self.boss.attack if self.boss else 85)*(move.multiplier if move else 1)*(1+.15*(phase-1))
                if move and move.execute and target.hp/target.maximum<=.35: power*=1.65
                if move and move.adds and not interrupted: power*=1.35
                if move and move.fury: power*=1+min(.5,.04*t)
                damage=max(1,round(power*.20),round(power)-target.defense)
                damage=round(damage*(.6 if collective else 1)*(.3 if target.effects.get('fort',0)>=t else 1)*(.5 if target.effects.get('defend',0)>=t else 1))
                damage=self.potions.absorb(target,self.potions.mitigation(target,round(damage*self.potions.enemy_attack(self,t)),t),t)
                absorbed=min(target.shield,damage); target.shield-=absorbed; target.hp=max(0,target.hp-damage+absorbed)
                self.log.append(f'Inimigo → {target.name}: {damage-absorbed} de dano')
                if not target.hp and target.role=='Tank' and target.rarity>=4 and not target.saved:
                    target.hp=1; target.saved=True; self.log.append(f'{target.name}: sobreviveu com 1 HP')
                if not target.hp: target.defeated=True
                if target.hp and ((move and move.poison) or (not move and t%3==0)): target.effects['poison']=t+2
                if target.hp and move and move.bleed: target.effects['bleed']=t+2
            for p in self.team:
                if p.hp and p.effects.get('poison',0)>=t:
                    poison=self.potions.dot_mitigation(p,max(10,round(p.maximum*.03)),t); p.hp=max(0,p.hp-poison); self.log.append(f'{p.name}: {poison} de dano por veneno')
                if p.hp and p.effects.get('bleed',0)>=t:
                    bleed=self.potions.dot_mitigation(p,max(1,round(p.maximum*.04)),t); p.hp=max(0,p.hp-bleed); self.log.append(f'{p.name}: {bleed} de dano por sangramento')
        for p in self.team:
            self.potions.end_turn(p,t,self.log)
            if not p.hp: p.defeated=True
            if p.effects.get('shield',0)<=t: p.shield=0
        if self.hp and self.phase>phase: self.log.append(f"⚠️ Fase {self.phase}: inimigo intensifica os ataques!")
        self.done=not self.hp or not any(p.hp for p in self.team) or t>=30; self.turn+=1

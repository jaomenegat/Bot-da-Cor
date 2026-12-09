"""Three-wave group exploration. Separate engine; regular bosses/camps untouched."""
from dataclasses import dataclass
import random
from combat import Battle, SKILLS
from ultimates import get_ultimate
from boss_mechanics import Move, intention
from bosses import NORMAL
from progression import unlock

MAX_TURNS=60
ATTACKS={'basic','precise','expose','execute','smash'}

@dataclass
class Enemy:
    id: str
    name: str
    maximum: int
    attack: int
    defense: int
    hp: int
    kind: str
    boss: object = None
    exposed: int = 0

class ExplorationBattle(Battle):
    def __init__(self,team,region,rng=None):
        super().__init__(team,region)
        self.rng=rng or random.Random()
        self.wave=1; self.wave_turn=1; self.result=None
        self.enemies=[]
        self.spawn()

    @property
    def alive(self): return [e for e in self.enemies if e.hp>0]

    def pick_enemy(self,target=None):
        return next((e for e in self.alive if e.id==target),None) or next(iter(self.alive),None)

    @staticmethod
    def needs_target(p,action):
        u=get_ultimate(p.weapon,p.rarity) if action=='ultimate' else None
        return action in ATTACKS or bool(u and u.kind not in ('guard','heal','revive'))

    def spawn(self):
        # Fixed region budgets, independent of actual gear and player levels.
        # Each wave has roughly one third of the former exploration health.
        region=self.boss; hp=region.health(len(self.team))*(.30,.33,.37)[self.wave-1]
        attack=region.attack*(.90,1.0,1.10)[self.wave-1]*(1.08,1.02,.88)[region.tier-1]*(1+.025*max(0,len(self.team)-3))
        self.enemies=[]
        if self.rng.random()<.5:
            boss=self.rng.choice([b for b in NORMAL if unlock(b)<=region.level])
            # Lower-ranked bosses remain weaker, but are scaled to the region.
            factor=.85+.15*boss.rank/region.base.rank
            maximum=max(1,round(hp*factor))
            self.enemies.append(Enemy(f'{self.wave}:1',boss.name,maximum,round(attack*factor),region.defense,maximum,'boss',boss))
        else:
            count=self.rng.randint(4,5); kinds=['sword','archer','captain']
            kinds.extend(self.rng.choice(('sword','archer')) for _ in range(count-3))
            specs={'sword':('Espadachim',1.0,.40),'archer':('Arqueiro',.8,.38),'captain':('Capitão',1.4,.60)}
            total=sum(specs[k][1] for k in kinds); seen={}
            for index,kind in enumerate(kinds,1):
                name,weight,damage=specs[kind]; seen[kind]=seen.get(kind,0)+1
                maximum=max(1,round(hp*weight/total)); power=round(attack*damage)
                self.enemies.append(Enemy(f'{self.wave}:{index}',f'{name} {seen[kind]}',maximum,power,round(region.defense*.55),maximum,kind))
        self.hp=self.maximum=sum(e.maximum for e in self.enemies)

    def enemy_phase(self,e):
        if e.boss and e.boss.rank>=10 and e.hp*4<=e.maximum: return 3
        return 2 if e.boss and e.hp*2<=e.maximum else 1

    def enemy_intent(self,e):
        t=self.wave_turn
        if e.boss:
            # Common exploration rotation plus the selected boss's signature move.
            special=intention(e.boss,t,self.enemy_phase(e))
            if special.name!='Ataque básico': return special
            return intention(self.boss,t,self.enemy_phase(e))
        if e.kind=='captain' and t%3==0: return Move('Golpe coletivo',.85,area=True,poison=True)
        if e.kind=='captain' and t%3==2: return Move('Golpe pesado',1.45)
        if e.kind=='archer' and t%3==0: return Move('Flecha serrilhada',1.0,bleed=True)
        return Move('Ataque básico')

    @property
    def phase(self): return max((self.enemy_phase(e) for e in self.alive),default=1)

    def intent(self):
        moves=[self.enemy_intent(e) for e in self.alive]
        return next((m for m in moves if m.area),next((m for m in moves if m.name!='Ataque básico'),moves[0] if moves else None))

    def resolve(self,actions,targets=None):
        if self.done: return
        t=self.turn; self.log=self.potions.notices; self.potions.notices=[]; collective=False; targets=targets or {}
        def heal(p,n):
            n=self.potions.heal(healer,p,n,t)
            amount=min(p.maximum-p.hp,n); p.hp+=amount
            if healer.rarity>=4 and n>amount: p.shield=max(p.shield,(n-amount)//4); p.effects['shield']=t+1
            self.log.append(f'{p.name}: +{amount} HP')
        chosen=[]; dealt_by_enemy={}
        moves={e.id:(self.enemy_intent(e),self.enemy_phase(e)) for e in self.alive}
        for p in self.team:
            if p.hp<=0: continue
            a=actions.get(p.name,'wait'); a=a if a in dict(self.available(p)) else 'wait'; chosen.append((p,a))
            if a=='wait': self.log.append(f'{p.name}: não agiu neste turno.')
            if a not in ('basic','defend','wait'): p.specials+=1
            if a=='ultimate':
                u=get_ultimate(p.weapon,p.rarity); p.mythic_used=True
                self.log.append(f'{p.name}: {u.name}!')
                if u.kind in ('guard','fort'): self.taunt=p; self.until=t+1
                if u.kind=='fort': p.effects['fort']=t+1
                if u.kind=='guard':
                    collective=True
                    for q in self.team:
                        if q.hp: q.shield=max(q.shield,round(p.defense*u.power)); q.effects['shield']=t+1
                if u.kind=='expose':
                    enemy=self.pick_enemy(targets.get(p.name));
                    if enemy: enemy.exposed=max(enemy.exposed,t+2)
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
            if a=='expose':
                enemy=self.pick_enemy(targets.get(p.name))
                if enemy: enemy.exposed=max(enemy.exposed,t+1)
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
            enemy=self.pick_enemy(targets.get(p.name))
            if not enemy: continue
            move=moves[enemy.id][0]
            mult={'basic':1,'precise':1.8,'expose':1.2,'execute':4.5 if enemy.hp<=enemy.maximum*.2 else 3,'smash':5}.get(a,0)
            if u and u.kind not in ('guard','heal','revive'): mult=u.power*(1.5 if u.kind=='execute' and enemy.hp<=enemy.maximum*.2 else 1)
            if a=='smash': p.effects['recovery']=t+2
            if mult:
                defense=0 if u and u.kind=='pierce' else enemy.defense
                damage,defense,_=self.potions.damage(p,enemy,mult*(1.15 if enemy.exposed>=t else 1),.4 if p.effects.get('focus',0)>=t else .1,1.8 if p.role=='DPS' and p.rarity>=4 else 1.5,defense,t,self.rng.random())
                damage=max(1,damage-defense)
                damage=max(1,round(damage*move.armor*(1.25 if move.weak else 1)*self.potions.vulnerability(enemy,t)*self.potions.outgoing(p,t)))
                actual=min(enemy.hp,damage); enemy.hp-=actual
                dealt_by_enemy[enemy.id]=dealt_by_enemy.get(enemy.id,0)+actual
                self.log.append(f'{p.name} → {enemy.name}: {actual} de dano'+(' · derrotado' if not enemy.hp else ''))
                if u and u.kind=='drain': heal(p,round(actual*.25))
        for enemy in self.alive:
            self.potions.tick_poison(enemy,t,self.log,enemy.name)
        for enemy in self.alive:
            move,phase=moves[enemy.id]
            interrupted=bool(move.adds and dealt_by_enemy.get(enemy.id,0)>=max(1,round(enemy.maximum*.035)))
            if move.adds: self.log.append('Reforços dispersados!' if interrupted else 'Reforços intensificam o ataque!')
            target=self.target(move.bypass)
            victims=[p for p in self.team if p.hp] if move.area else ([target] if target else [])
            if move.name!='Ataque básico': self.log.append(f'{enemy.name}: {move.name}')
            for target in victims:
                power=enemy.attack*move.multiplier*(1+.15*(phase-1))
                if move.execute and target.hp/target.maximum<=.35: power*=1.65
                if move.adds and not interrupted: power*=1.35
                if move.fury: power*=1+min(.5,.04*self.wave_turn)
                damage=max(1,round(power*.20),round(power)-target.defense)
                damage=round(damage*(.6 if collective else 1)*(.3 if target.effects.get('fort',0)>=t else 1)*(.5 if target.effects.get('defend',0)>=t else 1))
                damage=self.potions.absorb(target,self.potions.mitigation(target,round(damage*self.potions.enemy_attack(enemy,t)),t),t)
                absorbed=min(target.shield,damage); target.shield-=absorbed; target.hp=max(0,target.hp-damage+absorbed)
                self.log.append(f'{enemy.name} → {target.name}: {damage-absorbed} de dano')
                if not target.hp and target.role=='Tank' and target.rarity>=4 and not target.saved:
                    target.hp=1; target.saved=True; self.log.append(f'{target.name}: sobreviveu com 1 HP')
                if not target.hp: target.defeated=True
                if target.hp and move.poison: target.effects['poison']=t+2
                if target.hp and move.bleed: target.effects['bleed']=t+2
        # Periodic damage ticks once per team turn, even if multiple enemies inflicted it.
        for p in self.team:
            for key,rate in (('poison',.03),('bleed',.04)):
                if p.hp and p.effects.get(key,0)>=t:
                    dot=self.potions.dot_mitigation(p,max(1,round(p.maximum*rate)),t); p.hp=max(0,p.hp-dot); self.log.append(f'{p.name}: {dot} de dano por '+('veneno' if key=='poison' else 'sangramento'))
        for p in self.team:
            self.potions.end_turn(p,t,self.log)
            if not p.hp: p.defeated=True
            if p.effects.get('shield',0)<=t: p.shield=0
        self.turn+=1
        self.hp=sum(e.hp for e in self.enemies)
        if not any(p.hp for p in self.team): self.done=True; self.result='defeat'
        elif not self.hp and self.wave==3: self.done=True; self.result='victory'
        elif t>=MAX_TURNS: self.done=True; self.result='timeout'
        elif not self.hp:
            self.wave+=1; self.wave_turn=1
            # Enemy-specific effects expire when their targets disappear; player effects and
            # shared poison budget, consumable recarga, and Ultimate usage are kept.
            self.potions.enemy.clear()
            self.spawn()
            self.log.append(f'Onda {self.wave}/3 iniciada!')
        else: self.wave_turn+=1

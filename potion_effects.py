"""Battle-local consumable effects, independent of Discord and persistent inventory."""
from consumables import CATALOG, stock, take_one

ENEMY_KINDS = {'snake','meridian','scorpion','ruin'}
REWARD_KINDS = {'fortune','wisdom'}

class Effects:
    def __init__(self):
        self.personal = {}; self.enemy = {}; self.next_use = {}; self.once = set()
        self.poison_total = 0
        self.notices = []

    def _personal(self,p): return self.personal.setdefault(id(p),{})
    def _enemy(self,target): return self.enemy.setdefault(getattr(target,'id',id(target)),{})
    @staticmethod
    def _value(effects,kind,t):
        entry=effects.get(kind)
        return entry[0] if entry and entry[1]>=t else 0
    def value(self,p,kind,t): return self._value(self._personal(p),kind,t)
    def enemy_value(self,target,kind,t): return self._value(self._enemy(target),kind,t)
    def ready(self,p,t): return t>=self.next_use.get(id(p),1)
    def validate(self,p,item,t,target=None,*,drops=False,rewards=True):
        k=item.kind
        if not p.hp: return 'Jogador derrotado.'
        if not self.ready(p,t): return f'Consumíveis em recarga por {self.next_use[id(p)]-t} turno(s).'
        if k=='ruin': return 'O inimigo atual não possui cura ou regeneração.'
        if k in ENEMY_KINDS and (target is None or not target.hp): return 'Selecione um inimigo vivo primeiro.'
        if k=='snake' and self.poison_total>=.2-1e-9: return 'Limite de veneno desta batalha atingido.'
        if k in REWARD_KINDS:
            if t!=1: return 'Use antes da resolução do primeiro turno.'
            if (id(p),k) in self.once: return 'Este elixir já foi usado nesta batalha.'
            if not rewards or (k=='fortune' and not drops): return 'Esta batalha não concede essa recompensa.'
        if k=='medicine' and p.hp>=p.maximum: return 'Sua vida já está cheia.'
        if k=='purification' and not any(p.effects.get(x,0)>=t for x in ('poison','bleed')): return 'Nenhum efeito negativo para purificar.'
        if k=='awakening' and not any(v>t for v in p.cooldown.values()): return 'Nenhuma habilidade em recarga.'
        current=self.enemy_value(target,k,t) if k in ENEMY_KINDS else self.value(p,k,t)
        if item.turns and current>=item.power: return 'Já existe um efeito igual ou mais forte ativo.'
        return None

    def use(self,db,uid,p,key,t,target=None,*,drops=False,rewards=True):
        item=CATALOG.get(key)
        if item is None: return False,'Consumível inválido.'
        error=self.validate(p,item,t,target,drops=drops,rewards=rewards)
        if error: return False,error
        if not take_one(db,uid,key): return False,'Você não possui esse consumível.'
        k=item.kind; power=item.power; personal=self._personal(p)
        self.next_use[id(p)]=t+3
        if k in REWARD_KINDS:
            self.once.add((id(p),k)); personal[k]=(power,10**9)
        elif k=='medicine': p.hp=min(p.maximum,p.hp+round(p.maximum*power*(1+self.value(p,'chrysanthemum',t))))
        elif k=='purification':
            for x in ('poison','bleed'):
                if p.effects.get(x,0)>=t: p.effects.pop(x,None); break
        elif k=='awakening':
            for x in p.cooldown:
                if p.cooldown[x]>t: p.cooldown[x]=max(t,p.cooldown[x]-1)
        elif k in ENEMY_KINDS: self._enemy(target)[k]=(power,t+item.turns-1)
        else:
            if k=='rice_cake':
                old=personal.get(k)
                base=old[2] if old else p.maximum
                new=round(base*(1+power)); p.hp=min(new,p.hp+new-p.maximum); p.maximum=new
                personal[k]=(power,t+item.turns-1,base)
            elif k=='iron_body': personal[k]=(power,t+item.turns-1,round(p.maximum*power))
            else: personal[k]=(power,t+item.turns-1)
        self.notices.append(f'{p.name}: {item.name} utilizado.')
        return True,f'{item.name} utilizado. Recarga de consumíveis: 3 turnos.'

    def heal(self,source,target,n,t):
        return round(n*(1+self.value(source,'vitality',t))*(1+self.value(target,'chrysanthemum',t)))
    def damage(self,p,target,mult,crit_chance,crit_mult,defense,t,random_value):
        crit=random_value<min(1,crit_chance+self.value(p,'warrior_wine',t))
        crit_mult=crit_mult*(1+self.value(p,'precision',t)) if crit else 1
        damage=round(p.attack*mult*crit_mult)
        defense=round(defense*(1-self.value(p,'penetration',t)))
        return damage,defense,crit
    def outgoing(self,p,t): return 1+self.value(p,'strength',t)
    def vulnerability(self,target,t): return 1+self.enemy_value(target,'meridian',t)
    def enemy_attack(self,target,t): return 1-self.enemy_value(target,'scorpion',t)
    def mitigation(self,p,damage,t): return round(damage*(1-self.value(p,'ginseng',t)))
    def dot_mitigation(self,p,damage,t): return round(damage*(1-self.value(p,'lotus',t)))
    def absorb(self,p,damage,t):
        effects=self._personal(p); entry=effects.get('iron_body')
        if not entry or entry[1]<t: return damage
        used=min(damage,entry[2]); effects['iron_body']=(entry[0],entry[1],entry[2]-used)
        return damage-used
    def tick_poison(self,target,t,log,name):
        power=self.enemy_value(target,'snake',t)
        if not power or not target.hp: return
        # Battle-wide budget in proportions of the poisoned enemy's maximum HP.
        limit=max(0,.2-self.poison_total)
        amount=min(target.hp,int(target.maximum*min(power,limit)+1e-9))
        if amount:
            target.hp-=amount; self.poison_total+=amount/target.maximum
            log.append(f'{name}: {amount} de dano por Veneno da Serpente')
    def end_turn(self,p,t,log):
        effects=self._personal(p); regen=self.value(p,'herbal_soup',t)
        if p.hp and regen:
            amount=min(p.maximum-p.hp,round(p.maximum*regen*(1+self.value(p,'chrysanthemum',t))))
            p.hp+=amount
            if amount: log.append(f'{p.name}: +{amount} HP por regeneração')
        for k,entry in list(effects.items()):
            if entry[1]<=t:
                if k=='rice_cake': p.maximum=entry[2]; p.hp=min(p.hp,p.maximum)
                effects.pop(k,None)
    def xp(self,p,xp): return round(xp*(1+self.value(p,'wisdom',1)))
    def weights(self,p,weights):
        power=self.value(p,'fortune',1)
        return tuple(w*(1+power if i>=3 else 1) for i,w in enumerate(weights))
    def labels(self,p,t):
        return self._labels(self._personal(p),t)
    def enemy_labels(self,target,t): return self._labels(self._enemy(target),t)
    @staticmethod
    def _labels(effects,t):
        labels=[]
        for k,entry in effects.items():
            if entry[1]<t: continue
            name=next(x.name.rsplit(' ',1)[0] for x in CATALOG.values() if x.kind==k)
            suffix='batalha' if k in REWARD_KINDS else f'{entry[1]-t+1}t'
            if k=='iron_body': suffix+=f', {entry[2]} HP'
            labels.append(f'{name} ({suffix})')
        return labels

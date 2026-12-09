"""Independent solo encounter engine. No Discord or database side effects in turns."""
from dataclasses import dataclass
import random
from combat import Battle, SKILLS
from potion_effects import Effects
from ultimates import get_ultimate
from progression import grant_xp, MAX_LEVEL

# All camps share the same rules. Scale with level, not currently equipped gear.
# Every surviving enemy attacks individually, after the player's action.
ENEMY_TYPES = {
    'sword': ('Espadachim', 1.0, 1.0, .12),
    'archer': ('Arqueiro', .76, 1.12, .06),
    'captain': ('Capitão', 1.45, 1.24, .24),
}
ATTACK_SKILLS = frozenset(('basic', 'smash', 'precise', 'expose', 'execute'))
MAX_TURNS = 45


@dataclass
class Enemy:
    id: str
    name: str
    maximum: int
    attack: int
    defense: int
    hp: int
    exposed: int = 0


class CampBattle:
    def __init__(self, player, level, rng=None):
        self.player = player
        self.level = max(1, min(MAX_LEVEL, int(level)))
        self.rng = rng if rng is not None else random.Random()
        self.turn = 1
        self.wave = 1
        self.log = []
        self.done = False
        self.result = None
        self.rewarded = False
        self.enemies = []
        self.potions = Effects()
        self.spawn()

    @property
    def alive(self):
        return [e for e in self.enemies if e.hp > 0]

    def spawn(self):
        count = (2, self.rng.randint(3, 4), self.rng.randint(4, 5))[self.wave - 1]
        # Separate HP scaling for each class keeps solo healer/tank viable.
        base_hp = {'Tank': 230, 'DPS': 290, 'Healer': 175}[self.player.role]
        base_attack = {'Tank': 40, 'DPS': 34, 'Healer': 40}[self.player.role]
        scale = 1.04 ** (self.level - 1)
        kinds = ['sword', 'archer']
        if self.wave > 1:
            kinds.append('captain')
        kinds.extend(self.rng.choice(('sword', 'archer')) for _ in range(count-len(kinds)))
        counts = {}
        self.enemies = []
        for index, kind in enumerate(kinds, 1):
            name, hp_mult, atk_mult, defense_mult = ENEMY_TYPES[kind]
            counts[kind] = counts.get(kind, 0) + 1
            maximum = max(1, round(base_hp * hp_mult * scale * (1 + .12*(self.wave-1))))
            attack = max(1, round(base_attack * atk_mult * scale * (1 + .12*(self.wave-1))))
            defense = max(0, round(45 * defense_mult * scale))
            self.enemies.append(Enemy(f'{self.wave}:{index}', f'{name} {counts[kind]}', maximum, attack, defense, maximum))

    def available(self):
        if self.done or not self.player.hp:
            return []
        # Same availability rules, cooldown and ultimate flags as bosses.
        return Battle.available(self, self.player)

    def needs_target(self, action):
        if action in ATTACK_SKILLS:
            return True
        if action == 'ultimate':
            u = get_ultimate(self.player.weapon, self.player.rarity)
            return bool(u and u.kind not in ('guard', 'heal', 'revive'))
        return False

    def finish(self, result):
        if not self.done:
            self.done = True
            self.result = result

    def resolve(self, action, target_id=None):
        """Resolve one turn; None is an internal timeout with no player action."""
        if self.done or not self.player.hp or (action is not None and action not in dict(self.available())):
            raise ValueError('Habilidade indisponível.')
        target = next((e for e in self.alive if e.id == target_id), None)
        if self.needs_target(action) and target is None:
            raise ValueError('Selecione um inimigo vivo.')
        p = self.player
        t = self.turn
        self.log = self.potions.notices; self.potions.notices=[]
        collective = False

        def heal(n):
            n = max(0, self.potions.heal(p,p,n,t))
            amount = min(p.maximum-p.hp, n)
            p.hp += amount
            if p.rarity >= 4 and n > amount:
                p.shield = max(p.shield, (n-amount)//4)
                p.effects['shield'] = max(p.effects.get('shield', 0), t+1)
            self.log.append(f'Cura: +{amount} HP')

        def shield(n):
            p.shield = max(p.shield, round(n))
            p.effects['shield'] = max(p.effects.get('shield', 0), t+1)

        def cleanse():
            for effect in ('poison', 'bleed'):
                p.effects.pop(effect, None)

        if action is None:
            self.log.append('Tempo esgotado: você não agiu neste turno.')
        elif action not in ('basic', 'defend'):
            p.specials += 1
        for k, _, cooldown in SKILLS[p.role]:
            if action == k:
                p.cooldown[k] = t + cooldown + 1
        u = get_ultimate(p.weapon, p.rarity) if action == 'ultimate' else None
        if u:
            p.mythic_used = True
            self.log.append(f'Ultimate: {u.name}!')
            if u.kind == 'guard':
                collective = True
                shield(p.defense*u.power)
            elif u.kind == 'fort':
                p.effects['fort'] = t+1
            elif u.kind == 'heal':
                cleanse(); heal(p.cure*u.power)
            elif u.kind == 'revive':
                heal(p.maximum*u.power)
            elif u.kind == 'expose':
                target.exposed = max(target.exposed, t+2)
            elif u.kind == 'focus':
                p.effects['focus'] = t+2
            elif u.kind == 'reset':
                for k in p.cooldown:
                    p.cooldown[k] = max(t+1, p.cooldown[k]-2)
            elif u.kind == 'shieldstrike':
                shield(p.maximum*.3)
        if action == 'taunt':
            # A solo character already has all aggro, so taunt grants mitigation.
            p.effects['camp_taunt'] = t+1
        elif action == 'guard':
            collective = True
        elif action == 'fort':
            p.effects['fort'] = t+1
        elif action == 'defend':
            p.effects['defend'] = t
        elif action == 'focus':
            p.effects['focus'] = t+1
        elif action == 'expose':
            target.exposed = t+1
        elif action == 'shield':
            shield(p.cure*1.5)
        elif action == 'heal':
            heal(p.cure*2)
        elif action == 'group':
            heal(p.cure)
        elif action == 'cleanse':
            cleanse(); heal(p.cure//3)
        elif action == 'smash':
            p.effects['recovery'] = t+2

        if self.needs_target(action):
            low_hp = target.hp * 5 <= target.maximum
            mult = {'basic':1,'precise':1.8,'expose':1.2,'execute':4.5 if low_hp else 3,'smash':5}.get(action,0)
            if u:
                mult = u.power*(1.5 if u.kind == 'execute' and low_hp else 1)
            raw,defense,crit=self.potions.damage(p,target,mult*(1.15 if target.exposed>=t else 1),.4 if p.effects.get('focus',0)>=t else .1,1.8 if p.role=='DPS' and p.rarity>=4 else 1.5,0 if u and u.kind=='pierce' else target.defense,t,self.rng.random())
            damage=max(1,round(max(1,raw-defense)*self.potions.vulnerability(target,t)*self.potions.outgoing(p,t)))
            actual = min(target.hp, damage)
            target.hp -= actual
            self.log.append(f'{target.name}: {actual} de dano'+(' · crítico' if crit else '')+(' · derrotado' if not target.hp else ''))
            if u and u.kind=='drain':
                heal(actual*.25)

        # Dead enemies cannot act. Each survivor attacks; captain has periodic heavy strikes.
        for enemy in self.alive:
            self.potions.tick_poison(enemy,t,self.log,enemy.name)
        for enemy in self.alive:
            if not p.hp:
                break
            heavy = enemy.name.startswith('Capitão') and t%3==0
            power = enemy.attack*(1.35 if heavy else 1)
            # Partial defense per enemy: prevents large armor from trivialising a crowd.
            damage = max(1, round(power*.20), round(power-p.defense*.35))
            damage = max(0, round(damage*(.6 if collective else 1)*(.3 if p.effects.get('fort',0)>=t else 1)*(.5 if p.effects.get('defend',0)>=t else 1)*(.7 if p.effects.get('camp_taunt',0)>=t else 1)))
            damage=self.potions.absorb(p,self.potions.mitigation(p,round(damage*self.potions.enemy_attack(enemy,t)),t),t)
            absorbed = min(p.shield, damage)
            p.shield -= absorbed
            actual = min(p.hp, damage-absorbed)
            p.hp -= actual
            self.log.append(f'{enemy.name} → Você: {actual} de dano'+(' · golpe pesado' if heavy else ''))
            if not p.hp and p.role=='Tank' and p.rarity>=4 and not p.saved:
                p.hp=1; p.saved=True; self.log.append('Você sobreviveu com 1 HP!')
            # Archers apply a short bleeding effect on periodic shots; healer can cleanse it.
            if p.hp and actual and enemy.name.startswith('Arqueiro') and t%4==0:
                p.effects['bleed'] = max(p.effects.get('bleed',0), t+1)
        # Effects tick even on the last turn of a wave; no free reset between waves.
        for key, ratio, label in (('poison', .03, 'veneno'), ('bleed', .025, 'sangramento')):
            if p.hp and p.effects.get(key,0)>=t:
                amount=min(p.hp,self.potions.dot_mitigation(p,max(1,round(p.maximum*ratio)),t))
                p.hp-=amount; self.log.append(f'{amount} de dano por {label}')
                if not p.hp and p.role=='Tank' and p.rarity>=4 and not p.saved:
                    p.hp=1; p.saved=True; self.log.append('Você sobreviveu com 1 HP!')
        self.potions.end_turn(p,t,self.log)
        if p.effects.get('shield',0)<=t:
            p.shield=0
        self.turn += 1
        if not p.hp:
            p.defeated=True
            self.finish('defeat')
        elif not self.alive and self.wave==3:
            self.finish('victory')
        elif t>=MAX_TURNS:
            self.finish('limit')
        elif not self.alive:
            self.wave+=1
            self.spawn()
            self.log.append(f'Onda {self.wave}/3 iniciada!')

    @property
    def rewards(self):
        # Lower than boss rewards at similar progression; no item grants.
        return 15 + (self.level-1)//2, 30 + (self.level-1)*2

    def grant_rewards(self, db, uid):
        if self.result!='victory' or self.rewarded:
            return None
        coins, xp = self.rewards
        xp=self.potions.xp(self.player,xp)
        # No awaits inside the transaction or before marking as paid.
        with db:
            if db.execute('UPDATE rpg_profiles SET coins=coins+? WHERE user=?',(coins,str(uid))).rowcount!=1:
                raise ValueError('Perfil inexistente')
            old,new=grant_xp(db,uid,xp)
        self.rewarded=True
        return coins,xp,old,new

import os
import asyncio
import time
import logging
import random
from ultimates import get_ultimate
import discord
import gear
from progression import fighter_stats, level_of
from combat import Fighter,SKILLS
from camp_combat import CampBattle
from potion_ui import open_menu
from consumables import setup as setup_consumables

SKILL_DESCRIPTIONS = {'basic': 'Causa 100% do ATQ. Sem recarga.', 'defend': 'Reduz o dano recebido em 50% neste turno.', 'taunt': 'Força o inimigo a atacar você por 2 turnos. Recarga: 3.', 'guard': 'Reduz o dano recebido pela equipe em 40% neste turno. Recarga: 3.', 'fort': 'Reduz seu dano recebido em 70% por 2 turnos. Recarga: 4.', 'smash': 'Causa 500% do ATQ. Bloqueia habilidades por 2 turnos. Recarga: 5.', 'precise': 'Causa 180% do ATQ. Recarga: 1 turno.', 'expose': 'Causa 120% do ATQ e aumenta dano recebido pelo inimigo em 15% por 2 turnos. Recarga: 4.', 'focus': 'Eleva a chance de crítico de 10% para 40% por 2 turnos. Recarga: 4.', 'execute': 'Causa 300% do ATQ, ou 450% se o inimigo tiver até 20% de HP. Recarga: 5.', 'heal': 'Cura o aliado selecionado em 200% da potência de cura. Recarga: 1.', 'group': 'Cura todos os aliados vivos em 100% da potência de cura. Recarga: 3.', 'cleanse': 'Remove veneno e sangramento dos aliados vivos e cura 1/3 da potência de cura. Recarga: 4.', 'shield': 'Escudo coletivo de 150% da potência de cura por 2 turnos. Recarga: 5.'}

CAMPS = (
    ('mistveil_village', 'Vilarejo da Névoa'),
    ('frostbound_fortress', 'Fortaleza Congelada'),
    ('underground_hideout', 'Esconderijo Subterrâneo'),
    ('watermill_settlement', 'Vilarejo dos Moinhos'),
    ('moonlit_outpost', 'Posto Avançado Lunar'),
)

def choose_camp(previous=None):
    return random.choice([camp for camp in CAMPS if camp[0] != previous])

def camp_image(key):
    return os.getenv('RPG_ASSET_BASE', 'https://raw.githubusercontent.com/jaomenegat/Bot-da-Cor/main/assets').rstrip('/') + '/camps/' + key + '.webp'

# Solo combat uses two public selectors. Group DMs are unchanged.
CAMP_DESCRIPTIONS = dict(SKILL_DESCRIPTIONS, taunt='Reduz seu dano recebido em 30% por 2 turnos. Recarga: 3.', heal='Cura você em 200% da potência de cura. Recarga: 1.', group='Cura você em 100% da potência de cura. Recarga: 3.')
TURN_SECONDS = 30
logger = logging.getLogger(__name__)


def install(bot,db,ensure,panel,footer):
    setup_consumables(db)
    active={}
    last_camp={}
    from coop import install as install_coop, room_active, training_active
    group_members=install_coop(bot,db,ensure,panel,SKILL_DESCRIPTIONS,active)

    @bot.command(name='treino')
    async def treino(ctx):
        if not await ensure(ctx): return
        uid=str(ctx.author.id)
        if room_active(group_members.get(ctx.author.id)): return await ctx.send('Você já está em um grupo.')
        if training_active(active,uid): return await ctx.send('Você já tem um acampamento ativo. Use o painel para continuar ou encerrar.')
        slots=gear.loadout(db,uid); primary=gear.info(db,uid,slots[1]) if 1 in slots else None
        if not primary: return await ctx.send('Equipe uma arma primária com #equipamentos.')
        data=[gear.info(db,uid,k) for k in slots.values()]; role=primary[1]
        a=sum(x[2] for x in data if x); d=sum(x[3] for x in data if x)
        level=level_of(db,uid)
        hp,atk,df,cure=fighter_stats(role,a,d,level)
        player=Fighter('Você',role,atk,df,hp,cure)
        player.rarity=primary[4]; player.weapon=primary[0]
        camp_key,camp_name=choose_camp(last_camp.get(uid))
        battle=CampBattle(player,level)
        active[uid]=battle
        lock=asyncio.Lock()
        message=None; current_view=None; timer=None; deadline=0; deadline_wall=0
        reward_text=''; selected_action=None; selected_target=None

        def bar(hp,maximum,enemy=False):
            filled=min(10,max(0,(hp*10+maximum-1)//maximum))
            color='🟥' if enemy or hp*4<=maximum else '🟨' if hp*2<=maximum else '🟩'
            return color*filled+'⬛'*(10-filled)

        def release():
            if active.get(uid) is battle: active.pop(uid,None)
            if current_view: current_view.stop()
            if timer and timer is not asyncio.current_task(): timer.cancel()

        def valid(turn):
            return (active.get(uid) is battle and not battle.done and battle.turn==turn and time.monotonic()<deadline)

        async def refresh():
            nonlocal current_view
            try:
                if current_view: current_view.stop()
                current_view=render()
                await message.edit(view=current_view,allowed_mentions=discord.AllowedMentions.none())
                return True
            except discord.HTTPException:
                battle.finish('unavailable'); release(); return False
            except Exception:
                battle.finish('unavailable'); release()
                logger.exception('Falha no painel do acampamento; liberando jogador')
                return False

        def arm():
            nonlocal timer,deadline,deadline_wall
            if timer and timer is not asyncio.current_task(): timer.cancel()
            deadline=time.monotonic()+TURN_SECONDS
            deadline_wall=int(time.time())+TURN_SECONDS
            turn=battle.turn
            async def expire():
                try:
                    await asyncio.sleep(max(0,deadline-time.monotonic()))
                    async with lock:
                        if active.get(uid) is not battle or battle.done or battle.turn!=turn: return
                        # No automatic attack or defense: resolve the missed turn normally.
                        await advance(None)
                except Exception:
                    battle.finish('unavailable'); release()
                    logger.exception('Falha no temporizador do acampamento; liberando jogador')
            timer=asyncio.create_task(expire())
            battle._expiry_task=timer

        async def advance(action,target=None):
            nonlocal reward_text,selected_action,selected_target
            selected_action=selected_target=None
            try:
                battle.resolve(action,target)
            except Exception:
                battle.finish('unavailable'); release()
                logger.exception('Falha no turno do acampamento; liberando jogador')
                await refresh()
                return
            if battle.done:
                if battle.result=='victory':
                    try:
                        result=battle.grant_rewards(db,uid)
                        if result:
                            coins,xp,old,new=result
                            xp_text=f'+{xp} XP' if old<70 else 'Nível máximo'
                            reward_text=f'+{coins} moedas · {xp_text}'+(f'\nNível {old} → {new}' if new>old else '')+'\nNenhum equipamento.'
                    except Exception:
                        logger.exception('Falha na recompensa do acampamento')
                        reward_text='Falha ao entregar recompensas; transação revertida.'
                release()
            else:
                arm()
            await refresh()

        def render():
            v,c=panel(camp_name); v.timeout=None if not battle.done else 1
            c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(camp_image(camp_key))))
            def add(text): c.add_item(discord.ui.TextDisplay(text))
            def sep(): c.add_item(discord.ui.Separator())
            status={'victory':'Vitória! Acampamento conquistado.', 'defeat':'Derrota.', 'timeout':'Tempo esgotado.', 'cancelled':'Acampamento encerrado.', 'limit':'Limite de turnos atingido.', 'unavailable':'Painel indisponível.'}
            if battle.done: add('**'+status.get(battle.result,'Encerrado')+'**')
            else: add(f'**Onda {battle.wave}/3 · Turno {battle.turn}**\n-# Escolha sua ação <t:{deadline_wall}:R>')
            sep(); add(f'### Inimigos · {len(battle.alive)}/{len(battle.enemies)} vivos')
            for enemy in battle.enemies:
                text=f'**{enemy.name}** · '+('Derrotado' if not enemy.hp else f'{enemy.hp}/{enemy.maximum} HP')+'\n'+bar(enemy.hp,enemy.maximum,True)
                if enemy.hp and enemy.exposed>=battle.turn: text+='\n-# Vulnerável'
                if enemy.hp and enemy.name.startswith('Capitão') and battle.turn%3==0 and not battle.done: text+='\n-# Próximo ataque: golpe pesado'
                debuffs=battle.potions.enemy_labels(enemy,battle.turn)
                if enemy.hp and debuffs: text+='\n-# '+' · '.join(debuffs)
                add(text)
            sep(); add('### Aventureiro')
            icon={'Tank':'🛡️','DPS':'⚔️','Healer':'💚'}[role]
            add(f'{icon} **Você** · {role}\n{bar(player.hp,player.maximum)} **{player.hp}/{player.maximum} HP**')
            labels={'bleed':'Sangramento','poison':'Veneno','fort':'Fortaleza','focus':'Concentração','recovery':'Recuperação','camp_taunt':'Provocação'}
            effects=[label for key,label in labels.items() if player.effects.get(key,0)>=battle.turn]
            if player.shield: effects.append(f'Escudo: {player.shield}')
            effects.extend(battle.potions.labels(player,battle.turn))
            if effects: add('-# '+' · '.join(effects))
            if battle.log:
                sep(); add('### Registro do último turno'); add('\n'.join(battle.log))
            if reward_text:
                sep(); add('### Recompensas'); add(reward_text)
            if not battle.done:
                sep()
                waiting=[f'{n}: {player.cooldown.get(k,0)-battle.turn}t' for k,n,_ in SKILLS[role] if player.cooldown.get(k,0)>battle.turn]
                if waiting: add('-# Recargas: '+' · '.join(waiting))
                ultimate=get_ultimate(player.weapon,player.rarity)
                if ultimate: add('-# Ultimate: '+('utilizada' if player.mythic_used else ultimate.name))
                options=battle.available(); turn=battle.turn
                select=discord.ui.Select(placeholder='Selecionar habilidade',options=[discord.SelectOption(label=n,value=k,default=k==selected_action,description=(ultimate.description+' · 1 uso' if k=='ultimate' and ultimate else CAMP_DESCRIPTIONS.get(k,''))[:100] or None) for k,n in options])
                targets=discord.ui.Select(placeholder='Selecionar inimigo',options=[discord.SelectOption(label=e.name,value=e.id,default=e.id==selected_target,description=f'{e.hp}/{e.maximum} HP') for e in battle.alive])
                if selected_action and battle.needs_target(selected_action):
                    add('-# Habilidade selecionada. Escolha um inimigo para atacar.')
                elif selected_target:
                    add('-# Alvo selecionado. Escolha uma habilidade.')
                async def choose(i,kind):
                    nonlocal selected_action,selected_target
                    if i.user.id!=ctx.author.id: return await i.response.send_message('Este acampamento não é seu.',ephemeral=True)
                    async with lock:
                        if not valid(turn): return await i.response.send_message('Turno expirado.',ephemeral=True)
                        values=(i.data or {}).get('values',[])
                        value=values[0] if len(values)==1 else None
                        if kind=='skill':
                            if value not in dict(battle.available()): return await i.response.send_message('Habilidade indisponível.',ephemeral=True)
                            selected_action=value
                        else:
                            if value not in {e.id for e in battle.alive}: return await i.response.send_message('Inimigo indisponível.',ephemeral=True)
                            selected_target=value
                        await i.response.defer()
                        if selected_action and (not battle.needs_target(selected_action) or selected_target):
                            await advance(selected_action,selected_target if battle.needs_target(selected_action) else None)
                        else:
                            await refresh()
                async def choose_skill(i): await choose(i,'skill')
                async def choose_target(i): await choose(i,'target')
                select.callback=choose_skill; c.add_item(discord.ui.ActionRow(select))
                targets.callback=choose_target; c.add_item(discord.ui.ActionRow(targets))
                stop=discord.ui.Button(label='Encerrar acampamento',style=discord.ButtonStyle.danger)
                async def end(i):
                    if i.user.id!=ctx.author.id: return await i.response.send_message('Este acampamento não é seu.',ephemeral=True)
                    async with lock:
                        if active.get(uid) is not battle or battle.done: return await i.response.send_message('Acampamento expirado.',ephemeral=True)
                        await i.response.defer(); battle.finish('cancelled'); release(); await refresh()
                stop.callback=end; c.add_item(discord.ui.ActionRow(stop))
                # Target selection is reused for debuffs; no extra private enemy selector.
                consumable=discord.ui.Button(label='Consumíveis',style=discord.ButtonStyle.secondary,disabled=not battle.potions.ready(player,turn))
                async def use_item(i):
                    await open_menu(i,db=db,uid=uid,player=player,effects=battle.potions,turn=turn,valid=lambda:valid(turn),lock=lock,target=lambda:next((e for e in battle.alive if e.id==selected_target),None),refresh=refresh,timeout=max(.1,deadline-time.monotonic()),ephemeral=True)
                consumable.callback=use_item; c.add_item(discord.ui.ActionRow(consumable))
            footer(c); return v
        try:
            # Keep the first deadline accurate even if the initial send is slow.
            deadline_wall=int(time.time())+TURN_SECONDS
            current_view=render()
            message=await ctx.send(view=current_view,allowed_mentions=discord.AllowedMentions.none())
            last_camp[uid]=camp_key
            arm()
        except Exception:
            release(); raise

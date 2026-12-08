import asyncio, os, random, sqlite3, csv, io, logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import discord
from discord.ext import tasks, commands
from dotenv import load_dotenv
load_dotenv()
logging.basicConfig(level=logging.INFO)
GUILD_ID=int(os.getenv('GUILD_ID','1441255766819471392'))
ROLE_ID=int(os.getenv('ROLE_ID','1578239118276558858'))
GUILD=discord.Object(id=GUILD_ID)
TOKEN=os.environ['DISCORD_TOKEN']
db=sqlite3.connect('gvg.sqlite'); db.row_factory=sqlite3.Row
db.executescript('''CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT); CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,week TEXT UNIQUE,sat TEXT,sun TEXT,channel TEXT,message TEXT,closed INTEGER DEFAULT 0); CREATE TABLE IF NOT EXISTS signups(event INTEGER,user TEXT,sat INTEGER,sun INTEGER,PRIMARY KEY(event,user));''')
if 'layout' not in {r[1] for r in db.execute('PRAGMA table_info(events)')}:
    with db: db.execute('ALTER TABLE events ADD COLUMN layout INTEGER DEFAULT 1')
def get(k,default=None):
    r=db.execute('SELECT v FROM config WHERE k=?',(k,)).fetchone(); return r[0] if r else default
def put(k,v):
    with db: db.execute('INSERT OR REPLACE INTO config VALUES(?,?)',(k,str(v)))
def event(id=None):
    return db.execute('SELECT * FROM events WHERE id=?',(id,)).fetchone() if id is not None else db.execute('SELECT * FROM events ORDER BY id DESC LIMIT 1').fetchone()
def current_event():
    return db.execute('SELECT * FROM events WHERE week=?',(dates()[0],)).fetchone()
def users(id): return db.execute('SELECT * FROM signups WHERE event=? ORDER BY user',(id,)).fetchall()
def dates():
    t=datetime.fromisoformat(week_now()).date(); return t.isoformat(),(t+timedelta(days=5)).isoformat(),(t+timedelta(days=6)).isoformat()
def fmt(s): return s[8:10]+'/'+s[5:7]
intents=discord.Intents.default(); intents.message_content=True
@tasks.loop(seconds=90)
async def rainbow():
    try:
        guild=gvg.get_guild(GUILD_ID); role=guild.get_role(ROLE_ID) if guild else None
        if role is None: raise RuntimeError('Cargo não encontrado')
        value=random.randint(0,0xffffff); await role.edit(colour=discord.Colour(value)); print(f'Color updated: #{value:06x}')
    except Exception: logging.exception('Erro no rainbow')
lock=asyncio.Lock()
def embed(e):
    u=users(e['id']); a=sum(x['sat'] for x in u); b=sum(x['sun'] for x in u)
    em=discord.Embed(title='⚔ GUERRA DE GUILDAS | GvG',description='Selecione os dias em que você estará disponível para a guerra desta semana.',colour=int(get('cor','#bd303b').lstrip('#'),16))
    em.add_field(name='SÁBADO — '+fmt(e['sat']),value=f'21:30\n**{a} inscritos**'); em.add_field(name='DOMINGO — '+fmt(e['sun']),value=f'21:30\n**{b} inscritos**'); em.add_field(name='🔒 Inscrições encerradas' if e['closed'] else '🟢 Inscrições abertas',value='Os times serão organizados pelo comando no dia da guerra.',inline=False); em.set_footer(text=f"Guild Manager • Evento #{e['id']}")
    if get('banner'): em.set_image(url=get('banner'))
    return em
class Signup(discord.ui.View):
    def __init__(self,e):
        super().__init__(timeout=None); self.eid=e['id']; u=users(self.eid)
        for action,label,style in [('sat',f"Sábado · {sum(x['sat'] for x in u)}",discord.ButtonStyle.success),('sun',f"Domingo · {sum(x['sun'] for x in u)}",discord.ButtonStyle.primary),('both','Ambos os dias',discord.ButtonStyle.secondary),('cancel','Cancelar inscrição',discord.ButtonStyle.danger)]:
            button=discord.ui.Button(label=label,style=style,custom_id=f'gvg:{self.eid}:{action}',disabled=bool(e['closed']))
            async def callback(i,action=action): await self.handle(i,action)
            button.callback=callback; self.add_item(button)
    async def handle(self,i,action):
        await i.response.defer(ephemeral=True,thinking=True)
        async with lock:
            e=event(self.eid)
            if i.guild_id!=GUILD_ID or not e or e['week']!=dates()[0] or e['closed'] or str(i.message.id)!=e['message']: return await i.followup.send('Inscrição indisponível.',ephemeral=True)
            uid=str(i.user.id); old=db.execute('SELECT sat,sun FROM signups WHERE event=? AND user=?',(self.eid,uid)).fetchone(); a,b=old if old else (0,0)
            if action=='sat': a=1-a
            elif action=='sun': b=1-b
            elif action=='both': a=b=1
            else: a=b=0
            with db:
                if a or b: db.execute('INSERT OR REPLACE INTO signups VALUES(?,?,?,?)',(self.eid,uid,a,b))
                else: db.execute('DELETE FROM signups WHERE event=? AND user=?',(self.eid,uid))
            await i.followup.send('Você está inscrito para '+('sábado e domingo' if a and b else 'sábado' if a else 'domingo')+'.' if a or b else 'Inscrição cancelada.',ephemeral=True)
            await refresh(e)
class SignupV2(discord.ui.LayoutView):
    def __init__(self,e):
        super().__init__(timeout=None); self.eid=e['id']; u=users(self.eid)
        a=sum(x['sat'] for x in u); b=sum(x['sun'] for x in u)
        c=discord.ui.Container(accent_colour=int(get('cor','#bd303b').lstrip('#'),16))
        role=get('role')
        if role: c.add_item(discord.ui.TextDisplay(f'<@&{role}>'))
        if get('banner'): c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(get('banner'))))
        c.add_item(discord.ui.TextDisplay('## ⚔ GUERRA DE GUILDAS | GvG\nSelecione os dias em que você estará disponível para a guerra desta semana.'))
        c.add_item(discord.ui.Separator())
        c.add_item(discord.ui.TextDisplay(f"**SÁBADO — {fmt(e['sat'])}** · 21:30\n**{a} inscritos**\n\n**DOMINGO — {fmt(e['sun'])}** · 21:30\n**{b} inscritos**"))
        c.add_item(discord.ui.Separator())
        c.add_item(discord.ui.TextDisplay(('🔒 **Inscrições encerradas**' if e['closed'] else '🟢 **Inscrições abertas**')+'\nOs times serão organizados pelo comando no dia da guerra.'))
        for entries in [[('sat',f'Sábado · {a}',discord.ButtonStyle.success),('sun',f'Domingo · {b}',discord.ButtonStyle.primary)],[('both','Ambos os dias',discord.ButtonStyle.secondary),('cancel','Cancelar inscrição',discord.ButtonStyle.danger)]]:
            row=discord.ui.ActionRow()
            for action,label,style in entries:
                button=discord.ui.Button(label=label,style=style,custom_id=f'gvg:{self.eid}:{action}',disabled=bool(e['closed']))
                async def callback(i,action=action): await self.handle(i,action)
                button.callback=callback; row.add_item(button)
            c.add_item(row)
        c.add_item(discord.ui.TextDisplay(f"-# Guild Manager • Evento #{self.eid}"))
        self.add_item(c)
    handle=Signup.handle

def signup_view(e): return SignupV2(e) if e['layout']==2 else Signup(e)

class GVG(commands.Bot):
    async def setup_hook(self):
        for e in db.execute('SELECT * FROM events WHERE message IS NOT NULL'):
            try:
                self.add_view(signup_view(e),message_id=int(e['message']))
            except Exception:
                logging.exception('Falha ao restaurar evento %s', e['id'])
        schedule.start(); heartbeat.start()
        await start_events()
gvg=GVG(command_prefix="#", intents=intents, help_command=None, case_insensitive=True)
@gvg.event
async def on_ready():
    print(f'Bot GvG v1.1: {gvg.user}', flush=True)
    if get('rainbow','1')=='1' and not rainbow.is_running(): rainbow.start()
@gvg.event
async def on_message(message):
    if message.author.bot or not message.guild or message.guild.id!=GUILD_ID: return
    cmd=message.content.strip().lower()
    if cmd not in ('#rainbow','#unrainbow'):
        await gvg.process_commands(message)
        return
    if not message.author.guild_permissions.manage_roles: return
    if cmd=='#rainbow':
        put('rainbow',1)
        if rainbow.is_running(): await message.channel.send('Ja ta funcionando zé.')
        else: rainbow.start(); await message.channel.send('🌈 jarvis ativar.')
    else:
        put('rainbow',0)
        if rainbow.is_running(): rainbow.cancel(); await message.channel.send('🌈 paro.')
        else: await message.channel.send('nem ta ativo ainda zé.')

async def refresh(e):
    if not e['message']: return
    c=gvg.get_channel(int(e['channel'])) or await gvg.fetch_channel(int(e['channel'])); m=c.get_partial_message(int(e['message'])); e=event(e['id']); 
    if e['layout']==2: await m.edit(view=SignupV2(e),allowed_mentions=discord.AllowedMentions.none())
    else: await m.edit(embed=embed(e),view=Signup(e),allowed_mentions=discord.AllowedMentions.none())
async def publish(manual=False):
    async with lock:
        week,sat,sun=dates(); settle(db,week); channel=get('channel')
        if not manual and get('gvg_skip_week')==week: return 'Publicação automática suspensa nesta semana.'
        if not channel: return 'Configure o canal primeiro com #gvg configurar.'
        e=db.execute('SELECT * FROM events WHERE week=?',(week,)).fetchone()
        if e and e['message'] and (not manual or e['layout']==2): return 'A inscrição desta semana já foi publicada.'
        if not e:
            with db: db.execute('UPDATE events SET closed=1 WHERE week<>?',(week,))
            with db: db.execute('INSERT INTO events(id,week,sat,sun,channel) VALUES(?,?,?,?,?)',(max(int(get('gvg_last_id','0')),db.execute('SELECT COALESCE(MAX(id),0) FROM events').fetchone()[0])+1,week,sat,sun,channel))
            e=db.execute('SELECT * FROM events WHERE week=?',(week,)).fetchone()
        c=await gvg.fetch_channel(int(channel)); role=get('role')
        m=await c.send(view=SignupV2(e),allowed_mentions=discord.AllowedMentions(everyone=False,users=False,roles=[discord.Object(id=int(role))] if role else False))
        with db: db.execute('UPDATE events SET message=?,channel=?,layout=2 WHERE id=?',(str(m.id),str(channel),e['id']))
        return 'Inscrição publicada!'
@tasks.loop(seconds=30)
async def schedule():
    await gvg.wait_until_ready()
    try:
        await publish()
    except Exception: logging.exception('Agendamento')
@tasks.loop(hours=1)
async def heartbeat():
    await gvg.wait_until_ready()
    try: await gvg.fetch_user(gvg.user.id); print('Discord API OK')
    except Exception: logging.exception('Heartbeat')
def gvg_allowed():
    async def predicate(ctx):
        if not ctx.guild or ctx.guild.id!=GUILD_ID: return False
        ids=get('gvg_admin_roles')
        return any(str(r.id) in ids.split(',') for r in ctx.author.roles) if ids else any(r.name=='Comandante' for r in ctx.author.roles)
    return commands.check(predicate)

@gvg.group(name='gvg', invoke_without_command=True)
@gvg_allowed()
async def group(ctx):
    await ctx.send('**Comandos GvG**\n`#gvg configurar #canal @cargo [banner] [cor]`\n`#gvg publicar` · `#gvg inscritos [evento]` · `#gvg painel`\n`#gvg limpar` · `#gvg encerrar` · `#gvg reabrir` · `#gvg exportar [evento]` · `#gvg historico` · `#gvg permissoes @Cargo`')

@group.command()
@gvg_allowed()
async def configurar(ctx, canal: discord.TextChannel, cargo: discord.Role, banner: str=None, cor: str=None):
    import re
    if banner and re.fullmatch(r'#[0-9a-fA-F]{6}',banner) and cor is None: cor,banner=banner,None
    if banner and not re.fullmatch(r'https://\S+',banner): return await ctx.send('URL HTTPS inválida.')
    if cor and not re.fullmatch(r'#[0-9a-fA-F]{6}',cor): return await ctx.send('Cor inválida.')
    put('channel',canal.id); put('role',cargo.id)
    if banner: put('banner',banner)
    if cor: put('cor',cor)
    await ctx.send('Configuração salva.')
@group.command()
@gvg_allowed()
async def permissoes(ctx, *cargos: discord.Role):
    if not cargos: return await ctx.send('Uso: #gvg permissoes @Cargo [@OutroCargo]')
    if any(r.is_default() or r.managed for r in cargos): return await ctx.send('Cargo inválido.')
    if not any(r in ctx.author.roles for r in cargos): return await ctx.send('Mantenha pelo menos um cargo seu para evitar perder acesso.')
    put('gvg_admin_roles',','.join(str(r.id) for r in cargos))
    await ctx.send('Permissões GvG atualizadas.')
@group.command()
@gvg_allowed()
async def publicar(ctx): await ctx.send(await publish(manual=True))
def csvfile(e):
    s=io.StringIO(); w=csv.writer(s); w.writerow(['Discord ID','Sabado','Domingo']); w.writerows((u['user'],'Sim' if u['sat'] else 'Nao','Sim' if u['sun'] else 'Nao') for u in users(e['id'])); return discord.File(io.BytesIO(s.getvalue().encode('utf-8-sig')),filename=f"gvg-{e['week']}.csv")
@group.command()
@gvg_allowed()
async def inscritos(ctx, evento:int=None):
    e=event(evento) if evento is not None else current_event()
    if not e: return await ctx.send('Nenhum evento encontrado.')
    u=users(e['id']); msg='\n\n'.join('**'+label+' — '+str(sum(bool(x[k]) for x in u))+' inscritos**\n'+('\n'.join(f"<@{x['user']}>" for x in u if x[k]) or 'Nenhum inscrito') for k,label in [('sat','Sábado'),('sun','Domingo')]); await ctx.send(msg,allowed_mentions=discord.AllowedMentions.none()) if len(msg)<1900 else await ctx.send(f"Sábado — {sum(bool(x['sat']) for x in u)} inscritos | Domingo — {sum(bool(x['sun']) for x in u)} inscritos",file=csvfile(e))
@group.command()
@gvg_allowed()
async def exportar(ctx, evento:int=None):
    e=event(evento) if evento is not None else current_event()
    if not e: return await ctx.send('Nenhum evento encontrado.')
    await ctx.send(file=csvfile(e))
@group.command()
@gvg_allowed()
async def painel(ctx):
    e=current_event()
    if not e: return await ctx.send('Nenhum evento encontrado.')
    await ctx.send(embed=embed(e))
async def state(ctx,closed):
    async with lock:
        e=current_event()
        if not e: return await ctx.send('Nenhum evento encontrado.')
        with db: db.execute('UPDATE events SET closed=? WHERE id=?',(closed,e['id']))
        await refresh(e)
    await ctx.send('Estado atualizado.')
@group.command()
@gvg_allowed()
async def encerrar(ctx): await state(ctx,1)
@group.command()
@gvg_allowed()
async def reabrir(ctx): await state(ctx,0)
@group.command()
@gvg_allowed()
async def historico(ctx):
    rows=db.execute('SELECT * FROM events ORDER BY id DESC LIMIT 15'); await ctx.send('\n'.join(f"#{e['id']} • {fmt(e['sat'])} e {fmt(e['sun'])} • {len(users(e['id']))} jogadores" for e in rows) or 'Sem histórico.')
def clear_event(e):
    with db:
        db.execute('INSERT OR REPLACE INTO config VALUES(?,?)',('gvg_skip_week',e['week']))
        db.execute('INSERT OR REPLACE INTO config VALUES(?,?)',('gvg_last_id',str(max(e['id'],int(get('gvg_last_id','0'))))))
        db.execute('DELETE FROM signups WHERE event=?',(e['id'],))
        db.execute('DELETE FROM events WHERE id=?',(e['id'],))

class ClearView(discord.ui.View):
    def __init__(self,ctx,e):
        super().__init__(timeout=60); self.owner=ctx.author.id; self.eid=e['id']; self.message=None
    async def interaction_check(self,i):
        ids=get('gvg_admin_roles')
        allowed=i.guild_id==GUILD_ID and i.user.id==self.owner and any((str(r.id) in ids.split(',') if ids else r.name=='Comandante') for r in i.user.roles)
        if not allowed: await i.response.send_message('Sem permissão.',ephemeral=True)
        return allowed
    async def on_timeout(self):
        if self.message:
            try: await self.message.edit(content='Confirmação expirada.',view=None)
            except discord.HTTPException: pass
    @discord.ui.button(label='Confirmar exclusão',style=discord.ButtonStyle.danger)
    async def confirm(self,i,button):
        await i.response.defer()
        async with lock:
            e=current_event()
            if not e or e['id']!=self.eid:
                await i.edit_original_response(content='Evento não está mais disponível.',view=None); self.stop(); return
            warning=''
            if e['message']:
                try:
                    c=await gvg.fetch_channel(int(e['channel'])); await c.get_partial_message(int(e['message'])).delete()
                except discord.NotFound: pass
                except discord.HTTPException: warning=' Não consegui excluir a mensagem antiga; remova-a manualmente.'
            clear_event(e)
        await i.edit_original_response(content='Guerra da semana limpa. Use #gvg publicar para recriar.'+warning,view=None); self.stop()
    @discord.ui.button(label='Cancelar',style=discord.ButtonStyle.secondary)
    async def cancel(self,i,button):
        await i.response.edit_message(content='Limpeza cancelada.',view=None); self.stop()

@group.command()
@gvg_allowed()
async def limpar(ctx):
    e=current_event()
    if not e: return await ctx.send('Nenhuma guerra cadastrada nesta semana.')
    v=ClearView(ctx,e)
    v.message=await ctx.send(f"**Limpar guerra da semana?**\n{fmt(e['sat'])} e {fmt(e['sun'])} • {len(users(e['id']))} inscritos. Todas as inscrições desta semana serão excluídas permanentemente.",view=v)

from guild_events import install_events
start_events=install_events(gvg,db,GUILD_ID)

from rpg import install_rpg
install_rpg(gvg,db)
from economy import setup, settle, week_now
setup(db,dates()[0])

@gvg.command()
async def ping(ctx): await ctx.send(f'Online! Latência: {gvg.latency*1000:.0f} ms')
@gvg.event
async def on_command_error(ctx,error):
    if isinstance(error,commands.CommandNotFound): return
    if isinstance(error,commands.CheckFailure): return await ctx.send('Sem permissão.')
    if isinstance(error,commands.UserInputError): return await ctx.send(f'Argumentos inválidos. Uso: #{ctx.command.qualified_name} {ctx.command.signature}')
    logging.error('Comando: %s',error); await ctx.send('Erro. Confira o console.')
async def main():
    async with gvg: await gvg.start(TOKEN)
if __name__=='__main__':
    try:
        asyncio.run(main())
    except Exception:
        logging.exception('Falha fatal na inicialização')
        raise

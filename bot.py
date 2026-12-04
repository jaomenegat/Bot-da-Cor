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
def get(k,default=None):
    r=db.execute('SELECT v FROM config WHERE k=?',(k,)).fetchone(); return r[0] if r else default
def put(k,v):
    with db: db.execute('INSERT OR REPLACE INTO config VALUES(?,?)',(k,str(v)))
def event(id=None):
    return db.execute('SELECT * FROM events WHERE id=?',(id,)).fetchone() if id is not None else db.execute('SELECT * FROM events ORDER BY id DESC LIMIT 1').fetchone()
def users(id): return db.execute('SELECT * FROM signups WHERE event=? ORDER BY user',(id,)).fetchall()
def dates():
    d=datetime.now(ZoneInfo('America/Sao_Paulo')).date(); t=d-timedelta(days=(d.weekday()-1)%7); return t.isoformat(),(t+timedelta(days=4)).isoformat(),(t+timedelta(days=5)).isoformat()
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
        await i.response.defer(ephemeral=True)
        async with lock:
            e=event(self.eid)
            if i.guild_id!=GUILD_ID or not e or e['closed'] or str(i.message.id)!=e['message']: return await i.followup.send('Inscrição indisponível.',ephemeral=True)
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
class GVG(commands.Bot):
    async def setup_hook(self):
        for e in db.execute('SELECT * FROM events WHERE message IS NOT NULL'):
            self.add_view(Signup(e),message_id=int(e['message']))
        self.tree.clear_commands(guild=GUILD)
        await self.tree.sync(guild=GUILD)
        schedule.start(); heartbeat.start()
gvg=GVG(command_prefix="#", intents=intents, help_command=None, case_insensitive=True)
@gvg.event
async def on_ready():
    print(f'Bot GvG: {gvg.user}')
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
    c=await gvg.fetch_channel(int(e['channel'])); m=await c.fetch_message(int(e['message'])); e=event(e['id']); await m.edit(embed=embed(e),view=Signup(e))
async def publish():
    async with lock:
        week,sat,sun=dates(); channel=get('channel')

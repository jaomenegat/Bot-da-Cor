import discord
import random
import asyncio
import os
from discord.http import Route

TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = 1441255766819471392
ROLE_ID = 1578239118276558858
INTERVAL = 90
PREFIX = "#"

def random_hex():
    return random.randint(0, 0xFFFFFF)

async def cycle_color(bot):
    while True:
        primary = random_hex()
        route = Route(
            "PATCH",
            "/guilds/{guild_id}/roles/{role_id}",
            guild_id=GUILD_ID,
            role_id=ROLE_ID
        )
        await bot.http.request(
            route,
            json={"color": primary}
        )
        p = f"#{primary:06x}"
        print(f"Color updated: {p}")
        await asyncio.sleep(INTERVAL)

intents = discord.Intents.default()
intents.message_content = True
bot = discord.Client(intents=intents)

task = None

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")

@bot.event
async def on_message(message):
    global task
    if message.author.bot:
        return
    if not message.content.startswith(PREFIX):
        return
    cmd = message.content[len(PREFIX):].strip().lower()
    if cmd == "rainbow":
        if task is None or task.done():
            task = asyncio.create_task(cycle_color(bot))
            await message.channel.send("🌈 jarvis ativar.")
        else:
            await message.channel.send("Ja ta funcionando zé.")
    elif cmd == "unrainbow":
        if task is not None and not task.done():
            task.cancel()
            task = None
            await message.channel.send("🌈 paro.")
        else:
            await message.channel.send("nem ta ativo ainda zé.")

bot.run(TOKEN)   

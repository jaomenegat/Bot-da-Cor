"""Persistent, bounded commercial notification queue."""
import logging

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS rpg_notifications(id INTEGER PRIMARY KEY, user TEXT NOT NULL, body TEXT NOT NULL)')

def enqueue(db,user,body):
    db.execute('INSERT INTO rpg_notifications(user,body) VALUES(?,?)',(user,body))

async def deliver(bot,db):
    import discord
    for row in db.execute('SELECT * FROM rpg_notifications ORDER BY id LIMIT 10').fetchall():
        try:
            user=bot.get_user(int(row['user'])) or await bot.fetch_user(int(row['user']))
            await user.send(row['body'],allowed_mentions=discord.AllowedMentions.none())
        except (discord.Forbidden,discord.NotFound):
            pass
        except discord.HTTPException:
            logging.getLogger(__name__).warning('Notificação comercial temporariamente indisponível')
            break
        with db:
            db.execute('DELETE FROM rpg_notifications WHERE id=?',(row['id'],))

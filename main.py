import logging
from dotenv import load_dotenv
import os
import datetime
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands, tasks

from scoring import player_scoring
from groceries import add_groceries, remove_groceries
from loss_alert import check_loss_streak
from reminders import (
    weekly_period_reminder,
    daily_habits_reminder,
    monthly_rent_reminder as send_monthly_rent_reminder,
)


load_dotenv()

token = os.getenv('DISCORD_API_KEY')

handler = logging.FileHandler(filename='discord.log', encoding='utf-8', mode="w")
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='!', intents=intents)

@bot.event
async def on_ready():
    print(f"We are ready to go in, {bot.user.name}")

    if not reminders.is_running():
        reminders.start()

    if not loss_alert.is_running():
        loss_alert.start()

@bot.event
async def on_member_join(member):
    await member.send(f"Welcome to the server {member.name}")

@bot.event
async def on_message(message):
    if message.author == bot.user: 
        return

    await bot.process_commands(message)

@bot.command()
async def ping(ctx):
    await ctx.send("pong")  

@bot.command()
async def scoring(ctx, game: str): 
    await player_scoring(ctx, game.capitalize(), bot)

@bot.command()
async def add(ctx):
    await add_groceries(ctx, bot)

@bot.command()
async def remove(ctx): 
    await remove_groceries(ctx, bot)

REMINDER_TIME = datetime.time(hour=9, tzinfo=ZoneInfo("America/Los_Angeles"))

@tasks.loop(time=REMINDER_TIME)
async def reminders():
    await daily_habits_reminder(bot)
    await weekly_period_reminder(bot)
    await send_monthly_rent_reminder(bot)

@tasks.loop(minutes=30)
async def loss_alert():
    await check_loss_streak(bot)


bot.run(token, log_handler=handler, log_level=logging.DEBUG)
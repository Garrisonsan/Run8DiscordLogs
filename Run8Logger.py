#! python3

"""
Tail implementation from https://pypi.org/project/pygtail/ (license is the cancerous GPLv2, included as a separate file)
Discord.py library from https://github.com/Rapptz/discord.py
Basis for Discord communication from https://github.com/Rapptz/discord.py/blob/v2.1.1/examples/background_task_asyncio.py

License for discord.py and background_task_asyncio.py is as follows:
The MIT License (MIT)

Copyright (c) 2015-present Rapptz

Permission is hereby granted, free of charge, to any person obtaining a
copy of this software and associated documentation files (the "Software"),
to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense,
and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
"""

import argparse
import asyncio
from collections import deque
from dataclasses import dataclass
import logging
import re
import time
import datetime
import discord
import os
import sys
from pygtail import Pygtail
from discord.ext import commands, tasks


def LogFilter(line):
    # Join
    if ("has joined the session" in line):
        return ":green_circle: " + line

    # Join 2
    if ("PW:" in line):
        return ":passport_control: " + line

    # Leave
    elif ("has exited the session" in line):
        return ":yellow_circle: " + line

    # Player attempt spawn train
    elif ("has attempted to spawn a train into the world" in line):
        return ":new: :bust_in_silhouette: :steam_locomotive: " + line

    # Player delete train
    elif ("has just deleted a train" in line):
        return ":put_litter_in_its_place: :steam_locomotive: " + line

    # DTMF
    elif ("used DTMF" in line):
        return ":hash: " + line

    # Player spawn AI train
    elif ("has spawned a random AI train" in line):
        return ":new: :desktop: :steam_locomotive: " + line

    # Place/remove MOW Object
    elif ("an MOW Flag or Object" in line):
        return ":stop_sign: " + line

    # Current Player List (logged by Run-8 every 10 minutes - uncomment if you want this posted to Discord)
    # elif ("Current Player List" in line):
    #    return ":white_check_mark: " + line

    # Current Player List 2 (same as above)
    # elif ("ClientID:" in line and not "PendingRespawnRequest" in line):
    #    return ":white_check_mark: " + line

    # Kick/Ban
    elif ("kicked and added to the Banned List" in line):
        return ":no_entry: " + line

    # Bad Password
    elif ("This guy tried to join with a Bad Password" in line):
        frags = line.split('Password: ')
        cr = '\n'   # Carriage return for strip call below
        ret_line = f'{frags[0]}Password: {frags[1]}Password: `{frags[2].strip(cr)}`'
        return f':lock: ' + ret_line

    # Loco Failure
    elif ("LocoFailure Message Sent" in line):
        return ":poo: :steam_locomotive: " + line

    # Otto Toggle
    elif ("AIDS Toggled by" in line):
        return ":man_technologist: " + line

    # Integri-tah Problem
    elif ("Train has an integrity problem" in line):
        return ":face_with_symbols_over_mouth: :steam_locomotive: " + line

    # Manual Switch
    elif ("Manual Switch" in line):
        return ":bust_in_silhouette: :beginner: " + line

    # CTC Switch
    elif ("CTC switch" in line or "CTC Switch" in line):
        return ":desktop: :beginner: " + line

    # Interlocking Error
    elif ("Interlocking Error" in line):
        return ":lock: :beginner: :bangbang: " + line

    # Corrupt Train Detected
    elif ("Corrupt train detected" in line or "In the vicinity of Tile" in line):
        return ":face_with_symbols_over_mouth: :steam_locomotive: " + line

    # Split Track Condition
    elif ("Possible Split" and "Track Condition" in line):
        return ":twisted_rightwards_arrows: :steam_locomotive: " + line

    # Client Takes Ownership of Train
    elif ("Client Requested Train" in line):
        return ":pilot: :steam_locomotive: " + line

    # Client Relinquishes Train
    elif ("Client Train Relinquished" in line):
        return ":person_walking: :steam_locomotive: " + line

    # Say
    elif ("INFO  - 0:" in line):
        return "\N{SPEECH BALLOON} " + line

    # No match found
    else:
        # return empty line
        return ''


WINDOW = 300
QUIET = 60
LIMIT = 100
LOG = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ +(\w+) +- (.*)')
HEADER = 'Corrupt train detected ... lead unit ='
SORT = 'Error sorting rail list.'
TILE = 'In the vicinity of Tile:'
DETAIL = re.compile(r'Unit count=(\d+) sortedCount=(\d+) couplings=(\d+) ControlRV=(\S+)')


@dataclass
class Incident:
    label: str
    last: float
    due: float
    repeats: int = 0
    total: int = 0


class Alerts:
    def __init__(self, log_filter, poll=10):
        self.quiet = max(QUIET, poll * 2)
        self.filter = log_filter
        self.queue = deque()
        self.active = {}
        self.pending = deque()

    def push(self, message, expires=None):
        if len(self.queue) >= LIMIT:
            # Prefer evicting repetitive alerts over ordinary session messages.
            index = next((i for i, (deadline, _) in enumerate(self.queue)
                          if deadline is not None), None)
            if index is None and expires is not None:
                return
            del self.queue[index or 0]
            logging.warning("Logbot queue full, dropped one notification")
        self.queue.append((expires, message))

    def pop(self, now):
        while self.queue:
            deadline, message = self.queue.popleft()
            if deadline is None or now < deadline:
                return message

    def record(self, label, message, stamp, now):
        if now - stamp >= WINDOW:
            return
        incident = self.active.get(label)
        if incident is None:
            if len(self.active) >= LIMIT:
                del self.active[min(self.active, key=lambda k: self.active[k].last)]
            self.active[label] = Incident(label, stamp, now + WINDOW)
            self.push(message, stamp + WINDOW)
        else:
            incident.last = max(stamp, incident.last)
            incident.repeats += 1
            incident.total += 1

    def flush(self, now, tile=''):
        stamp, timestamp, detail, _ = self.pending.popleft()
        match = DETAIL.search(detail)
        label = 'Corrupt train'
        if match:
            units, reachable, couplings, car = match.groups()
            label += f' {car}'
            detail = f'{units} units | {reachable} reachable | {couplings} couplings'
        elif detail:
            label += ' ' + detail
        if tile:
            label += f' at tile {tile}'
        self.record(label, f'🚂 {timestamp} | {label} | {detail}'.rstrip(' |'), stamp, now)

    def scan(self, lines, now):
        for line in lines:
            match = LOG.match(line)
            if not match:
                filtered = self.filter(line)
                if filtered:
                    self.push(filtered.strip())
                continue
            timestamp, level, body = match.groups()
            body = body.strip()
            try:
                stamp = datetime.datetime.fromisoformat(timestamp).timestamp()
            except ValueError:
                continue
            # Concurrent checks can emit header/header/detail/detail/tile/tile.
            while self.pending and abs(stamp - self.pending[0][0]) > 2:
                self.flush(now)
            if self.pending and body.startswith(TILE):
                self.flush(now, body[len(TILE):].strip())
                continue
            if body.startswith(SORT):
                header = next((p for p in self.pending if not p[2]), None)
                if header is not None:
                    header[2] = body
                    continue
            if body == HEADER or body.startswith(SORT):
                if len(self.pending) >= LIMIT:
                    self.flush(now)
                self.pending.append([stamp, timestamp, '' if body == HEADER else body, now])
                continue
            try:
                filtered = self.filter(line)
            except IndexError:
                logging.warning("Skipping malformed Run8 event")
                continue
            if not filtered:
                continue
            if level == 'ERROR' or 'Corrupt train detected' in body or body.startswith(TILE):
                self.record(body, filtered.strip(), stamp, now)
            else:
                self.push(filtered.strip())

        # Allow a partial diagnostic one more poll to receive its tile.
        while self.pending and now > self.pending[0][3]:
            self.flush(now)
        for key, item in list(self.active.items()):
            if now - item.last >= self.quiet:
                if item.total:
                    self.push(f'✅ {item.label} — no repeats for {self.quiet}s. '
                              f'{item.total} duplicates suppressed in total.', now + WINDOW)
                del self.active[key]
            elif now >= item.due:
                if item.repeats:
                    self.push(f'⚠️ {item.label} — {item.repeats} duplicates suppressed '
                              'since last alert.', now + WINDOW)
                item.repeats = 0
                item.due = now + WINDOW


async def send_alert(client, main, spawn, message):
    destinations = [main]
    if spawn and spawn != main and 'random AI' in message:
        destinations.append(spawn)
    for channel_id in destinations:
        channel = client.get_channel(channel_id)
        if channel is None:
            logging.warning("Channel %s unavailable", channel_id)
            continue
        try:
            await channel.send(message[:2000])
        except discord.HTTPException:
            logging.exception("Discord delivery failed for channel %s", channel_id)


if __name__ == '__main__':

    parser = argparse.ArgumentParser(description="Tail a file and output as a Discord bot to a Discord channel.")
    parser.add_argument('--token', '-t', help="The bot token that will connect to Discord.")
    parser.add_argument('--channel', '-c', type=int, help="Discord channel to output to.")
    parser.add_argument('--file', '-f', help="The file to tail.", required=True)
    parser.add_argument('--wait', '-W', metavar='SEC', type=int,
                        help="Try to read new lines every SEC seconds. (default: 10)", default=10)
    parser.add_argument('--hb_timer', '-b', type=int,
                        help="Time (minutes) between sending heartbeat messages (0 for no message, default = 30).",
                        default=30)
    parser.add_argument('--spawn', '-s', type=int,
                        help="Discord channel to send train spawn messages to. Default: send to main channel")
    args = parser.parse_args()
    #
    # Define discord bot command structure and register
    #

    # Instantiate client
    # client = commands.Bot(command_prefix="!", intents=discord.Intents.all())
    # Above call only needed if the bot needs to respond to commands (which opens up permission issues)
    # Below call is for a bot that only sends messages to channels
    client = discord.Client(intents=discord.Intents.default())


    alerts = Alerts(LogFilter, args.wait)
    ready = asyncio.Event()

    @client.event
    async def on_ready():
        if not scan_log.is_running():
            alerts.push(f'LOGBOT starting {time.ctime()}')
            ready.set()
            scan_log.start()
        if not deliver.is_running():
            deliver.start()
        if args.hb_timer and not report_size.is_running():
            report_size.start()

    @tasks.loop(seconds=args.wait)
    async def scan_log():
        try:
            alerts.scan(Pygtail(args.file, full_lines=True, copytruncate=True,
                                paranoid=True), time.time())
        except OSError:
            logging.exception("Unable to read Run8 log")
        if alerts.queue:
            ready.set()

    @tasks.loop()
    async def deliver():
        await ready.wait()
        await client.wait_until_ready()
        message = alerts.pop(time.time())
        if message:
            await send_alert(client, args.channel, args.spawn, message)
        if not alerts.queue:
            ready.clear()

    @tasks.loop(minutes=args.hb_timer)
    async def report_size():
        file = args.file
        channel = client.get_channel(args.channel)
        fstat = os.stat(file)
        tdstr = datetime.datetime.now().strftime("%H:%M:%S %m-%d-%Y")
        #sz_str = f'```ansi\n\u001b[1;32m[{tdstr}] **Logbot heartbeat** Log file size = {fstat.st_size / 1024:.1f} KB```'
        sz_str = f'`[{tdstr}] LOGBOT heartbeat : Log file size = {fstat.st_size / 1024:.1f} KB`'

        try:
            await channel.send(sz_str)
        except discord.HTTPException as e:
            print(f'Error sending message to discord channel {channel} : {e}')

    try:
        client.run(args.token)
    except discord.LoginFailure:
        sys.exit("FATAL ERROR: Couldn't login with token \"{}\".".format(args.token))


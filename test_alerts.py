import unittest
from datetime import datetime
from Run8Logger import LogFilter, send_alert, Alerts, LIMIT, HEADER, SORT, TILE

BASE = 1797631200


def event(t, body, level='ERROR'):
    date = datetime.fromtimestamp(BASE + t)
    return f'{date:%Y-%m-%d %H:%M:%S},369 {level} - {body}\n'


def train(t, car='CAGX959604'):
    return [event(t, HEADER, 'INFO'), event(t, f'{SORT} Unit count=35 sortedCount=17 '
            f'couplings=33 ControlRV={car}'), event(t, f'{TILE} -43,14')]


class Tests(unittest.TestCase):
    def setUp(self):
        self.bot = Alerts(LogFilter)

    def test_incident(self):
        b = self.bot
        for t in range(601):
            b.scan(train(t), BASE+t)
        self.assertEqual(len(b.queue), 3)
        first = b.pop(BASE)
        for part in ('CAGX959604', '-43,14', '35 units', '17 reachable', '33 couplings'):
            self.assertIn(part, first)
        for t in (300, 600):
            self.assertIn('300 duplicates', b.pop(BASE+t))
        b.scan([], BASE+660)
        b.scan([], BASE+670)
        self.assertIn('600 duplicates', b.pop(BASE+670))
        self.assertFalse(b.queue)
        b.scan(train(680), BASE+680)
        self.assertIn('CAGX', b.pop(BASE+680))

    def test_split_and_distinct(self):
        b = self.bot
        b.scan(train(0)[:2], BASE)
        b.scan(train(0)[2:] + train(1, 'CR109654'), BASE+10)
        self.assertIn('-43,14', b.pop(BASE+10))
        self.assertIn('CR109654', b.pop(BASE+10))
        self.assertFalse(b.queue)

    def test_windows_file_and_offset(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from pygtail import Pygtail

        with TemporaryDirectory() as folder:
            path = Path(folder) / 'Run8 test.log'
            path.write_bytes(''.join(train(0)).replace('\n', '\r\n').encode())
            for _ in range(2):
                self.bot.scan(Pygtail(str(path), full_lines=True, copytruncate=True,
                                      paranoid=True), BASE)
            self.assertEqual(len(self.bot.queue), 1)
            self.assertEqual(next(iter(self.bot.active.values())).total, 0)

    def test_interleaved(self):
        self.bot.scan([line for line in train(0) for _ in range(2)], BASE)
        self.assertEqual(len(self.bot.queue), 1)
        self.assertEqual(next(iter(self.bot.active.values())).total, 1)

    def test_backlog(self):
        b = self.bot
        b.scan(train(0)*1000, BASE+3600)
        self.assertFalse(b.queue)
        b.scan(train(3600), BASE+3600)
        self.assertIsNone(b.pop(BASE+3901))
        with self.assertLogs(level='WARNING'):
            for i in range(LIMIT+2):
                b.push(str(i))
        self.assertEqual(len(b.queue), LIMIT)
        self.assertEqual(b.pop(BASE), '2')

    def test_other_events(self):
        b = self.bot
        join = event(0, 'Player has joined the session', 'INFO')
        b.scan([join, join, event(0, 'Interlocking Error'),
                event(1, 'Interlocking Error')], BASE+1)
        self.assertEqual(len(b.queue), 3)

class Delivery(unittest.IsolatedAsyncioTestCase):
    async def test_spawn(self):
        from unittest.mock import AsyncMock, Mock
        channels = {1: AsyncMock(), 2: AsyncMock()}
        client = Mock()
        client.get_channel.side_effect = channels.get
        await send_alert(client, 1, 2, 'random AI')
        for channel in channels.values():
            channel.send.assert_awaited_once_with('random AI')
        await send_alert(client, 1, 2, 'regular')
        self.assertEqual(channels[1].send.await_count, 2)
        self.assertEqual(channels[2].send.await_count, 1)

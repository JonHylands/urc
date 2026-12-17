#
#   robot_session.py - what the URC says to a robot, without the screens:
#
#   MissionCatalog  asks for the robot's mission categories, then a category's
#                   missions (MISSION-CATEGORIES -> categories, MISSION-LIST ->
#                   missions), retrying, and notices when another URC has control.
#   MissionRun      one mission's run: MISSION-STARTED, then MISSION-STATUS as the
#                   failsafe trigger (or a tap) pauses and resumes it, then
#                   MISSION-ENDED; and the robot's telemetry, for the run screen.
#
#   Both work on a telemetry.Connection and are stepped by tick() (10 Hz).
#   The windows (mission_menu.py, rover_window.py, roz_window.py) only show them.
#

import time

RETRY_MS = 1000
TRIES = 5


class MissionCatalog:
    """state: 'asking', 'ready' (categories or missions is filled in), 'no answer',
    'no control' (another URC has the robot: take_control() asks for it), 'asking control'."""

    def __init__(self, connection):
        self.connection = connection
        self.connection.set_handler(self.received)
        self.categories = None      # [{'name', 'desc', 'count', ...}]
        self.missions = {}          # cat -> [{'name', 'desc'}]
        self.request = None
        self.state = 'idle'
        self.tries = 0
        self.next_try = 0

    def ask_categories(self):
        self._ask({'type': 'MISSION-CATEGORIES'})

    def ask_missions(self, cat):
        self.missions.pop(cat, None)
        self._ask({'type': 'MISSION-LIST', 'cat': cat})

    def take_control(self):
        self.connection.send({'type': 'CONTROL-REQUEST', 'name': self.connection.link.name})
        self.state = 'asking control'

    def _ask(self, packet):
        self.request = packet
        self.state = 'asking'
        self.tries = 0
        self.next_try = time.ticks_ms()

    def _answered(self):
        r = self.request
        if r is None:
            return True
        if r['type'] == 'MISSION-CATEGORIES':
            return self.categories is not None
        return r['cat'] in self.missions

    def tick(self):
        c = self.connection
        if c.in_control is False and self.state not in ('no control', 'asking control'):
            self.state = 'no control'
        if self.state in ('asking control', 'no control') and c.in_control:
            self.state = 'asking'            # control is ours now: ask again
            self.tries = 0
        if self.state == 'asking control' and not c.asking and c.in_control is False and self.tries > 0:
            self.state = 'no control'        # refused
        if self.state != 'asking' or self.request is None:
            return
        if self._answered():
            self.state = 'ready'
            return
        now = time.ticks_ms()
        if time.ticks_diff(now, self.next_try) >= 0:
            if self.tries >= TRIES:
                self.state = 'no answer'
                return
            self.tries += 1
            self.next_try = time.ticks_add(now, RETRY_MS)
            c.send(self.request)

    def received(self, packet):
        kind = packet.get('type')
        if kind == 'categories' and isinstance(packet.get('list'), list):
            self.categories = packet['list']
        elif kind == 'missions' and isinstance(packet.get('list'), list):
            self.missions[packet.get('cat', '')] = packet['list']


class MissionRun:
    """failsafe True: the trigger must be held for the robot to move (released or
    unplugged: paused), and must be released once after the mission opens before it
    can start it. failsafe False: tap to pause and resume (toggle())."""

    STATUS_RETRY_MS = 200
    PAUSED_REPEAT_MS = 1000
    LINK_MS = 3000

    def __init__(self, connection, mission_name, cat=None, failsafe=True):
        self.connection = connection
        self.connection.set_handler(self.received)
        self.connection.allow_control = False     # nobody takes the robot mid-mission
        self.mission_name = mission_name
        self.cat = cat
        self.failsafe = failsafe
        self.paused = True               # what this URC wants
        self.sent_paused = None          # what the robot was last told (acked)
        self.started = False
        self.armed = not failsafe
        self.trigger = 'N/C' if failsafe else ''
        self.run_ms = 0
        self.last_tick = None
        self.next_status = 0
        self.trying = None               # the status being sent (retried until acked)
        self.values = {}                 # the newest of each telemetry key
        self.ended = False

    # -- the screen calls these --

    def start(self):
        packet = {'type': 'MISSION-STARTED', 'mission_name': self.mission_name}
        if self.cat:
            packet['cat'] = self.cat
        self.started = self.connection.send(packet)
        self.last_tick = time.ticks_ms()

    def set_trigger(self, connected, pressed):
        if not self.failsafe:
            return
        if not connected:
            self.trigger = 'N/C'
            self.paused = True
        elif not pressed:
            self.trigger = 'OFF'
            self.armed = True
            self.paused = True
        elif not self.armed:
            self.trigger = 'RELEASE'     # held when the mission opened: let go first
            self.paused = True
        else:
            self.trigger = 'ON'
            self.paused = False

    def toggle(self):
        if not self.failsafe:
            self.paused = not self.paused

    def tick(self):
        now = time.ticks_ms()
        if self.last_tick is not None and not self.paused and self.sent_paused is False:
            self.run_ms += time.ticks_diff(now, self.last_tick)
        self.last_tick = now
        if self.ended:
            return
        if not self.started:
            self.start()
            return
        # Tell the robot when this changes, until its bridge acks it. Paused is
        # also repeated every second (always safe); running is never repeated, so
        # after a lost link the robot stays stopped until the trigger is pressed again.
        # A change goes on this tick; only a retry (not acked) waits STATUS_RETRY_MS.
        if self.paused != self.sent_paused:
            if self.paused != self.trying or time.ticks_diff(now, self.next_status) >= 0:
                self.trying = self.paused
                if self.connection.send({'type': 'MISSION-STATUS', 'paused': self.paused}):
                    self.sent_paused = self.paused
                    self.next_status = time.ticks_add(now, self.PAUSED_REPEAT_MS)
                else:
                    self.next_status = time.ticks_add(now, self.STATUS_RETRY_MS)
        elif self.paused and time.ticks_diff(now, self.next_status) >= 0:
            self.connection.send({'type': 'MISSION-STATUS', 'paused': True})
            self.next_status = time.ticks_add(now, self.PAUSED_REPEAT_MS)

    def end(self):
        if self.ended:
            return
        self.ended = True
        for _ in range(3):
            if self.connection.send({'type': 'MISSION-ENDED'}):
                break
        self.connection.allow_control = True

    def received(self, packet):
        if 'type' in packet:
            return
        for key, value in packet.items():
            if key not in ('to', 'urc'):
                self.values[key] = value

    # -- for the screen --

    def linked(self):
        return self.connection.heard_within(self.LINK_MS)

    def status(self):
        """(text, kind): kind 'good', 'warning' or 'alert'."""
        c = self.connection
        if c.in_control is False:
            return ('NO CTRL', 'alert')
        if not self.linked():
            return ('NO LINK', 'alert')
        if self.failsafe and self.trigger in ('N/C', 'RELEASE'):
            return (self.trigger, 'alert')
        if self.paused or self.sent_paused is not False:
            return ('PAUSED', 'alert')
        return ('RUNNING', 'good')

    def run_time_string(self):
        s = self.run_ms // 1000
        return '{:02d}:{:02d}'.format(s // 60, s % 60)

    def get(self, key, default=None):
        return self.values.get(key, default)

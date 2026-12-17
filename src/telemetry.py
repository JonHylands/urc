#
#   telemetry.py - the URC's ESP-NOW link to the robots, speaking the current URC
#   protocol (urc-large/docs/protocol.md) to the current peers (urc-large/peer):
#
#   - long packets (over ESP-NOW's 250 bytes, up to ~3.9 KB) are split and joined
#     again with frag.py, as the peers and URC-LARGE do;
#   - while a robot's screens are open, HELLO every 2 s: the robots that keep one
#     URC in control (Roz, Crawler) answer with "control", and Crawler's STM32 stops
#     the robot if the HELLOs stop during a mission;
#   - "control" and "control-request" are handled here, for every screen.
#
#   One link (one ESP-NOW) for the whole URC; each robot screen opens a Connection
#   to its robot. The old Telemetry class is still here, on top of it, for the
#   screens that only send and receive packets (Pendu).
#
#   No display code here, so it runs on the desktop too (crawler/python/tests).
#

import json
import time
import network
import espnow
import frag

HELLO_MS = 2000


def mac_text(mac):
    return ':'.join('{:02x}'.format(b) for b in mac)


class Connection:
    """A robot, as one screen talks to it. set_handler(callback) gets each packet
    (a dict) the robot sends; "control" packets also update in_control, controller
    and asking here. allow_control: the answer when another URC asks for control
    (a run screen says no while its mission is open)."""

    def __init__(self, link, mac, says_hello):
        self.link = link
        self.mac = mac
        self.says_hello = says_hello
        self.handler = None
        self.in_control = None      # None: the robot hasn't said
        self.controller = ''
        self.asking = False
        self.allow_control = True
        self.last_heard_ms = None
        self.next_hello = time.ticks_ms()
        self.open = True

    def set_handler(self, callback):
        self.handler = callback

    def send(self, packet):
        """A dict (or JSON text). True if every fragment was acked by the robot's bridge."""
        if not self.open:
            return False
        return self.link.send(self.mac, packet)

    def heard_within(self, ms):
        return self.last_heard_ms is not None and time.ticks_diff(time.ticks_ms(), self.last_heard_ms) < ms

    def close(self):
        if self.open:
            self.open = False
            self.link.closed(self)

    # -- the link calls these --

    def service(self, now):
        if self.says_hello and time.ticks_diff(now, self.next_hello) >= 0:
            self.next_hello = time.ticks_add(now, HELLO_MS)
            self.send({'type': 'HELLO', 'name': self.link.name})

    def received(self, packet):
        self.last_heard_ms = time.ticks_ms()
        kind = packet.get('type')
        if kind == 'control':
            self.in_control = bool(packet.get('you'))
            self.controller = packet.get('by', '')
            self.asking = bool(packet.get('asking'))
        elif kind == 'control-request':
            asker = packet.get('urc', '')
            allow = bool(self.allow_control)
            print('{} asks for control: {}'.format(packet.get('name', asker), 'allowed' if allow else 'refused'))
            self.send({'type': 'CONTROL-ANSWER', 'for': asker, 'allow': allow})
            return
        if self.handler is not None:
            self.handler(packet)


class URCLink:
    """The ESP-NOW link: on while any Connection is open, off when the last closes
    (as the old Telemetry was, so the admin screen's WiFi has the radio)."""

    def __init__(self):
        self.connections = []
        self.wlan = None
        self.esp_now = None
        self.peers = set()
        self.joiners = {}
        self.splitter = frag.Splitter()
        self.name = 'URC'

    def connect(self, mac, says_hello=True):
        if self.esp_now is None:
            self._start()
        if mac not in self.peers:
            try:
                self.esp_now.add_peer(mac)
            except OSError:
                pass  # already a peer
            self.peers.add(mac)
        connection = Connection(self, mac, says_hello)
        self.connections.append(connection)
        return connection

    def _start(self):
        self.wlan = network.WLAN(network.STA_IF)
        self.wlan.active(True)
        self.wlan.disconnect()
        try:
            self.wlan.config(pm=self.wlan.PM_NONE)   # a dozing radio misses packets
        except (AttributeError, ValueError):
            pass
        mac = self.wlan.config('mac')
        self.name = 'URC {:02x}:{:02x}'.format(mac[-2], mac[-1])
        self.esp_now = espnow.ESPNow()
        try:
            self.esp_now.config(rxbuf=8192)          # a long packet arrives as a burst of fragments
        except (AttributeError, ValueError, OSError):
            pass
        self.esp_now.active(True)
        self.esp_now.irq(self._receive)
        self.peers = set()
        self.joiners = {}

    def _stop(self):
        try:
            self.esp_now.active(False)
            self.wlan.active(False)
        except OSError:
            pass
        self.esp_now = None
        self.wlan = None

    def closed(self, connection):
        if connection in self.connections:
            self.connections.remove(connection)
        if not self.connections and self.esp_now is not None:
            self._stop()

    def send(self, mac, packet):
        if self.esp_now is None:
            return False
        if not isinstance(packet, (str, bytes)):
            packet = json.dumps(packet)
        ok = True
        try:
            for part in self.splitter.split(packet):
                ok = self.esp_now.send(mac, part, True) and ok
        except (OSError, ValueError) as err:
            print('Send failed: {}'.format(err))
            return False
        return ok

    def _receive(self, interface):
        while True:
            mac, msg = interface.recv(0)
            if mac is None:
                return
            joiner = self.joiners.get(mac)
            if joiner is None:
                joiner = self.joiners[mac] = frag.Joiner()
            whole = joiner.feed(msg)
            if whole is None or not whole.startswith(b'{'):
                continue
            try:
                packet = json.loads(whole)
            except ValueError:
                print('Not JSON: {}'.format(whole[:60]))
                continue
            if isinstance(packet, dict):
                for connection in list(self.connections):
                    if connection.mac == mac:
                        connection.received(packet)

    def service(self):
        """Call often (every 100 ms or so): HELLOs, and expiring half-received packets."""
        now = time.ticks_ms()
        for joiner in self.joiners.values():
            joiner.expire(now)
        for connection in list(self.connections):
            connection.service(now)


LINK = URCLink()


class Telemetry:
    """The old interface: one robot, packets in and out. No HELLO unless asked
    (Pendu has no control handover)."""

    def __init__(self, peer_mac, says_hello=False):
        self.peer_mac = peer_mac
        self.connection = LINK.connect(peer_mac, says_hello)
        self.connection.set_handler(self.process_packet)
        self.telemetry_callback = None

    def register_telemetry_callback(self, callback):
        self.telemetry_callback = callback

    def process_packet(self, packet):
        if self.telemetry_callback is not None:
            self.telemetry_callback(packet)

    def send_packet(self, packet_bytes):
        return self.connection.send(packet_bytes)

    def service(self):
        LINK.service()

    def shutdown(self):
        self.connection.close()

#!/usr/bin/env python3
"""drnet.dll against packets that a normal game does not send, or that arrive in a bad order.

  python3 native/test_packets.py [stranger] [crossed] [number] [restart] [late] [overtaken] [relay] [delay]
                                                                                       default: all

test_drnet.exe is the game on one side or on both; this script is the rest and speaks the protocol of drnet.c itself.

  stranger   while a host waits and plays, another program sends it player 2's goodbye, wrong input and a wrong
             hash, as a game of an earlier session does when it closes late: the session must not notice
  crossed    a client leaves just as the host welcomes it: the host stops at once, not after 10 s; with 3 players the
             third one stops too and names the player who left, also when its WELCOME got lost and when the host's
             goodbye arrives before that player's
  number     two games are player 2: the one that was there first keeps the place; if it crashed, the session starts
             with the other one, not with the dead one
  restart    a host whose game says goodbye at the start of a chapter, before it waits for players: it welcomes
             nobody before that and tells nobody goodbye
  late       a LEAVE from a client that already plays is a late one of an earlier session and ends nothing
  overtaken  3 players: the host's goodbye arrives before another player's last input: the client still plays its
             last frame, and when that input never comes, it gives up well before the 10 s timeout; it names the
             player who left also when the host's goodbye arrives before that player's
  relay      3 players: the host's goodbye goes out together with the other players' last input, unchanged
  delay      a delay setting that is too long for the resend window is cut to 7 frames, and the session runs

On Linux the game runs under Wine, on Windows natively. Needs native/build (sh native/build.sh). Used by
tools/verify.sh and .github/workflows/tests.yml.
"""
import hashlib
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
BUILD = os.path.join(ROOT, "native", "build")
PORT = 7845                         # test_drnet.exe always uses it
HOST = ("127.0.0.1", PORT)
HELLO, WELCOME, INPUT, HASH, BYE, REJECT, LEAVE = range(1, 8)
WINDOW = 16
HDR = struct.Struct("<IBBBB")
BODY = struct.Struct("<IIIHIB" + str(WINDOW) + "H" + str(WINDOW) + "I")


def proto():
    with open(os.path.join(ROOT, "native", "drnet.c"), encoding="utf-8") as f:
        return int(re.search(r"^#define PROTO (\d+)", f.read(), re.M).group(1))


PROTO = proto()


def check(ok, what, *details):
    if not ok:
        raise AssertionError(what + "".join("\n    " + str(d) for d in details))


def hdr(kind, player, players):
    return HDR.pack(0x44524F4E, kind, player, players, PROTO)


def frames(player, players, first, bits, kind=INPUT, aux=()):
    """An input packet (or a goodbye) with one player's input from frame `first` on."""
    count, pad = len(bits), [0] * WINDOW
    bits, aux = (list(bits) + pad)[:WINDOW], (list(aux) + pad)[:WINDOW]
    return hdr(kind, player, players) + BODY.pack(1, 0, 0, 0, first, count, *bits, *aux)


def parse(data):
    """(type, player, first frame, number of frames); the last two only for input and goodbyes."""
    _, kind, player, _, _ = HDR.unpack_from(data)
    if kind not in (INPUT, BYE):
        return kind, player, None, 0
    body = BODY.unpack_from(data, HDR.size)
    return kind, player, body[4], body[5]


def content(data):
    """{frame: (bits, aux)} of an input packet or a goodbye."""
    body = BODY.unpack_from(data, HDR.size)
    first, count = body[4], body[5]
    return {first + i: (body[6 + i], body[6 + WINDOW + i]) for i in range(count)}


def sample(player, frame):
    """The input that this script sends for a player: different for every player and frame."""
    return player << 8 | frame & 0xFF, player * 1000 + frame


def game_sample(player, frame):
    """The input of test_drnet.exe (bits_for and drnet_set_aux in test_drnet.c)."""
    bits = ((frame * 2654435761 + player * 40503) & 0xFFFFFFFF) >> 7 & 0x7FF
    return bits, 0 if frame % 37 else 100000 + frame * 3 + player


def samples(player, players, first, count):
    bits, aux = zip(*(sample(player, first + i) for i in range(count)))
    return frames(player, players, first, bits, aux=aux)


class Peer:
    """One UDP socket that plays a client, the host or a stranger."""

    def __init__(self, port=0):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(("127.0.0.1", port))
        self.s.settimeout(0.02)

    def send(self, data, to=HOST):
        self.s.sendto(data, to)

    def recv(self):
        try:
            return self.s.recvfrom(2048)
        except (socket.timeout, ConnectionResetError):      # Windows reports a closed port as a reset
            return None, None

    def close(self):
        self.s.close()


class Test:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="drnet_packets_")
        for name in ("drnet.dll", "test_drnet.exe"):
            shutil.copy(os.path.join(BUILD, name), self.dir)
        data = b"DELTARUNE_TEST_A_" * 100
        with open(os.path.join(self.dir, "test_a.win"), "wb") as f:
            f.write(data)
        self.sha = hashlib.sha256(data).digest()
        self.env = dict(os.environ)
        self.cmd = [os.path.join(self.dir, "test_drnet.exe")]
        if os.name != "nt":
            self.env.update(WINEDEBUG="-all", WINEDLLOVERRIDES="mscoree,mshtml=")
            self.env.setdefault("WINEPREFIX", os.path.join(
                os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "dronline-test", "pair"))
            self.env.pop("TMPDIR", None)
            os.makedirs(os.path.dirname(self.env["WINEPREFIX"]), exist_ok=True)
            self.cmd.insert(0, os.environ.get("WINE", "wine"))
        self.running = []
        self.peers = []

    def game(self, *args):
        p = subprocess.Popen(self.cmd + [str(a) for a in args] + ["-game", "test_a.win"], cwd=self.dir, env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.running.append(p)
        return p

    def peer(self, port=0):
        self.peers.append(Peer(port))
        return self.peers[-1]

    def end(self, p, timeout=40):
        out = p.communicate(timeout=timeout)[0]
        return p.returncode, out

    def cleanup(self):
        for p in self.running:
            if p.poll() is None:
                p.kill()
                p.communicate()
        for s in self.peers:
            s.close()
        self.running, self.peers = [], []

    def hello(self, player, players):
        return hdr(HELLO, player, players) + self.sha

    def welcomed(self, peer, player, players, seconds=20):
        """Says HELLO every 200 ms until WELCOME arrives."""
        end = time.monotonic() + seconds
        last = 0
        while time.monotonic() < end:
            if time.monotonic() - last > 0.2:
                peer.send(self.hello(player, players))
                last = time.monotonic()
            data, _ = peer.recv()
            if data and parse(data)[0] == WELCOME:
                return True
        return False

    # ---- the tests ----

    def stranger(self):
        host = self.game("host", 2, 1, 60)
        s = self.peer()
        packets = [frames(2, 2, 163, [0] * WINDOW, BYE), frames(2, 2, 0, [0x7FF] * WINDOW),
                   hdr(HASH, 2, 2) + struct.pack("<II", 30, 12345)]
        client = None
        begin = time.monotonic()
        while host.poll() is None and time.monotonic() - begin < 40:
            for data in packets:
                s.send(data)
            if client is None and time.monotonic() - begin > 3:
                client = self.game("client", 2, 2, 60)
            time.sleep(0.05)
        check(client, "the host ended before a client came", self.end(host)[1] if not client else "")
        results = [self.end(host), self.end(client)]
        sums = [re.search(r"final sum (\w+), desync (-?\d+)", out) for _, out in results]
        check(all(sums), "a stranger's packets ended the session", *[out for _, out in results])
        check(sums[0].groups() == sums[1].groups() and sums[0].group(2) == "-1",
              "a stranger's packets changed the session", *[m.group(0) for m in sums])

    def crossed(self):
        host = self.game("host", 2, 1, 60)
        c = self.peer()
        check(self.welcomed(c, 2, 2), "the host did not welcome the client")
        c.send(hdr(LEAVE, 2, 2))
        begin = time.monotonic()
        code, out = self.end(host)
        took = time.monotonic() - begin
        check("left the game" in out and took < 5, f"the host needed {took:.1f} s to notice that the client left", out)
        self.cleanup()

        host = self.game("host", 3, 1, 60)                  # 3 players: the host tells the third one who left
        two, three = self.peer(), self.peer()
        got = {two: False, three: False}
        end = time.monotonic() + 20
        while not all(got.values()) and time.monotonic() < end:
            for p, n in ((two, 2), (three, 3)):
                if not got[p]:
                    p.send(self.hello(n, 3))
                data, _ = p.recv()
                if data and parse(data)[0] == WELCOME:
                    got[p] = True
                    if p is two:
                        two.send(hdr(LEAVE, 2, 3))
        check(all(got.values()), "the host did not welcome both clients")
        byes = []
        end = time.monotonic() + 5
        while 1 not in byes and time.monotonic() < end:
            data, _ = three.recv()
            if data and parse(data)[0] == BYE:
                byes.append(parse(data)[1])
        check(2 in byes and 1 in byes, "the host did not tell player 3 that player 2 left before its own goodbye", byes)
        out = self.end(host)[1]
        check("player 2 left the game" in out, "the host names the wrong player", out)
        self.cleanup()

        # WELCOME got lost, only the goodbyes arrive: in order, the host's first, only the host's
        for order, left in (((2, 1), 2), ((1, 2), 2), ((1,), 1)):
            host = self.peer(PORT)
            client = self.game("client", 3, 3, 60)
            to = None
            end = time.monotonic() + 20
            while to is None and time.monotonic() < end:
                data, addr = host.recv()
                if data and parse(data)[0] == HELLO:
                    to = addr
            check(to, "the client did not say HELLO")
            for i, p in enumerate(order):
                time.sleep(0.1 if i else 0)
                host.send(frames(p, 3, 0, [1] if p == 1 else [], BYE), to)
            begin = time.monotonic()
            code, out = self.end(client)
            took = time.monotonic() - begin
            check(f"connect failed: player {left} left the game" in out and took < 5,
                  f"the client that was never welcomed needed {took:.1f} s to stop, goodbyes of {order}", out)
            self.cleanup()

    def heard(self):
        """Waits until the host answers at all: it refuses a client that expects two players."""
        probe, answer = self.peer(), None
        end = time.monotonic() + 25
        while not (answer and parse(answer)[0] == REJECT) and time.monotonic() < end:
            probe.send(self.hello(2, 2))
            time.sleep(0.1)
            answer, _ = probe.recv()
        check(answer and parse(answer)[0] == REJECT, "the host does not answer")

    def number(self):
        host = self.game("host", 3, 1, 60)
        first, second, third = self.peer(), self.peer(), self.peer()
        got = {first: False, second: False, third: False}
        self.heard()                                        # the first game must call the host before the second one
        begin = time.monotonic()
        started = None
        while time.monotonic() - begin < 25 and not (got[third] and time.monotonic() - started > 1):
            first.send(self.hello(2, 3))
            time.sleep(0.05)
            second.send(self.hello(2, 3))
            time.sleep(0.05)
            if time.monotonic() - begin > 2:                # the host has heard both for a while
                started = started or time.monotonic()
                third.send(self.hello(3, 3))
            for p in got:
                data, _ = p.recv()
                got[p] = got[p] or bool(data and parse(data)[0] == WELCOME)
        first.send(hdr(LEAVE, 2, 3))
        third.send(hdr(LEAVE, 3, 3))
        self.end(host)
        check(got[first] and got[third] and not got[second],
              "the second game with player 2's number took the place", list(got.values()))
        self.cleanup()

        host = self.game("host", 3, 1, 60)                  # player 2 calls once and crashes, then starts again
        first, second, third = self.peer(), self.peer(), self.peer()
        got = {first: False, second: False, third: False}
        self.heard()
        first.send(self.hello(2, 3))
        time.sleep(0.1)
        begin = time.monotonic()
        while not (got[second] and got[third]) and time.monotonic() - begin < 5:
            second.send(self.hello(2, 3))
            time.sleep(0.05)
            third.send(self.hello(3, 3))
            for p in got:
                data, _ = p.recv()
                got[p] = got[p] or bool(data and parse(data)[0] == WELCOME)
        second.send(hdr(LEAVE, 2, 3))
        third.send(hdr(LEAVE, 3, 3))
        self.end(host)
        check(got[second] and got[third] and not got[first],
              "the session started with the crashed game of player 2", list(got.values()))

    def restart(self):
        """The host's Game End at the start of a chapter, before its game asks for the connection."""
        host = self.game("host", 2, 1, 30, 0, 2, "127.0.0.1", "restart")
        c = self.peer()
        begin, last, got = time.monotonic(), 0, []
        while INPUT not in got and time.monotonic() - begin < 20:       # up to the first frame the host plays
            if WELCOME not in got and time.monotonic() - last > 0.2:
                c.send(self.hello(2, 2))
                last = time.monotonic()
            data, _ = c.recv()
            if data:
                got.append(parse(data)[0])
        check(got[:1] == [WELCOME] and got[-1] == INPUT and BYE not in got,
              "the host said goodbye, or did not start to play", got)
        for first in range(0, 48, WINDOW):
            c.send(frames(2, 2, first, [1] * WINDOW))
        _, out = self.end(host)
        check("host done: 30 frames" in out, "the session of the restarted host does not run", out)

    def late(self):
        """A LEAVE from a client that plays: it comes from an earlier session of the same address and port."""
        host = self.game("host", 2, 1, 60, 0, 2)
        c = self.peer()
        check(self.welcomed(c, 2, 2), "the host did not welcome the client")
        c.send(frames(2, 2, 0, [1] * WINDOW))
        time.sleep(0.3)
        c.send(hdr(LEAVE, 2, 2))
        time.sleep(1)                                       # the host waits for frame 16 now
        for first in range(WINDOW, 80, WINDOW):
            c.send(frames(2, 2, first, [1] * WINDOW))
        _, out = self.end(host)
        check("host done: 60 frames" in out, "a late LEAVE ended the session", out)

    def playing(self, second):
        """A client that is player 2 of 3 and waits for frame 24: the input of player 3 ends at frame 23, that of
        player 1, the host, 15 frames after `second`."""
        host = self.peer(PORT)
        client = self.game("client", 3, 2, 30)
        to = None
        end = time.monotonic() + 20
        while to is None and time.monotonic() < end:
            data, addr = host.recv()
            if data and parse(data)[0] == HELLO:
                to = addr
        check(to, "the client did not say HELLO")
        host.send(hdr(WELCOME, 1, 3) + struct.pack("<I", 5), to)
        for first in (0, second):
            host.send(frames(1, 3, first, [1] * WINDOW), to)
        host.send(frames(3, 3, 0, [2] * WINDOW), to)
        host.send(frames(3, 3, 8, [2] * WINDOW), to)
        seen = -1
        end = time.monotonic() + 10
        while seen < 24 and time.monotonic() < end:
            data, _ = host.recv()
            if data and parse(data)[0] == INPUT:
                seen = parse(data)[2] + parse(data)[3] - 1
        check(seen >= 24, "the client did not play up to frame 24", seen)
        time.sleep(0.2)
        return host, client, to

    def overtaken(self):
        for late in (True, False):
            host, client, to = self.playing(14)             # player 1 is done
            host.send(frames(1, 3, 14, [1] * WINDOW, BYE), to)
            begin = time.monotonic()
            if late:
                time.sleep(0.1)
                host.send(frames(3, 3, 14, [2] * WINDOW), to)
            _, out = self.end(client)
            took = time.monotonic() - begin
            if late:
                check("client done: 30 frames" in out, "the client gave up although the input was on its way", out)
            else:
                check("left the game" in out and took < 5, f"the client needed {took:.1f} s to give up", out)
            self.cleanup()

        # player 3 left and the host stopped because of it: the client names player 3 in either order of the goodbyes
        for order, left in (((3, 1), 3), ((1, 3), 3), ((1,), 1)):
            host, client, to = self.playing(8)
            for i, player in enumerate(order):
                time.sleep(0.1 if i else 0)
                host.send(frames(player, 3, 8, [1 if player == 1 else 2] * WINDOW, BYE), to)
            begin = time.monotonic()
            _, out = self.end(client)
            took = time.monotonic() - begin
            check(f"player {left} left the game" in out and took < 5,
                  f"wrong player named, or late ({took:.1f} s), goodbyes of {order}", out)
            self.cleanup()

    def relay(self):
        host = self.game("host", 3, 1, 60, 300, 0, "127.0.0.1", 20)     # 300 ms test latency, quits at frame 20
        two, three = self.peer(), self.peer()
        begin = time.monotonic()
        got = {two: False, three: False}
        while not all(got.values()) and time.monotonic() - begin < 20:
            for p, n in ((two, 2), (three, 3)):
                if not got[p]:
                    p.send(self.hello(n, 3))
                data, _ = p.recv()
                got[p] = got[p] or bool(data and parse(data)[0] == WELCOME)
            time.sleep(0.05)
        check(all(got.values()), "the host did not welcome both clients")
        for first in (0, 16, 32):
            three.send(samples(3, 3, first, WINDOW))
        known, sent, start = -1, -1, time.monotonic()
        while time.monotonic() - start < 15:
            now = int((time.monotonic() - start) * 30)      # player 2 plays at 30 fps, so its last input is fresh
            if now > sent:
                sent = now
                first = max(0, sent - WINDOW + 1)
                two.send(samples(2, 3, first, sent - first + 1))
            data, _ = three.recv()
            if not data:
                continue
            kind, player, first, count = parse(data)
            if kind in (INPUT, BYE):
                right = {f: (sample if player == 2 else game_sample)(player, f) for f in range(first, first + count)}
                check(content(data) == right, f"the host sent wrong input of player {player}", content(data), right)
            if player == 2 and kind in (INPUT, BYE):
                known = max(known, first + count - 1)
            if player == 1 and kind == BYE:
                last = first + count - 1
                check(known >= last, f"the host said goodbye after frame {last}, player 2's input is known up to {known}")
                break
        else:
            check(False, "the host did not say goodbye")
        self.end(host)

    def delay(self):
        host = self.game("host", 2, 1, 40, 0, 20)
        c = self.peer()
        check(self.welcomed(c, 2, 2), "the host did not welcome the client")
        data = None
        end = time.monotonic() + 5
        while not (data and parse(data)[0] == INPUT) and time.monotonic() < end:
            data, _ = c.recv()
        # the first packet holds the input of frame 0 and of every frame of the delay
        check(data and parse(data)[2:] == (0, 8), "delay=20 is not cut to 7 frames", data and parse(data))
        c.send(frames(2, 2, 0, [], BYE))
        self.end(host)
        self.cleanup()

        host = self.game("host", 2, 1, 40, 0, 20)
        time.sleep(1)
        client = self.game("client", 2, 2, 40, 0, 20)
        results = [self.end(host), self.end(client)]
        sums = [re.search(r"final sum (\w+), desync -1", out) for _, out in results]
        check(all(sums) and sums[0].group(1) == sums[1].group(1), "a session with delay=20 does not run",
              *[out for _, out in results])


def main():
    names = ["stranger", "crossed", "number", "restart", "late", "overtaken", "relay", "delay"]
    wanted = sys.argv[1:] or names
    if set(wanted) - set(names):
        sys.exit(__doc__)
    if not os.path.isfile(os.path.join(BUILD, "test_drnet.exe")):
        sys.exit("build first: sh native/build.sh")
    t = Test()
    failed = 0
    print("== packet checks", flush=True)
    try:
        for name in wanted:
            begin = time.monotonic()
            try:
                getattr(t, name)()
                print(f"  OK: {name} ({time.monotonic() - begin:.1f} s)", flush=True)
            except (AssertionError, subprocess.TimeoutExpired) as e:
                failed += 1
                print(f"  FAIL: {name}: {e}", flush=True)
            finally:
                t.cleanup()
    finally:
        shutil.rmtree(t.dir, ignore_errors=True)
    print("FAIL" if failed else "OK: all packet checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

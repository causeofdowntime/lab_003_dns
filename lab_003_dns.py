#!/usr/bin/env python3
"""
Cause of Downtime, lab 003
The night Amazon's cloud lost the address of its own database, 19 October 2025.

This is a small re-creation of what AWS describes in public: a planner that keeps
writing new plans, three identical robots that decide which one is in use, one
lock, one check before starting, and a clean-up of old plans. It is not AWS code,
and the timings are invented. Sources:
  AWS, Summary of the Amazon DynamoDB Service Disruption (message 101925)
  AWS re:Invent 2025, session DAT453, the talk by the DynamoDB team

10,000 ordinary nights:            python3 lab_003_dns.py
Watch one of them, slowly:         python3 lab_003_dns.py --night 5720
Either of them, with the repair:   add --fix
No packages needed. Python 3.8 or newer.
"""
import heapq
import random
import socket
import struct
import sys
import threading
import time

NIGHTS = 10_000
NIGHT = 8 * 3600        # seconds in a night
NEW_PLAN = 120          # the planner writes a new plan every two minutes, more or less
MOVE = 10               # moving the sign
MANNERS = 20            # somebody else has the sign: wait this long, then twice as long
TIDY = 40               # the clean-up comes a little later
REST = 30
KEEP = 10               # the clean-up keeps the last ten plans

# Three copies of the same program. The names only make sense on night 5,720.
ROBOTS = "third", "late", "early"


class Rail:
    """The plans hang here in order. A sign that says THIS ONE hangs over one of them."""

    def __init__(self):
        self.newest = 0                         # the last plan the planner wrote
        self.sign = 0                           # the plan under the sign
        self.plans = {0: self.addresses(0)}     # plan number -> addresses
        self.way_back = None                    # a copy of the plan before, in case it goes wrong
        self.busy = None                        # the robot that is moving the sign

    @staticmethod
    def addresses(plan):
        return [f"10.0.{plan % 256}.{n}" for n in (1, 2)]

    def answer(self):
        """Where is the database? Find the sign, read what is under it."""
        return self.plans.get(self.sign, [])


def planner(rail, dice):
    while True:
        yield NEW_PLAN * (0.5 + dice())
        rail.newest += 1
        rail.plans[rail.newest] = rail.addresses(rail.newest)


def robot(me, rail, dice, say, fix):
    """All three run exactly this. Each yield means: this takes a while."""
    yield REST * 3 * dice()
    while True:
        plan = rail.newest
        if plan > rail.sign:                                    # the check. once, before queueing
            say(me, plan, "takes plan {}. newer than {}? yes", plan, rail.sign)
            wait = MANNERS
            while rail.busy:
                say(me, plan, "{} has the sign, on plan {}. after you", rail.busy, rail.sign)
                yield wait * (0.5 + dice())
                wait *= 2
            rail.busy = me
            yield MOVE * (0.5 + dice())
            if fix and plan <= rail.sign:                       # repair 1: check again, sign in hand
                say(me, plan, "has the sign. it was on {}, mine is {}. never mind", rail.sign, plan)
            else:
                try:
                    rail.way_back = rail.plans[rail.sign]       # copy the old plan first
                except KeyError:
                    rail.busy = None
                    raise
                rail.plans[plan] = rail.addresses(plan)
                rail.sign = plan
                say(me, plan, "hangs the sign on plan {}", plan)
            rail.busy = None
            yield TIDY * (0.5 + dice())
            for old in [n for n in rail.plans if n < plan - KEEP]:
                if fix and old == rail.sign:                    # repair 2: ask before you bin it
                    continue
                del rail.plans[old]
                if old == rail.sign:
                    say(me, plan, "tidies up. plan {} is ancient. bins it", old)
        yield REST * (0.5 + dice())


def quiet(*what):
    pass


def night(number, fix, say=quiet):
    """One whole night, without the waiting. The same number is always the same night."""
    dice, rail, clock = random.Random(number).random, Rail(), 0.0

    def tell(*what):
        say(clock, rail, *what)

    crew = [planner(rail, dice)] + [robot(name, rail, dice, tell, fix) for name in ROBOTS]
    queue = [(next(who), n) for n, who in enumerate(crew)]
    heapq.heapify(queue)
    working = len(ROBOTS)
    while working:
        clock, n = heapq.heappop(queue)
        if clock > NIGHT or (not rail.answer() and say is quiet):
            break
        try:
            heapq.heappush(queue, (clock + next(crew[n]), n))
        except KeyError as missing:
            tell(ROBOTS[n - 1], None, "copies the old plan first. KeyError: {}", missing)
            working -= 1
    return rail


# ------------------------------------------------ a real question to a real server


def phone_book(shelf):
    """A real DNS server, about as small as they come. It knows one name."""
    line = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    line.bind(("127.0.0.1", 0))

    def pick_up():
        while True:
            call, who = line.recvfrom(512)
            found = shelf[0].answer()
            reply = call[:2] + b"\x81\x80\x00\x01" + struct.pack("!3H", len(found), 0, 0)
            reply += call[12:call.index(b"\0", 12) + 5]
            for ip in found:
                reply += b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x00\x00\x04" + socket.inet_aton(ip)
            line.sendto(reply, who)

    threading.Thread(target=pick_up, daemon=True).start()
    return line.getsockname()


def ask(server, name="database.lab"):
    """What every phone, fridge and bed does first: turn a name into an address."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as line:
        line.settimeout(2)
        question = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0\0\1\0\1"
        line.sendto(b"\0\7\1\0\0\1\0\0\0\0\0\0" + question, server)
        reply = line.recv(512)
    found = struct.unpack("!H", reply[6:8])[0]
    return [socket.inet_ntoa(reply[len(reply) - 16 * n - 4:len(reply) - 16 * n])
            for n in reversed(range(found))]


# --------------------------------------------------------------- two ways to look at it


def many(fix):
    print("one address, one sign, three robots")
    print(f"{NIGHTS:,} ordinary nights. nobody tells them to fail\n")
    lost = [n for n in range(1, NIGHTS + 1) if not night(n, fix).answer()]
    print(f"nights that kept the address   {NIGHTS - len(lost):>6,}")
    print(f"nights that lost it            {len(lost):>6,}")
    if lost:
        print("\nnight " + ", ".join(f"{n:,}" for n in lost))


def slowly(number, fix):
    # once, quickly, to find out who to look at
    story = []
    night(number, False, lambda clock, rail, *what: story.append(what))
    binned = [what for what in story if "bins it" in what[2]]
    if not binned:
        return print(f"night {number:,}: nobody noticed anything. most nights are like that")
    early, its_plan, _, plan = binned[0]
    late = [who for who, p, text, *_ in story if p == plan and text.startswith("hangs")][-1]

    # and once more, slowly, with a bed that keeps asking
    print(f"night {number:,}, slowly\n")
    shelf = [Rail()]
    server = phone_book(shelf)

    def bed():
        print(f"{'':8}  {'bed':<6} where is the database? {' '.join(ask(server)) or 'no address'}", flush=True)
        time.sleep(0.5)

    def watch(clock, rail, who, p, text, *numbers):
        shelf[0] = rail
        if (who, p) not in ((late, plan), (early, its_plan), (who, None)):
            return
        h, m, s = int(clock) // 3600, int(clock) // 60 % 60, int(clock) % 60
        print(f"{h:02}:{m:02}:{s:02}  {who:<6} {text.format(*numbers)}", flush=True)
        time.sleep(0.5)
        if text.startswith(("hangs", "tidies", "has the sign")):
            bed()

    night(number, fix, watch)
    if not shelf[0].answer():
        bed()


if __name__ == "__main__":
    repaired = "--fix" in sys.argv
    if "--night" in sys.argv:
        slowly(int(sys.argv[sys.argv.index("--night") + 1].replace(",", "")), repaired)
    else:
        many(repaired)

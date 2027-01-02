#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
"""Boot two isolated FreeBSD hosts and delay traffic on their private link."""

import asyncio
from collections import Counter, deque
import os
import re
import socket
import struct
import sys
from pathlib import Path


async def observe(serial):
    # Both pipes use this process's monotonic clock. No guest clock sync
    # or timestamp conversion across the migration is needed.
    loop = asyncio.get_running_loop()
    samples = {}
    async for line in serial:
        when = loop.time()
        match = re.fullmatch(rb"P (l[A-Z]*) ([0-9]+)\r?\n", line)
        if match is None:
            raise ValueError(f"Malformed progress sample {line!r}")
        mode, value = match.groups()
        samples.setdefault(mode, []).append((when, int(value)))
    return samples


def report_gaps(log, source, destination):
    modes = re.findall(rb"^PAIR TRANSFER (l[A-Z]*)\r?$", log, re.M)
    counts = re.findall(rb"^PAIR (?:PIT|BURST) (l[A-Z]*) (\d+) (\d+)\r?$", log, re.M)
    if not modes or len(set(modes)) != len(modes) or modes != [c[0] for c in counts]:
        raise ValueError("Missing or duplicate migration counter results")
    for mode, last, new in counts:
        label = mode.decode("ascii")
        before = source.get(mode, [])
        restored = destination.get(mode, [])
        final = int(last)
        # Loading the checkpoint can make the saved value visible before
        # the VM runs. Only advances past that value prove guest progress.
        after = [s for s in restored if s[1] > final]
        if len(before) < 2 or len(after) < 2:
            raise ValueError(f"{label}: insufficient guest counter advances")
        for stream in (before, restored):
            if any(b[1] <= a[1] for a, b in zip(stream, stream[1:])):
                raise ValueError(f"{label}: non-increasing guest counter")
        if not 0 < before[-1][1] <= final < int(new):
            raise ValueError(f"{label}: progress disagrees with checkpoint")
        gap_ms = 1000 * (after[0][0] - before[-1][0])
        if gap_ms <= 0:
            raise ValueError(f"{label}: overlapping progress samples")
        print(f"PAIR GAP {label} {gap_ms:.3f} {len(before)} {len(after)}")


def verify_application(log, limit_ms=None):
    """Check both readbacks before evaluating the unrounded client interval."""
    passed = re.findall(rb"^APP PASS count=(\d+) max_gap_ms=\d+\.\d{3} late=\d+ "
                        rb"post_restore=8 run=([0-9a-f]{16})\r?$", log, re.M)
    verified = re.findall(rb"^APP VERIFY count=(\d+) run=([0-9a-f]{16})\r?$", log, re.M)
    if len(passed) != 1 or int(passed[0][0]) < 13 or passed != verified:
        raise ValueError("Incomplete application trial or mismatched disk readback")
    if limit_ms is None:
        return
    gaps = re.findall(rb"^APP GAP (\d+) (\d+) (\d+)\r?$", log, re.M)
    if len(gaps) != 1:
        raise ValueError("Expected one application gap")
    previous, issued, ack = map(int, gaps[0])
    if not previous <= issued <= ack or previous == ack:
        raise ValueError("Invalid application interval")
    gap = ack - previous
    met = gap < limit_ms * 1_000_000
    print(f"APP BUDGET gap_ns={gap} limit_ms={limit_ms} met={int(met)}")
    if not met:
        raise SystemExit("Application recovered but missed the reply gap target")


def report_local(log, limit_ms=None):
    """A local checkpoint has one sender clock and no network handoff."""
    rows = re.findall(rb"^APP TIME ([a-z-]+) (\d+)\r?$", log, re.M)
    if [name for name, _ in rows] != [b"pause", b"suspended", b"confirmed"]:
        raise ValueError("Missing or duplicate local checkpoint timestamps")
    pause, stopped, confirmed = (int(value) for _, value in rows)
    if not pause <= stopped <= confirmed:
        raise ValueError("Out-of-order local checkpoint timestamps")
    if log.count(b"PAIR LOCAL SNAPSHOT") != 1:
        raise ValueError("Incomplete local checkpoint")
    verify_application(log, limit_ms)
    print(f"APP LOCAL suspend_ms={(stopped-pause)/1e6:.3f} "
          f"checkpoint_resume_ms={(confirmed-stopped)/1e6:.3f}")


def report_receiver(log, local=False, bulk=False):
    """Use the receiver's monotonic clock only, independent of sender time."""
    def stamp(label):
        values = re.findall(rb"^PAIR " + label + rb" (\d+)\r?$", log, re.M)
        if len(values) != 1 or int(values[0]) == 0:
            raise ValueError("Missing or duplicate receiver timestamp")
        return int(values[0])

    launch = stamp(b"LAUNCH")
    entry = launch if local else stamp(b"ENTRY")
    lines = re.findall(rb"^PAIR RESTORE ([^\r\n]+)\r?$", log, re.M)
    names = "setup init tables ram devices kernel resume release".split()
    pattern = "start_ns=(\\d+) " + " ".join(f"{name}_us=(\\d+)" for name in names + ["total"])
    match = re.fullmatch(pattern.encode(), lines[0]) if len(lines) == 1 else None
    if not match:
        raise ValueError("Expected one complete bhyve restore report")
    start, *parts, total = map(int, match.groups())
    # Each stage and the total are independently truncated to microseconds.
    if not entry <= launch <= start or not 0 <= total - sum(parts) < len(parts):
        raise ValueError("Inconsistent receiver timing")
    if bulk:
        # Reject duplicate reports even if only one of them is well formed.
        reports = re.findall(rb"^PAIR RAM BULK[^\n]*", log, re.M)
        pattern = rb"PAIR RAM BULK copied_bytes=[1-9]\d* fallback_bytes=0\r?"
        if len(reports) != 1 or not re.fullmatch(pattern, reports[0]):
            raise ValueError("Expected one bulk RAM report with copied bytes and no fallback")
    manager = "na" if local else f"{(launch-entry)/1e6:.3f}"
    stages = " ".join(f"{name}_ms={value/1000:.3f}" for name, value in zip(names, parts))
    print(f"APP RECEIVER manager_ms={manager} exec_ms={(start-launch)/1e6:.3f} "
          f"{stages} bhyve_ms={total/1000:.3f}")


def report_application(log):
    """All timestamps come from the sender's monotonic clock."""
    phases = (b"pause", b"suspended", b"transfer", b"transfer-done",
              b"restore", b"restore-done")
    rows = re.findall(rb"^APP TIME ([a-z-]+) (\d+)\r?$", log, re.M)
    stamps = {name: int(value) for name, value in rows}
    if len(rows) != len(stamps) or set(stamps) != {*phases, b"moved"}:
        raise ValueError("Missing or duplicate migration timestamps")
    times = [stamps[key] for key in phases]
    if any(a > b for a, b in zip(times, times[1:])):
        raise ValueError("Out-of-order migration timestamps")
    pause, stopped, sending, sent, resume, confirmed = times
    moved = stamps[b"moved"]
    if moved < resume:
        raise ValueError("Guest MAC moved before restore")
    gaps = re.findall(rb"^APP GAP (\d+) (\d+) (\d+)\r?$", log, re.M)
    if len(gaps) != 1:
        raise ValueError("Expected one application gap")
    previous, issued, ack = map(int, gaps[0])
    if not previous <= issued <= ack:
        raise ValueError("Out-of-order application timestamps")
    # The MAC may be visible before the vCPU runs or sampled after
    # the next acknowledgement. Report both independently of confirmation.
    print(f"APP PHASES suspend_ms={(stopped-pause)/1e6:.3f} "
          f"prepare_ms={(sending-stopped)/1e6:.3f} "
          f"send_ms={(sent-sending)/1e6:.3f} "
          f"handoff_ms={(resume-sent)/1e6:.3f} "
          f"restore_to_mac_ms={(moved-resume)/1e6:.3f}")
    print(f"APP FROM_PAUSE mac_ms={(moved-pause)/1e6:.3f} "
          f"confirmed_ms={(confirmed-pause)/1e6:.3f} "
          f"gap_start_ms={(previous-pause)/1e6:.3f} "
          f"request_ms={(issued-pause)/1e6:.3f} "
          f"ack_ms={(ack-pause)/1e6:.3f}")


class AppTrace:
    """Metadata from the lab guest's RARP and one observer connection."""

    mac = bytes.fromhex("58 9c fc 01 52 03")
    observer = socket.inet_aton("192.0.2.2")
    guest = socket.inet_aton("192.0.2.3")

    def __init__(self):
        self.events = deque(maxlen=32)
        self.last_data = None
        self.interval_head = []
        self.interval_tail = deque(maxlen=4)
        self.interval_count = 0
        self.longest = None
        self.counts = Counter()
        self.first = {}
        self.bases = {}

    def frame(self, when, direction, head, size):
        # Only the restored guest on the receiver TAP should announce.
        incoming = direction == "to_guest"
        if not incoming and head[6:12] == self.mac and (
                head[12:22] == b"\x80\x35\x00\x01\x08\x00\x06\x04\x00\x03"
                and size >= 42):
            direction, details = "rarp", ""
            payload = 0
        else:
            # The lab uses untagged IPv4 with a fixed 20-byte IP header.
            if (len(head) < 54 or head[12:15] != b"\x08\x00\x45" or
                    head[23] != 6 or head[20] & 0x3f or head[21]):
                return
            if incoming:
                if head[:6] != self.mac or head[26:34] != self.observer + self.guest:
                    return
            elif head[6:12] != self.mac or head[26:34] != self.guest + self.observer:
                return
            src, dst, seq, ack, offset, flags = struct.unpack_from("!HHIIBB", head, 34)
            length = struct.unpack_from("!H", head, 16)[0]
            header = 20 + (offset >> 4) * 4
            if (src if incoming else dst) != 45000 or not 40 <= header <= length <= size - 14:
                return
            # Sequence deltas make retransmissions visible without recording
            # the actual sequence numbers, ports or application bytes.
            first_seq, first_ack = self.bases.setdefault(direction, (seq, ack))
            payload = length - header
            details = (f" flags=0x{flags:02x} bytes={payload}"
                       f" dseq={(seq-first_seq) & 0xffffffff}"
                       f" dack={(ack-first_ack) & 0xffffffff}")
        self.counts[direction] += 1
        self.first.setdefault(direction, when)
        event = (when, direction, details)
        self.events.append(event)

        # The last 32 frames can roll past a stall before the disk check.
        # Keep the boundaries of the longest completed interval between
        # data-bearing guest frames. TCP ACKs do not end this interval.
        if self.last_data is not None:
            self.interval_count += 1
            if len(self.interval_head) < 4:
                self.interval_head.append(event)
            else:
                self.interval_tail.append(event)
        if direction == "from_guest" and payload:
            if self.last_data is not None:
                duration = when - self.last_data
                if duration >= 0.5 and (self.longest is None or duration > self.longest[0]):
                    frames = self.interval_head + list(self.interval_tail)
                    self.longest = duration, self.interval_count, frames
            self.last_data = when
            self.interval_count = 1
            self.interval_head = [event]
            self.interval_tail.clear()

    def report(self, failed):
        def relative(when):
            if when is None or "rarp" not in self.first:
                return "na"
            return f"{1000 * (when - self.first['rarp']):.3f}"

        print(f"APP LINK rarp={self.counts['rarp']} to_guest={self.counts['to_guest']} "
              f"from_guest={self.counts['from_guest']} "
              f"first_to_guest_ms={relative(self.first.get('to_guest'))} "
              f"first_from_guest_ms={relative(self.first.get('from_guest'))}")
        if self.longest is not None:
            duration, count, frames = self.longest
            print(f"APP LINK GAP duration_ms={duration * 1000:.3f} frames={count} "
                  f"omitted={count - len(frames)}")
            for when, direction, details in frames:
                print(f"APP LINK EDGE rarp_ms={relative(when)} {direction}{details}")
        if failed:
            for when, direction, details in self.events:
                print(f"APP FRAME rarp_ms={relative(when)} {direction}{details}")


class AppFrames:
    """Parse QEMU's big-endian packet lengths across arbitrary stream chunks."""

    def __init__(self, trace, direction):
        self.trace = trace
        self.direction = direction
        self.prefix = bytearray()
        self.head = bytearray()
        self.left = 0

    def feed(self, data, when):
        pos = 0
        while pos < len(data):
            if not self.left:
                if not self.prefix and len(data) - pos >= 4:
                    self.size = struct.unpack_from("!I", data, pos)[0]
                    pos += 4
                else:
                    n = min(4 - len(self.prefix), len(data) - pos)
                    self.prefix.extend(data[pos:pos+n])
                    pos += n
                    if len(self.prefix) < 4:
                        return
                    self.size = int.from_bytes(self.prefix, "big")
                    self.prefix.clear()
                if not self.size:
                    continue
                if self.size <= len(data) - pos:
                    # Skip the bulk SSH stream without copying its frames.
                    mac = pos if self.direction == "to_guest" else pos + 6
                    if self.size >= 12 and data.startswith(self.trace.mac, mac):
                        self.trace.frame(when, self.direction, data[pos:pos+min(54, self.size)], self.size)
                    pos += self.size
                    continue
                self.left = self.size
            # Save only the header of a split frame. Timestamp delivery of
            # the last chunk, even if its header arrived much earlier.
            n = min(self.left, len(data) - pos)
            self.head.extend(data[pos:pos+min(n, 54-len(self.head))])
            pos += n
            self.left -= n
            if not self.left:
                self.trace.frame(when, self.direction, self.head, self.size)
                self.head.clear()


async def relay(source, target, delay, rate_mbit=0, frames=None):
    # Serialize bytes at the selected link rate, then apply the one-way
    # propagation delay. Each direction has its own queue and clock.
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue(maxsize=512)

    async def reader():
        available = 0
        while True:
            data = await loop.sock_recv(source, 65536)
            available = max(available, loop.time())
            if rate_mbit:
                available += len(data) * 8 / (rate_mbit * 1_000_000)
            await queue.put((available + delay, data))
            if not data:
                return

    async def writer():
        while True:
            when, data = await queue.get()
            if not data:
                return
            await asyncio.sleep(max(0, when - loop.time()))
            await loop.sock_sendall(target, data)
            if frames is not None:
                frames.feed(data, loop.time())

    tasks = [asyncio.create_task(reader()), asyncio.create_task(writer())]
    try:
        await asyncio.gather(*tasks)
    except ConnectionError:
        pass
    finally:
        for task in tasks:
            task.cancel()


async def main(work, rtt_ms, rate_mbit=0):
    if not 0 <= rtt_ms <= 100:
        raise ValueError("Choose a simulated RTT between 0 and 100 ms")
    if rate_mbit < 0:
        raise ValueError("Choose a nonnegative link rate in Mbit/s")
    print(f"PAIR LINK RTT_MS={rtt_ms} RATE_MBIT={rate_mbit}")
    trace = AppTrace() if (work / "cd/lab/app-mode").is_file() else None
    passed = False
    try:
        await run_pair(work, rtt_ms, rate_mbit, trace)
        passed = True
    finally:
        if trace is not None:
            trace.report(failed=not passed)


async def run_pair(work, rtt_ms, rate_mbit, trace):
    sockets, hosts, links = [], [], []
    monitor = (work / "cd/lab/progress").is_file()
    observers = {}
    try:
        for index, name in enumerate(("dst", "src"), start=1):
            local, nic = socket.socketpair()
            sockets.append(local)
            local.setblocking(False)
            # Keep the shell's machine-readable COM1 log separate from
            # progress.c on COM2. The latter is timestamped as it arrives.
            serial = ["-serial", "stdio"]
            output = work / (name + ".log")
            if monitor:
                serial = ["-serial", f"file:{output}", *serial]
                output = work / (name + ".qemu.log")
            with nic, output.open("wb") as log:
                proc = await asyncio.create_subprocess_exec(
                    "qemu-system-x86_64", "-nodefaults", "-no-reboot",
                    "-display", "none", *serial, "-monitor", "none",
                    "-machine", "pc,accel=kvm", "-cpu",
                    "host,vmx-apicv-vid=off,vmx-apicv-register=off,"
                    "vmx-apicv-x2apic=off,vmx-posted-intr=off",
                    "-m", "2816", "-smp", "2", "-boot", "d",
                    "-drive", f"file={work / 'pair.iso'},format=raw,media=cdrom,readonly=on",
                    "-device", "VGA", "-netdev", f"socket,id=lab,fd={nic.fileno()}",
                    "-device", f"virtio-net-pci,netdev=lab,mac=52:54:00:32:10:0{index}",
                    pass_fds=(nic.fileno(),), stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE if monitor else log,
                    stderr=log,
                )
                hosts.append(proc)
                if monitor:
                    observers[name] = asyncio.create_task(observe(proc.stdout))
        for (a, b), direction in ((sockets, "from_guest"), (sockets[::-1], "to_guest")):
            frames = AppFrames(trace, direction) if trace is not None else None
            links.append(asyncio.create_task(relay(a, b, rtt_ms / 2000, rate_mbit, frames)))
        await asyncio.wait_for(hosts[1].wait(), 210)
        await asyncio.wait_for(hosts[0].wait(), 15)
    finally:
        for proc in hosts:
            if proc.returncode is None:
                proc.terminate()
                await proc.wait()
        for task in links:
            task.cancel()
        for fd in sockets:
            fd.close()
        await asyncio.gather(*links, *observers.values(), return_exceptions=True)

    log = (work / "src.log").read_bytes()
    if any(p.returncode for p in hosts) or b"PAIR PASS" not in log:
        sys.exit("Migration lab failed")
    if monitor:
        report_gaps(log, observers["src"].result(), observers["dst"].result())
    if trace is not None:
        limit = os.environ.get("APP_GAP_LIMIT_MS")
        limit_ms = int(limit) if limit else None
        local = (work / "cd/lab/app-mode").read_text().strip() == "local"
        bulk = (work / "cd/lab/app-bulk").is_file()
        if (work / "cd/lab/app-timing").is_file() or bulk:
            report_receiver(log, local, bulk)
        if local:
            report_local(log, limit_ms)
        else:
            report_application(log)
            verify_application(log, limit_ms)


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), int(sys.argv[2]),
                     int(sys.argv[3]) if len(sys.argv) > 3 else 0))

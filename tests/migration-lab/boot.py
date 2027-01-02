#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
"""Boot two isolated FreeBSD hosts and delay traffic on their private link."""

import asyncio
import re
import socket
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


async def relay(source, target, delay, rate_mbit=0):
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
        for a, b in (sockets, sockets[::-1]):
            links.append(asyncio.create_task(relay(a, b, rtt_ms / 2000, rate_mbit)))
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


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), int(sys.argv[2]),
                     int(sys.argv[3]) if len(sys.argv) > 3 else 0))

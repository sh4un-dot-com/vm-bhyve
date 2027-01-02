#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
"""Boot two isolated FreeBSD hosts and delay traffic on their private link."""

import asyncio
import socket
import sys
from pathlib import Path


async def relay(source, target, delay):
    # Timestamp each chunk on arrival so the delay is per flight, not
    # cumulative for all packets in a bulk transfer. Bound memory usage.
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue(maxsize=512)

    async def reader():
        while True:
            data = await loop.sock_recv(source, 65536)
            await queue.put((loop.time() + delay, data))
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


async def main(work, rtt_ms):
    if not 0 <= rtt_ms <= 100:
        raise ValueError("Choose a simulated RTT between 0 and 100 ms")
    sockets, hosts, links = [], [], []
    try:
        for index, name in enumerate(("dst", "src"), start=1):
            local, nic = socket.socketpair()
            sockets.append(local)
            local.setblocking(False)
            with nic, (work / (name + ".log")).open("wb") as log:
                proc = await asyncio.create_subprocess_exec(
                    "qemu-system-x86_64", "-nodefaults", "-no-reboot",
                    "-display", "none", "-serial", "stdio", "-monitor", "none",
                    "-machine", "pc,accel=kvm", "-cpu",
                    "host,vmx-apicv-vid=off,vmx-apicv-register=off,"
                    "vmx-apicv-x2apic=off,vmx-posted-intr=off",
                    "-m", "2816", "-smp", "2", "-boot", "d",
                    "-drive", f"file={work / 'pair.iso'},format=raw,media=cdrom,readonly=on",
                    "-device", "VGA", "-netdev", f"socket,id=lab,fd={nic.fileno()}",
                    "-device", f"virtio-net-pci,netdev=lab,mac=52:54:00:32:10:0{index}",
                    pass_fds=(nic.fileno(),), stdin=asyncio.subprocess.DEVNULL,
                    stdout=log, stderr=asyncio.subprocess.STDOUT,
                )
                hosts.append(proc)
        for a, b in (sockets, sockets[::-1]):
            links.append(asyncio.create_task(relay(a, b, rtt_ms / 2000)))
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

    log = (work / "src.log").read_bytes()
    if any(p.returncode for p in hosts) or b"PAIR PASS" not in log:
        sys.exit("Migration lab failed")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), int(sys.argv[2])))

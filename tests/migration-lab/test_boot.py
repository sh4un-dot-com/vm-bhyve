#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
"""Check guest progress and application diagnostics without booting hosts."""

import asyncio
import contextlib
import io
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from boot import (AppFrames, AppTrace, main, report_application, report_gaps,
                  report_local, report_receiver, verify_application)


class ReceiverTiming(unittest.TestCase):
    entry = b"PAIR ENTRY 50000000\r\n"
    launch = b"PAIR LAUNCH 60500000\r\n"
    restore = (b"PAIR RESTORE start_ns=61000000 setup_us=1000 init_us=2000 "
               b"tables_us=3000 ram_us=4500 devices_us=101 kernel_us=1 "
               b"resume_us=20 release_us=10 total_us=10635\r\n")

    def test_independent_receiver_clock(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report_receiver(self.entry + self.launch + self.restore)
            report_receiver(self.launch + self.restore, local=True)
        remote, local = out.getvalue().splitlines()
        self.assertIn("manager_ms=10.500 exec_ms=0.500", remote)
        self.assertIn("ram_ms=4.500", remote)
        self.assertIn("bhyve_ms=10.635", remote)
        self.assertIn("manager_ms=na exec_ms=0.500", local)

    def test_incomplete_or_mixed_reports(self):
        log = self.entry + self.launch + self.restore
        for bad in (self.launch + self.restore, log + self.launch, log + self.restore,
                    log.replace(b"61000000", b"60000000"), log.replace(b"ram_us", b"cpu_us"),
                    log.replace(b"10635", b"10631"), log.replace(b"10635", b"10640")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                report_receiver(bad)

    def test_bulk_remote_and_local(self):
        bulk = b"PAIR RAM BULK copied_bytes=1048576 fallback_bytes=0"
        log = self.launch + self.restore
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report_receiver(self.entry + log + bulk + b"\r\n", bulk=True)
            report_receiver(log + bulk + b"\n", local=True, bulk=True)
        self.assertEqual(out.getvalue().count("APP RECEIVER "), 2)

    def test_bulk_requires_one_complete_report_without_fallback(self):
        log = self.entry + self.launch + self.restore
        good = b"PAIR RAM BULK copied_bytes=4096 fallback_bytes=0\r\n"
        for evidence in (b"", good * 2, good + b"PAIR RAM BULK\n",
                         good.replace(b"4096", b"0"), good.replace(b"4096", b"-1"),
                         good.replace(b"fallback_bytes=0", b"fallback_bytes=4096"),
                         good.replace(b" fallback_bytes=0", b""),
                         good.replace(b"\r", b" extra=1")):
            with self.subTest(evidence=evidence), self.assertRaisesRegex(ValueError, "bulk RAM"):
                report_receiver(log + evidence, bulk=True)


def packet(frame):
    return struct.pack("!I", len(frame)) + frame


class AppLinkTest(unittest.TestCase):
    mac = bytes.fromhex("58 9c fc 01 52 03")
    bridge = bytes.fromhex("02 00 00 20 00 02")
    rarp = packet(b"\xff" * 6 + mac + bytes.fromhex("8035 0001 0800 0604 0003") +
                  (mac + bytes(4)) * 2 + bytes(18))

    def tcp(self, incoming=True, port=45000, seq=987654, payload=b"secret-data!"):
        src = (self.bridge, bytes([192, 0, 2, 2]), port)
        dst = (self.mac, bytes([192, 0, 2, 3]), 50816)
        if not incoming:
            src, dst = dst, src
        ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 52 + len(payload), 0, 0x4000,
                         64, 6, 0, src[1], dst[1])
        tcp = struct.pack("!HHIIBBHHH", src[2], dst[2], seq, 234567, 0x80, 0x18, 0, 0, 0)
        return packet(dst[0] + src[0] + b"\x08\x00" + ip + tcp + bytes(12) + payload)

    def setUp(self):
        self.trace = AppTrace()
        self.to_guest = AppFrames(self.trace, "to_guest")
        self.from_guest = AppFrames(self.trace, "from_guest")

    def report(self, failed=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.trace.report(failed)
        return out.getvalue()

    def test_fragmented_frames(self):
        self.from_guest.feed(self.rarp, 2)
        data = self.tcp() * 2
        for byte in data[:-1]:
            self.to_guest.feed(bytes([byte]), 2.1)
        self.to_guest.feed(data[-1:], 2.2)
        self.from_guest.feed(self.tcp(False, payload=b"") + self.tcp(False), 2.3)
        self.assertEqual(self.report(), "APP LINK rarp=1 to_guest=2 from_guest=2 "
                         "first_to_guest_ms=100.000 first_from_guest_ms=300.000\n")
        report = self.report(True)
        self.assertIn("rarp_ms=200.000 to_guest flags=0x18 bytes=12 dseq=0 dack=0", report)
        self.assertIn("from_guest flags=0x18 bytes=0", report)
        for private in ("secret", "987654", "234567", "50816"):
            self.assertNotIn(private, report)

    def test_longest_guest_data_gap_survives_rollover(self):
        self.from_guest.feed(self.rarp, 1)
        self.from_guest.feed(self.tcp(False), 2)
        self.to_guest.feed(self.tcp(), 2.1)
        self.from_guest.feed(self.tcp(False, payload=b"") * 10, 2.4)
        self.from_guest.feed(self.tcp(False, seq=987666), 2.75)
        self.from_guest.feed(self.tcp(False) * 40, 2.8)
        report = self.report(True)
        self.assertIn("APP LINK GAP duration_ms=750.000 frames=13 omitted=5", report)
        self.assertEqual(report.count("APP LINK EDGE "), 8)
        self.assertIn("rarp_ms=1100.000 to_guest", report)
        self.assertIn("rarp_ms=1750.000 from_guest flags=0x18 bytes=12 dseq=12", report)
        self.assertEqual(report.count("APP FRAME "), 32)
        self.assertNotIn("secret", report)
        self.assertNotIn("987666", report)

    def test_link_gap_threshold_and_replacement(self):
        self.from_guest.feed(self.tcp(False), 0)
        self.from_guest.feed(self.tcp(False), .25)
        self.assertNotIn("APP LINK GAP", self.report())
        self.from_guest.feed(self.tcp(False), .75)
        self.assertIn("duration_ms=500.000 frames=2 omitted=0", self.report())
        self.from_guest.feed(self.tcp(False), 2)
        self.assertIn("duration_ms=1250.000 frames=2 omitted=0", self.report())
        self.assertEqual(self.report().count("APP LINK EDGE rarp_ms=na"), 2)

    def test_bound_and_filter(self):
        # Coalesced, unrelated, reversed and undersized frames.
        self.to_guest.feed(packet(b"") + packet(self.mac) + self.tcp(port=22) +
                           self.tcp(False) + self.rarp + self.tcp() * 35, 3)
        self.to_guest.feed(self.tcp(seq=987666), 4)
        self.to_guest.feed(struct.pack("!I", 0xffffffff) + bytes(5000), 5)
        self.assertEqual(len(self.to_guest.head), 54)
        report = self.report(True)
        self.assertIn("rarp=0 to_guest=36 from_guest=0 first_to_guest_ms=na", report)
        self.assertEqual(report.count("APP FRAME"), 32)
        self.assertIn("dseq=12", report)

    def test_timeout_still_reports(self):
        async def timed_out(work, rtt, rate, trace):
            AppFrames(trace, "from_guest").feed(self.rarp, 1)
            raise asyncio.TimeoutError

        out = io.StringIO()
        with patch("boot.run_pair", timed_out), patch.object(Path, "is_file", return_value=True), \
                contextlib.redirect_stdout(out), self.assertRaises(asyncio.TimeoutError):
            asyncio.run(main(Path("."), 0))
        self.assertIn("APP FRAME rarp_ms=0.000 rarp", out.getvalue())


class LocalSnapshotTest(unittest.TestCase):
    log = (b"APP PASS count=19 max_gap_ms=450.900 late=0 post_restore=8 "
           b"run=1234567890abcdef\r\n"
           b"APP TIME pause 100000000\r\nAPP TIME suspended 200000000\r\n"
           b"APP TIME confirmed 650000000\r\n"
           b"APP VERIFY count=19 run=1234567890abcdef\r\n"
           b"PAIR LOCAL SNAPSHOT\r\nPAIR PASS\r\n")

    def test_local_intervals(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report_local(self.log)
        self.assertEqual(out.getvalue(),
                         "APP LOCAL suspend_ms=100.000 checkpoint_resume_ms=450.000\n")

    def test_strict_gap_budget(self):
        evidence = self.log.replace(b"450.900", b"1000.000")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            verify_application(evidence + b"APP GAP 1 200 1000000000\n", 1000)
            with self.assertRaises(SystemExit):
                verify_application(evidence + b"APP GAP 1 200 1000000001\n", 1000)
        self.assertIn("gap_ns=999999999 limit_ms=1000 met=1", out.getvalue())
        self.assertIn("gap_ns=1000000000 limit_ms=1000 met=0", out.getvalue())
        with self.assertRaises(ValueError):
            verify_application(evidence.replace(b"VERIFY count=19", b"VERIFY count=18"))

    def test_reject_incomplete_checkpoint_or_wrong_disk(self):
        for log in (self.log * 2, self.log.replace(b"confirmed 650000000", b"confirmed 1"),
                    self.log.replace(b"post_restore=8", b"post_restore=0"),
                    self.log.replace(b"count=19", b"count=12"),
                    self.log.replace(b"VERIFY count=19", b"VERIFY count=18"),
                    self.log.replace(b"1234567890abcdef", b"1234567890abcdee", 1),
                    self.log.replace(b"PAIR LOCAL SNAPSHOT", b"PAIR TRANSFER lMC")):
            with self.subTest(log=log), self.assertRaises(ValueError):
                report_local(log)


class ApplicationTest(unittest.TestCase):
    log = (b"APP TIME pause 100000000\r\nAPP TIME suspended 200000000\r\n"
           b"APP TIME transfer 220000000\r\nAPP TIME transfer-done 620000000\r\n"
           b"APP TIME restore 650000000\r\nAPP TIME moved 900000000\r\n"
           b"APP TIME restore-done 1300000000\r\n"
           b"APP GAP 60000000 150000000 1100000000\r\n")

    def test_sender_timeline(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report_application(self.log)
        self.assertEqual(out.getvalue(),
                         "APP PHASES suspend_ms=100.000 prepare_ms=20.000 "
                         "send_ms=400.000 handoff_ms=30.000 restore_to_mac_ms=250.000\n"
                         "APP FROM_PAUSE mac_ms=800.000 confirmed_ms=1200.000 "
                         "gap_start_ms=-40.000 request_ms=50.000 ack_ms=1000.000\n")

    def test_invalid_timestamps(self):
        for log in (self.log * 2, self.log.split(b"APP GAP")[0],
                    self.log.replace(b"TIME pause", b"TIME missing"),
                    self.log.replace(b"moved 900000000", b"moved 600000000"),
                    self.log.replace(b"suspended 200000000", b"suspended 1"),
                    self.log.replace(b"GAP 60000000", b"GAP 600000000")):
            with self.subTest(log=log):
                with self.assertRaises(ValueError):
                    report_application(log)


class ProgressTest(unittest.TestCase):
    log = b"PAIR TRANSFER lDMCZ\r\nPAIR BURST lDMCZ 20 25\r\n"
    before = [(1.0, 16), (1.1, 19)]
    after = [(1.2, 20), (1.5, 21), (1.6, 23)]

    def report(self, before, after):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report_gaps(self.log, {b"lDMCZ": before}, {b"lDMCZ": after})
        return out.getvalue()

    def test_restore_bytes_are_not_guest_execution(self):
        self.assertEqual(self.report(self.before, self.after),
                         "PAIR GAP lDMCZ 400.000 2 2\n")

    def test_unusable_samples(self):
        for source, destination in (
            ([], self.after),
            (self.before, self.after[:2]),
            (self.before, [(1.5, 21), (1.6, 21)]),
            (self.before, [(1.5, 24), (1.6, 23)]),
            (self.before, [(1.0, 21), (1.2, 24)]),
            ([(1.0, 16), (1.1, 22)], self.after),
        ):
            with self.subTest(source=source, destination=destination):
                with self.assertRaises(ValueError):
                    self.report(source, destination)

    def test_incomplete_and_duplicate_runs(self):
        for log in (self.log.splitlines()[0], self.log * 2):
            with self.assertRaises(ValueError):
                report_gaps(log, {}, {})


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
"""Check guest progress accounting without booting either lab host."""

import contextlib
import io
import unittest

from boot import report_application, report_gaps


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

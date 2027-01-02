#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause
"""Check guest progress accounting without booting either lab host."""

import contextlib
import io
import unittest

from boot import report_gaps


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

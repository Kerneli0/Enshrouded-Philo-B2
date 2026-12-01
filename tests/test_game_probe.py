import os
from pathlib import Path
import tempfile
import unittest

from runtime.b2.game_probe import FreshGameLog, read_process, find_game, remaining_processes

class LogTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"game.log"

    def test_preexisting_log_rejected(self):
        self.path.write_bytes(b"HostOnline\n")
        with self.assertRaises(ValueError):
            FreshGameLog(self.path)

    def test_complete_token_in_fresh_log(self):
        reader=FreshGameLog(self.path)
        self.addCleanup(reader.close)
        self.path.write_bytes(b"notHostOnline\nHostOnlineOther\nHostOn")
        self.assertIsNone(reader.poll())
        with self.path.open("ab") as f:
            f.write(b"line\n")
        c=reader.poll()
        self.assertIsNotNone(c)
        self.assertEqual(c.line_number,3)
        self.assertEqual(len(c.sha256),64)

    def test_replacement_invalidates(self):
        reader=FreshGameLog(self.path)
        self.addCleanup(reader.close)
        self.path.write_bytes(b"HostOnline\n")
        self.assertIsNotNone(reader.poll())
        self.path.rename(self.path.with_suffix(".old"))
        self.path.write_bytes(b"HostOnline\n")
        self.assertIsNone(reader.poll())
        self.assertTrue(reader.invalid)

    def test_truncation_invalidates(self):
        reader=FreshGameLog(self.path)
        self.addCleanup(reader.close)
        self.path.write_bytes(b"padding\n")
        self.assertIsNone(reader.poll())
        self.path.write_bytes(b"")
        self.assertIsNone(reader.poll())
        self.assertTrue(reader.invalid)

    def test_symlink_is_not_log(self):
        reader=FreshGameLog(self.path)
        self.addCleanup(reader.close)
        target=self.path.with_suffix(".other")
        target.write_bytes(b"HostOnline\n")
        self.path.symlink_to(target)
        self.assertIsNone(reader.poll())
        self.assertTrue(reader.invalid)

    def test_overlong_record_not_candidate(self):
        reader=FreshGameLog(self.path)
        self.addCleanup(reader.close)
        self.path.write_bytes(b"x"*17000+b" HostOnline\n")
        self.assertIsNone(reader.poll())

class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proc=Path(self.tmp.name)

    def add(self,pid,pgid,sid,*,name="enshrouded_serv",caught="0000000000000002",state="S",start=42,threads=1):
        p=self.proc/str(pid)
        p.mkdir()
        # stat fields 3..22: state, ppid, pgrp, session, then 15 fields, starttime
        p.joinpath("stat").write_text(f"{pid} ({name}) {state} 1 {pgid} {sid} "+"0 "*15+f"{start}\n")
        p.joinpath("status").write_text(f"SigCgt:\t{caught}\nThreads:\t{threads}\n")
        return p

    def test_unique_live_game_with_handler(self):
        self.add(75,7,7)
        self.add(31,31,31,name="wineserver")
        p=find_game(self.proc,7)
        self.assertEqual((p.pid,p.pgid,p.sid,p.start_ticks),(75,7,7,42))
        self.assertTrue(p.sigint_caught)

    def test_no_handler_is_not_safe(self):
        self.add(75,7,7,caught="0000000000000000")
        self.assertIsNone(find_game(self.proc,7))

    def test_wrong_group_is_not_safe(self):
        self.add(75,8,7)
        self.assertIsNone(find_game(self.proc,7))

    def test_ambiguous_game_is_not_safe(self):
        self.add(75,7,7)
        self.add(76,8,8)
        self.assertIsNone(find_game(self.proc,7))

    def test_residual_sessions_are_counted(self):
        self.add(1,1,1,name="tini")
        self.add(7,7,7,name="python3")
        self.add(31,31,31,name="wineserver")
        self.add(32,32,32,name="wine",state="Z")
        self.assertEqual([p.pid for p in remaining_processes(self.proc,7)], [31])

    def test_residual_scan_does_not_treat_incomplete_live_proc_as_empty(self):
        p=self.add(31,31,31,name="wineserver")
        p.joinpath("status").unlink()
        with self.assertRaises(ValueError):
            remaining_processes(self.proc,7)

    def test_residual_scan_does_not_treat_identity_drift_as_empty(self):
        from unittest.mock import patch
        self.add(31,31,31,name="wineserver")
        a=(31,31,31,42,"wineserver","S")
        b=(31,31,31,43,"wineserver","S")
        with patch("runtime.b2.game_probe.parse_stat",side_effect=[a,b]):
            with self.assertRaises(ValueError):
                remaining_processes(self.proc,7)

    def test_zombie_leader_with_live_threads_is_busy(self):
        self.add(31,31,31,name="wine",state="Z",threads=2)
        self.assertEqual([p.pid for p in remaining_processes(self.proc,7)], [31])

    def test_zombie_leader_unknown_threads_is_not_empty(self):
        p=self.add(31,31,31,name="wine",state="Z")
        p.joinpath("status").write_text("SigCgt: 0000000000000002\n")
        with self.assertRaises(ValueError):
            remaining_processes(self.proc,7)

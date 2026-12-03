import hashlib
import io
import json
import os
from pathlib import Path
import struct
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from runtime.b2 import update as u

BUILD=26430253
def acf(build=BUILD,flags=4):
    return ('"AppState"\n{\n"appid" "2278520"\n"buildid" "%d"\n"StateFlags" "%d"\n'
            '"SizeOnDisk" "12345"\n"InstalledDepots" {"2278521" {"manifest" "123" "size" "12345"}}\n}\n'%(build,flags)).encode()
def write(p,data):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
def pe():
    b=bytearray(256)
    b[:2]=b"MZ";struct.pack_into("<I",b,60,64)
    b[64:68]=b"PE\0\0";struct.pack_into("<H",b,68,0x8664)
    struct.pack_into("<H",b,84,0x70);struct.pack_into("<H",b,88,0x20b)
    return bytes(b)
def elf(bits):
    b=bytearray(128);b[:6]=b"\x7fELF"+bytes([1 if bits==32 else 2,1])
    struct.pack_into("<H",b,18,3 if bits==32 else 62)
    return bytes(b)
def installed(vol,flags=4,build=BUILD):
    write(vol/"steamapps/appmanifest_2278520.acf",acf(build,flags))
    write(vol/"enshrouded_server.exe",pe())
    for bits in (32,64):
        write(vol/f"steamcmd/linux{bits}/steamclient.so",elf(bits))
        write(vol/f".steam/sdk{bits}/steamclient.so",elf(bits))
def success(log):
    log.write_bytes(b"Success! App '2278520' fully installed.\n")
    return u.ProcessResult(0,"EXITED")
class UpdateTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve();self.vol=self.root/"volume";self.vol.mkdir()
        self.state=self.root/"state";self.state.mkdir(mode=0o700)
        self.cmd=self.vol/"steamcmd/steamcmd.sh"
        write(self.cmd,b"#!/bin/sh\nexit 1\n");self.cmd.chmod(0o700)
        self.latch=u.StopLatch()
    def run_update(self,**kw):
        def runner(argv,log,latch,timeout,cwd):
            installed(self.vol);return success(log)
        opt=dict( expected_build=BUILD,validate="0",kind="install",runner=runner,
                  min_free_bytes=0,timeout=2,retry_delay=0)
        opt.update(kw)
        return u.run(self.vol,self.state,self.latch,**opt)
    def state_value(self):
        return json.loads((self.state/"update-state.json").read_text())["state"]
    def test_argv_is_exact_and_validate_is_strict(self):
        a=u.command(self.vol,"0")
        self.assertEqual(a,[str(self.cmd),"+@ShutdownOnFailedCommand","1","+@NoPromptForPassword","1","+@sSteamCmdForcePlatformType","windows","+force_install_dir",str(self.vol),"+login","anonymous","+app_update","2278520","+quit"])
        self.assertEqual(u.command(self.vol,"1")[-3:],["2278520","validate","+quit"])
        for bad in ("true","1;echo",True,None):
            with self.assertRaises(u.UpdateError):u.command(self.vol,bad)
    def test_disk_headroom_boundaries_and_unknown_capacity(self):
        gib = 1024**3
        required = 13*gib
        for free in (required,required+1):
            reading = shutil._ntuple_diskusage(20*gib,20*gib-free,free)
            with patch.object(u.shutil,"disk_usage",return_value=reading):
                u.require_disk_space(self.vol,required)
        reading = shutil._ntuple_diskusage(20*gib,10*gib,10*gib)
        with patch.object(u.shutil,"disk_usage",return_value=reading):
            with self.assertRaisesRegex(u.UpdateError,"DISK_HEADROOM .*可用 10.00 GiB.*需 13.00 GiB.*尚缺 3.00 GiB.*面板磁盘配额未知"):
                u.require_disk_space(self.vol,required)
        with patch.object(u.shutil,"disk_usage",side_effect=OSError("permission")):
            with self.assertRaisesRegex(u.UpdateError,"DISK_HEADROOM_UNKNOWN .*可用空间未知.*面板磁盘配额未知"):
                u.require_disk_space(self.vol,required)
    def test_steam_target_includes_optional_installed_size(self):
        info=b'Connecting anonymously to Steam Public...OK\nWaiting for user info...OK\n"2278520" {"depots" {"branches" {"public" {"buildid" "26430253"}} "2278521" {"config" {"oslist" "windows"} "manifests" {"public" {"gid" "123" "size" "7516192768"}}}}}\n'
        self.assertEqual(u.parse_app_info(info),{"buildid":BUILD,"depot_manifest":"123","size_bytes":7516192768})
        self.assertEqual(u.parse_app_info(info.replace(b' "size" "7516192768"',b'')),{"buildid":BUILD,"depot_manifest":"123"})

    def test_manifest_and_binary_proof(self):
        installed(self.vol)
        r=u.inspect_install(self.vol,expected_build=BUILD)
        self.assertEqual(r["buildid"],BUILD)
        for key in ("manifest_sha256","exe_sha256","sdk32_sha256","sdk64_sha256"):
            self.assertRegex(r[key],r"^[0-9a-f]{64}$")
        for raw in (acf(flags=2),acf(build=2),b'"AppState" {"appid" "2278520" "appid" "2278520"}', b'"AppState" {"apparently" "4"}'):
            write(self.vol/"steamapps/appmanifest_2278520.acf",raw)
            with self.assertRaises(u.UpdateError):u.inspect_install(self.vol,expected_build=BUILD)
    def test_success_and_world_free_noop(self):
        r=self.run_update()
        self.assertEqual(self.state_value(),"READY")
        self.assertEqual(r["buildid"],BUILD)
        r2=self.run_update(kind="refresh")
        self.assertEqual(r,r2)
        self.assertEqual(self.state_value(),"READY")
    def test_unknown_written_before_spawn(self):
        def runner(argv,log,latch,timeout,cwd):
            self.assertEqual(self.state_value(),"UNKNOWN")
            installed(self.vol);return success(log)
        self.run_update(runner=runner)
    def test_failed_old_exe_does_not_count(self):
        self.run_update()
        def runner(argv,log,latch,timeout,cwd):
            log.write_bytes(b"ERROR! Failed to install app '2278520' (Disk write failure)\n")
            return u.ProcessResult(0,"EXITED")
        with self.assertRaises(u.UpdateError):self.run_update(kind="refresh",runner=runner)
        self.assertEqual(self.state_value(),"UNKNOWN")
        with self.assertRaises(u.UpdateError):self.run_update(kind="refresh")
    def test_conflicting_success_and_failure_rejected(self):
        def runner(argv,log,latch,timeout,cwd):
            installed(self.vol)
            log.write_bytes(b"Success! App '2278520' fully installed.\nERROR! failed\n")
            return u.ProcessResult(0,"EXITED")
        with self.assertRaises(u.UpdateError):self.run_update(runner=runner)
        self.assertEqual(self.state_value(),"UNKNOWN")
    def test_zero_exit_no_success_rejected(self):
        def runner(argv,log,latch,timeout,cwd):
            installed(self.vol);log.write_bytes(b"nothing\n");return u.ProcessResult(0,"EXITED")
        with self.assertRaises(u.UpdateError):self.run_update(runner=runner)
        self.assertEqual(self.state_value(),"UNKNOWN")
    def test_manifest_incomplete_rejected(self):
        def runner(argv,log,latch,timeout,cwd):
            installed(self.vol,flags=2);return success(log)
        with self.assertRaises(u.UpdateError):self.run_update(runner=runner)
        self.assertEqual(self.state_value(),"UNKNOWN")
    def test_wrong_build_rejected(self):
        def runner(argv,log,latch,timeout,cwd):
            installed(self.vol,build=2);return success(log)
        with self.assertRaises(u.UpdateError):self.run_update(runner=runner)
        self.assertEqual(self.state_value(),"UNKNOWN")
    def test_sdk_atomic_refresh_and_bad_elf(self):
        self.run_update()
        def runner(argv,log,latch,timeout,cwd):
            write(self.vol/"steamcmd/linux32/steamclient.so",elf(32)+b"changed");return success(log)
        r=self.run_update(kind="refresh",runner=runner)
        self.assertEqual((self.vol/".steam/sdk32/steamclient.so").read_bytes(),elf(32)+b"changed")
        self.assertEqual(r["sdk32_sha256"],hashlib.sha256(elf(32)+b"changed").hexdigest())
        def bad(argv,log,latch,timeout,cwd):
            write(self.vol/"steamcmd/linux64/steamclient.so",elf(32));return success(log)
        with self.assertRaises(u.UpdateError):self.run_update(kind="refresh",runner=bad)
        self.assertEqual(self.state_value(),"UNKNOWN")
    def test_cancel_and_timeout_are_unknown(self):
        for reason in ("CANCELLED","TIMEOUT"):
            with self.subTest(reason=reason),tempfile.TemporaryDirectory() as t:
                root=Path(t).resolve();vol=root/"volume";vol.mkdir();s=root/"state";s.mkdir(mode=0o700)
                cmd=vol/"steamcmd/steamcmd.sh";write(cmd,b"#!/bin/sh\n");cmd.chmod(0o700)
                def bad(argv,log,latch,timeout,cwd):
                    installed(vol);success(log);return u.ProcessResult(0,reason)
                with self.assertRaises(u.UpdateError):
                    u.run(vol,s,self.latch,expected_build=BUILD,validate="0",kind="install",runner=bad,min_free_bytes=0,timeout=1,retry_delay=0)
                self.assertEqual(json.loads((s/"update-state.json").read_text())["state"],"UNKNOWN")
    def test_disk_gate_and_world_gate(self):
        with self.assertRaises(u.UpdateError):self.run_update(min_free_bytes=10**30)
        self.assertFalse((self.state/"update-state.json").exists())
        self.run_update()
        world=self.vol/"savegame";world.mkdir();write(world/"world.ksd",b"keep")
        with self.assertRaises(u.UpdateError):self.run_update(kind="refresh")
        self.assertEqual((world/"world.ksd").read_bytes(),b"keep")
        self.assertEqual(self.state_value(),"READY")
    def test_lock_and_drift(self):
        with u.lock(self.state):
            with self.assertRaisesRegex(u.UpdateError,"LOCK_BUSY"):self.run_update()
        self.run_update()
        (self.vol/"enshrouded_server.exe").write_bytes(pe()+b"drift")
        with self.assertRaises(u.UpdateError):self.run_update(kind="refresh")
    def test_retry_transient_exactly_once(self):
        calls=[]
        def runner(argv,log,latch,timeout,cwd):
            calls.append(tuple(argv))
            if len(calls)==1:
                log.write_bytes(b"ERROR! Failed to install app '2278520' (Missing configuration)\n")
                return u.ProcessResult(1,"EXITED")
            installed(self.vol);return success(log)
        self.run_update(runner=runner)
        self.assertEqual(len(calls),2)
        self.assertIn("+app_info_update",calls[1])
        self.assertEqual(self.state_value(),"READY")
    def test_observed_ansi_missing_configuration_retries_once(self):
        # Exact line recorded in historical SteamCMD regression evidence.
        first=b"\x1b[0mERROR! Failed to install app '2278520' (Missing configuration)\n"
        calls=[]
        def runner(argv,log,latch,timeout,cwd):
            calls.append(tuple(argv))
            if len(calls)==1:
                log.write_bytes(first)
                return u.ProcessResult(1,"EXITED")
            installed(self.vol);return success(log)
        self.run_update(runner=runner)
        self.assertEqual(len(calls),2)
        self.assertIn("+app_info_update",calls[1])
        self.assertEqual(self.state_value(),"READY")
        self.assertFalse((self.state/"update.pending").exists())
        logs=sorted(self.state.glob("steam-*-*.log"))
        self.assertEqual(logs[0].read_bytes(),first)

    def test_observed_0x402_retries_with_fresh_metadata_and_validates_install(self):
        calls=[]
        first=b"Error! App '2278520' state is 0x402 after update job.\n"
        def runner(argv,log,latch,timeout,cwd):
            calls.append(argv)
            if len(calls)==1:
                log.write_bytes(first)
                return u.ProcessResult(1,"EXITED")
            installed(cwd)
            return success(log)
        proof=self.run_update(runner=runner,expected_depot="123")
        self.assertEqual(len(calls),2)
        self.assertIn("+app_info_update",calls[1])
        self.assertEqual(proof["buildid"],BUILD)
        self.assertEqual(self.state_value(),"READY")
        self.assertFalse((self.state/u.PENDING).exists())
        self.assertEqual(sorted(self.state.glob("steam-*.log"))[0].read_bytes(),first)

    def test_repeated_0x402_is_bounded_and_preserves_pending(self):
        calls=[]
        def runner(argv,log,latch,timeout,cwd):
            calls.append(argv)
            log.write_bytes(b"Error! App '2278520' state is 0x402 after update job.\n")
            return u.ProcessResult(1,"EXITED")
        with self.assertRaisesRegex(u.UpdateError,"^STEAMCMD_FAILED$"):
            self.run_update(runner=runner)
        self.assertEqual(len(calls),2)
        self.assertEqual(self.state_value(),"UNKNOWN")
        self.assertTrue((self.state/u.PENDING).exists())

    def test_ansi_error_with_success_cannot_be_authorized(self):
        def runner(argv,log,latch,timeout,cwd):
            installed(self.vol)
            log.write_bytes(b"Success! App '2278520' fully installed.\n\x1b[0mERROR! Disk write failure\n")
            return u.ProcessResult(0,"EXITED")
        with self.assertRaisesRegex(u.UpdateError,"STEAMCMD_FAILED"):
            self.run_update(runner=runner)
        self.assertEqual(self.state_value(),"UNKNOWN")
        self.assertTrue((self.state/"update.pending").exists())

    def test_styled_nontransient_and_malformed_errors_never_retry(self):
        for error in (
            b"\x1b[31;1mERROR! Failed to install app '2278520' (Disk write failure)\x1b[0m",
            b"\x1b[0mERROR! Failed to install app '2278520' (Missing configuration)\n\x1b[31mERROR! other",
            b"\x1b[2JERROR! Failed to install app '2278520' (Missing configuration)",
            b"Error! App '1234' state is 0x402 after update job.",
            b"Error! App '2278520' state is 0x406 after update job.",
            b"Error! App '2278520' state is 0x402 after update job.\nERROR! Disk write failure",
            b"Success! App '2278520' fully installed.\nError! App '2278520' state is 0x402 after update job.",
        ):
            with self.subTest(error=error):
                log=self.root/"classify.log";log.write_bytes(error+b"\n")
                self.assertEqual(u.log_result(log),(False,False))

    def test_unrecognized_control_sequence_cannot_hide_error_from_success(self):
        log=self.root/"classify.log"
        log.write_bytes(b"Success! App '2278520' fully installed.\n\x1b[2JERROR! other\n")
        self.assertEqual(u.log_result(log),(False,False))

    def test_ansi_transient_retry_remains_bounded(self):
        calls=[]
        def runner(argv,log,latch,timeout,cwd):
            calls.append(tuple(argv))
            log.write_bytes(b"\x1b[0mERROR! Failed to install app '2278520' (Missing configuration)\n")
            return u.ProcessResult(1,"EXITED")
        with self.assertRaisesRegex(u.UpdateError,"STEAMCMD_FAILED"):
            self.run_update(runner=runner)
        self.assertEqual(len(calls),2)
        self.assertEqual(self.state_value(),"UNKNOWN")
        self.assertTrue((self.state/"update.pending").exists())

    def test_symlink_and_malformed_pe_rejected(self):
        installed(self.vol)
        p=self.vol/"enshrouded_server.exe";p.unlink();p.symlink_to(self.cmd)
        with self.assertRaises(u.UpdateError):u.inspect_install(self.vol,expected_build=BUILD)
        p.unlink();p.write_bytes(b"MZ")
        with self.assertRaises(u.UpdateError):u.inspect_install(self.vol,expected_build=BUILD)
    def test_ready_publication_fsync_failure_is_not_refreshable(self):
        real=u.sync_dir
        def bad(path):
            if path==self.state and (self.state/"update-state.json").exists() and self.state_value()=="READY":
                raise OSError("injected")
            return real(path)
        with patch.object(u,"sync_dir",side_effect=bad):
            with self.assertRaises(u.UpdateError):self.run_update()
        self.assertEqual(self.state_value(),"UNKNOWN")
        with self.assertRaises(u.UpdateError):self.run_update(kind="refresh")
    def test_cancellation_while_ready_is_written(self):
        real=u.state_write
        def write_state(directory,value):
            real(directory,value)
            if value["state"]=="READY":self.latch.request()
        with patch.object(u,"state_write",side_effect=write_state):
            with self.assertRaises(u.UpdateError):self.run_update()
        self.assertEqual(self.state_value(),"UNKNOWN")
    def test_residual_process_audit_blocks_ready(self):
        count=[0]
        def audit():
            count[0]+=1;return count[0]==1
        with self.assertRaisesRegex(u.UpdateError,"STEAMCMD_RESIDUAL"):
            self.run_update(audit=audit)
        self.assertEqual(self.state_value(),"UNKNOWN")
    def test_pending_marker_blocks_refresh_even_if_state_ready(self):
        self.run_update()
        (self.state/"update.pending").write_text("pending")
        with self.assertRaisesRegex(u.UpdateError,"PENDING_RECOVERY_REQUIRED"):self.run_update(kind="refresh")
    def test_bootstrap_is_part_of_unknown_transaction(self):
        shutil.rmtree(self.vol/"steamcmd")
        archive=self.root/"bootstrap.tar.gz"
        with tarfile.open(archive,"w:gz") as t:
            for name in ("steamcmd.sh","linux32/steamcmd"):
                info=tarfile.TarInfo(name);info.size=1;info.mode=0o755
                t.addfile(info,io.BytesIO(b"x"))
        sha=hashlib.sha256(archive.read_bytes()).hexdigest()
        def runner(argv,log,latch,timeout,cwd):
            self.assertEqual(self.state_value(),"UNKNOWN")
            self.assertTrue(self.cmd.is_file())
            installed(self.vol);return success(log)
        self.run_update(runner=runner,bootstrap_archive=archive,bootstrap_sha=sha)
        self.assertEqual(self.state_value(),"READY")
        self.assertTrue(self.cmd.is_file())
    def test_bootstrap_pinned_tar_and_traversal(self):
        archive=self.root/"steam.tar.gz";dest=self.root/"bootstrap"
        def make(name):
            with tarfile.open(archive,"w:gz") as t:
                for p in ("steamcmd.sh",name):
                    data=b"x";info=tarfile.TarInfo(p);info.size=len(data);info.mode=0o755
                    t.addfile(info,io.BytesIO(data))
            return hashlib.sha256(archive.read_bytes()).hexdigest()
        sha=make("../escape")
        with self.assertRaises(u.UpdateError):u.bootstrap(archive,dest,sha)
        self.assertFalse(dest.exists())
        self.assertFalse((self.root/"escape").exists())
        sha=make("linux32/steamcmd")
        with self.assertRaises(u.UpdateError):u.bootstrap(archive,dest,"0"*64)
        u.bootstrap(archive,dest,sha)
        self.assertTrue((dest/"linux32/steamcmd").is_file())
        self.assertTrue(os.access(dest/"steamcmd.sh",os.X_OK))


class RealProcessTests(unittest.TestCase):
    def test_real_nonroot_child_cancel_timeout_and_exit(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve();root.chmod(0o755)
            module=root/"runtime/b2";module.mkdir(parents=True,mode=0o755)
            module.parent.chmod(0o755);module.chmod(0o755)
            for name in ("update.py","lifecycle.py"):
                dest=module/name;shutil.copyfile(Path(u.__file__).parent/name,dest);dest.chmod(0o644)
            run=root/"run";run.mkdir(mode=0o700)
            kw={}
            if os.geteuid()==0:
                os.chown(run,65534,65534);kw={"user":65534,"group":65534,"extra_groups":[]}
            code="""import sys,threading
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from runtime.b2 import update as u
root=Path(sys.argv[1])/'run'
latch=u.StopLatch()
p=u.run_process([sys.executable,'-c','import sys;print(123);sys.exit(7)'],root/'exit.log',latch,2,root)
assert p.reason=='EXITED' and p.code==7
p=u.run_process([sys.executable,'-c','import time;time.sleep(10)'],root/'timeout.log',latch,.2,root)
assert p.reason=='TIMEOUT'
latch=u.StopLatch();threading.Timer(.2,latch.request).start()
p=u.run_process([sys.executable,'-c','import time;time.sleep(10)'],root/'cancel.log',latch,2,root)
assert p.reason=='CANCELLED'
"""
            result=subprocess.run([sys.executable,"-I","-B","-c",code,str(root)],cwd="/tmp",
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,**kw)
            self.assertEqual(result.returncode,0,result.stderr.decode())
    def test_public_process_stops_when_free_space_falls_below_floor(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve();root.chmod(0o755)
            module=root/"runtime/b2";module.mkdir(parents=True,mode=0o755)
            module.parent.chmod(0o755);module.chmod(0o755)
            for name in ("update.py","lifecycle.py"):
                dest=module/name;shutil.copyfile(Path(u.__file__).parent/name,dest);dest.chmod(0o644)
            run=root/"run";run.mkdir(mode=0o700)
            kw={}
            if os.geteuid()==0:
                os.chown(run,65534,65534);kw={"user":65534,"group":65534,"extra_groups":[]}
            code="""import sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
from runtime.b2 import update as u
root=Path(sys.argv[1])/'run'
gib=1024**3
high=u.shutil._ntuple_diskusage(10*gib,8*gib,2*gib)
low=u.shutil._ntuple_diskusage(10*gib,10*gib-123,123)
child_code='from pathlib import Path; import time; Path("started").touch(); time.sleep(30)'
with patch.object(u.shutil,'disk_usage',side_effect=[high,low]):
    try:
        u.run_process([sys.executable,'-c',child_code],root/'low.log',u.StopLatch(),10,root,space_floor=gib)
    except u.UpdateError as e:
        assert 'DISK_HEADROOM' in str(e) and 'available_bytes=123' in str(e),str(e)
    else:
        raise AssertionError('disk pressure not detected')
assert (root/'started').is_file()
"""
            result=subprocess.run([sys.executable,"-I","-B","-c",code,str(root)],cwd="/tmp",
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,**kw)
            self.assertEqual(result.returncode,0,result.stderr.decode())

    def test_root_rejected_before_process(self):
        with patch.object(u.os,"geteuid",return_value=0):
            with self.assertRaisesRegex(u.UpdateError,"STEAMCMD_ROOT_FORBIDDEN"):
                u.run_process(["/bin/false"],Path("/invalid"),u.StopLatch(),1,Path("/tmp"))

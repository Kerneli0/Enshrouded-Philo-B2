import hashlib
import io
import json
import tarfile
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from runtime.b2 import update as u, data_protection as d
from test_update import BUILD, installed, write, success

class PublicInstallTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=Path(td.name).resolve()
        self.latch=u.StopLatch()
        self.target={"buildid":BUILD,"depot_manifest":"123"}
        self.calls=[]
        self.patches=[
            patch.object(d,"download_bootstrap",side_effect=lambda p,latch:(write(p,b"archive") or "hash")),
            patch.object(u,"query_target",side_effect=lambda *a,**kw:self.target),
            patch.object(u,"run",side_effect=self.worker),
            patch.object(d,"require_space"),
        ]
        for p in self.patches:p.start();self.addCleanup(p.stop)
    def worker(self,stage,state,latch,**kw):
        self.calls.append(kw)
        self.assertTrue(not (stage/"savegame").exists())
        self.assertTrue(not (stage/"enshrouded_server.json").exists())
        installed(stage,build=self.target["buildid"])
        write(stage/"steamcmd/steamcmd.sh",b"#!/bin/sh\n");(stage/"steamcmd/steamcmd.sh").chmod(0o755)
        write(stage/"enshrouded_server_data"/"data.bin",b"game")
        return u.inspect_install(stage,expected_build=self.target["buildid"],expected_depot="123")
    def update(self,mode="repair",validate="0"):
        return u.update_game(self.root,mode=mode,validate=validate,latch=self.latch)
    def add_legacy_sdk_aliases(self):
        aliases = [self.root/f".steam/sdk{bits}/steamservice.so" for bits in (32, 64)]
        for alias in aliases:
            alias.symlink_to("steamclient.so")
        return aliases

    def test_legacy_sdk_aliases_can_be_replaced_without_touching_world_or_config(self):
        self.update()
        aliases = self.add_legacy_sdk_aliases()
        world = self.root/"savegame/world0.ksd"
        write(world,b"old-world")
        config = self.root/"enshrouded_server.json"
        before = config.read_bytes()
        self.target = {"buildid": BUILD+1, "depot_manifest": "123"}

        self.assertEqual(self.update(mode="auto",validate="1")["buildid"],BUILD+1)
        self.assertEqual(self.calls[-1]["kind"],"install")
        self.assertTrue(all(not os.path.lexists(alias) for alias in aliases))
        self.assertEqual(world.read_bytes(),b"old-world")
        self.assertEqual(config.read_bytes(),before)
        with tarfile.open(next((self.root/".philo/backups").glob("*.tar.gz"))) as archive:
            self.assertEqual(archive.extractfile("savegame/world0.ksd").read(),b"old-world")

    def test_interrupted_sdk_directory_swap_restores_the_legacy_aliases(self):
        self.update()
        aliases = self.add_legacy_sdk_aliases()
        old = u.inspect_install(self.root)
        self.target = {"buildid": BUILD+1, "depot_manifest": "123"}
        move = d.move

        def interrupt_after_sdk(src,dst):
            if dst == self.root/"enshrouded_server.exe":
                self.assertTrue(all(not os.path.lexists(alias) for alias in aliases))
                raise KeyboardInterrupt()
            move(src,dst)

        with patch.object(d,"move",side_effect=interrupt_after_sdk):
            with self.assertRaises(KeyboardInterrupt):
                self.update(mode="auto",validate="1")
        with d.instance_lock(self.root):
            d.recover(self.root)
        self.assertEqual(u.inspect_install(self.root),old)
        self.assertEqual([os.readlink(alias) for alias in aliases],["steamclient.so"]*2)

    def test_legacy_sdk_tree_without_inventory_is_recoverable(self):
        self.update()
        self.add_legacy_sdk_aliases()
        (self.root/".philo/assets.json").unlink()
        self.target = {"buildid": BUILD+1, "depot_manifest": "123"}

        self.assertEqual(self.update(mode="auto",validate="1")["buildid"],BUILD+1)
        backups = self.root/".philo/recovered-assets"
        for bits in (32,64):
            alias, = backups.glob(f"*/.steam/sdk{bits}/steamservice.so")
            self.assertEqual(os.readlink(alias),"steamclient.so")
            self.assertTrue((alias.parent/"steamclient.so").is_file())

    def test_legacy_sdk_tree_missing_from_former_paths_is_preserved(self):
        self.update()
        self.add_legacy_sdk_aliases()
        inventory_path = self.root/".philo/assets.json"
        inventory = d.json_read(inventory_path)
        inventory["paths"] = [name for name in inventory["paths"] if not name.startswith(".steam/sdk64")]
        d.json_write(inventory_path,inventory)
        self.target = {"buildid": BUILD+1, "depot_manifest": "123"}

        self.assertEqual(self.update(mode="auto",validate="1")["buildid"],BUILD+1)
        self.assertFalse((self.root/".philo/work").exists())
        alias, = (self.root/".philo/recovered-assets").glob("*/.steam/sdk64/steamservice.so")
        self.assertEqual(os.readlink(alias),"steamclient.so")
        self.assertTrue((alias.parent/"steamclient.so").is_file())

    def test_sdk_links_outside_the_legacy_shape_still_abort_the_update(self):
        self.update()
        old = u.inspect_install(self.root)
        sdk = self.root/".steam/sdk64"
        bad_alias = sdk/"steamservice.so"
        bad_alias.symlink_to("./steamclient.so")
        with self.assertRaisesRegex(u.UpdateError,"^UNSAFE_ASSET_OR_SAVE$"):
            self.update(mode="auto",validate="1")
        self.assertEqual(os.readlink(bad_alias),"./steamclient.so")
        self.assertEqual(u.inspect_install(self.root),old)
        bad_alias.unlink()

        def staged_link(stage,*args,**kwargs):
            result = self.worker(stage,*args,**kwargs)
            (stage/".steam/sdk64/steamservice.so").symlink_to("steamclient.so")
            return result

        with patch.object(u,"run",side_effect=staged_link):
            with self.assertRaisesRegex(u.UpdateError,"^UNSAFE_ASSET_OR_SAVE$"):
                self.update(mode="auto",validate="1")
        self.assertEqual(u.inspect_install(self.root),old)

    def test_auto_update_rejects_case_equivalent_internal_and_overlapping_paths(self):
        self.update()
        path = self.root/"enshrouded_server.json"
        original = json.loads(path.read_text())
        for config_paths in ({"saveDirectory": "./.PHILO/world"},
                             {"saveDirectory": "./world", "logDirectory": "./World/logs"}):
            with self.subTest(paths=config_paths):
                path.write_text(json.dumps({**original, **config_paths}))
                with self.assertRaisesRegex(u.UpdateError,"^UNSAFE_CONFIG_PATH$"):
                    self.update(mode="auto",validate="1")
                self.assertEqual(len(self.calls),1)

    def test_case_equivalent_existing_world_is_saved_in_the_protection_archive(self):
        self.update()
        path = self.root/"enshrouded_server.json"
        data = json.loads(path.read_text())
        data["saveDirectory"] = "./existingworld/subworld"
        path.write_text(json.dumps(data))
        write(self.root/"ExistingWorld/SubWorld/world0.ksd",b"existing-world")

        self.assertEqual(self.update(mode="auto",validate="1")["buildid"],BUILD)
        with tarfile.open(next((self.root/".philo/backups").glob("*.tar.gz"))) as archive:
            self.assertEqual(archive.extractfile("ExistingWorld/SubWorld/world0.ksd").read(),b"existing-world")

    def test_ambiguous_or_linked_case_equivalent_world_is_rejected(self):
        self.update()
        path = self.root/"enshrouded_server.json"
        data = json.loads(path.read_text())
        data["saveDirectory"] = "./existingworld"
        path.write_text(json.dumps(data))
        (self.root/"ExistingWorld").symlink_to("savegame")
        with self.assertRaisesRegex(u.UpdateError,"^UNSAFE_CONFIG_PATH$"):
            self.update(mode="auto",validate="1")
        (self.root/"ExistingWorld").unlink()
        (self.root/"ExistingWorld").mkdir()
        (self.root/"existingworld").mkdir()
        with self.assertRaisesRegex(u.UpdateError,"^UNSAFE_CONFIG_PATH$"):
            self.update(mode="auto",validate="1")
        self.assertEqual(len(self.calls),1)

    def test_fresh_and_same_build_noop(self):
        self.assertEqual(self.update()["buildid"],BUILD)
        self.assertTrue((self.root/"enshrouded_server.json").is_file())
        cfg=(self.root/"enshrouded_server.json").read_bytes()
        self.assertNotIn(b"GENERATE_FRESH_ROLE_PASSWORD",cfg)
        self.assertEqual(self.update()["buildid"],BUILD)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(cfg,(self.root/"enshrouded_server.json").read_bytes())
    def test_existing_bad_config_never_reports_maintenance_success(self):
        self.update()
        p=self.root/"enshrouded_server.json"
        write(self.root/"savegame/world",b"SAVE")
        for payload in (b"",b"{broken",b"{}"):
            p.write_bytes(payload)
            with self.assertRaisesRegex(u.UpdateError,"CONFIG_RESTORE_REQUIRED"):
                self.update()
            self.assertEqual(p.read_bytes(),payload)
            self.assertEqual((self.root/"savegame/world").read_bytes(),b"SAVE")
        self.assertEqual(len(self.calls),1)

    def test_auto_update_allows_panel_config_repair(self):
        from runtime.b2 import config
        self.update()
        path=self.root/"enshrouded_server.json"
        data=json.loads(path.read_text());data["slotCount"]=0;path.write_text(json.dumps(data))
        self.assertEqual(self.update(mode="auto")["buildid"],BUILD)
        config.create_or_merge_config(self.root,{"SERVER_PORT":"15640","MAX_PLAYERS":"8"})
        self.assertEqual(json.loads(path.read_text())["slotCount"],8)

    def test_removed_known_root_is_recoverable_not_live(self):
        original=self.worker
        def first(stage,state,latch,**kw):
            result=original(stage,state,latch,**kw)
            write(stage/"old.dll",b"OLD")
            return result
        with patch.object(u,"run",side_effect=first):self.update()
        self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        def newer(stage,state,latch,**kw):
            result=original(stage,state,latch,**kw)
            (stage/"old.dll").unlink(missing_ok=True)
            return result
        with patch.object(u,"run",side_effect=newer):self.update()
        self.assertFalse((self.root/"old.dll").exists())
        recovered=list((self.root/".philo/recovered-assets").rglob("old.dll"))
        self.assertEqual([p.read_bytes() for p in recovered],[b"OLD"])

    def test_removed_root_rollback_after_interrupted_swap(self):
        original=self.worker
        def first(stage,state,latch,**kw):
            result=original(stage,state,latch,**kw);write(stage/"a-old.dll",b"OLD")
            return result
        with patch.object(u,"run",side_effect=first):self.update()
        self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        def newer(stage,state,latch,**kw):
            result=original(stage,state,latch,**kw);(stage/"a-old.dll").unlink(missing_ok=True)
            return result
        real=d.move
        def interrupt(src,dst):
            if Path(dst)==self.root/"enshrouded_server.exe":raise KeyboardInterrupt()
            return real(src,dst)
        with patch.object(u,"run",side_effect=newer),patch.object(d,"move",side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):self.update()
        self.assertFalse((self.root/"a-old.dll").exists())
        d.recover(self.root)
        self.assertEqual((self.root/"a-old.dll").read_bytes(),b"OLD")
        self.assertEqual(u.inspect_install(self.root)["buildid"],BUILD)

    def test_completed_update_survives_deferred_temp_cleanup(self):
        self.update()
        with patch.object(d,"remove_owned_trash",side_effect=OSError("busy")):
            self.assertEqual(self.update()["buildid"],BUILD)
        self.assertTrue(list((self.root/".philo").glob("discard-*")))
        d.recover(self.root)
        self.assertFalse(list((self.root/".philo").glob("discard-*")))

    def test_committed_game_survives_failed_work_retirement(self):
        self.update();self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        move=d.move
        def fail_retirement(src,dst):
            if Path(src)==self.root/".philo/work":raise OSError("busy")
            return move(src,dst)
        with patch.object(d,"move",side_effect=fail_retirement):
            self.assertEqual(self.update()["buildid"],BUILD+1)
            self.assertEqual(json.loads((self.root/".philo/work/journal.json").read_text())["phase"],"committed")
        d.recover(self.root)
        self.assertFalse((self.root/".philo/work").exists())
        self.assertEqual(u.inspect_install(self.root)["buildid"],BUILD+1)

    def test_legacy_backup_and_unknown_archive_remain_intact(self):
        self.update()
        root=self.root/".philo/backups";root.mkdir(exist_ok=True)
        legacy=d.backup_world(self.root)
        receipt=legacy.with_name(legacy.name.removesuffix(".tar.gz")+".json")
        d.json_write(receipt,{"format":"philo-update-protection-1","archive":legacy.name})
        original=legacy.read_bytes();unknown=root/"manual.tar.gz";write(unknown,b"manual")
        for _ in range(4):d.backup_world(self.root)
        d.retain_backups(self.root)
        self.assertEqual(legacy.read_bytes(),original)
        self.assertEqual(unknown.read_bytes(),b"manual")
        self.assertEqual(len(list(root.glob("philo-protection-*.tar.gz"))),4)

    def test_replaced_archive_is_not_unlinked(self):
        self.update();backups=[d.backup_world(self.root) for _ in range(4)]
        verify=d.verify_backup
        def replace(receipt,archive):
            identity=verify(receipt,archive)
            if archive==backups[0]:
                replacement=archive.with_suffix(".replacement");write(replacement,b"USER")
                os.replace(replacement,archive)
            return identity
        with patch.object(d,"verify_backup",side_effect=replace):d.retain_backups(self.root)
        self.assertEqual(backups[0].read_bytes(),b"USER")

    def test_noop_cleanup_does_not_follow_temporary_symlinks(self):
        self.update()
        keep=self.root/"user-note";keep.write_bytes(b"KEEP")
        def query(meta,*args,**kw):
            (meta/"link").symlink_to(keep)
            return self.target
        with patch.object(u,"query_target",side_effect=query):
            self.assertEqual(self.update()["buildid"],BUILD)
        self.assertEqual(keep.read_bytes(),b"KEEP")
        self.assertFalse(list((self.root/".philo").glob("discard-*")))

    def test_unknown_discard_is_not_deleted(self):
        unknown=self.root/".philo"/("discard-"+"a"*32)
        write(unknown/"keep",b"USER");(self.root/".philo").chmod(0o700)
        d.recover(self.root)
        self.assertEqual((unknown/"keep").read_bytes(),b"USER")

    def test_unknown_prejournal_work_is_quarantined(self):
        work=self.root/".philo/work"
        write(work/"unknown",b"USER");(self.root/".philo").chmod(0o700)
        d.recover(self.root)
        self.assertFalse(work.exists())
        self.assertEqual([p.read_bytes() for p in (self.root/".philo/recovered-transactions").rglob("unknown")],[b"USER"])

    def test_verified_backup_receipt_and_tampered_preservation(self):
        self.update();p=self.root/"savegame/world";write(p,b"SAVE")
        backups=[d.backup_world(self.root) for _ in range(5)]
        receipt=backups[0].with_name(backups[0].name.removesuffix(".tar.gz")+".json")
        self.assertEqual(json.loads(receipt.read_text())["sha256"],hashlib.sha256(backups[0].read_bytes()).hexdigest())
        with backups[0].open("ab") as out:out.write(b"TAMPER")
        d.retain_backups(self.root)
        self.assertTrue(backups[0].exists())
        self.assertFalse(backups[1].exists())
        self.assertTrue(all(p.exists() for p in backups[2:]))

    def test_reinstall_preserves_world_password_and_custom_file(self):
        self.update()
        cfg=(self.root/"enshrouded_server.json").read_bytes()
        write(self.root/"savegame"/"world",b"SAVE")
        write(self.root/"enshrouded_server_data"/"user.note",b"unique")
        write(self.root/"unrelated.txt",b"user")
        self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        self.assertEqual(self.update()["buildid"],BUILD+1)
        self.assertEqual((self.root/"savegame"/"world").read_bytes(),b"SAVE")
        self.assertEqual((self.root/"enshrouded_server.json").read_bytes(),cfg)
        self.assertEqual((self.root/"unrelated.txt").read_bytes(),b"user")
        self.assertTrue(any(p.read_bytes()==b"unique" for p in (self.root/".philo"/"recovered-assets").rglob("user.note")))
        self.assertEqual(len(list((self.root/".philo"/"backups").glob("*.tar.gz"))),1)
    def test_validation_does_not_retain_managed_assets_for_one_unknown_file(self):
        self.update()
        write(self.root/"enshrouded_server_data"/"notes"/"user.note",b"unique")
        write(self.root/"savegame"/"world",b"SAVE")
        cfg=(self.root/"enshrouded_server.json").read_bytes()
        for _ in range(2):
            self.assertEqual(self.update(validate="1")["buildid"],BUILD)
        recovered=self.root/".philo/recovered-assets"
        files=sorted(p.relative_to(recovered).as_posix().split("/",1)[1]
                     for p in recovered.rglob("*") if p.is_file())
        self.assertEqual(files,["enshrouded_server_data/notes/user.note"])
        self.assertEqual(next(recovered.rglob("user.note")).read_bytes(),b"unique")
        self.assertEqual((self.root/"savegame/world").read_bytes(),b"SAVE")
        self.assertEqual((self.root/"enshrouded_server.json").read_bytes(),cfg)

    def test_legacy_without_inventory_preserves_previous_assets(self):
        self.update()
        (self.root/".philo/assets.json").unlink()
        self.update(validate="1")
        recovered=self.root/".philo/recovered-assets"
        self.assertTrue(list(recovered.rglob("enshrouded_server.exe")))

    def test_validate_forces_worker(self):
        self.update();self.update(validate="1")
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.calls[-1]["validate"],"1")
        self.assertEqual(self.calls[-1]["kind"],"refresh")
    def test_public_validation_with_limited_free_space(self):
        self.update()
        cfg=(self.root/"enshrouded_server.json").read_bytes()
        write(self.root/"savegame/world",b"SAVE")
        self.patches[-1].stop()  # exercise the real disk check
        gib=1024**3
        with patch.object(d.shutil,"disk_usage",return_value=d.shutil._ntuple_diskusage(16*gib,12*gib,4*gib)):
            self.assertEqual(self.update(validate="1")["buildid"],BUILD)
        self.assertEqual(self.calls[-1]["kind"],"refresh")
        self.assertEqual(self.calls[-1]["validate"],"1")
        self.assertEqual((self.root/"savegame/world").read_bytes(),b"SAVE")
        self.assertEqual((self.root/"enshrouded_server.json").read_bytes(),cfg)

    def test_fresh_install_uses_steam_target_size_not_fixed_sixteen_gib(self):
        gib=1024**3
        self.target["size_bytes"]=8*gib
        self.patches[-1].stop()
        with patch.object(d.shutil,"disk_usage",return_value=d.shutil._ntuple_diskusage(58*gib,44*gib,14*gib)):
            self.assertEqual(self.update(mode="install")["buildid"],BUILD)
        self.assertEqual(self.calls[-1]["kind"],"install")

    def test_target_growth_reports_required_space_and_preserves_game(self):
        self.update()
        old=u.inspect_install(self.root)
        write(self.root/"savegame/world",b"SAVE")
        gib=1024**3
        self.target={"buildid":BUILD+1,"depot_manifest":"123","size_bytes":12*gib}
        self.patches[-1].stop()
        with patch.object(d.shutil,"disk_usage",return_value=d.shutil._ntuple_diskusage(20*gib,10*gib,10*gib)):
            with self.assertRaisesRegex(u.UpdateError,r"DISK_HEADROOM .*available_bytes=10737418240 .*required_bytes=13958643712"):
                self.update()
        self.assertEqual(len(self.calls),1)
        self.assertEqual(u.inspect_install(self.root),old)
        self.assertEqual((self.root/"savegame/world").read_bytes(),b"SAVE")
        self.assertFalse((self.root/".philo/work").exists())

    def test_failed_worker_retains_original(self):
        self.update()
        old=u.inspect_install(self.root)
        self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        with patch.object(u,"run",side_effect=u.UpdateError("STEAMCMD_FAILED")):
            with self.assertRaises(u.UpdateError):self.update()
        self.assertEqual(u.inspect_install(self.root),old)

    def test_successful_retry_keeps_bounded_logs_after_staging_cleanup(self):
        def worker(stage,state,latch,**kw):
            write(state/"steam-123-1.log",b"old progress\n"+b"x"*16384+b"state is 0x402 after update job.\n")
            write(state/"steam-123-2.log",b"Success! App '2278520' fully installed.\n")
            return self.worker(stage,state,latch,**kw)
        with patch.object(u,"run",side_effect=worker):
            self.assertEqual(self.update()["buildid"],BUILD)
        self.assertFalse((self.root/".philo/work").exists())
        log=(self.root/".philo/last-steam-retry.log").read_bytes()
        self.assertNotIn(b"old progress",log)
        self.assertIn(b"steam-123-1.log",log)
        self.assertIn(b"state is 0x402 after update job.",log)
        self.assertIn(b"steam-123-2.log",log)
        self.assertIn(b"Success! App '2278520' fully installed.",log)
        self.assertLessEqual(len(log),2*16384+128)

    def test_exhausted_retry_keeps_both_logs_and_latest_raw_error(self):
        def worker(stage,state,latch,**kw):
            for attempt in (1,2):
                path=state/f"steam-123-{attempt}.log"
                write(path,f"failed attempt {attempt}\n".encode())
                os.utime(path,(attempt,attempt))
            raise u.UpdateError("STEAMCMD_FAILED")
        with patch.object(u,"run",side_effect=worker):
            with self.assertRaisesRegex(u.UpdateError,"^STEAMCMD_FAILED$"):self.update()
        self.assertFalse((self.root/".philo/work").exists())
        log=(self.root/".philo/last-steam-retry.log").read_bytes()
        self.assertIn(b"failed attempt 1",log)
        self.assertIn(b"failed attempt 2",log)
        self.assertEqual((self.root/".philo/last-update-error.log").read_bytes(),b"failed attempt 2\n")

    def test_empty_second_attempt_does_not_discard_the_first_log(self):
        def worker(stage,state,latch,**kw):
            write(state/"steam-123-1.log",b"first error\n")
            write(state/"steam-123-2.log",b"")
            raise u.UpdateError("STEAMCMD_FAILED")
        with patch.object(u,"run",side_effect=worker):
            with self.assertRaisesRegex(u.UpdateError,"^STEAMCMD_FAILED$"):self.update()
        log=(self.root/".philo/last-steam-retry.log").read_bytes()
        self.assertIn(b"first error",log)
        self.assertIn(b"steam-123-2.log",log)
        self.assertIn(b"[SteamCMD output unavailable]",log)

    def test_backup_failure_and_space_failure(self):
        self.update();old=u.inspect_install(self.root);self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        for name in ("backup_world","require_space"):
            with patch.object(d,name,side_effect=u.UpdateError("FAIL")):
                with self.assertRaises(u.UpdateError):self.update()
            self.assertEqual(u.inspect_install(self.root),old)
        self.assertEqual(len(self.calls),1)
    def test_commit_interrupt_rolls_back_and_retries(self):
        self.update();old=u.inspect_install(self.root);self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        real=os.replace;fired=False
        def fail(src,dst):
            nonlocal fired
            if Path(dst)==self.root/"enshrouded_server.exe" and not fired:
                fired=True;raise KeyboardInterrupt()
            return real(src,dst)
        with patch.object(d.os,"replace",side_effect=fail):
            with self.assertRaises(KeyboardInterrupt):self.update()
        with d.instance_lock(self.root):d.recover(self.root)
        self.assertTrue(fired)
        self.assertEqual(u.inspect_install(self.root),old)
        self.assertEqual(self.update()["buildid"],BUILD+1)
    def test_dangerous_save_path(self):
        self.update()
        p=self.root/"enshrouded_server.json"
        cfg=json.loads(p.read_text());cfg["saveDirectory"]="../outside";p.write_text(json.dumps(cfg))
        self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        with self.assertRaises((u.UpdateError,ValueError,RuntimeError)):self.update()
        self.assertEqual(len(self.calls),1)
    def test_lock_exclusion(self):
        with d.instance_lock(self.root):
            with self.assertRaises(u.UpdateError):self.update()
    def test_symlink_world_refused(self):
        self.update()
        (self.root/"savegame").symlink_to("/tmp",target_is_directory=True)
        self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        with self.assertRaises((u.UpdateError,RuntimeError)):self.update()
        self.assertEqual(len(self.calls),1)

    def test_retention_and_custom_world_archive(self):
        self.update()
        p=self.root/"enshrouded_server.json"
        cfg=json.loads(p.read_text());cfg["saveDirectory"]="./custom/worlds";p.write_text(json.dumps(cfg))
        write(self.root/"custom/worlds/one",b"custom-world")
        write(self.root/".steam/compatdata/2278520/pfx/file",b"prefix")
        write(self.root/".philo/backups/my-backup.tar.gz",b"USER")
        for i in range(4):
            self.target={"buildid":BUILD+i+1,"depot_manifest":"123"};self.update()
        backups=list((self.root/".philo/backups").glob("philo-protection-*.tar.gz"))
        self.assertEqual(len(backups),3)
        with tarfile.open(backups[-1]) as t:
            self.assertEqual(t.extractfile("custom/worlds/one").read(),b"custom-world")
            self.assertEqual(t.extractfile("enshrouded_server.json").read(),p.read_bytes())
        self.assertEqual((self.root/".philo/backups/my-backup.tar.gz").read_bytes(),b"USER")
        self.assertEqual((self.root/".steam/compatdata/2278520/pfx/file").read_bytes(),b"prefix")
    def test_cancel_before_commit(self):
        self.update();old=u.inspect_install(self.root)
        self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        def cancelled(*args,**kw):
            result=self.worker(*args,**kw);self.latch.request();return result
        with patch.object(u,"run",side_effect=cancelled):
            with self.assertRaises(u.UpdateError):self.update()
        self.assertEqual(u.inspect_install(self.root),old)
    def test_existing_damage_repair_same_build(self):
        self.update();(self.root/"enshrouded_server.exe").write_bytes(b"broken")
        self.assertEqual(self.update()["buildid"],BUILD)
        self.assertEqual(self.calls[-1]["kind"],"install")
    def test_commit_finished_recovery_after_previous_preservation(self):
        self.update()
        write(self.root/"enshrouded_server_data"/"user.note",b"unique")
        self.target={"buildid":BUILD+1,"depot_manifest":"123"}
        real=d.json_write
        def fail(path,value):
            if path==self.root/".philo/assets.json":raise KeyboardInterrupt()
            real(path,value)
        with patch.object(d,"json_write",side_effect=fail):
            with self.assertRaises(KeyboardInterrupt):self.update()
        with d.instance_lock(self.root):d.recover(self.root)
        self.assertEqual(u.inspect_install(self.root)["buildid"],BUILD+1)
        self.assertTrue(any(p.read_bytes()==b"unique" for p in (self.root/".philo/recovered-assets").rglob("user.note")))
    def test_recover_before_journal(self):
        work=self.root/".philo/work/previous/.steam";work.mkdir(parents=True,mode=0o700)
        (self.root/".philo").chmod(0o700)
        with d.instance_lock(self.root):d.recover(self.root)
        self.assertFalse(work.exists())

class PublicWorkerIntegration(unittest.TestCase):
    @unittest.skipIf(os.geteuid()==0,"production SteamCMD cannot run as root")
    def test_real_worker_pipeline_with_stub_steam(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            calls=[]
            def bootstrap_archive(p,latch):
                with tarfile.open(p,"w:gz") as t:
                    for n in ("steamcmd.sh","linux32/steamcmd"):
                        info=tarfile.TarInfo(n);info.size=1;info.mode=0o755
                        t.addfile(info,io.BytesIO(b"x"))
                return hashlib.sha256(p.read_bytes()).hexdigest()
            def run_fake(argv,log,latch,timeout,cwd,**kw):
                calls.append(argv)
                self.assertLess(argv.index("windows"),argv.index("+login"))
                if "+app_info_print" in argv:
                    log.write_text('Connecting anonymously to Steam Public...OK\nWaiting for user info...OK\n"2278520" {"depots" {"branches" {"public" {"buildid" "26430253"}} "2278521" {"config" {"oslist" "windows"} "manifests" {"public" {"gid" "123"}}}}}\n')
                    return u.ProcessResult(0,"EXITED")
                self.assertEqual(argv[argv.index("+app_update")+1],"2278520")
                self.assertEqual(argv[argv.index("+force_install_dir")+1],str(cwd))
                installed(cwd)
                return success(log)
            # Disk policy isn't under test here; actual worker still checks state,
            # real bootstrap extraction, ACF/PE/SDK, metadata and result logs.
            with patch.object(d,"download_bootstrap",side_effect=bootstrap_archive),patch.object(u,"run_process",side_effect=run_fake),patch.object(u,"PUBLIC_DISK_RESERVE",0):
                self.assertEqual(u.update_game(root,mode="repair",validate="0",latch=u.StopLatch())["buildid"],BUILD)
                self.assertEqual(u.update_game(root,mode="repair",validate="1",latch=u.StopLatch())["buildid"],BUILD)
                self.assertEqual(len(calls),4)
                self.assertIn("validate",calls[-1])
                self.assertEqual(u.inspect_install(root)["buildid"],BUILD)

if __name__=="__main__":unittest.main()

import copy
import importlib
import io
import json
import os
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import patch
from runtime.b2 import config, data_protection, update
from runtime.b2.lifecycle import StopLatch, Result
from test_update import installed, BUILD

ROOT = Path(__file__).resolve().parents[1]
EGG = ROOT / "tests/fixtures/eggs/Philo-B2-v1.0.2-egg.json"
TEMPLATE = ROOT / "image/schema/native-template.sanitized.json"

class PublicEgg(unittest.TestCase):
    def test_rc1_keeps_the_published_egg_contract_and_matches_the_image_command(self):
        baseline = json.loads(EGG.read_text())
        candidate = json.loads((ROOT / "tests/fixtures/eggs/Philo-B2-v1.1.0-rc1-egg.json").read_text())
        self.assertEqual(list(candidate["docker_images"].values()), ["~local/philo-b2:v1.1.0-rc1"])
        install = candidate["scripts"]["installation"]
        self.assertEqual(install["container"], "local/philo-b2-installer:v1.1.0-rc1")
        self.assertEqual(len(candidate["variables"]), 27)
        dockerfile = (ROOT / "image/Dockerfile").read_text()
        runtime = dockerfile.split("FROM common AS runtime", 1)[1].split("FROM common AS installer", 1)[0]
        cmd, = [json.loads(line.removeprefix("CMD ")) for line in runtime.splitlines() if line.startswith("CMD ")]
        self.assertEqual(shlex.split(candidate["startup"]),cmd)
        for key in ("_comment", "name", "docker_images", "startup"):
            baseline[key] = candidate[key]
        baseline["scripts"]["installation"]["container"] = install["container"]
        self.assertEqual(baseline, candidate)

    def test_ptdl_v2_native_installer_and_core_vars(self):
        egg=json.loads(EGG.read_text())
        self.assertEqual(egg["meta"]["version"],"PTDL_v2")
        self.assertIn("steam_disk_space",egg["features"])
        self.assertEqual(egg["config"]["stop"],"^C")
        self.assertEqual(json.loads(egg["config"]["startup"])["done"],"B2_READY: HostOnline")
        self.assertEqual(json.loads(egg["config"]["files"]),{})
        self.assertEqual(egg["startup"],"/opt/b2/supervisor.py")
        self.assertIn("exec /opt/b2/install.sh",egg["scripts"]["installation"]["script"])
        self.assertNotIn("exit 77",egg["scripts"]["installation"]["script"])
        self.assertEqual(egg["scripts"]["installation"]["container"],"ghcr.io/kerneli0/enshrouded-philo-b2-installer:v1.0.2")
        self.assertIn("ghcr.io/kerneli0/enshrouded-philo-b2:v1.0.2",egg["docker_images"].values())
        variables={v["env_variable"]:v for v in egg["variables"]}
        self.assertEqual(len(variables),len(egg["variables"]))
        for k in ["SRV_NAME","MAX_PLAYERS","SRV_PW","SRV_PW2","SRV_PW3","SRV_PW4","AUTO_UPDATE","VALIDATE","B2_CONFIG_MODE","GAME_PRESET","TEXT_CHAT","VOICE_CHAT","RESOURCE_RATE","COMBAT_XP"]:
            self.assertTrue(variables[k]["user_editable"] and variables[k]["user_viewable"],k)
        for k in ["SRCDS_APPID","WINDOWS_INSTALL"]:
            self.assertFalse(variables[k]["user_editable"] or variables[k]["user_viewable"],k)
        self.assertEqual(variables["MAX_PLAYERS"]["default_value"],"inherit")
        self.assertEqual(variables["AUTO_UPDATE"]["default_value"],"0")
        self.assertTrue(all(variables[k]["default_value"]=="inherit" for k in ["SRV_PW","SRV_PW2","SRV_PW3","SRV_PW4"]))
    def test_numeric_switches_use_pterodactyl_numeric_payload(self):
        """Numeric switch rules must not request the Panel's true/false string payload."""
        egg=json.loads(EGG.read_text())
        variables={v["env_variable"]:v for v in egg["variables"]}
        # Panel renders in:0,1 as a switch; a string rule changes its
        # submitted values to "true"/"false" (incompatible with the runtime).
        for key in ("AUTO_UPDATE","VALIDATE"):
            with self.subTest(variable=key):
                rules=variables[key]["rules"].split("|")
                self.assertIn("required",rules)
                self.assertIn("in:0,1",rules)
                self.assertNotIn("string",rules)
                self.assertEqual(variables[key]["default_value"],"0")

    def test_wings_install_command_not_duplicated_by_image_entrypoint(self):
        docker=(ROOT/"image/Dockerfile").read_text()
        stage=docker.split("FROM common AS installer",1)[1]
        self.assertIn("ENTRYPOINT []",stage)
        self.assertNotIn('ENTRYPOINT ["/bin/bash"]',stage)
    def test_image_does_not_ship_private_gate(self):
        docker=(ROOT/"image/Dockerfile").read_text()
        self.assertNotIn("release_gate.py",docker)
        self.assertIn("runtime_ready.py",docker)

class PublicConfig(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=Path(td.name).resolve()
        self.path=self.root/"enshrouded_server.json"
        config.create_initial_config(self.root)
        self.env={"SERVER_PORT":"28441","B2_CONFIG_MODE":"panel"}
    def read(self):return json.loads(self.path.read_text())
    def write(self,c):self.path.write_text(json.dumps(c))
    def merge(self,**env):
        self.assertTrue(hasattr(config,"create_or_merge_config"),"public config merge missing")
        return config.create_or_merge_config(self.root,{**self.env,**env})
    def test_fresh_roles_and_distinct_random_passwords(self):
        data=self.read()
        self.assertEqual([g["name"] for g in data["userGroups"]],["Admin","Friend","Guest","Visitor"])
        pw=[g["password"] for g in data["userGroups"]]
        self.assertEqual(len(set(pw)),4)
        self.assertTrue(all(p and not p.startswith("GENERATE_") for p in pw))
    def test_named_roles_not_indices_and_unknown_fields(self):
        data=self.read()
        data["userGroups"].reverse()
        custom=copy.deepcopy(data["userGroups"][0]);custom.update(name="Custom",password="custom-secret",reservedSlots=1,extra=True)
        data["userGroups"].insert(1,custom)
        data["futureField"]={"keep":True};data["bannedAccounts"]=["banned-fixture"]
        data["gameSettings"]["futureSetting"]=42
        self.write(data)
        result=self.merge(SRV_NAME="通用服",MAX_PLAYERS="12",SRV_PW="a-secret",SRV_PW2="b-secret",SRV_PW3="c-secret",SRV_PW4="d-secret")
        after=self.read()
        self.assertEqual(after["queryPort"],28441)
        self.assertEqual((after["name"],after["slotCount"]),("通用服",12))
        self.assertEqual({g["name"]:g["password"] for g in after["userGroups"]},{"Admin":"a-secret","Friend":"b-secret","Guest":"c-secret","Visitor":"d-secret","Custom":"custom-secret"})
        self.assertEqual(after["userGroups"][1],custom)
        self.assertEqual(after["futureField"],data["futureField"])
        self.assertEqual(after["gameSettings"]["futureSetting"],42)
        self.assertEqual(after["bannedAccounts"],data["bannedAccounts"])
        self.assertNotIn("a-secret",repr(result))
    def test_file_mode_only_allocated_port_and_bind(self):
        data=self.read();data["ip"]="127.0.0.1";data["queryPort"]=1337
        data["gameSettings"]["playerHealthFactor"]=1.23456;data["name"]="Restored"
        self.write(data)
        self.merge(B2_CONFIG_MODE="file",SRV_NAME="ignored",MAX_PLAYERS="999",SRV_PW="ignored",GAME_PRESET="Survival")
        data.update(ip="0.0.0.0",queryPort=28441)
        self.assertEqual(self.read(),data)
    def test_inherit_preserves_password_and_config_on_noop(self):
        self.merge();before=self.path.read_bytes()
        self.merge(SRV_NAME="inherit",MAX_PLAYERS="inherit",SRV_PW="inherit")
        self.assertEqual(self.path.read_bytes(),before)
    def test_egg_defaults_preserve_migrated_name_slots_passwords(self):
        env={v["env_variable"]:v["default_value"] for v in json.loads(EGG.read_text())["variables"]}
        data=self.read();data.update(name="Old world",slotCount=8);self.write(data)
        self.merge(**env)
        after=self.read()
        self.assertEqual((after["name"],after["slotCount"]),("Old world",8))
        self.assertEqual(after["userGroups"],data["userGroups"])
        self.path.unlink();self.merge(**env)
        self.assertEqual(self.read()["slotCount"],16)

    def test_public_gameplay_presets_and_units(self):
        self.merge(GAME_PRESET="Custom",TEXT_CHAT="1",VOICE_CHAT="0",RESOURCE_RATE="150",DAY_MIN="20",TOMBSTONE_MODE="NoTombstone")
        after=self.read()
        self.assertEqual(after["gameSettingsPreset"],"Custom")
        self.assertIs(after["enableTextChat"],True)
        self.assertIs(after["enableVoiceChat"],False)
        self.assertEqual(after["gameSettings"]["resourceDropStackAmountFactor"],1.5)
        self.assertEqual(after["gameSettings"]["dayTimeDuration"],1200000000000)
        self.assertEqual(after["gameSettings"]["tombstoneMode"],"NoTombstone")
    def test_non_custom_setting_is_deferred(self):
        original=self.read()
        result=self.merge(GAME_PRESET="Hard",RESOURCE_RATE="200")
        self.assertEqual(self.read()["gameSettings"]["resourceDropStackAmountFactor"],original["gameSettings"]["resourceDropStackAmountFactor"])
        self.assertIn("RESOURCE_RATE",result.deferred)
    def test_unsafe_path_invalid_value_and_duplicate_rollback(self):
        before=self.path.read_bytes()
        for env in ({"MAX_PLAYERS":"17"},{"SRV_PW":"12345"},{"SRV_PW":"same","SRV_PW2":"same"},{"RESOURCE_RATE":"900"}):
            with self.assertRaises(config.ConfigError):self.merge(**env)
            self.assertEqual(self.path.read_bytes(),before)
        data=self.read();data["saveDirectory"]="../other";self.write(data)
        before=self.path.read_bytes()
        with self.assertRaises(config.ConfigError):self.merge()
        self.assertEqual(self.path.read_bytes(),before)
    def test_legacy_role4_is_not_silently_renamed(self):
        data=self.read();data["userGroups"][-1]["name"]="Role 4";self.write(data)
        self.merge(SRV_PW4="inherit")
        self.assertEqual(self.read()["userGroups"][-1]["name"],"Role 4")
        before=self.path.read_bytes()
        with self.assertRaises(config.ConfigError):self.merge(SRV_PW4="new-pass")
        self.assertEqual(self.path.read_bytes(),before)
    def test_legacy_top_password_migration_left_to_game(self):
        data=self.read();del data["userGroups"];data["password"]="old-friend-password";self.write(data)
        self.merge(B2_CONFIG_MODE="file")
        after=self.read()
        self.assertNotIn("userGroups",after)
        self.assertEqual(after["password"],"old-friend-password")
    def test_missing_role_can_be_added_by_explicit_setting(self):
        data=self.read();data["userGroups"]=[g for g in data["userGroups"] if g["name"]!="Visitor"];self.write(data)
        self.merge(SRV_PW4="new-visitor")
        after=self.read()
        self.assertEqual(after["userGroups"][:-1],data["userGroups"])
        self.assertEqual(after["userGroups"][-1]["name"],"Visitor")
        self.assertEqual(after["userGroups"][-1]["password"],"new-visitor")
        self.assertIs(after["userGroups"][-1]["canEditWorld"],False)

class PublicRuntime(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup);self.root=Path(td.name).resolve()
        self.env={"SERVER_PORT":"28601","AUTO_UPDATE":"0","VALIDATE":"0","SRV_NAME":"native panel"}
        self.latch=StopLatch();self.lines=[]
    def module(self):
        self.assertTrue((ROOT/"image/runtime/b2/runtime_ready.py").exists(),"public runtime not implemented")
        return importlib.import_module("runtime.supervisor")
    def exercise(self, result=None):
        mod=self.module()
        with patch.object(mod.preflight,"check_runtime"),patch.object(mod,"run_lifecycle",return_value=result or Result("STOPPED",0,0,True,True,False)) as game:
            code=mod.run_server(self.root,self.env,self.latch,emit=self.lines.append)
            return code,game
    def test_normal_start_without_steam_query_or_permit(self):
        installed(self.root,build=BUILD+5)
        mod=self.module()
        with patch.object(mod.data_protection,"update_game_locked",side_effect=AssertionError("unexpected update")):
            rc,game=self.exercise()
        self.assertEqual(rc,0);game.assert_called_once()
        self.assertEqual(json.loads((self.root/"enshrouded_server.json").read_text())["queryPort"],28601)
        self.assertIn("B2_INSTALL_OK BUILD_ID="+str(BUILD+5),self.lines)
        self.assertNotIn("B2_READY: HostOnline",self.lines) # real lifecycle alone may report online

    def test_internal_proton_prefix_keeps_the_exact_linux_path(self):
        old = self.root/".steam/CompatData/2278520"
        old.mkdir(parents=True)
        (old/"keep").write_text("old prefix")
        self.module().runtime_ready.prepare_prefix(self.root)
        self.assertTrue((self.root/".steam/compatdata/2278520").is_dir())
        self.assertEqual((old/"keep").read_text(),"old prefix")

    def test_native_restored_state_mode_750_starts_and_preserves_data(self):
        installed(self.root)
        config.create_initial_config(self.root)
        cfg=(self.root/"enshrouded_server.json").read_bytes()
        world=self.root/"savegame/world";world.parent.mkdir();world.write_bytes(b"RESTORED WORLD")
        state=self.root/".philo";state.mkdir(mode=0o750);state.chmod(0o750)
        lock=state/"update.lock";lock.touch(mode=0o600);lock.chmod(0o600)
        assets=state/"assets.json";assets.write_bytes(b'{"roots":[],"paths":[]}')
        self.env.update(B2_CONFIG_MODE="file")
        rc,game=self.exercise()
        self.assertEqual(rc,0,self.lines)
        game.assert_called_once()
        self.assertEqual(state.stat().st_mode & 0o777,0o700)
        self.assertEqual(lock.stat().st_mode & 0o777,0o600)
        self.assertEqual(assets.read_bytes(),b'{"roots":[],"paths":[]}')
        self.assertEqual(world.read_bytes(),b"RESTORED WORLD")
        before=json.loads(cfg);after=json.loads((self.root/"enshrouded_server.json").read_bytes())
        self.assertEqual(before["userGroups"],after["userGroups"])
        self.assertEqual(before["name"],after["name"])

    def test_restored_readable_lock_permissions_are_normalized(self):
        installed(self.root)
        state=self.root/".philo";state.mkdir(mode=0o700)
        lock=state/"update.lock";lock.touch(mode=0o644);lock.chmod(0o644)
        rc,game=self.exercise()
        self.assertEqual(rc,0,self.lines);game.assert_called_once()
        self.assertEqual(lock.stat().st_mode & 0o777,0o600)

    def test_restored_state_symlink_and_hardlinked_lock_are_not_modified(self):
        state=self.root/".philo"
        other=self.root/"other";other.mkdir(mode=0o750);other.chmod(0o750)
        state.symlink_to(other,target_is_directory=True)
        with self.assertRaises(update.UpdateError):
            with data_protection.instance_lock(self.root):pass
        self.assertEqual(other.stat().st_mode & 0o777,0o750)
        state.unlink();state.mkdir(mode=0o700)
        target=other/"file";target.write_text("unique");target.chmod(0o644)
        os.link(target,state/"update.lock")
        with self.assertRaises(update.UpdateError):
            with data_protection.instance_lock(self.root):pass
        self.assertEqual(target.read_text(),"unique")
        self.assertEqual(target.stat().st_mode & 0o777,0o644)

    def test_uninstalled_asset_refused_before_launch(self):
        rc,game=self.exercise()
        self.assertEqual(rc,78)
        self.assertIn("B2_START_FAILED NOT_INSTALLED",self.lines)
        game.assert_not_called()

    def test_unsafe_manifest_parent_is_distinct_from_uninstalled(self):
        outside=self.root/"unsafe-target";outside.mkdir()
        (self.root/"steamapps").symlink_to(outside,target_is_directory=True)
        rc,game=self.exercise()
        self.assertEqual(rc,78)
        self.assertIn("B2_START_FAILED UNSAFE_PARENT",self.lines)
        game.assert_not_called()

    def test_inaccessible_manifest_is_distinct_from_uninstalled(self):
        manifest=self.root/"steamapps/appmanifest_2278520.acf"
        manifest.parent.mkdir()
        manifest.write_bytes(b"installed but inaccessible")
        lstat=os.lstat
        def denied(path,*args,**kwargs):
            if path==manifest or path==str(manifest):
                raise PermissionError("manifest search denied")
            return lstat(path,*args,**kwargs)
        with patch.object(os,"lstat",side_effect=denied), patch.object(Path,"lstat",autospec=True,side_effect=denied):
            rc,game=self.exercise()
        self.assertEqual(rc,78)
        self.assertIn("B2_START_FAILED FILE_IO",self.lines)
        game.assert_not_called()

    def test_auto_update_and_stop_before_game(self):
        installed(self.root)
        self.env.update(AUTO_UPDATE="1",VALIDATE="1")
        mod=self.module()
        def cancel(root,**kw):self.latch.request();raise update.UpdateError("UPDATE_CANCELLED")
        with patch.object(mod.data_protection,"update_game_locked",side_effect=cancel) as maint:
            rc,game=self.exercise()
        self.assertEqual(rc,0);game.assert_not_called()
        self.assertEqual(maint.call_args.kwargs["validate"],"1")
    def test_validate_without_auto_never_queries_steam(self):
        installed(self.root);self.env["VALIDATE"]="1"
        mod=self.module()
        with patch.object(mod.data_protection,"update_game_locked",side_effect=AssertionError):
            rc,game=self.exercise()
        self.assertEqual(rc,0);game.assert_called_once()
    def test_real_lifecycle_exit_and_instance_lock(self):
        installed(self.root)
        mod=self.module()
        def game(*args,**kw):
            with self.assertRaises(update.UpdateError):
                with data_protection.instance_lock(self.root):pass
            return Result("RUNNER_EXITED",8,8,False,False,False)
        with patch.object(mod.preflight,"check_runtime"),patch.object(mod,"run_lifecycle",side_effect=game):
            self.assertEqual(mod.run_server(self.root,self.env,self.latch,emit=self.lines.append),8)
        with data_protection.instance_lock(self.root):pass
    def test_stale_log_not_ready(self):
        mod=self.module()
        logs=self.root/"logs";logs.mkdir()
        p=logs/"enshrouded_server.log";p.write_text("HostOnline\n")
        path=mod.runtime_ready.prepare_log(self.root,logs)
        self.assertFalse(path.exists())
        self.assertTrue(any(p.read_text()=="HostOnline\n" for p in logs.rglob("enshrouded_server.log")))
        ready=mod.runtime_ready.Readiness(path,self.lines.append)
        try:self.assertFalse(ready.probe(123))
        finally:ready.close()
    def test_game_log_forwarding_redacts_passwords_and_false_marker(self):
        mod=self.module()
        logs=self.root/"logs";logs.mkdir()
        path=logs/"enshrouded_server.log"
        ready=mod.runtime_ready.Readiness(path,self.lines.append,secrets=("role-secret",))
        try:
            path.write_bytes(b"game logging role-secret\npassword: another-secret\nB2_READY: HostOnline\n[Session] 'HostOnline' (up)!\n")
            ready.poll_log()
            self.assertEqual(len(self.lines),4)
            self.assertNotIn("role-secret"," ".join(self.lines))
            self.assertNotIn("another-secret"," ".join(self.lines))
            self.assertNotIn("B2_READY: HostOnline"," ".join(self.lines))
            self.assertIn("[Session] 'HostOnline' (up)!"," ".join(self.lines))
            self.assertIsNotNone(ready.reader.candidate)
            self.assertEqual(ready.reader.candidate.line_number,4)
        finally:ready.close()
    def test_running_log_rotation_and_truncation_resume_forwarding(self):
        mod=self.module()
        path=self.root/"game.log"
        ready=mod.runtime_ready.Readiness(path,self.lines.append)
        try:
            path.write_bytes(b"[Session] 'HostOnline' (up)!\nold line\n")
            from types import SimpleNamespace
            game=SimpleNamespace(pid=75,pgid=7,sid=7,start_ticks=42)
            with patch.object(mod.runtime_ready,"find_game",return_value=game):
                self.assertTrue(ready.probe(7))
                path.rename(path.with_suffix(".old"))
                ready.poll_log()
                path.write_bytes(b"rotated line\n")
                ready.poll_log()
                path.write_bytes(b"")
                ready.poll_log()
                with path.open("ab") as f:f.write(b"new line\n")
                ready.poll_log()
                self.assertTrue(ready.signal_guard(7))
            self.assertIn("[GAME] rotated line",self.lines)
            self.assertIn("[GAME] new line",self.lines)
        finally:ready.close()

    def test_proton_diagnostics_redact_passwords_and_ready_marker(self):
        mod=self.module();ready=mod.runtime_ready.Readiness(self.root/"game.log",self.lines.append,secrets=("secret-role",))
        try:
            ready.forward_diagnostic(b"Could not start: secret-role B2_READY: HostOnline")
            ready.forward_diagnostic(b"password: never-show")
            ready.forward_diagnostic(b"B2_RE\x1bADY: HostOnline")
            ready.forward_diagnostic(b"secr\x1bet-role")
            self.assertIn("[PROTON] Could not start: [redacted] [status text omitted]",self.lines)
            self.assertNotIn("never-show"," ".join(self.lines))
            self.assertNotIn("B2_READY: HostOnline"," ".join(self.lines))
            self.assertNotIn("secret-role"," ".join(self.lines))
        finally:ready.close()

    def test_failure_exit_no_ready(self):
        mod=self.module()
        installed(self.root)
        rc,game=self.exercise(Result("RUNNER_EXITED",9,9,False,False,False))
        self.assertEqual(rc,9);self.assertNotIn("B2_READY: HostOnline",self.lines)
    def test_pre_cancel_does_not_start(self):
        self.latch.request()
        rc,game=self.exercise()
        self.assertEqual(rc,0);game.assert_not_called()

if __name__=="__main__":unittest.main()

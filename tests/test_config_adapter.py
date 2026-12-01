"""Public config safety regressions retained from the historical adapter."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from runtime.b2 import config as m

class ConfigTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.volume=self.root/"volume";self.volume.mkdir()
        self.path=self.volume/"enshrouded_server.json"
        m.create_initial_config(self.volume)
        self.cfg=json.loads(self.path.read_text())
        self.cfg["customExtra"]={"kept":[1,False,"数据"]}
        self.cfg["queryPort"]=15639
        self.write(self.cfg)

    def write(self,c):
        self.path.write_text(json.dumps(c,ensure_ascii=False));self.path.chmod(0o600)

    def merge(self,**env):
        return m.create_or_merge_config(self.volume,{"SERVER_PORT":"15639",**env})

    def test_catalog_counts(self):
        cat=m.catalog()
        self.assertEqual(len(cat["top"]),14)
        self.assertEqual(len(cat["gameSettings"]),38)
        self.assertEqual(len(cat["userGroups"]),8)

    def test_unicode_slots_and_unknowns_preserved(self):
        result=self.merge(SRV_NAME='中文 "测试"',MAX_PLAYERS="9")
        self.assertEqual(json.loads(self.path.read_text()),{**self.cfg,"name":'中文 "测试"',"slotCount":9})
        self.assertTrue(result.changed)
        for g in self.cfg["userGroups"]:self.assertNotIn(g["password"],repr(result))

    def test_idempotent_no_rewrite(self):
        self.merge(SRV_NAME="新名称")
        before=self.path.read_bytes();st=self.path.stat()
        again=self.merge(SRV_NAME="新名称")
        self.assertFalse(again.changed)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(self.path.stat().st_ino,st.st_ino)

    def test_strict_json_and_nonfinite(self):
        for bad in ('{"name":"a","name":"b"}','{"x":NaN}','{"x":1e999}','{"x":Infinity}','[]','{'):
            self.path.write_text(bad)
            with self.assertRaises(m.ConfigError):self.merge()
            self.assertEqual(self.path.read_text(),bad)

    def test_precision_loss_rejected_without_write(self):
        for num in ("9007199254740993.0","0.1000000000000000000001","1e-999"):
            raw=self.path.read_bytes().rstrip()[:-1]+b', "extraNumeric":'+num.encode()+b'}'
            self.path.write_bytes(raw)
            with self.assertRaisesRegex(m.ConfigError,"NUMBER_PRECISION"):self.merge(SRV_NAME="changed")
            self.assertEqual(self.path.read_bytes(),raw)
            self.write(self.cfg)

    def test_file_mode_ignores_overrides_but_enforces_port(self):
        result=self.merge(SERVER_PORT="15637",B2_CONFIG_MODE="file",SRV_NAME="ignored",MAX_PLAYERS="garbage",TEXT_CHAT="malformed")
        self.assertEqual(json.loads(self.path.read_text()),{**self.cfg,"queryPort":15637})
        self.assertEqual(result.fields,("queryPort",))

    def test_voice_chat_without_private_approval(self):
        self.merge(VOICE_CHAT="1")
        self.assertTrue(json.loads(self.path.read_text())["enableVoiceChat"])

    def test_invalid_value_never_written(self):
        for overrides in ({"TEXT_CHAT":"false"},{"RESOURCE_RATE":"1e2"},{"DAY_MIN":"61"}):
            with self.subTest(overrides=overrides),self.assertRaises(m.ConfigError):self.merge(**overrides)
            self.assertEqual(json.loads(self.path.read_text()),self.cfg)

    def test_noncustom_preserves_values_and_reports_deferred(self):
        result=self.merge(RESOURCE_RATE="150",TEXT_CHAT="0")
        self.assertIn("RESOURCE_RATE",result.deferred)
        actual=json.loads(self.path.read_text())
        self.assertFalse(actual["enableTextChat"])
        self.assertEqual(actual["gameSettings"],self.cfg["gameSettings"])

    def test_custom_transition_ordinary_panel_and_units(self):
        self.merge(GAME_PRESET="Custom",MINING_XP="0",RESOURCE_RATE="150",DAY_MIN="20")
        g=json.loads(self.path.read_text())["gameSettings"]
        self.assertEqual(g["experienceMiningFactor"],0)
        self.assertEqual(g["resourceDropStackAmountFactor"],1.5)
        self.assertEqual(g["dayTimeDuration"],1200000000000)
        self.assertIs(type(g["dayTimeDuration"]),int)

    def test_file_to_panel_preserves_latest_unmanaged_fields(self):
        self.merge(B2_CONFIG_MODE="file")
        self.cfg["customExtra"]["kept"].append(33);self.write(self.cfg)
        self.merge(SRV_NAME="B")
        self.assertEqual(json.loads(self.path.read_text())["customExtra"],self.cfg["customExtra"])

    def test_symlink_hardlink_and_path_escape(self):
        outside=self.root/"outside";outside.mkdir()
        for value in ("../outside","/tmp","./savegame/../other","C:/outside","C:relative","./NUL","./COM1.txt","./savegame. ","/x","a?b","./.philo"):
            self.cfg["saveDirectory"]=value;self.write(self.cfg)
            with self.assertRaises(m.ConfigError):self.merge()
        self.cfg["saveDirectory"]="savegame";self.write(self.cfg)
        (self.volume/"savegame").symlink_to(outside)
        with self.assertRaises(m.ConfigError):self.merge()
        (self.volume/"savegame").unlink()
        self.path.rename(self.root/"original")
        self.path.symlink_to(self.root/"original")
        with self.assertRaises(m.ConfigError):self.merge()
        self.path.unlink();os.link(self.root/"original",self.path)
        with self.assertRaises(m.ConfigError):self.merge()

    def test_role_duplicate_and_ports(self):
        for kind in ("name","password"):
            c=copy.deepcopy(self.cfg);c["userGroups"][1][kind]=c["userGroups"][0][kind]
            self.write(c)
            with self.assertRaises(m.ConfigError):self.merge()
        self.write(self.cfg)
        for value in (0,"65536",True,"0"):
            with self.assertRaises(m.ConfigError):self.merge(SERVER_PORT=value)
        for value in ("8.0",True,"0","17"):
            with self.assertRaises(m.ConfigError):self.merge(MAX_PLAYERS=value)

    def test_replace_failure_preserves_bytes(self):
        before=self.path.read_bytes()
        with patch.object(m.os,"replace",side_effect=OSError("simulated secret")):
            with self.assertRaises(m.ConfigError) as e:self.merge(SRV_NAME="B")
        self.assertNotIn("secret",str(e.exception))
        self.assertEqual(self.path.read_bytes(),before)
        self.assertFalse(list(self.volume.glob(".philo-config-*")))

    def test_missing_optional_fields_remain_missing_until_explicit_override(self):
        del self.cfg["gameSettings"]["resourceDropStackAmountFactor"]
        self.write(self.cfg);self.merge()
        self.assertNotIn("resourceDropStackAmountFactor",json.loads(self.path.read_text())["gameSettings"])
        self.merge(GAME_PRESET="Custom",RESOURCE_RATE="150")
        self.assertEqual(json.loads(self.path.read_text())["gameSettings"]["resourceDropStackAmountFactor"],1.5)

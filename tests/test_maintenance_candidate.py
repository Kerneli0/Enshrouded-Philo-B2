"""Offline targeted regression for maintenance candidate."""
import csv, hashlib, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
from runtime.b2 import config, data_protection as d, runtime_ready as rr, update
from runtime.b2.lifecycle import StopLatch, run_lifecycle
ROOT=Path(__file__).resolve().parents[1]

class RetentionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve();self.logs=self.root/'logs';self.logs.mkdir()
        self.history=self.logs/'.b2-history';self.history.mkdir();self.current=self.logs/'enshrouded_server.log'
    def rotate(self,value):
        self.current.write_bytes(value);rr.prepare_log(self.root,self.logs)
    def test_count_retention(self):
        for i in range(25):self.rotate(str(i).encode())
        paths=list(self.history.glob('managed-v1-*/enshrouded_server.log'))
        self.assertEqual(len(paths),16);self.assertEqual({int(p.read_text()) for p in paths},set(range(9,25)))
        self.assertFalse(self.current.exists())
    def test_byte_retention(self):
        with patch.object(rr,'HISTORY_BYTES',10):
            for _ in range(3):self.rotate(b'123456')
        self.assertEqual(sum(p.stat().st_size for p in self.history.glob('*/enshrouded_server.log')),6)
    def test_legacy_unknown_extra_preserved(self):
        for name in ('generation-old','unrelated','managed-v1-12345678'):
            p=self.history/name;p.mkdir();(p/'enshrouded_server.log').write_text('retain')
        (self.history/'managed-v1-12345678'/'other').write_text('retain')
        with patch.object(rr,'HISTORY_COUNT',0):self.rotate(b'old')
        self.assertEqual(len(list(self.history.iterdir())),3)
    def test_matching_name_without_receipt_is_not_owned(self):
        p=self.history/'managed-v1-abcdefgh';p.mkdir();(p/rr.HISTORY_LOG).write_text('keep')
        with patch.object(rr,'HISTORY_COUNT',0):self.rotate(b'old')
        self.assertEqual((p/rr.HISTORY_LOG).read_text(),'keep')
        self.assertEqual(list(self.history.iterdir()),[p])
    def test_symlinks_and_hardlinks_preserved(self):
        other=self.root/'save';other.mkdir();target=other/'enshrouded_server.log';target.write_text('world')
        (self.history/'managed-v1-abcdefgh').symlink_to(other,target_is_directory=True)
        p=self.history/'managed-v1-12345678';p.mkdir();os.link(target,p/'enshrouded_server.log');(p/rr.HISTORY_RECEIPT).write_bytes(rr.history_record(p.name))
        q=self.history/'managed-v1-87654321';q.mkdir();(q/'enshrouded_server.log').symlink_to(target);(q/rr.HISTORY_RECEIPT).write_bytes(rr.history_record(q.name))
        with patch.object(rr,'HISTORY_COUNT',0):self.rotate(b'old')
        self.assertEqual(target.read_text(),'world');self.assertEqual(target.stat().st_nlink,2)
        self.assertEqual(len(list(self.history.iterdir())),3)

class BootstrapTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve();self.path=self.root/'archive';self.latch=StopLatch()
    def launch(self,script):
        original=subprocess.Popen
        def start(args,**kw):return original([sys.executable,'-I','-B','-c',script,args[-1]],**kw)
        return patch.object(d.subprocess,'Popen',side_effect=start)
    def clean(self):self.assertEqual(list(self.root.glob('.bootstrap-*')),[])
    def test_success_and_digest(self):
        with self.launch("import sys,hashlib; from pathlib import Path; Path(sys.argv[1]).write_bytes(b'archive'); print(hashlib.sha256(b'archive').hexdigest())"):
            self.assertEqual(d.download_bootstrap(self.path,self.latch),hashlib.sha256(b'archive').hexdigest())
        self.assertEqual(self.path.read_bytes(),b'archive');self.clean()
    def test_failure_cleans(self):
        with self.launch("from pathlib import Path; import sys; Path(sys.argv[1]).write_bytes(b'partial'); sys.exit(1)"):
            with self.assertRaisesRegex(update.UpdateError,'BOOTSTRAP_DOWNLOAD'):d.download_bootstrap(self.path,self.latch)
        self.assertFalse(self.path.exists());self.clean()
    def test_deadline_cleans_and_reaps(self):
        with self.launch('import time; time.sleep(10)'),patch.object(d,'BOOTSTRAP_TIMEOUT',.15):
            start=time.monotonic()
            with self.assertRaisesRegex(update.UpdateError,'BOOTSTRAP_TIMEOUT'):d.download_bootstrap(self.path,self.latch)
            self.assertLess(time.monotonic()-start,2)
        self.assertFalse(self.path.exists());self.clean()
    def test_cancel_before_download(self):
        self.latch.request()
        with self.assertRaisesRegex(update.UpdateError,'UPDATE_CANCELLED'):d.download_bootstrap(self.path,self.latch)
        self.clean()
    def test_cancel_during_download(self):
        import threading
        timer=threading.Timer(.12,self.latch.request);timer.start()
        try:
            with self.launch('import time; time.sleep(10)'):
                with self.assertRaisesRegex(update.UpdateError,'UPDATE_CANCELLED'):d.download_bootstrap(self.path,self.latch)
        finally:timer.cancel();timer.join()
        self.assertFalse(self.path.exists());self.clean()
    def test_existing_file_never_overwritten(self):
        self.path.write_text('existing')
        with self.assertRaisesRegex(update.UpdateError,'BOOTSTRAP_EXISTS'):d.download_bootstrap(self.path,self.latch)
        self.assertEqual(self.path.read_text(),'existing');self.clean()
    def test_worker_checks_size_and_hash(self):
        import io
        class Response(io.BytesIO):
            def geturl(self):return 'https://example.invalid/archive'
        class Opener:
            def __init__(self,data):self.data=data
            def open(self,req,timeout):
                self.request=req;self.timeout=timeout;return Response(self.data)
        opener=Opener(b'archive')
        with patch.object(d.urllib.request,'build_opener',return_value=opener):
            self.assertEqual(d.bootstrap_worker(self.path),hashlib.sha256(b'archive').hexdigest())
        self.assertEqual(opener.timeout,15)
        with patch.object(d.urllib.request,'build_opener',return_value=Opener(b'1234')),patch.object(d,'BOOTSTRAP_LIMIT',3):
            with self.assertRaisesRegex(update.UpdateError,'BOOTSTRAP_SIZE'):d.bootstrap_worker(self.path)
    def test_insecure_redirect_rejected(self):
        with self.assertRaisesRegex(update.UpdateError,'BOOTSTRAP_HTTPS'):
            d.BootstrapRedirect().redirect_request(None,None,302,'',{},'http://example.invalid/')

class CandidateTests(unittest.TestCase):
    def test_egg_generator_and_pcre(self):
        subprocess.run([sys.executable,str(ROOT/'tools/generate-candidate-egg.py'),'--check'],check=True)
        egg=json.loads((ROOT/'Philo-B2-v1.1.1-rc1-egg.json').read_text());old=json.loads((ROOT/'Philo-B2-v1.1.0-egg.json').read_text())
        self.assertEqual(len(egg['variables']),27)
        self.assertEqual([v['env_variable'] for v in egg['variables']],[v['env_variable'] for v in old['variables']])
        rows=config.public_variables()
        for v in egg['variables']:
            if '|regex:' not in v['rules']:continue
            with self.subTest(variable=v['env_variable']):
                pattern=v['rules'].split('|regex:')[1];lo,hi=rows[v['env_variable']]['candidate']
                self.assertLessEqual(len(v['rules']),191)
                vals=['inherit','','abc','inherit1','-1','+1','1.0','１２','\n','1\n']+[str(n).zfill(w) for n in range(1100) for w in (1,2,3)]
                out=subprocess.check_output(['php','-r','$x=json_decode(stream_get_contents(STDIN),true); foreach($x[1] as $v) echo preg_match($x[0],$v) ? "1" : "0";'],input=json.dumps([pattern,vals]).encode()).decode()
                expected=[v=='inherit' or (v.isascii() and v.isdigit() and len(v)<=3 and lo<=int(v)<=hi) for v in vals]
                self.assertEqual(out,''.join('1' if v else '0' for v in expected))
    def test_openssl_lock_versions(self):
        for filename,n in [('debian.lock.tsv',164),('debian-no-winbind.lock.tsv',142)]:
            with (ROOT/'image/base'/filename).open() as f:rows=list(csv.DictReader(f,delimiter='\t'))
            self.assertEqual(len(rows),n)
            changed=[r for r in rows if r['package'] in ('openssl','libssl3t64','openssl-provider-legacy')]
            self.assertEqual(len(changed),3);self.assertTrue(all(r['version']=='3.5.10-1~deb13u1' for r in changed))
    def test_slow_guard_never_sends_after_deadline(self):
        latch=StopLatch();children=[];actual=subprocess.Popen
        def start(*a,**kw):
            child=actual(*a,**kw);children.append(child);latch.request();return child
        def slow(_):time.sleep(.2);return True
        try:
            with patch('runtime.b2.lifecycle.subprocess.Popen',side_effect=start):
                result=run_lifecycle([sys.executable,'-c','import time; time.sleep(5)'],latch,safe_probe=lambda _:True,signal_guard=slow,stop_timeout=.1,container_deadlines=True,emit=lambda _:None)
            self.assertEqual(result.outcome,'STOP_TIMEOUT');self.assertFalse(result.signal_sent)
        finally:
            for p in children:
                if p.poll() is None:p.kill()
                p.wait()

class ImageTarTests(unittest.TestCase):
    def test_archive_identity_and_wrong_diffid_rejected(self):
        import importlib.util,io,tarfile
        spec=importlib.util.spec_from_file_location('verify_image_tar',ROOT/'tools/verify-image-tar.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); archive=root/'images.tar'; manifest=[]
            with tarfile.open(archive,'w') as t:
                def add(name,data):
                    info=tarfile.TarInfo(name);info.size=len(data);t.addfile(info,io.BytesIO(data))
                for i,role in enumerate(('runtime','installer')):
                    label={'role':role};diff=['sha256:'+str(i)*64];cfg={'os':'linux','architecture':'amd64','rootfs':{'diff_ids':diff},'config':{'Labels':label}}
                    raw=json.dumps(cfg).encode();digest='sha256:'+hashlib.sha256(raw).hexdigest()
                    meta=[{'Id':digest,'Os':'linux','Architecture':'amd64','RootFS':{'Layers':diff},'Config':{'Labels':label}}]
                    (root/f'{role}.inspect.json').write_text(json.dumps(meta))
                    name=role+'.json';layer=role+'.tar';add(name,raw);add(layer,b'layer')
                    repo='local/philo-b2'+('-installer' if role=='installer' else '')
                    manifest.append({'Config':name,'RepoTags':[repo+':v1.1.1-rc1'],'Layers':[layer]})
                add('manifest.json',json.dumps(manifest).encode())
            mod.verify(archive,root,'v1.1.1-rc1')
            path=root/'runtime.inspect.json';meta=json.loads(path.read_text());meta[0]['RootFS']['Layers']=['bad'];path.write_text(json.dumps(meta))
            with self.assertRaisesRegex(ValueError,'diff ID mismatch'):mod.verify(archive,root,'v1.1.1-rc1')

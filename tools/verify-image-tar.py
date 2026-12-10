#!/usr/bin/env python3
"""Bind Docker save archive metadata to both already inspected image identities."""
import hashlib,json,sys,tarfile
from pathlib import Path

def verify(archive, evidence, version):
    with tarfile.open(archive,'r:') as tar:
        entries={}
        for member in tar:
            name=member.name.removeprefix('./')
            if name in entries:raise ValueError('duplicate member '+name)
            entries[name]=member
        def read(name):
            member=entries[name.removeprefix('./')]
            if not member.isfile() or member.size>8*1024**2:raise ValueError('invalid metadata '+name)
            return tar.extractfile(member).read()
        manifest=json.loads(read('manifest.json'))
        if len(manifest)!=2:raise ValueError('expected exactly two saved image records')
        print('role\ttag\timage_id\tplatform\tconfig_digest\tlayer_count')
        for role,repo in [('runtime','local/philo-b2'),('installer','local/philo-b2-installer')]:
            tag=repo+':'+version
            records=[m for m in manifest if tag in (m.get('RepoTags') or [])]
            if len(records)!=1 or records[0]['RepoTags']!=[tag]:raise ValueError('unexpected tag '+tag)
            record=records[0];raw=read(record['Config']);cfg=json.loads(raw)
            meta,=json.loads((evidence/f'{role}.inspect.json').read_text())
            digest='sha256:'+hashlib.sha256(raw).hexdigest()
            if ((cfg['os'],cfg['architecture'])!=('linux','amd64') or (meta['Os'],meta['Architecture'])!=('linux','amd64')
                or meta['Id']!=digest or cfg['rootfs']['diff_ids']!=meta['RootFS']['Layers']
                or cfg['config']['Labels']!=meta['Config']['Labels'] or len(record['Layers'])!=len(cfg['rootfs']['diff_ids'])):
                raise ValueError('config/platform/diff ID mismatch '+tag)
            if any(not entries[n.removeprefix('./')].isfile() for n in record['Layers']):raise ValueError('missing regular layer '+tag)
            print(role,tag,meta['Id'],'linux/amd64',digest,len(record['Layers']),sep='\t')
if __name__=='__main__':verify(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])

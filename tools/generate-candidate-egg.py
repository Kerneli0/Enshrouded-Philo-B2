#!/usr/bin/env python3
"""Derive local candidate Egg from immutable v1.1.0 Egg and runtime catalog."""
import argparse
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
VERSION=(ROOT/'image/VERSION').read_text().strip()
OUTPUT=ROOT/'tools/candidates'/f'Philo-B2-{VERSION}-egg.json'

def generate():
    egg=json.loads((ROOT/'tests/fixtures/eggs/Philo-B2-v1.1.0-egg.json').read_text())
    catalog=json.loads((ROOT/'image/schema/enshrouded-config.zh-CN.json').read_text())
    egg['name']='Philo-B2 '+VERSION
    egg['docker_images']={'Philo-B2 '+VERSION:'~local/philo-b2:'+VERSION}
    egg['scripts']['installation']['container']='local/philo-b2-installer:'+VERSION
    egg['_comment']='Philo-B2 local candidate; not a public release.'
    rows={row['variable']:row for row in catalog['gameSettings'].values() if 'variable' in row}
    for var in egg['variables']:
        row=rows.get(var['env_variable'])
        if row is None or row['kind'] not in ('percent','percent_enum','minutes'):continue
        # Rules are stored as a pipe-delimited Laravel string. Avoid internal
        # alternation and keep the expression short enough for panel storage.
        # Accept inherit or 1-3 digits; forbid mixed strings and out-of-range digits.
        bounds=row['candidate']
        if row['kind']=='percent_enum':raise ValueError('new enum requires explicit rule')
        lo,hi=bounds
        # Audited no-pipe templates reject invalid lengths and ranges.
        # Unsupported new ranges fail closed; test every accepted spelling.
        patterns={(25,400):r'(?!0{0,2}[0-9]\z)(?!0?1[0-9]\z)(?!0?2[0-4]\z)(?![5-9][0-9]{2}\z)(?!4(?!00)[0-9]{2}\z)',
                  (25,200):r'(?!0{0,2}[0-9]\z)(?!0?1[0-9]\z)(?!0?2[0-4]\z)(?![3-9][0-9]{2}\z)(?!2(?!00)[0-9]{2}\z)',
                  (0,200):r'(?![3-9][0-9]{2}\z)(?!2(?!00)[0-9]{2}\z)',
                  (25,500):r'(?!0{0,2}[0-9]\z)(?!0?1[0-9]\z)(?!0?2[0-4]\z)(?![6-9][0-9]{2}\z)(?!5(?!00)[0-9]{2}\z)',
                  (2,60):r'(?!0{0,2}[01]\z)(?!0?[7-9][0-9]\z)(?!0?6[1-9]\z)(?![1-9][0-9]{2}\z)'}
        # A conditional with no else branch accepts either the full literal or
        # digits, and an initial positive lookahead excludes the empty match.
        body=r'\A(?=.)'+patterns[(lo,hi)]+r'(?(?=inherit\z)inherit)(?(?=[0-9])[0-9]{1,3})\z'
        var['rules']='required|string|regex:/'+body+'/'
    return json.dumps(egg,ensure_ascii=False,indent=2)+'\n'

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true');args=parser.parse_args()
    expected=generate()
    if args.check:
        if OUTPUT.read_text()!=expected:raise SystemExit('CANDIDATE_EGG_DRIFT')
        print('PHILO_CANDIDATE_EGG_PASS')
    else:OUTPUT.write_text(expected)
if __name__=='__main__':main()

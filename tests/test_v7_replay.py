"""Real saved-pool replay coverage and safe destination lifecycle."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest


def test_all_v6_pilot_and_dev_drafts_replayed_once_without_overwrite(tmp_path, monkeypatch):
    script=Path(__file__).resolve().parents[1]/'tools/replay_v6_quality.py'
    spec=importlib.util.spec_from_file_location('v7_replay_tool',script)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    destination=tmp_path/'replay'
    monkeypatch.setattr(sys,'argv',[str(script),str(destination)])
    module.main()
    result=json.loads((destination/'summary.json').read_text())
    test=result['counts']['frozen-v6-vertex']
    assert test['records']==52 and test['replayed']==51 and test['before_delivered']==31
    assert test['after_delivered']==28 and test['after_deferred']==23
    assert len(result['cases'])==91
    assert sum(x['replayed'] for x in result['cases'])==90
    for case in result['cases']:
        assert (destination/case['run']/(case['case']+'.json')).is_file()
        if case['after']=='deferred_to_human':
            assert case['causes'] and case['after_draft'] is None
    cases={x['case']:x for x in result['cases'] if x['run']=='frozen-v6-vertex'}
    # All pre-existing delivered outputs in the ten-draft sample are accounted
    # for, including stricter deferrals. These assertions measure delivery only.
    assert cases['snapshot-INC-00058']['after']=='deferred_to_human'
    assert cases['snapshot-INC-00316']['after']=='deferred_to_human'
    assert cases['fresh-INC-00305']['after']=='deferred_to_human'
    text=cases['fresh-INC-00102']['after_draft']['requester_reply']
    assert 'Inspect the print head and rubber feed roller.' in text
    assert text.index('Reload the roll and close the cover.') < text.index('print a test receipt')
    before=(destination/'README.md').read_bytes()
    with pytest.raises(FileExistsError):
        module.main()
    assert (destination/'README.md').read_bytes()==before

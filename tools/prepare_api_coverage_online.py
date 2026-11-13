"""Prepare only dedicated meeting permissions; users join manually, passwords untouched."""
import argparse
import json
import os
import sys
import uuid
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.api_versions import normalize
from common.config_util import config_util, deployment_evidence_path, online_state_path
from common.request_util import RequestUtil
from common.ces440 import Runtime
from common.api_coverage import Coverage


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--user-a',required=True);p.add_argument('--user-b',required=True)
    p.add_argument('--test-version',required=True);args=p.parse_args()
    assert args.user_a!=args.user_b,'A/B必须是两个不同的现有用户'
    version=normalize(args.test_version)
    proof=deployment_evidence_path(config_util)
    evidence=json.loads(proof.read_text(encoding='utf-8'))
    assert normalize(evidence['server_version'])==version and evidence['api_base_url']==config_util.get('api','base_url'), '部署证据版本或地址不匹配'
    os.environ['CES_TEST_VERSION']=args.test_version
    c=Coverage(Runtime(RequestUtil(),config_util));users=[c.user(n) for n in (args.user_a,args.user_b)]
    result={'protocol_version':version,'api_base_url':config_util.get('api','base_url','').rstrip('/'),
            'users':[{k:u[k] for k in ('userId','userName','departId')} for u in users],'rooms':[]}
    token=uuid.uuid4().hex[:12]
    for tag in ('ONLINE','REFERENCE'):
        room=c.ok(c.call('/api/v1/room/addRoomInfo',{'roomName':'API-COVERAGE-'+tag+'-'+token,'verifyMode':'1',
            'maxUserCount':10,'callBitrate':4,'videoNum':1,'meetingMinutes':False,'terminalReInvite':False,'autoRecord':0,'roomMode':'standard'}))
        rid=int(room['roomId']);c.authorize(rid,[(args.user_a,3),(args.user_b,2)])
        assert all(u['userName'] in c.auth(rid) for u in users)
        result['rooms'].append({'roomId':rid,'roomName':room['roomName']})
    target=Path('reports')/('api-coverage-online-'+token+'.json')
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    state=online_state_path(config_util);state.parent.mkdir(parents=True,exist_ok=True)
    state.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('专用会议已准备；现有账号和密码未修改。证据：',target)
    print('会议和账号已自动记录，不用手填roomId或userId：',state)
    print('目标会议roomId：',result['rooms'][0]['roomId'],'；账号A：',args.user_a,'；账号B：',args.user_b)
    print('在data/config.ini的[api_coverage]中设置 online_enabled = true 即可。')
    print('请A/B提前进入目标会议一次即可；默认流程先查询和发消息，再自动请出A，B保持在线。')


if __name__=='__main__':main()

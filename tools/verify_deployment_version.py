"""Read deployment versions over SSH; never alter services or remote files."""
import argparse
import getpass
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.api_versions import normalize
from common.config_util import config_util, deployment_evidence_path


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--host',default=urlsplit(config_util.get('api','base_url','')).hostname)
    p.add_argument('--port',type=int,default=22);p.add_argument('--username',default='root')
    p.add_argument('--password-env',help='可选：保存密码的环境变量名，密码本身不写入文件或日志')
    args=p.parse_args()
    password=os.environ.get(args.password_env) if args.password_env else getpass.getpass('SSH password: ')
    assert password,'SSH密码未提供'
    import paramiko
    client=paramiko.SSHClient();client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(args.host,port=args.port,username=args.username,password=password,timeout=10)
    command="cat /hst/meeting/manifest.json; find /hst/meeting/ces-manager/lib -maxdepth 1 -name 'hst_fmapi_rest-*.jar'"
    try:
        _,stdout,stderr=client.exec_command(command,timeout=15)
        text=stdout.read().decode();error=stderr.read().decode()
        assert not error,error
    finally:client.close()
    manifest,end=json.JSONDecoder().raw_decode(text.lstrip())
    version=manifest['all'];protocol=normalize(version)
    manager_versions=re.findall(r'hst_fmapi_rest-([\d.]+)\.jar',text[end:])
    assert manager_versions and all(normalize(v)==protocol for v in manager_versions),'Manager库与部署清单小版本不一致'
    evidence={'api_base_url':config_util.get('api','base_url',''),'server_version':version,
              'protocol_version':protocol,'manager_library_versions':manager_versions,
              'source':'read-only SSH: '+command,'checked_at':datetime.now(timezone.utc).isoformat(),
              'environment_mutations':0}
    output=deployment_evidence_path(config_util)
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Verified deployment:',version,'protocol:',protocol,'evidence:',output)


if __name__=='__main__':main()

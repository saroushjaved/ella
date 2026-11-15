import datetime,json,os,pathlib,subprocess,sys,time
root=pathlib.Path.cwd()
stamp=datetime.datetime.now(datetime.UTC).strftime('%Y%m%dT%H%M%S%fZ')
base=root/'logs'/('m46-accounting-'+sys.argv[1]+'-'+stamp)
args=[str(root/'.venv/Scripts/python.exe'),'-B',*sys.argv[2:]]
if '-m' in args and 'pytest' in args:
    temp=root/('.m46a'+stamp)
    assert not temp.exists()
    args += ['--basetemp='+str(temp),'--junitxml='+str(base)+'.xml']
for suffix in ('.stdout.txt', '.stderr.txt', '.run.json', '.xml'):
    assert not os.path.lexists(str(base)+suffix), str(base)+suffix
with open(str(base)+'.stdout.txt','x',encoding='utf-8') as out,open(str(base)+'.stderr.txt','x',encoding='utf-8') as err:
    start=time.monotonic(); result=subprocess.run(args,cwd=root,stdout=out,stderr=err)
record=dict(command=args,cwd=str(root),duration_seconds=time.monotonic()-start,exit_code=result.returncode,stdout=str(base)+'.stdout.txt',stderr=str(base)+'.stderr.txt',xml=str(base)+'.xml' if 'pytest' in args else None)
with open(str(base)+'.run.json','x',encoding='utf-8') as f: json.dump(record,f,indent=2)
print(json.dumps(record)); print(pathlib.Path(record['stdout']).read_text(encoding='utf-8')[-2500:]); print(pathlib.Path(record['stderr']).read_text(encoding='utf-8')[-2500:])
sys.exit(result.returncode)

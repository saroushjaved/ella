"""Guarded qualification continuation; stops on any failed gate."""
import json, subprocess, sys, time, shutil
from pathlib import Path
from xml.etree import ElementTree as E
from localforge.benchmarks.harness import implementation_hash
ROOT=Path(__file__).resolve().parents[1]
SOURCE="7628232ba0cda0c6a49c133d6e81500c4645b1fefa00b31afaed977e38367b29"
STATUS=ROOT/"logs/m11-v44-corrected-pipeline-status.json"
def status(stage, **extra):
 STATUS.write_text(json.dumps(dict(stage=stage,source_sha256=SOURCE,cloud_calls_authorized=False,**extra),indent=2))
def run(stage,args,timeout=900):
 assert implementation_hash()==SOURCE,"source changed"
 status(stage)
 with (ROOT/"logs"/f"m11-v44-corrected-{stage}.log").open("w") as log:
  subprocess.run(args,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=timeout)
def main():
 import os
 os.environ["UV_CACHE_DIR"]=str(ROOT/".cache/uv")
 os.environ["UV_PYTHON_DOWNLOADS"]="never"
 os.environ["SOURCE_DATE_EPOCH"]="0"
 xml=ROOT/"logs/m11-v44-corrected-full-20261101.xml"
 status("waiting_for_full_regression")
 deadline=time.monotonic()+1200
 while not xml.exists():
  if time.monotonic()>deadline:raise TimeoutError("full regression did not finish")
  time.sleep(2)
 suite=E.parse(xml).find(".//testsuite")
 assert suite.attrib["errors"]==suite.attrib["failures"]=="0","full regression failed"
 skips=E.parse(xml).findall(".//testcase[skipped]")
 assert len(skips)<=1 and all(x.attrib["name"]=="test_symlink_in_exchange_is_rejected_when_supported" for x in skips)
 assert implementation_hash()==SOURCE
 snapshot=ROOT/"build/m44-corrected-source"
 snapshot.mkdir(exist_ok=False)
 for p in (ROOT/"src/localforge").rglob("*"):
  if p.is_file() and p.suffix in (".py",".json"):
   d=snapshot/p.relative_to(ROOT/"src");d.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,d)
 py=sys.executable
 wheel="build/m11-wheel-m44-corrected/localforge-0.1.0.dev0-py3-none-any.whl"
 run("wheel",[str(ROOT/".tools/uv/bin/uv.exe"),"build","--wheel","--offline","--out-dir","build/m11-wheel-m44-corrected"])
 run("package",[py,"-I","scripts/inspect_m11_wheel_m43.py",wheel])
 run("install",[py,"scripts/update_linux_manager.py","--wheel",wheel])
 run("probes",[py,"scripts/qualify_linux_executor.py","--root","build/linux-vm/q44c-1"])
 run("seal",[py,"scripts/seal_linux_qualification.py","--root","build/linux-vm/q44c-1","--wheel",wheel,"--regression-xml",str(xml),"--regression-log","logs/m11-v44-corrected-full-20261101.log"])
 run("operations",[py,"scripts/qualify_linux_benchmarks.py","--root","build/m44cop1","--probe-root","build/linux-vm/q44c-1","--config","docs/linux-executor-9b-qualification.toml","--timeout-seconds","7200"])
 run("audit",[py,"scripts/audit_linux_executor.py","--config","docs/linux-executor-9b-qualification.toml"])
 run("local_trials",[py,"scripts/qualify_m39_repetitions.py","--root","build/m44corrected1","--operations-evidence","build/m44cop1/qualification.json","--timeout-seconds","7200"],timeout=65400)
 summary=json.loads((ROOT/"build/m44corrected1/summary.json").read_text())
 status("trials_finished",successful_trials=summary.get("successful_trials"),release_gate_passed=False)
try:main()
except Exception as exc:
 status("stopped",error=type(exc).__name__+": "+str(exc));raise

"""Verify and replay the private audit supplement with only the bundled evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def check(ok,message):
    if not ok:
        raise ValueError(message)


def members(archive, directory):
    with ZipFile(archive) as z:
        all_files = z.infolist()
        names = set()
        for info in all_files:
            name = info.filename
            path = PurePosixPath(name)
            check(name==path.as_posix() and name not in names and not path.is_absolute()
                  and name and ".." not in path.parts and "\\" not in name and "\0" not in name
                  and not stat.S_ISLNK(info.external_attr>>16) and not info.is_dir(),
                  "Invalid or duplicate payload member")
            names.add(name)
        checks = json.loads(z.read("CHECKSUMS.json"))
        check(set(checks)==names-{"CHECKSUMS.json"},"Manifest and archive do not enumerate the same files")
        for name,rec in checks.items():
            info=z.getinfo(name)
            check(info.file_size==rec["bytes"],"Recorded member length conflicts with ZIP")
            p=directory/name
            p.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as src, p.open("xb") as dest:
                shutil.copyfileobj(src,dest,1024*1024)
            check(digest(p)==rec["sha256"],"Member digest mismatch at "+name)
        return checks


def json_same(p,q):
    actual, expected = p.read_bytes(),q.read_bytes()
    check(json.loads(actual)==json.loads(expected),"Replay differs from expected "+q.name)
    check(actual==expected,"Replayed JSON bytes differ from "+q.name)


def tree_same(p,q):
    def tree(root):
        return {i.relative_to(root).as_posix():digest(i) for i in root.rglob("*") if i.is_file()}
    a,b=tree(p),tree(q)
    check(b and a==b,"Partition file names or bytes differ for "+q.name)
    return len(b)


class Replay:
    def __init__(self, payload, scratch):
        self.payload,self.work=payload,scratch
        self.source=scratch/"lab"
        self.release=scratch/"witnessed-release"
        self.python=scratch/"runtime/bin/python"
        self.meta=json.loads((payload/"INTAKE.json").read_bytes())
        self.log=[]
        guard=scratch/"runtime-guard"
        guard.mkdir()
        # Replays require local Git and private files only, including subprocess Python invocations.
        (guard/"sitecustomize.py").write_text(
            "import sys\n"
            "def offline(event,args):\n"
            "    if event in ('socket.connect','socket.getaddrinfo','socket.sendto'):\n"
            "        raise PermissionError('Offline owner replay blocks outbound connections')\n"
            "sys.addaudithook(offline)\n")
        self.env=dict(os.environ,PYTHONNOUSERSITE="1",PYTHONPATH=str(guard),PYTHONDONTWRITEBYTECODE="1",
                      PYTHONHASHSEED="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,
                      GIT_ALLOW_PROTOCOL="file",PIP_NO_INDEX="1",PIP_DISABLE_PIP_VERSION_CHECK="1",TZ="UTC")

    def record(self,msg):
        self.log.append(msg)
        print(msg,flush=True)

    def call(self,args,where=None):
        run=subprocess.run(list(map(str,args)),cwd=where or self.source,env=self.env,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if run.returncode:
            raise RuntimeError("Replay failed in "+str(args[2:4])+"\n"+run.stderr.decode(errors="replace")[-3500:])
        return run.stdout

    def module(self,name,*args):
        return self.call([self.python,"-B","-m",name,*args])

    def setup(self):
        self.source.mkdir()
        self.call(["git","init","-q"])
        self.call(["git","fetch","-q",self.payload/"lab.bundle","HEAD"])
        self.call(["git","checkout","--detach","-q",self.meta["audited_release"]])
        self.call(["git","worktree","add","--detach","-q",self.release,self.meta["audited_release"]])
        check(self.call(["git","rev-parse","HEAD"]).decode().strip()==self.meta["audited_release"],"Release checkout mismatch")
        # Provenance is always derived from this commit's release ledger and status.
        # The later, hash-inventoried supplement supplies research and verification code.
        self.call([sys.executable,"-m","venv",self.work/"runtime"])
        wheels=self.payload/"runtime/wheels"
        versions=json.loads((self.payload/"runtime/pypi-wheels.json").read_bytes())
        for name,proof in versions.items():
            check(digest(wheels/name)==proof["sha256"],"Wheel digest mismatch")
        self.call([self.python,"-I","-m","pip","--isolated","install","--no-index","--no-deps","--no-input",
                   *sorted(wheels.glob("*.whl"))])
        self.record("Runtime wheels installed locally from their PyPI-matched digests.")
        shutil.copytree(self.payload/"research",self.source,dirs_exist_ok=True)
        # The audited run's historical monitoring packs stay at their original commit.
        for group in ("external","probability_audit","repairs","workload_audit"):
            dest=self.source/"site/data"/group
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(self.payload/"expected/site"/group,dest)

    def quick(self):
        p=self.payload;w=self.work;r=self.source/"reports"
        self.module("lab.verify_audit1","--root",self.release,"--cache",p/"website","--receipt",w/"release.json")
        json_same(w/"release.json",p/"expected/independent-release.json")
        (w/"origins.json").write_bytes(self.module("lab.origin_audit","--root",self.release,"--cache",p/"website"))
        json_same(w/"origins.json",p/"expected/independent-origins.json")
        self.record("Both Git-bound source origins and all point, selection and outcome witnesses reproduced.")
        selection,=sorted((p/"selections").glob("*.zip"))
        result=json.loads(self.call([self.python,"-B",selection]))
        check(result and digest(selection)==self.meta["selection_archive_sha256"],"Selection archive replay differed")
        self.module("lab.probability_audit","--cache",p/"probability","--out",w/"probability")
        count=tree_same(w/"probability",p/"expected/site/probability_audit")
        self.record(f"Ordered W13 selection packet reopened and all {count} C probability output files matched.")
        data=self.module("lab.context_audit","--cache",p/"website","--weather-cache",p/"environment")
        (w/"context.json").write_bytes(data)
        json_same(w/"context.json",r/"context-cutoffs.json")
        self.record("Real NWS, personnel and weekly ranking clock probes matched.")
        self.module("lab.venue_publication","--cache",p/"external","--receipt",w/"grib.json")
        json_same(w/"grib.json",r/"external-weather-origin.json")
        if shutil.which("gdalinfo") and shutil.which("gdallocationinfo"):
            self.module("lab.venue_publication","--cache",p/"external","--gdal","--receipt",w/"grib-gdal.json")
            json_same(w/"grib-gdal.json",r/"external-weather-origin.json")
            self.record("NOAA native GRIB2 origin, forecast time, grid pixel and GDAL temperature replay matched.")
        else:
            self.record("NOAA native GRIB2 origin and forecast-time proof matched. GDAL tools unavailable on this host.")
        daily=p/"observer"
        receipts=sorted((daily/"receipts").glob("*.json"))
        check(receipts,"Missing daily source observer receipts")
        for receipt in receipts:
            check(digest(receipt)==receipt.stem.split("-")[-1],"Daily source receipt hash mismatch")
        self.module("lab.external_monitor","--verify-catalog",daily/"nflverse-releases.json","--receipt",receipts[-1])
        recheck = ("from pathlib import Path\nimport json,sys\nfrom lab.external_monitor import summarize,reference_schemas\n"
                   "r=json.loads(Path(sys.argv[1]).read_bytes()); schemas=reference_schemas(Path.cwd())\n"
                   "for family,c in r['families'].items():\n"
                   " q=c.get('qualified')\n"
                   " if q is None: continue\n"
                   " asset=next(i for i in c['inventory']['matching_assets'] if i['id']==q['asset_id'])\n"
                   " assert summarize(Path(sys.argv[2])/q['name'],asset,family,r['season'],schemas[family])==q['summary']\n")
        self.call([self.python,"-B","-c",recheck,receipts[-1],daily/"assets"])
        self.record("External observer catalogs and input files reproduced the recorded roster and snap summaries.")

    def full(self):
        p=self.payload;w=self.work;r=self.source/"reports"
        self.module("lab.migrate","--primary",p/"workbooks/primary.xlsx","--secondary",p/"workbooks/secondary.xlsx",
                    "--audit",p/"workbooks/audit.xlsx","--database",w/"workbooks.sqlite","--report",w/"migration.json")
        json_same(w/"migration.json",r/"migration.json")
        target=json.loads((r/"migration-receipt.json").read_bytes())["migration_database_sha256"]
        check(digest(w/"workbooks.sqlite")==target,"Workbook rebuild bytes differ")
        self.record("Three original XLSX files rebuilt the byte-identical workbook database.")
        env=p/"environment"
        self.module("lab.environment","--cache",env,"--website-cache",p/"website"/self.meta["checkpoint_revision"],
                    "--out",w/"environment-site","--receipt",w/"environment.json")
        json_same(w/"environment.json",r/"environment-results.json")
        base,=env.glob("context-history-*.sqlite")
        check(digest(base)==self.meta["base_database_sha256"],"Historical source database does not reproduce")
        # The snap experiment was registered against the pre-generation database.
        # Rebuild its literal source bytes before the external publisher adds its generation table.
        ext=w/"registered-snap-input.sqlite"
        rebuild = ("import json,sqlite3,sys\nfrom pathlib import Path\nfrom lab.external_store import build\n"
                   "locked=json.loads(Path('registry/external-inputs.json').read_bytes())['files']\n"
                   "db=sqlite3.connect(sys.argv[1]); build(db,Path(sys.argv[2]),locked,False); db.close()\n")
        self.call([self.python,"-B","-c",rebuild,ext,p/"external"])
        check(digest(ext)==self.meta["external_database_sha256"],"Registered snap input database does not reproduce")
        external_release=w/"external-publication.sqlite"
        self.module("lab.external","--cache",p/"external","--history-db",base,"--database",external_release,
                    "--out",w/"external","--receipt",w/"external.json")
        json_same(w/"external.json",r/"external-results.json")
        count=tree_same(w/"external",p/"expected/site/external")
        check(digest(external_release)==self.meta["external_release_database_sha256"],"Released external database does not reproduce")
        self.record(f"Retained NFL and new external databases rebuilt; {count} external projection files match.")
        for file in (base,ext,external_release,w/"workbooks.sqlite"):
            with sqlite3.connect(file.resolve().as_uri()+"?mode=ro",uri=True) as db:
                check(db.execute("PRAGMA integrity_check").fetchone()==("ok",)
                      and not db.execute("PRAGMA foreign_key_check").fetchone(),"SQLite integrity check failed")
        factors=p/"factor/inputs";out=w/"workload"
        self.module("lab.workload_study_run","--database",base,"--provider-cache",factors,"--public",out,
                    "--private",w/"workload-private","--report",w/"base-study.json")
        json_same(w/"base-study.json",r/"workload-study-v1.json")
        check(digest(w/"workload-private/player-week-cases.jsonl.gz")==self.meta["workload_ledger_sha256"],
              "Private longitudinal case ledger differs")
        self.module("lab.workload_study_snaps","--database",base,"--extension",ext,"--provider-cache",factors,
                    "--public",out,"--report",w/"snap-study.json")
        self.module("lab.chronology_audit","--database",base,"--extension",ext,"--cache",factors,"--receipt",w/"chronology.json")
        json_same(w/"snap-study.json",r/"workload-snap-study-v1.json")
        json_same(w/"chronology.json",r/"workload-chronology.json")
        count=tree_same(out,p/"expected/site/workload_audit")
        self.record(f"Workload, snap, case-ledger and chronology receipts and {count} files matched.")
        self.module("lab.outcome_repairs","--inputs",factors,"--environment",env,"--identity",p/"peer-cache",
                    "--peer-rows",p/"peer-cache/rows.json","--cache",p/"outcome-repairs","--workbooks",w/"workbooks.sqlite",
                    "--tickets",p/"factor/original-strength-run.zip","--private",w/"repairs-private","--report",w/"repairs.json",
                    "--site",w/"repairs")
        json_same(w/"repairs.json",r/"outcome-repairs.json")
        count=tree_same(w/"repairs",p/"expected/site/repairs")
        tree_same(w/"repairs-private",p/"case-evidence/repairs")
        self.record(f"Source repairs, private evidence digests, before/after controls and {count} output files matched.")
        tests=subprocess.run([str(self.python),"-B","-m","unittest","discover","-s","tests","-q"],cwd=self.source,
                             env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        check(tests.returncode==0,tests.stderr.decode(errors="replace")[-3500:])
        summary=next((line for line in tests.stderr.decode().splitlines() if line.startswith("Ran ")),"suite passed")
        self.record("Bundled regression suite passed. "+summary)
        first = next(o["first_lab_persistence"]["commit"] for o in json.loads((w/"origins.json").read_bytes())["origins"]
                     if o["revision"]==self.meta["checkpoint_revision"])
        pinned=w/"initial-board-layout"
        pinned.mkdir()
        (pinned/"manifest.json").write_bytes(self.call(["git","show",first+":site/data/research/manifest.json"]))
        fixture = ("import sys,unittest\nfrom pathlib import Path\nsys.path.insert(0,'tests')\n"
                   "import test_sources\ntest_sources.PUBLIC=Path(sys.argv[1])\n"
                   "t=test_sources.PublishedContract('test_pinned_checkpoint_when_served')\n"
                   "res=t.run(); assert res.wasSuccessful() and not res.skipped\n")
        self.call([self.python,"-B","-c",fixture,pinned])
        self.record("Initial-board parity test passed on its own first Git manifest.")


def main():
    # Both 'python package.zip' and 'python docs/verify_audit1_owner.py package.zip' work.
    default = Path(sys.argv[0]) if Path(sys.argv[0]).suffix==".zip" else None
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",nargs="?" if default else None,default=default,type=Path)
    parser.add_argument("--quick",action="store_true",help="Verify membership and rerun frozen release, C and context checks")
    parser.add_argument("--sha256",help="Independent outer archive digest to match before extraction")
    parser.add_argument("--receipt",type=Path,help="Create a new owner-only verification note outside temporary storage")
    args=parser.parse_args()
    outer=digest(args.archive)
    if args.sha256:
        check(outer==args.sha256,"Outer archive digest mismatch")
    with tempfile.TemporaryDirectory(prefix="nfl-audit1-private-") as folder:
        private=Path(folder);payload=private/"package";payload.mkdir()
        sums=members(args.archive,payload)
        print(f"Verified {len(sums)} retained payload files. Archive SHA-256 {outer}",flush=True)
        work=private/"replay";work.mkdir()
        runner=Replay(payload,work)
        runner.setup()
        runner.quick()
        if not args.quick:
            runner.full()
        note=dict(archive=args.archive.name,sha256=outer,verified_members=len(sums),audited_release=runner.meta["audited_release"],
                  mode="quick" if args.quick else "full",checks=runner.log,passed=True)
        if args.receipt:
            with args.receipt.open("x") as target:
                json.dump(note,target,sort_keys=True,indent=2)
                target.write("\n")
        print("Offline owner verification passed.",flush=True)


if __name__=="__main__":
    main()

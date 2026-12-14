"""Single-writer rolling weather intake. Frozen checkpoint exports use lab.environment."""
from __future__ import annotations

import argparse
from datetime import timedelta
import gzip
import json
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlsplit

from .environment import DESCRIPTIONS, LABELS, PACKET_SHA, forecast_rows
from .environment_io import REGISTRY, encoded, get, sealed, sha, timestamp
from .environment_weather import capture_key, clock, collect, replay
from .release import ROOT, put, single_writer, validate_pack
from .sources import BOARD_PATH, checked_payload, git_blob, immutable_revision

SCHEDULE_REPO = "https://api.github.com/repos/nflverse/nfldata"
CHECKPOINT = "https://github.com/NickNicky19/NFL-matchup-context-lab/tree/main/evidence-public/weather"
WORKFLOW = "https://github.com/NickNicky19/NFL-matchup-context-lab/actions/workflows/research.yml"


def bound_inputs(root, cache_root):
    state = json.loads((root/"site/data/status.json").read_bytes())
    manifest = json.loads((root/"site/data/research/manifest.json").read_bytes())
    rev = immutable_revision(state["source_revision"])
    if state["state"] != "Current" or manifest["revision"] != rev:
        raise ValueError("A current producer-bound release is required")
    season, week = manifest["season"], manifest["week"]
    src = root/"releases"/str(int(season))/f"w{int(week):02}"/rev/"sources.json"
    proof = json.loads(src.read_bytes())
    if proof["revision"] != rev:
        raise ValueError("Source proof and current board disagree")
    record, = (v for v in proof["files"] if v["path"] == BOARD_PATH)
    board_path = cache_root/rev/BOARD_PATH
    raw = checked_payload(cache_root/rev, BOARD_PATH, manifest["board_blob"])
    if record["git_blob"] != manifest["board_blob"] or record["sha256"] != sha(raw):
        raise ValueError("Verified source board hash conflict")
    board = json.loads(raw)
    if (board["season"], board["week"], board["generated_at"]) != (season, week, manifest["as_of"]):
        raise ValueError("Board season, week or issuance conflict")
    games = [{k:r.get(k) for k in ("id","home","away","venue","kickoff")} for r in board["games"]]
    return rev, board_path, record["sha256"], board, sha(encoded(sorted(games,key=lambda g:g["id"])))


def current_schedule(cache):
    # Resolve the branch once, then fetch both metadata and bytes at that commit.
    rev = immutable_revision(json.loads(get(SCHEDULE_REPO + "/git/ref/heads/master"))["object"]["sha"])
    meta = json.loads(get(SCHEDULE_REPO + "/contents/data/games.csv?ref="+rev))
    blob = immutable_revision(meta["sha"])
    path = cache/(blob+".csv")
    if path.exists():
        raw = path.read_bytes()
    else:
        raw = get("https://raw.githubusercontent.com/nflverse/nfldata/"+rev+"/data/games.csv")
        if git_blob(raw) != blob:
            raise ValueError("Current nflverse schedule Git verification failed")
        sealed(path, raw)
    if len(raw) != meta["size"] or git_blob(raw) != blob:
        raise ValueError("Schedule source readback failed")
    return dict(commit=rev, git_blob=blob, sha256=sha(raw), bytes=len(raw)), path


def cached_observations(root, live):
    known = {}
    checkpoint = root/"evidence-public/weather"/(PACKET_SHA + ".json")
    if checkpoint.exists():
        for r in json.loads(checkpoint.read_bytes())["sources"]:
            known[capture_key(r["url"],r["sha256"])] = r["available_not_after"]
    for file in sorted((live/"first-seen").glob("*.json")):
        rec = json.loads(file.read_bytes())
        if capture_key(rec["url"], rec["sha256"]) != file.stem:
            raise ValueError("Invalid persisted first-observation identity")
        clock(rec["first_captured_at"])
        known[file.stem] = min((known.get(file.stem, rec["first_captured_at"]),
                               rec["first_captured_at"]),key=clock)
    return known


def retain_packet(live, file, packet, revision, schedule):
    for src in packet["sources"]:
        sig = src["sha256"]
        body = gzip.decompress((file.parent/"nws"/(sig+".json.gz")).read_bytes())
        if sha(body) != sig or len(body) != src["bytes"]:
            raise ValueError("Raw source mismatch during weather persistence")
        sealed(live/"nws"/(sig+".json"), body)
        first = {k:src[k] for k in ("url","sha256","bytes")}
        first["first_captured_at"] = src["available_not_after"]
        sealed(live/"first-seen"/(capture_key(src["url"],sig)+".json"),encoded(first))
    dest = live/str(packet["season"])/f"w{packet['week']:02}"/file.stem
    sealed(dest/"packet.json",file.read_bytes())
    sealed(dest/"inputs.json",encoded({"board_revision":revision,"board_sha256":packet["board_sha256"],
                                      "schedule":schedule,"forecast_packet_sha256":file.stem}))


def window_state(board, now):
    starts = [clock(row["kickoff"]) for row in board["games"]]
    if not starts or len(starts) > 20:
        raise ValueError("Invalid regular-season slate size")
    return sum(now < start <= now + timedelta(days=7) for start in starts)


def capture_health(packet, count, good):
    """Identify unsupported venue coverage separately from failed source intake."""
    if any(r.get("fetch_failed") for r in packet["events"]):
        return "Degraded", "Weather source acquisition failed. Showing last qualified windows."
    if not good:
        if count and sum(r.get("unmapped_venue") is True for r in packet["events"]) == count:
            return "Unsupported", (
                f"FAA venue matches for 0 of {count} upcoming games. No NWS request qualified. "
                "Showing last qualified windows."
            )
        return "Degraded", "No complete usable NWS game window. Showing last qualified windows."
    return ("Current" if good == count else "Partial",
            f"Complete area forecasts for {good} of {count} upcoming games inside seven days. "
            "Unknown conditions remain in the event table.")


def view(id_, title, description, source_url, keys, rows, path, season=None, week=None):
    raw = encoded(rows)
    return ({"id":id_,"title":title,"description":description,"source_url":source_url,
             "columns":[{"key":k,"label":LABELS.get(k,k.replace("_"," ").capitalize())} for k in keys],
             "row_count":len(rows),"status":"Research",
             "partitions":[dict(path=path,season=season,week=week,rows=len(rows),bytes=len(raw),sha256=sha(raw))]},raw)


def publish(out, previous, table, status):
    """Publish a complete pack from an isolated stage with a rollback on replacement error."""
    if table is None:
        last = next((d for d in previous.get("datasets",[]) if d["id"]=="weather_live"),None)
        rows = []
        if last:
            for part in last["partitions"]:
                rows.extend(json.loads((out/part["path"]).read_bytes()))
        table = rows
    ds = DESCRIPTIONS["weather_forecasts"]
    season = table[0]["season"] if table else None
    week = table[0]["week"] if table else None
    keys = ds[3].split()
    values = [{k:r.get(k) for k in keys} for r in table]
    forecast, points = view("weather_live","Latest collected NWS game windows",ds[1],CHECKPOINT,
                            keys,values,"forecasts.json",season,week)
    status_keys = ["status","season","week","attempted_at","last_qualified_at","board_revision",
                   "in_window","qualified","message","evidence_url"]
    status_table, notes = view("weather_status","Weather intake status",
            "Qualifying NWS windows cover four hours. Acquisition is capped at one attempt per six-hour UTC slot for an unchanged game slate after success. Source changes and failures are retained.",
            WORKFLOW,status_keys,[{k:status.get(k) for k in status_keys}],"status.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent.parent) as tmp:
        stage = Path(tmp)/"pack"
        stage.mkdir()
        (stage/"forecasts.json").write_bytes(points)
        (stage/"status.json").write_bytes(notes)
        put(stage/"index.json",dict(schema_version=1,as_of=status["attempted_at"],weather=status,
                                   datasets=[forecast,status_table]))
        validate_pack(stage/"index.json")
        backup = Path(tmp)/"previous"
        if out.exists():
            out.rename(backup)
        try:
            stage.rename(out)
        except Exception:
            if backup.exists():
                backup.rename(out)
            raise


def refresh(root, cache_root):
    out = root/"site/data/weather_live"
    live = root/"evidence-public/weather/live"
    cache = cache_root/"environment"
    cache.mkdir(parents=True,exist_ok=True)
    with single_writer(root/".git/weather-refresh.lock"):
        previous = validate_pack(out/"index.json") if (out/"index.json").exists() else {}
        old = previous.get("weather",{})
        now = timestamp()
        slot = clock(now).strftime("%Y%m%d") + "-" + str(clock(now).hour//6)
        status = dict(old, attempted_at=now, slot=slot, evidence_url=None, qualified=None, in_window=None)
        table = None
        try:
            rev, board_path, board_sig, board, slate = bound_inputs(root,cache_root)
            count = window_state(board,clock(now))
            status.update(board_revision=rev,season=board["season"],week=board["week"],in_window=count,
                          qualified=None,slate=slate)
            if (old.get("slot"),old.get("slate"),old.get("status")) == (slot,slate,"Current"):
                print("Qualified weather capture already persisted in this UTC slot")
                return True
            if not count:
                status.update(status="No upcoming games in range",message="Previous captured windows remain available.")
            else:
                schedule, schedule_path = current_schedule(cache)
                lock=json.loads(REGISTRY.read_text())
                faa_spec=lock["context"]["faa-all.json"]
                sealed(cache/"faa-all.json",(root/"evidence-public/weather/faa"/(faa_spec["sha256"]+".json")).read_bytes())
                first=cached_observations(root,live)
                with tempfile.TemporaryDirectory(dir=cache) as tmp:
                    packet_file=collect(cache,board_path,schedule_path,board_sig,schedule["sha256"],
                                        Path(tmp),True,first_seen=first)
                    packet=replay(packet_file,cache)
                    retain_packet(live,packet_file,packet,rev,schedule)
                rows=forecast_rows_live(packet)
                good=sum(r["status"]=="Experimental" for r in rows)
                link=(CHECKPOINT+f"/live/{board['season']}/w{board['week']:02}/{packet_file.stem}/packet.json")
                state, message = capture_health(packet, count, good)
                status.update(qualified=good, evidence_url=link, status=state, message=message)
                if state in ("Current", "Partial"):
                    table=rows
                    status.update(last_qualified_at=packet["completed_at"])
        except (ValueError,OSError,KeyError,TypeError,IndexError) as exc:
            reason = (f"{urlsplit(exc.geturl()).hostname} returned HTTP {exc.code}"
                      if isinstance(exc, HTTPError) else type(exc).__name__)
            status.update(status="Degraded",message=f"Weather intake failed ({reason}). Showing last qualified windows.")
            print("Weather intake failed:",exc)
        publish(out,previous,table,status)
        print(status["status"],status["message"])
        return status["status"]!="Degraded"


def forecast_rows_live(packet):
    # The upstream scoreboard can contain an added or removed game between the two captures.
    bound = [row for row in packet["events"] if "fields" in row]
    result = forecast_rows(dict(packet,events=bound))
    for row in packet["events"]:
        if "fields" not in row:
            result.append({"season":packet["season"],"week":packet["week"],"event":row["event"],
                           "status":"Unsupported","context_type":row.get("reason","Unbound event")})
    return sorted(result,key=lambda r:r["event"])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache",type=Path,required=True)
    ap.add_argument("--root",type=Path,default=ROOT)
    args=ap.parse_args()
    raise SystemExit(0 if refresh(args.root,args.cache) else 2)

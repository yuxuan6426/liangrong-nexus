"""Remote-only historical data acquisition with bounded pages and raw lineage."""
from __future__ import annotations

import argparse
import calendar
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import threading
import time
import urllib.error
import urllib.request

LIMIT = 8 * 1024 * 1024
ENDPOINT = "https://api.tushare.pro"


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def atomic(path, value):
    raw = canonical(value)
    if len(raw) > LIMIT:
        raise ValueError("INDEX_SHARD_LIMIT")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def runtime_token(path):
    st = path.lstat()
    if not (stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1
            and stat.S_IMODE(st.st_mode) == 0o600 and 0 < st.st_size <= 65536):
        raise ValueError("CREDENTIAL_METADATA")
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = re.fullmatch(r"\s*(?:export\s+)?TUSHARE_TOKEN\s*=\s*(.*?)\s*", line)
        if match:
            return match.group(1).strip().strip("'\"")
    raise ValueError("REQUIRED_RUNTIME_CREDENTIAL_UNAVAILABLE")


class Collector:
    def __init__(self, root, credential, interval=1.25):
        self.root = root.resolve()
        if not str(self.root).startswith("/home/admin/.local/share/qf-remote-experiments/campaigns/"):
            raise ValueError("REMOTE_DATA_ROOT_REQUIRED")
        self.root.mkdir(parents=True, exist_ok=True)
        self.token = runtime_token(credential)
        self.interval = interval
        self.rate_lock = threading.Lock()
        self.index_lock = threading.Lock()
        self.next_request = 0.0
        self.started = time.monotonic()
        self.count = 0

    def wait_slot(self):
        with self.rate_lock:
            delay = self.next_request - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self.next_request = time.monotonic() + self.interval
        disk = os.statvfs(self.root)
        if disk.f_bavail / disk.f_blocks < 0.20:
            raise RuntimeError("STORAGE_RESERVE")

    def request(self, api, params, fields, limit=5000, offset=0):
        params = dict(params, limit=limit, offset=offset)
        request_spec = {"api": api, "params": params, "fields": fields, "endpoint": ENDPOINT}
        key = sha(canonical(request_spec))
        directory = self.root / "raw" / api
        directory.mkdir(parents=True, exist_ok=True)
        meta_path = directory / (key + ".meta.json")
        if meta_path.exists():
            meta = json.loads(meta_path.read_text())
            if meta["status"] == "SUCCESS":
                data_path = directory / meta["raw_name"]
                raw = data_path.read_bytes()
                if sha(raw) != meta["sha256"]:
                    raise RuntimeError("RAW_CACHE_HASH_MISMATCH")
                return json.loads(raw), meta
        prior = list(directory.glob(key + ".attempt*.json")) + list(directory.glob(key + ".error*.json"))
        attempt = 1 + max([int(re.search(r"(?:attempt|error)(\d+)\.json$", p.name).group(1)) for p in prior], default=0)
        if attempt > 3:
            raise RuntimeError("DATA_READ_ATTEMPT_BUDGET")
        self.wait_slot()
        started = utc()
        payload = json.dumps({"api_name": api, "token": self.token, "params": params, "fields": fields}).encode()
        request = urllib.request.Request(ENDPOINT, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        raw_name = key + f".attempt{attempt}.json"
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                raise ValueError("SOURCE_PAGE_TOO_LARGE")
            if self.token.encode() in raw:
                raise ValueError("SENSITIVE_RESPONSE")
            with (directory / raw_name).open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            data = json.loads(raw)
            items = (data.get("data") or {}).get("items") or []
            meta = dict(request_spec, request_id=key, started_at=started, finished_at=utc(),
                        attempt=attempt, status="SUCCESS" if data.get("code") == 0 else "PROVIDER_RESPONSE",
                        provider_code=data.get("code"), rows=len(items), bytes=len(raw), sha256=sha(raw), raw_name=raw_name)
            if data.get("code") != 0:
                msg = str(data.get("msg") or "")
                meta["provider_message"] = msg if self.token not in msg else "REDACTED"
            atomic(meta_path, meta)
            return data, meta
        except Exception as exc:
            atomic(directory / (key + f".error{attempt}.json"),
                   dict(request_spec, started_at=started, finished_at=utc(), error_type=type(exc).__name__, status="READ_ERROR"))
            raise

    def paged(self, api, params, fields, max_pages=10):
        rows, parents = [], []
        for page in range(max_pages):
            response, meta = self.request(api, params, fields, offset=page * 5000)
            parents.append(meta)
            if meta["status"] != "SUCCESS":
                return {"status": meta["status"], "api": api, "params": params, "parents": parents, "rows": []}
            obj = response.get("data") or {}
            page_rows = [dict(zip(obj.get("fields") or [], values)) for values in obj.get("items") or []]
            rows.extend(page_rows)
            if len(page_rows) < 5000:
                return {"status": "SUCCESS", "api": api, "params": params, "parents": parents, "rows": rows}
        raise ValueError("SOURCE_PAGE_BUDGET")

    def save_clean(self, spec_id, data):
        parent_refs = [{"request_id": p["request_id"], "sha256": p["sha256"], "raw_name": p["raw_name"]}
                       for p in data.get("parents", []) if "sha256" in p]
        out = {"schema_version": "qf.acquired-table.v1", "spec_id": spec_id,
               "api": data["api"], "params": data["params"], "fields": data["fields"], "status": data["status"],
               "rows": data["rows"], "parents": parent_refs, "source": ENDPOINT}
        path = self.root / "clean" / (spec_id + ".json")
        atomic(path, out)
        return {"path": str(path.relative_to(self.root)), "sha256": sha(path.read_bytes()),
                "rows": len(out["rows"]), "status": out["status"], "api": out["api"], "spec_id": spec_id}

    def fetch_table(self, spec):
        spec_id, api, params, fields = spec
        try:
            path = self.root / "clean" / (spec_id + ".json")
            if path.exists():
                obj = json.loads(path.read_text())
                if obj["status"] == "SUCCESS":
                    if obj["api"] != api or obj["params"] != params or obj.get("fields") != fields:
                        raise ValueError("CLEAN_CACHE_SPEC_MISMATCH")
                    for parent in obj["parents"]:
                        raw = (self.root / "raw" / api / parent["raw_name"]).read_bytes()
                        if sha(raw) != parent["sha256"]:
                            raise ValueError("CLEAN_PARENT_HASH_MISMATCH")
                    return {"path": str(path.relative_to(self.root)), "sha256": sha(path.read_bytes()),
                            "rows": len(obj["rows"]), "status": obj["status"], "api": api, "spec_id": spec_id}
            data = self.paged(api, params, fields)
            data["fields"] = fields
            return self.save_clean(spec_id, data)
        except Exception as exc:
            return {"spec_id": spec_id, "api": api, "status": "READ_ERROR", "error_type": type(exc).__name__}

    def batch(self, specs, name, workers=2):
        results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            jobs = {pool.submit(self.fetch_table, spec): spec[0] for spec in specs}
            for future in concurrent.futures.as_completed(jobs):
                result = future.result()
                results.append(result)
                with self.index_lock:
                    self.count += 1
                    atomic(self.root / (name + "_index.json"), {"phase": name, "completed": len(results),
                           "total": len(specs), "records": sorted(results, key=lambda x: x["spec_id"]), "updated_at": utc()})
                print(json.dumps({"phase": name, "completed": len(results), "total": len(specs),
                                  **{k: result.get(k) for k in ("spec_id", "status", "rows")}}), flush=True)
        return sorted(results, key=lambda x: x["spec_id"])

    def acquire(self):
        months = [(year, month) for year in range(2015, 2026) for month in range(1, 13)
                  if (year, month) >= (2015, 12)]
        specs = [("calendar", "trade_cal", {"exchange": "SSE", "start_date": "20150101", "end_date": "20260115"},
                  "exchange,cal_date,is_open,pretrade_date")]
        for year, month in months:
            specs.append((f"universe_{year}{month:02}", "index_weight",
                          {"index_code": "399300.SZ", "start_date": f"{year}{month:02}01",
                           "end_date": f"{year}{month:02}{calendar.monthrange(year, month)[1]}"},
                          "index_code,con_code,trade_date,weight"))
        specs += [("stock_basic_" + status, "stock_basic", {"exchange": "", "list_status": status},
                   "ts_code,symbol,name,industry,list_date,delist_date,market,exchange") for status in ("L", "D", "P")]
        first = self.batch(specs, "universe")
        months_frozen, union = [], set()
        for year, month in months:
            path = self.root / "clean" / f"universe_{year}{month:02}.json"
            if not path.exists():
                continue
            table = json.loads(path.read_text())
            by_date = {}
            for row in table["rows"]:
                by_date.setdefault(row["trade_date"], []).append(row)
            dates = sorted(day for day, rows in by_date.items()
                           if len(rows) == 300 and len({r["con_code"] for r in rows}) == 300
                           and all(float(r["weight"]) > 0 for r in rows))
            if not dates:
                months_frozen.append({"month": f"{year}{month:02}", "status": "SNAPSHOT_COVERAGE_GAP"})
                continue
            selected = by_date[dates[-1]]
            union.update(r["con_code"] for r in selected)
            months_frozen.append({"month": f"{year}{month:02}", "snapshot_date": dates[-1],
                                  "assets": sorted(r["con_code"] for r in selected), "status": "MONTHLY_SNAPSHOT",
                                  "source_sha256": sha(path.read_bytes()), "usage_rule": "NEXT_MONTH_FIRST_TRADING_DAY"})
        atomic(self.root / "universe_coverage.json", {"created_at": utc(), "models_evaluated": 0,
               "monthly_snapshots": months_frozen, "union_assets": sorted(union),
               "target_identity": "STOCK_MONTHLY_300_NEXT_MONTH_VISIBLE", "months_requested": len(months),
               "months_complete": sum(m["status"] == "MONTHLY_SNAPSHOT" for m in months_frozen)})
        if len(months_frozen) != len(months) or any(m["status"] != "MONTHLY_SNAPSHOT" for m in months_frozen):
            atomic(self.root / "acquisition_state.json", {"state": "UNIVERSE_COVERAGE_REVIEW", "updated_at": utc(),
                   "union_assets": len(union), "models_evaluated": 0})
            return
        panels = []
        configs = {
            "daily": "ts_code,trade_date,open,high,low,close,pre_close,vol,amount",
            "adj_factor": "ts_code,trade_date,adj_factor",
            "stk_limit": "ts_code,trade_date,pre_close,up_limit,down_limit",
        }
        for asset in sorted(union):
            for api, fields in configs.items():
                panels.append((api + "_" + asset.replace(".", "_"), api,
                               {"ts_code": asset, "start_date": "20150101", "end_date": "20260115"}, fields))
        second = self.batch(panels, "market")
        atomic(self.root / "acquisition_state.json", {"state": "ACQUISITION_FINISHED", "updated_at": utc(),
               "union_assets": len(union), "requested_market_tables": len(panels),
               "successful_market_tables": sum(r["status"] == "SUCCESS" for r in second),
               "phase_indices": ["universe_index.json", "market_index.json"],
               "models_evaluated": 0, "wall_seconds": time.monotonic() - self.started,
               "raw_and_clean_location": "REMOTE_ONLY", "maximum_response_bytes": LIMIT,
               "minimum_request_interval_seconds": self.interval})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--credential", type=Path, default=Path.home() / "Downloads/.env")
    parser.add_argument("--interval", type=float, default=1.25)
    args = parser.parse_args()
    if args.interval < 1.0:
        parser.error("minimum interval is one second")
    Collector(args.root, args.credential, args.interval).acquire()


if __name__ == "__main__":
    main()

import os, sys
from pathlib import Path
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

def resolve_workspace() -> Path:
    if os.environ.get("QF_WORKSPACE_ROOT"):
        return Path(os.environ["QF_WORKSPACE_ROOT"]).resolve()
    p = Path(__file__).resolve()
    for parent in p.parents:
        if (parent / "dataset").is_dir() and (parent / "engine" / "qf_algorithm").is_dir():
            return parent
    return Path(__file__).resolve().parents[3]

WS_ROOT = resolve_workspace()
ENGINE_SRC = WS_ROOT / "engine" / "qf_algorithm"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))
os.environ.setdefault("QF_DATA_ROOT", str(WS_ROOT / "dataset"))

import argparse, json, re, urllib.request

def load_api_key() -> str:
    if os.environ.get("BOCHA_API_KEY"):
        return os.environ["BOCHA_API_KEY"].strip()
    env_file = WS_ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = re.match(r"^BOCHA_API_KEY=(.+)$", line.strip())
            if m:
                return m.group(1).strip().strip("'\"")
    raise RuntimeError("BOCHA_API_KEY is not set in environment or D:\\Q-Fintelligence\\.env")

def main():
    parser = argparse.ArgumentParser(description="Bocha Web Search CLI")
    parser.add_argument("--query", required=True)
    parser.add_argument("--freshness", choices=["noLimit", "oneDay", "oneWeek", "oneMonth", "oneYear"], default="noLimit")
    parser.add_argument("--count", type=int, default=8)
    args = parser.parse_args()

    key = load_api_key()
    payload = json.dumps({
        "query": args.query,
        "freshness": args.freshness,
        "summary": True,
        "count": args.count,
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.bocha.cn/v1/web-search",
        data=payload,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    items = data.get("data", {}).get("webPages", {}).get("value", [])
    results = []
    for idx, it in enumerate(items, 1):
        results.append({
            "citation": f"[{idx}]",
            "title": it.get("name"),
            "url": it.get("url"),
            "siteName": it.get("siteName"),
            "datePublished": it.get("datePublished"),
            "summary": (it.get("summary") or it.get("snippet") or "")[:500],
        })
    print(json.dumps({"status": "PASS", "query": args.query, "count": len(results), "results": results}, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()

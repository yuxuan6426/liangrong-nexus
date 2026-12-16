"""
量融智枢 (Q-Fintelligence) 官网与公开展示仓 README 3D 蓝白视觉资产生成脚本。

说明：
- 所有 18 张成品 PNG 均已归档于 `website/public/art/`，克隆仓库后无需重复生成；
- 仅在需要重绘或新增同风格配图时使用本脚本；
- 需在环境变量中配置 `OPENDEV_API_KEY`（NextRouter API Key），切勿硬编码写入源码。

用法示例：
  python scripts/generate_website_art.py                 # 补齐缺失文件（跳过已存在文件）
  python scripts/generate_website_art.py --force cap-1.png  # 强制重绘指定文件
"""

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "website" / "public" / "art"
OUT_DIR.mkdir(parents=True, exist_ok=True)

API_KEY = os.environ.get("OPENDEV_API_KEY", "").strip()
ENDPOINTS = [
    "https://us.api.openai-next.com/v1/images/generations",
    "https://api.openai-next.com/v1/images/generations",
]
MODELS = ["gpt-image-2.6", "gpt-image-2.5", "gpt-image-1.5"]

CAP_SHARED_STYLE = (
    "Cohesive flagship enterprise software product showcase illustration in the exact luminous blue-white style "
    "of China Telecom Quantum (royal blue #2B5AED, periwinkle sky blue #5A8AF4, ice cyan accents, crisp pure frosted white glass) "
    "set on a clean soft bright periwinkle-white studio gradient background (#EEF3FF to #E5EEFF) with gentle floating volumetric light, "
    "ultra-refined 3D glassmorphism, clean geometric precision, balanced centered 3:2 composition with comfortable breathing room, "
    "consistent camera perspective, studio reflections and soft cobalt ambient shadows. "
    "STRICTLY NO TEXT, NO LETTERS, NO NUMBERS, NO CHINESE CHARACTERS, NO PSEUDO-TEXT, NO WATERMARKS, NO LOGOS anywhere."
)

TASKS = [
    {
        "file": "hero-slide-1.png",
        "size": "1536x1024",
        "background": "transparent",
        "quality": "high",
        "prompt": (
            "Enterprise tech website hero illustration in the exact clean Chinese telecom quantum software style "
            "(luminous royal blue #2B5AED, periwinkle sky blue, frosted white glass). "
            "Layered floating translucent frosted-glass software cards arranged in refined isometric depth: "
            "a radiant 3D sapphire-blue crystalline quantum Bloch sphere with delicate glowing orbital rings in the center-left, "
            "floating sleek white UI glass panels behind and beside it showing abstract smooth cobalt-blue upward portfolio curves, "
            "clean node-network risk graph dots, and soft blue shield badges. "
            "Soft ambient blue shadow, ultra-clean commercial 3D UI art, airy bright lighting, transparent background. "
            "STRICTLY NO TEXT, NO LETTERS, NO NUMBERS, NO CHINESE CHARACTERS, NO WATERMARKS anywhere."
        ),
    },
    {
        "file": "hero-slide-2.png",
        "size": "1536x1024",
        "background": "transparent",
        "quality": "high",
        "prompt": (
            "Enterprise tech hero 3D illustration in luminous royal blue (#2B5AED), ice cyan, and pure frosted white glass. "
            "A sleek sculptural 3D superconducting quantum processor wafer floating at an elegant angle, made of translucent cobalt glass "
            "and silver-white precision micro-circuit traces, connected via graceful luminous blue light beams to four floating rounded "
            "frosted-glass hexagonal agent nodes hovering around it. "
            "Ultra-clean national-lab & flagship telecom cloud aesthetic, crisp studio reflections, transparent background. "
            "STRICTLY NO TEXT, NO LETTERS, NO NUMBERS, NO CHARACTERS anywhere."
        ),
    },
    {
        "file": "adv-1.png",
        "size": "1024x1024",
        "background": "transparent",
        "quality": "medium",
        "prompt": (
            "Single centered 3D frosted-glass enterprise tech icon in vibrant royal blue (#2B5AED), sky blue, and pure white: "
            "a translucent cobalt-blue faceted shield enclosing a glowing white precision geometric quantum wave & balance symbol, "
            "with two delicate translucent blue orbital rings around it. Soft glassmorphism, smooth specular highlights, "
            "clean centered composition with margin, transparent background. STRICTLY NO TEXT, NO LETTERS, NO NUMBERS."
        ),
    },
    {
        "file": "adv-2.png",
        "size": "1024x1024",
        "background": "transparent",
        "quality": "medium",
        "prompt": (
            "Single centered 3D frosted-glass enterprise tech icon in vibrant royal blue (#2B5AED), sky blue, and pure white: "
            "a sleek 3D luminous blue glass hexagonal hub with four interconnected glowing white spheres orbiting in clean symmetry. "
            "Smooth matte-glass refraction, crisp modern Chinese telecom cloud UI icon style, "
            "centered with margin, transparent background. STRICTLY NO TEXT, NO LETTERS, NO NUMBERS."
        ),
    },
    {
        "file": "adv-3.png",
        "size": "1024x1024",
        "background": "transparent",
        "quality": "medium",
        "prompt": (
            "Single centered 3D frosted-glass enterprise tech icon in vibrant royal blue (#2B5AED), cyan-blue, and pure white: "
            "a sleek 3D translucent sapphire-blue quantum circuit chip with glowing white qubit nodes and clean isometric pins, "
            "layered frosted glass depth, studio specular highlights, centered with margin, transparent background. "
            "STRICTLY NO TEXT, NO LETTERS, NO NUMBERS."
        ),
    },
    {
        "file": "adv-4.png",
        "size": "1024x1024",
        "background": "transparent",
        "quality": "medium",
        "prompt": (
            "Single centered 3D frosted-glass enterprise tech icon in vibrant royal blue (#2B5AED), sky blue, and pure white: "
            "a sleek 3D translucent cobalt-blue desktop server cube protected by a floating frosted-white crystalline dome and precision lock core. "
            "Clean glassmorphism, studio lighting, centered with margin, transparent background. STRICTLY NO TEXT, NO LETTERS, NO NUMBERS."
        ),
    },
    {
        "file": "cap-1.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "high",
        "prompt": (
            f"{CAP_SHARED_STYLE} "
            "Subject: Multi-Agent Collaborative Desktop Workbench. "
            "A sleek floating translucent white-glass desktop application window angled gracefully in soft 3D depth: "
            "left narrow frosted sidebar with four glowing royal-blue circular specialist agent nodes stacked vertically, "
            "center clean white-glass chat & workflow canvas featuring smooth abstract royal-blue and soft-indigo message pill bars "
            "and a glowing rising financial portfolio curve card, right floating translucent decision summary tile with four luminous "
            "interconnected glass spheres hovering above it linked by delicate sapphire light threads."
        ),
    },
    {
        "file": "cap-2.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "high",
        "prompt": (
            f"{CAP_SHARED_STYLE} "
            "Subject: Tianyan Superconducting Quantum Cloud Key & Gateway Integration. "
            "Left foreground shows a refined floating white frosted-glass configuration card containing a glowing 3D sapphire-blue "
            "crystalline key token and security shield badge with a soft emerald active indicator orb; flowing luminous blue optical-fiber "
            "light streams bridge smoothly from the key card to the right side where a sculptural 3D superconducting quantum processor wafer "
            "floats inside a radiant translucent blue cloud halo ring with delicate silver micro-circuit paths."
        ),
    },
    {
        "file": "cap-3.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "high",
        "prompt": (
            f"{CAP_SHARED_STYLE} "
            "Subject: Financial Risk Network to Quantum QUBO/Ising Mathematical Bridge. "
            "A clean symmetrical 3D visual transformation across a luminous translucent crystal bridge: "
            "on the left, a sleek floating 3D financial asset risk graph made of sapphire spheres connected by fine directional glowing blue arcs "
            "above a subtle candlestick wave plane; in the center, an elegant arched optical-glass prism bridge refracting clean cobalt light rays; "
            "on the right, a pristine floating 3D symmetrical Ising spin lattice & translucent blue QUBO matrix cube with glowing geometric grid nodes."
        ),
    },
    {
        "file": "cap-4.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "high",
        "prompt": (
            f"{CAP_SHARED_STYLE} "
            "Subject: Quantum Circuit Compilation & Statistical Receipt Auditing. "
            "In the upper-left to center, horizontal luminous sapphire quantum circuit rails with crisp translucent 3D glass quantum gate blocks "
            "and glowing cyan entangling links (XY-QAOA topology); flowing seamlessly into the lower-right, layered floating white frosted-glass "
            "audit & verification cards showing clean smooth blue probability distribution bell curves, neat bar histograms, and a prominent "
            "radiant 3D glass verification checkmark medallion glowing in cobalt blue and soft teal."
        ),
    },
    {
        "file": "readme-banner.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "high",
        "prompt": (
            f"{CAP_SHARED_STYLE} "
            "Subject: Flagship Panoramic Product Hero Banner for a Quantum-Classical Financial Intelligence Platform. "
            "A breathtaking centered architectural 3D glass sculpture: a luminous multifaceted royal-blue optical-glass quantum crystal core "
            "levitating above a sleek circular translucent glass dais, encircled by graceful concentric silver-and-cobalt orbital rings, "
            "flanked symmetrically by sleek floating translucent white UI glass panels showing abstract upward financial curves on the left "
            "and clean quantum circuit lattice nodes on the right, four radiant satellite spheres orbiting smoothly in balanced harmony."
        ),
    },
    {
        "file": "stats-wave-bg.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "medium",
        "prompt": (
            "Wide abstract enterprise technology banner background matching China Telecom Quantum website style: "
            "deep royal midnight navy blue gradient (#061539 to #0E347E) swept across by flowing luminous 3D sapphire and cyan "
            "digital particle waves, fine glowing light-dot mesh undulations and soft bokeh sparkles across the horizon, "
            "clean open center area for white text overlay. STRICTLY NO TEXT, NO LETTERS, NO NUMBERS, NO LOGOS."
        ),
    },
    {
        "file": "scene-1.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "low",
        "prompt": (
            "Moody low-key editorial architectural photography of a modern financial district glass skyscraper boardroom at dusk, "
            "subtle cool steel-blue ambient lighting, sleek dark glass table reflecting city lights, refined corporate tone "
            "with darker upper-left area suitable for crisp white Chinese title overlay. Photorealistic, NO TEXT, NO LOGOS."
        ),
    },
    {
        "file": "scene-2.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "low",
        "prompt": (
            "Moody low-key editorial photography of a sleek modern institutional risk control center desk with soft cool blue glass reflections "
            "and blurred abstract geometric light lines in deep slate-blue shadows, clean dark negative space for white text overlay. "
            "Photorealistic, NO TEXT, NO NUMBERS, NO LOGOS."
        ),
    },
    {
        "file": "scene-3.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "low",
        "prompt": (
            "Moody low-key editorial photography of a prestigious university scientific research laboratory with sleek optical glass lenses "
            "and subtle cobalt-blue laser light reflections in cool shadow, dark upper area for white text overlay. Photorealistic, NO TEXT, NO LOGOS."
        ),
    },
    {
        "file": "scene-4.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "low",
        "prompt": (
            "Moody low-key macro photography of a golden-and-sapphire superconducting quantum dilution refrigerator cryostat chamber "
            "illuminated with subtle deep blue laboratory lighting, clean dark areas for white text overlay. Photorealistic, NO TEXT, NO LOGOS."
        ),
    },
    {
        "file": "scene-5.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "low",
        "prompt": (
            "Moody low-key architectural photography looking up at dramatic sleek modern financial headquarters glass towers against a deep dusk blue sky, "
            "crisp geometric lines, calm authoritative state-enterprise tone. Photorealistic, NO TEXT, NO LOGOS."
        ),
    },
    {
        "file": "scene-6.png",
        "size": "1536x1024",
        "background": "opaque",
        "quality": "low",
        "prompt": (
            "Moody low-key editorial photography of a high-security modern enterprise data & audit center hallway with cool blue glass panels "
            "and rhythmic subtle blue LED light strips receding into clean dark perspective. Photorealistic, NO TEXT, NO LOGOS."
        ),
    },
]


def call_image_api(task: dict) -> bytes:
    payload_base = {
        "prompt": task["prompt"],
        "size": task["size"],
        "quality": task["quality"],
        "background": task["background"],
        "output_format": "png",
    }
    last_err = None
    for model in MODELS:
        for endpoint in ENDPOINTS:
            payload = dict(payload_base, model=model)
            req = urllib.request.Request(
                endpoint,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {API_KEY}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=300) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                item = (raw.get("data") or [{}])[0]
                if item.get("b64_json"):
                    return base64.b64decode(item["b64_json"])
                if item.get("url"):
                    with urllib.request.urlopen(item["url"], timeout=120) as img_resp:
                        return img_resp.read()
                raise RuntimeError("Empty image payload")
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="ignore")[:300]
                last_err = f"HTTP {e.code} ({model}): {body}"
                if e.code == 429:
                    time.sleep(8)
                elif e.code in (401, 403):
                    raise RuntimeError(last_err)
                else:
                    time.sleep(2)
            except Exception as e:
                last_err = f"{type(e).__name__} ({model}): {e}"
                time.sleep(2)
    raise RuntimeError(f"Failed to generate {task['file']}: {last_err}")


def main() -> None:
    if not API_KEY:
        print("ERROR: 请先设置环境变量 OPENDEV_API_KEY 再运行本脚本。", file=sys.stderr)
        sys.exit(1)
    force = "--force" in sys.argv
    only = {a for a in sys.argv[1:] if not a.startswith("--")}
    selected = [t for t in TASKS if not only or t["file"] in only]
    for idx, task in enumerate(selected, 1):
        out_file = OUT_DIR / task["file"]
        if not force and out_file.exists() and out_file.stat().st_size > 10_000:
            print(f"[{idx}/{len(selected)}] Skip existing {task['file']}")
            continue
        print(f"[{idx}/{len(selected)}] Generating {task['file']} ({task['size']})...")
        img_bytes = call_image_api(task)
        out_file.write_bytes(img_bytes)
        print(f"  -> Saved {out_file.name} ({len(img_bytes) / 1024:.1f} KB)")
        if idx < len(selected):
            time.sleep(1.5)


if __name__ == "__main__":
    main()

"""Build browser demos from pinned project commits into public/play/. Needs git, node and godot4 locally.

Built files are committed, so deploys and the Bunny backup never depend on a project build succeeding later.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import third_party

ROOT = Path(__file__).resolve().parents[1]
PLAY = ROOT / "public" / "play"
DEMOS = {
    "evolve-health": {"repo": "https://github.com/anthony-firn/evolve-health.git", "build": "health"},
    "evolve-hosting": {"repo": "https://github.com/anthony-firn/evolve-hosting.git", "build": "node"},
    "evolve-jobs": {"repo": "https://github.com/anthony-firn/evolve-jobs.git", "build": "jobs"},
    "evolve-inbox": {"repo": "https://github.com/anthony-firn/evolve-inbox.git", "build": "node"},
    "evolve-llm": {"repo": "https://github.com/anthony-firn/evolve-llm.git", "build": "llm"},
    "pulse-pop": {"repo": "https://github.com/anthony-firn/pulse-pop.git", "build": "expo",
                  "description": "Play Pulse Pop, a quick touch game built with Expo and React Native, in your browser."},
    "emberwake": {"repo": "https://github.com/anthony-firn/emberwake.git", "build": "godot",
                  "description": "Play Emberwake, a 3D action roguelike made with Godot and Blender, in your browser."},
    "symmetry-forge": {"repo": "https://github.com/anthony-firn/symmetry-forge.git", "build": "pyodide"},
    "retirement": {"repo": "https://github.com/anthony-firn/retirement-research.git", "build": "copy"},
    "fairground": {"repo": "https://github.com/anthony-firn/fairground.git", "build": "vite"},
    "emergence": {"repo": "https://github.com/anthony-firn/emergence.git", "build": "rust"},
    "de111": {"repo": "https://github.com/anthony-firn/de111.git", "build": "static"},
    "de221": {"repo": "https://github.com/anthony-firn/de221.git", "build": "static"},
}
PYODIDE = "314.0.7"
PYODIDE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
GODOT_PRESET = """[preset.0]
name="Web"
platform="Web"
runnable=true
dedicated_server=false
custom_features=""
export_filter="all_resources"
include_filter=""
exclude_filter="blender/*, tests/*, agents/*, reports/*, build/*, web/*"
export_path="build/index.html"
encryption_include_filters=""
encryption_exclude_filters=""
encrypt_pck=false
encrypt_directory=false

[preset.0.options]
custom_template/debug=""
custom_template/release=""
variant/extensions_support=false
variant/thread_support=false
vram_texture_compression/for_desktop=true
html/canvas_resize_policy=2
html/focus_canvas_on_start=true
html/experimental_virtual_keyboard=false
html/export_icon=true
html/custom_html_shell=""
html/head_include=""
progressive_web_app/enabled=false
"""


def run(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True)


def build_expo(src, name):
    app = json.loads((src / "app.json").read_text())
    app["expo"].setdefault("experiments", {})["baseUrl"] = f"/play/{name}"
    app["expo"]["web"]["output"] = "single"
    (src / "app.json").write_text(json.dumps(app, indent=2))
    run("npm", "ci", "--no-audit", "--no-fund", cwd=src)
    run("npm", "test", cwd=src)
    run("npx", "expo", "export", "--platform", "web", "--output-dir", "dist", cwd=src)
    return src / "dist"


def build_godot(src, name):
    preset = GODOT_PRESET
    if (src / "web" / "shell.html").exists():
        preset = preset.replace('html/custom_html_shell=""', 'html/custom_html_shell="res://web/shell.html"')
    (src / "export_presets.cfg").write_text(preset)
    (src / "build").mkdir(exist_ok=True)
    (src / "build" / ".gdignore").touch()
    run("godot4", "--headless", "--import", "--path", ".", cwd=src)
    run("godot4", "--headless", "--path", ".", "--export-release", "Web", "build/index.html", cwd=src)
    out = src / "build"
    # Move Godot's inline style and start-up script into files so the page runs without 'unsafe-inline' scripts.
    page = (out / "index.html").read_text()
    if "index.png" not in page:
        (out / "index.png").unlink(missing_ok=True)
    style = re.search(r"<style>(.*?)</style>", page, re.S)
    script = re.search(r'<script src="index.js"></script>\s*<script>(.*?)</script>', page, re.S)
    (out / "index.css").write_text(style.group(1).strip() + "\n")
    (out / "index.start.js").write_text(script.group(1).strip() + "\n")
    page = page.replace(style.group(0), '<link rel="stylesheet" href="index.css">')
    page = page.replace(script.group(0), '<script src="index.js"></script>\n\t\t<script src="index.start.js"></script>')
    (out / "index.html").write_text(page)
    return out


def build_pyodide(src, name):
    """Static lab page from demos/<name>/, the project's package as a zip, and a pinned Pyodide core."""
    out = src / "site"
    shutil.copytree(ROOT / "demos" / name, out)
    shutil.make_archive(str(out / "symforge"), "zip", src / "src", "symforge")
    run("npm", "pack", f"pyodide@{PYODIDE}", "--silent", cwd=src)
    run("tar", "xzf", f"pyodide-{PYODIDE}.tgz", cwd=src)
    (out / "pyodide").mkdir()
    for file in PYODIDE_FILES:
        shutil.copy2(src / "package" / file, out / "pyodide" / file)
    return out  # build_demo adds pyodide/NOTICE.txt (Pyodide, CPython and Emscripten licenses)


def build_copy(src, name):
    """Pages kept in this repository under demos/<name>/, copied as they are; nothing is taken from the project.
    BUILD.json still records the project commit they go with: its open-data code exports their data files and the
    fixtures their browser math is tested against."""
    out = src / "site"
    shutil.copytree(ROOT / "demos" / name, out)
    return out


def build_vite(src, name):
    """The project's own tests, then its Vite web build. The app shell gets the site's canonical link."""
    run("npm", "ci", "--no-audit", "--no-fund", cwd=src)
    run("npm", "test", cwd=src)
    run("npm", "run", "app:build", cwd=src)
    out = src / "app" / "dist"
    page = out / "index.html"
    page.write_text(page.read_text().replace(
        "</head>", f'  <link rel="canonical" href="https://www.evolvetech.dev/play/{name}/">\n</head>', 1))
    return out


def build_node(src, name):
    """A Node-built static demonstration with its own tests and no production data."""
    run("npm", "ci", "--no-audit", "--no-fund", cwd=src)
    run("npm", "test", cwd=src)
    run("npm", "run", "build", cwd=src)
    return src / "public"


def build_jobs(src, name):
    """Bundle the browser job search; provider form fixtures require Chromium."""
    run("npm", "ci", "--no-audit", "--no-fund", cwd=src)
    run("npx", "playwright", "install", "chromium", cwd=src)
    run("npm", "test", cwd=src)
    run("npm", "run", "build", cwd=src)
    return src / "dist" / "site"


def build_llm(src, name):
    """Test the Rust WebGPU engine and its browser modules, then compile it to WebAssembly with the app.

    GPU and model tests run when this machine has a GPU and GGUF files in $EVOLVE_LLM_MODELS;
    otherwise they skip themselves and only the fixture and unit tests run.
    """
    run("cargo", "test", "--release", cwd=src)
    run("node", "--test", "tests/web.test.mjs", cwd=src)
    out = src / "dist"
    run(sys.executable, "tools/build_web.py", "--out", str(out), cwd=src)
    return out


def build_health(src, name):
    """Encrypted health records: run the Node tests (crypto vectors, sync, membership, FHIR, importers), then
    publish the buildless web/ folder as is. The Argon2id WebAssembly is committed and checked by those tests."""
    run("npm", "ci", "--no-audit", "--no-fund", cwd=src)
    run("npm", "test", cwd=src)
    out = Path(tempfile.mkdtemp()) / "web"
    shutil.copytree(src / "web", out)
    # The site copy names its canonical address; self-hosted copies of the repo do not.
    for page, path in ((out / "index.html", f"/play/{name}/"), (out / "share" / "index.html", f"/play/{name}/share/")):
        link = f'<link rel="canonical" href="https://www.evolvetech.dev{path}">'
        page.write_text(page.read_text().replace("</head>", f"{link}\n</head>", 1))
    return out


def build_static(src, name):
    """A buildless browser tool: run the project's own tests, then publish its web/ folder as is."""
    run("npm", "test", cwd=src)
    return src / "web"


def build_rust(src, name):
    """Compile the project's Rust models to WebAssembly and copy its own lab UI."""
    out = src / "web" / "dist"
    run(sys.executable, str(src / "web" / "build.py"), "--out", str(out), cwd=src)
    return out


def build_demo(src, name):
    demo = DEMOS[name]
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=src, capture_output=True, text=True, check=True).stdout.strip()
    provenance = {"source": demo["repo"], "commit": commit}
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=src, capture_output=True, text=True, check=True).stdout
    if dirty:
        # A local preview must not claim to be the unmodified published commit.
        digest = hashlib.sha256()
        names = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                               cwd=src, capture_output=True, check=True).stdout.decode().split("\0")
        for filename in sorted(set(names) - {""}):
            path = src / filename
            if path.is_file():
                digest.update(filename.encode() + b"\0" + path.read_bytes() + b"\0")
        provenance.update(modified=True, working_tree_sha256=digest.hexdigest())
    out = {"expo": build_expo, "godot": build_godot, "pyodide": build_pyodide, "copy": build_copy, "vite": build_vite, "node": build_node, "jobs": build_jobs, "rust": build_rust, "static": build_static, "llm": build_llm, "health": build_health}[demo["build"]](src, name)
    # The site's third-party notices for this app (tools/third_party_sources.json): for example Emberwake's
    # THIRD-PARTY-LICENSES.txt and GODOT_COPYRIGHT.txt, Pyodide's NOTICE.txt, pdf-lib's and Pulse Pop's notices.
    third_party.write(name, out)
    if demo["build"] == "rust":
        provenance["wasm_sha256"] = hashlib.sha256((out / "emergence_web.wasm").read_bytes()).hexdigest()
    if demo["build"] == "health":
        provenance["wasm_sha256"] = hashlib.sha256((out / "src" / "lib" / "argon2.wasm").read_bytes()).hexdigest()
    if demo["build"] == "llm":
        provenance["wasm_sha256"] = hashlib.sha256((out / "pkg" / "evolve_llm_bg.wasm").read_bytes()).hexdigest()
    if "description" in demo:
        page = out / "index.html"
        head = (f'<meta name="description" content="{demo["description"]}">'
                f'<link rel="canonical" href="https://www.evolvetech.dev/play/{name}/"></head>')
        page.write_text(page.read_text().replace("</head>", head, 1))
    target = PLAY / name
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(out, target, ignore=shutil.ignore_patterns(".gdignore", "*.import"))
    (target / "BUILD.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(f"{name}: built {commit[:12]}{' + local changes' if dirty else ''} into {target.relative_to(ROOT)}")


def site_edits(name):
    """Edits the site made by hand to a built demo, listed under "site_edits" in its BUILD.json. A rebuild undoes them."""
    build = PLAY / name / "BUILD.json"
    edits = json.loads(build.read_text()).get("site_edits") if build.exists() else None
    return [*edits.get("removed", []), *edits.get("reworded", [])] if edits else []


def main(names, local_source=None, drop_site_edits=False):
    blocked = {name: site_edits(name) for name in names or DEMOS if site_edits(name)}
    if blocked and not drop_site_edits:
        raise SystemExit("\n".join(f"{name}: a rebuild would undo these site edits (public/play/{name}/BUILD.json)\n"
                                   + "\n".join(f"  - {edit}" for edit in edits) for name, edits in blocked.items())
                         + "\nMake them upstream first, or pass --drop-site-edits.")
    if local_source:
        if len(names) != 1:
            raise SystemExit("--local-source requires exactly one demo name")
        build_demo(local_source.resolve(), names[0])
        return
    for name in names or DEMOS:
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / name
            run("git", "clone", "--quiet", DEMOS[name]["repo"], str(src), cwd=temp)
            build_demo(src, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", choices=list(DEMOS))
    parser.add_argument("--local-source", type=Path, help="Build one local source checkout, recording uncommitted source provenance")
    parser.add_argument("--drop-site-edits", action="store_true", help="Rebuild even where BUILD.json lists site edits it would undo")
    args = parser.parse_args()
    main(args.names, args.local_source, args.drop_site_edits)

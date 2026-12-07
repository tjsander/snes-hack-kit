"""Run a Lua test script against a ROM in headless Mesen 2 and collect what it reports.

    python3 -m snes_hack_kit.mesen ROM script.lua [-p NAME=VALUE ...] [--shots DIR] [--mesen PATH]

The script is run with snes_hack_kit/lua/harness.lua prepended (see that file for the H.* API). Mesen is
found from --mesen, then $MESEN, then "Mesen" on the PATH. It runs as `Mesen --testrunner ROM script`,
with DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 set (without it, Mesen 2 aborts on some Linux systems).

Mesen must have a standard controller on port 1 (Settings > Input, or "Snes": {"Port1": {"Type":
"SnesController"}} in Mesen's settings.json), or the script's button presses never reach the game.

As a library:
    res = run("game.sfc", "test.lua", params={"STAGE": 3})
    res.ok, res.status          # True / "done", "timeout", "error", "crash"
    res.lines                   # every printed line except screenshots and dumps
    res.get("MODE")             # the text of each "MODE ..." line, in order
    res.screenshots["title"]    # PNG bytes from H.shot("title")
    res.dumps["oam"]            # bytes from H.dump("oam", ...)
"""
import argparse, os, pathlib, re, shutil, subprocess, sys, tempfile
from dataclasses import dataclass, field

HARNESS = pathlib.Path(__file__).resolve().parent / "lua" / "harness.lua"


@dataclass
class Result:
    returncode: int
    status: str
    lines: list = field(default_factory=list)
    screenshots: dict = field(default_factory=dict)
    dumps: dict = field(default_factory=dict)
    error: str = ""

    @property
    def ok(self):
        return self.status == "done"

    def get(self, tag):
        return [l[len(tag) + 1:] for l in self.lines if l == tag or l.startswith(tag + " ")]


def parse(stdout, returncode=0):
    res = Result(returncode, "crash")
    for line in stdout.splitlines():
        if line.startswith("PNG "):
            _, tag, data = line.split(" ", 2)
            res.screenshots[tag] = bytes.fromhex(data.strip())
        elif line.startswith("DUMP "):
            _, tag, data = line.split(" ", 2)
            res.dumps[tag] = bytes.fromhex(data.strip())
        elif line.startswith("HARNESS "):
            word, _, rest = line[8:].partition(" ")
            res.status, res.error = word, rest
            res.lines.append(line)
        elif line.strip() and "Uninitialized" not in line:
            res.lines.append(line)
    return res


def find_mesen(path=None):
    for cand in (path, os.environ.get("MESEN"), shutil.which("Mesen"), shutil.which("mesen")):
        if cand and pathlib.Path(cand).exists():
            return str(cand)
    raise FileNotFoundError("Mesen not found: pass --mesen PATH or set $MESEN")


def lua_string(v):
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def build_script(script_text, params=None, max_frames=36000):
    head = "HARNESS_PARAMS = {" + ", ".join(f"[{lua_string(k)}] = {lua_string(v)}" for k, v in (params or {}).items())
    head += "}\nHARNESS_MAX_FRAMES = " + str(int(max_frames)) + "\n"
    return head + HARNESS.read_text() + "\n-- ---- test script ----\n" + script_text


def run(rom, script, params=None, mesen=None, timeout=600, max_frames=36000):
    """script: a path to a .lua file, or Lua source text."""
    is_file = "\n" not in str(script) and pathlib.Path(script).is_file()
    text = pathlib.Path(script).read_text() if is_file else str(script)
    with tempfile.TemporaryDirectory(prefix="snes-hack-kit-") as tmp:
        lua = pathlib.Path(tmp) / "test.lua"
        lua.write_text(build_script(text, params, max_frames))
        env = dict(os.environ, DOTNET_SYSTEM_GLOBALIZATION_INVARIANT="1")
        try:
            proc = subprocess.run([find_mesen(mesen), "--testrunner", str(rom), str(lua)], capture_output=True,
                                  text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired as e:
            out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
            res = parse(out, -1)
            res.status, res.error = "timeout", f"Mesen still running after {timeout} s"
            return res
    res = parse(proc.stdout, proc.returncode)
    if res.error:   # point Lua line numbers at the test script, not the combined file
        offset = build_script("", params, max_frames).count("\n")
        name = pathlib.Path(script).name if is_file else "script"
        res.error = re.sub(r"\S*test\.lua:(\d+):", lambda m: f"{name}:{int(m[1]) - offset}:", res.error)
        res.lines = [f"HARNESS error {res.error}" if l.startswith("HARNESS error") else l for l in res.lines]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mesen-harness", description=__doc__.split("\n\n")[0])
    ap.add_argument("rom")
    ap.add_argument("script")
    ap.add_argument("-p", "--param", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--shots", help="directory to save screenshots in (TAG.png)")
    ap.add_argument("--dumps", help="directory to save memory dumps in (TAG.bin)")
    ap.add_argument("--mesen")
    ap.add_argument("--timeout", type=int, default=600, help="seconds before Mesen is stopped")
    ap.add_argument("--max-frames", type=int, default=36000, help="emulated frames before the script is stopped")
    a = ap.parse_args(argv)
    params = dict(kv.split("=", 1) for kv in a.param)
    res = run(a.rom, a.script, params, a.mesen, a.timeout, a.max_frames)
    for line in res.lines:
        print(line)
    for folder, items, ext in ((a.shots, res.screenshots, "png"), (a.dumps, res.dumps, "bin")):
        if folder:
            pathlib.Path(folder).mkdir(parents=True, exist_ok=True)
            for tag, data in items.items():
                (pathlib.Path(folder) / f"{tag}.{ext}").write_bytes(data)
    if res.screenshots and not a.shots:
        print(f"({len(res.screenshots)} screenshots not saved: use --shots DIR)")
    sys.exit(0 if res.ok else 1)


if __name__ == "__main__":
    main()

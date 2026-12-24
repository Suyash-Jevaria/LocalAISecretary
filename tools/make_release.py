"""Builds the two files for a GitHub release into dist\\:
  Orbitary-Setup.exe             the one-click installer, with its own Python and packages inside
  Orbitary-<version>-update.zip  only the code, for the Update button (app/update.py)

Run:  py tools\\make_release.py <folder with python\\> <Inno Setup's ISCC.exe>
<folder with python\\> is a "runtime" folder made by Install.bat: Orbitary's own Python with requirements.txt installed.
It only takes the files listed in CODE, so nothing private (data, logs, launch) can end up in a release."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
CODE = ["Orbitary.pyw", "Install.bat", "requirements.txt", "orbitary.ico", "LICENSE", "README.md", "CHANGELOG.md", "app", "docs", "tools/speed_test.py",
        "Speed test.bat", "tools/phonelink_send.ps1"]
SKIP = re.compile(r"(^|/)(__pycache__|config\.json|\.env.*|.*\.(pyc|log|db.*|tmp))$", re.I)


def files():
    for c in CODE:
        p = os.path.join(ROOT, c)
        if os.path.isfile(p):
            yield c
        else:
            if not os.path.isdir(p):
                raise SystemExit("missing: " + c)
            for d, dirs, names in os.walk(p):
                dirs[:] = [x for x in dirs if x != "__pycache__"]
                for n in names:
                    yield os.path.relpath(os.path.join(d, n), ROOT).replace("\\", "/")


def main(runtime, iscc):
    with open(os.path.join(ROOT, "app", "config.py"), encoding="utf-8") as f:
        version = re.search(r'^VERSION = "([\d.]+)"', f.read(), re.M).group(1)
    shutil.rmtree(DIST, ignore_errors=True)
    stage = os.path.join(DIST, "stage")
    code = [f for f in files() if not SKIP.search(f)]
    with zipfile.ZipFile(os.path.join(DIST if os.path.isdir(DIST) else (os.makedirs(DIST) or DIST), f"Orbitary-{version}-update.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for f in code:
            z.write(os.path.join(ROOT, f), f)
            os.makedirs(os.path.dirname(os.path.join(stage, f)), exist_ok=True)
            shutil.copyfile(os.path.join(ROOT, f), os.path.join(stage, f))
    shutil.copytree(os.path.join(runtime, "python"), os.path.join(stage, "runtime", "python"), ignore=shutil.ignore_patterns("__pycache__"))
    scripts = os.path.join(stage, "runtime", "python", "Scripts")
    for n in os.listdir(scripts):                          # pip's helper programs hold this PC's folder names. The DLLs beside them are needed
        if not n.lower().endswith(".dll"):
            os.remove(os.path.join(scripts, n))
    sys.path.insert(0, ROOT)
    from app import engine
    for n in engine.RUNTIME:
        if not os.path.isfile(os.path.join(scripts, n)):
            raise SystemExit(f"{n} is missing from the bundled Python, so new PCs couldn't start the AI")
    here = re.compile(re.escape(os.path.expanduser("~")).encode(), re.I)
    for d, _, names in os.walk(stage):
        for n in names:
            with open(os.path.join(d, n), "rb") as f:
                if here.search(f.read()):
                    raise SystemExit("This file names your user folder, so nothing was built: " + os.path.join(d, n))
    subprocess.run([iscc, "/Q", f"/DVersion={version}", f"/DStage={stage}", f"/DOut={DIST}", os.path.join(ROOT, "tools", "installer", "orbitary.iss")], check=True)
    shutil.rmtree(stage)
    for n in sorted(os.listdir(DIST)):
        p = os.path.join(DIST, n)
        with open(p, "rb") as f:
            print(n, f"{os.path.getsize(p) / 1e6:.1f} MB", hashlib.sha256(f.read()).hexdigest())
    print(len(code), "code files, version", version)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])

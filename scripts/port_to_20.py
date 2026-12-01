#!/usr/bin/env python3
"""Port OCA modules from Odoo 19.0 (or 18.0 with --from 18) to 20.0.

Usage:
  python3 scripts/port_to_20.py --odoo <odoo20 src> --python <odoo20 python> <repo>/<module> [...]

Steps per module:
  1. copy from third_party/src/<repo>/<module> (19.0) to oca20/<module>
  2. bump manifest version 19.0.x -> 20.0.x
  3. run Odoo's own upgrade_code scripts one by one (19.x, 20.x, owl3-migration)
  4. restore licence/copyright header comments the upgrade drops from XML
  5. replace t-esc with t-out in views (forbidden in Odoo 20 arch)
Afterwards: install, run the module's tests, and fix what remains by hand
(usually `_test_user_groups` on test classes - see docs/PORTING_20.md).
"""
import argparse, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC, DST = ROOT / "third_party" / "src", ROOT / "oca20"
HEADER = re.compile(r'^(<\?xml[^>]*\?>\s*)?(<!--.*?-->\s*)+', re.S)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--odoo", required=True)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--from", dest="src_version", default="19", choices=["18", "19"],
                    help="source version; 18 reads third_party/src18 and also runs the 18.x upgrade steps")
    ap.add_argument("modules", nargs="+", help="repo/module, e.g. manufacture/quality_control_oca")
    a = ap.parse_args()
    DST.mkdir(exist_ok=True)
    src_root = SRC if a.src_version == "19" else ROOT / "third_party" / "src18"
    headers = {}
    for spec in a.modules:
        repo, mod = spec.split("/")
        src, dst = src_root / repo / mod, DST / mod
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
        for x in src.rglob("*.xml"):
            m = HEADER.match(x.read_text())
            if m:
                headers[dst / x.relative_to(src)] = m.group(0)
        man = dst / "__manifest__.py"
        man.write_text(re.sub(r'"version":\s*"1[89]\.0\.', '"version": "20.0.', man.read_text()))
        # "--" inside an XML comment is invalid XML; the upgrade tool cannot parse such files
        for x in dst.rglob("*.xml"):
            t = x.read_text()
            fixed = re.sub(r"<!--(.*?)-->", lambda c: "<!--" + c.group(1).replace("--", "- -") + "-->", t, flags=re.S)
            if fixed != t:
                x.write_text(fixed)
    # files the upgrade tool cannot parse are set aside and restored afterwards (fix by hand)
    skip = {DST / "account_financial_report/report/templates/trial_balance.xml"}
    parked = {p: p.read_text() for p in skip if p.exists()}
    for p in parked:
        p.write_text('<?xml version="1.0" encoding="utf-8"?>\n<odoo/>\n')  # placeholder
    # run each 19.x/20.x upgrade script on its own: a single combined run crashes when one
    # step deletes a file that a later step still tries to read
    scripts = sorted(p.stem for p in (Path(a.odoo) / "odoo" / "upgrade_code").glob("*.py")
                     if re.match(r"(%s19|20)\.\d+-" % ("18|" if a.src_version == "18" else ""), p.name))
    scripts.append("owl3-migration")  # Owl 2 -> Owl 3 (JS + templates); review the result
    for name in scripts:
        r = subprocess.run([a.python, "odoo-bin", "upgrade_code", "--script", name,
                            "--addons-path", f"{DST},{ROOT / 'third_party20' / 'all'}"],
                           cwd=a.odoo, capture_output=True, text=True)  # exits 1 when it rewrote files
        if "Traceback" in r.stderr + r.stdout:
            print(f"SCRIPT {name} FAILED:\n", (r.stderr + r.stdout)[-1500:])
        subprocess.run(["git", "checkout", "-q", "--", "addons", "odoo"], cwd=a.odoo)  # tool also touches core
    for p, t in parked.items():
        p.write_text(t)
        print("NEEDS MANUAL REVIEW:", p)
    for path, head in headers.items():
        if path.exists():
            body = path.read_text()
            if not HEADER.match(body) or "<!--" not in body[:200]:
                body = re.sub(r'^<\?xml[^>]*\?>\s*', "", body)
                path.write_text(head.rstrip() + "\n" + body)
    for spec in a.modules:
        for v in (DST / spec.split("/")[1]).rglob("views/*.xml"):
            t = v.read_text()
            if "t-esc=" in t:
                v.write_text(t.replace("t-esc=", "t-out="))
    print("ported:", ", ".join(m.split("/")[1] for m in a.modules))


if __name__ == "__main__":
    main()

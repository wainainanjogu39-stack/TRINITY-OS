"""Run all suites, save one report, and exit non-zero if anything failed."""
import re, subprocess, sys, pathlib, platform
here = pathlib.Path(__file__).resolve().parent
out = [f"{platform.platform()} Python {sys.version}"]
failed = []
for name in ("test_core.py", "smoke_new.py", "test_hardening.py", "test_aimanager.py", "test_enterprise.py", "test_native_kernel.py", "test_github_sync.py", "test_pim_ai.py",
             "test_vulns.py", "test_shield.py", "test_posture.py", "test_assess.py", "test_respond.py", "test_soc.py", "test_autosoc.py",
             "test_hwcheck.py", "test_simple.py", "test_token.py"):
    print("Running", name, "...", flush=True)
    pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "test-report.txt").write_text("\n".join(out + [f"INCOMPLETE: stopped during {name}"]), encoding="utf-8")
    try:
        r = subprocess.run([sys.executable, str(here / name)], capture_output=True, timeout=600)
        text = (r.stdout + r.stderr).decode("utf-8", "replace")
        out += [f"===== {name} (exit {r.returncode})", text]
        print(f"  exit {r.returncode}", flush=True)
        if r.returncode or re.search(r"^\s*FAIL\b|passed, [1-9]\d* failed", text, re.M): failed.append(name)
    except subprocess.TimeoutExpired:
        out.append(f"===== {name}: TIMED OUT"); failed.append(name)
out.append("FAILED SUITES: " + (", ".join(failed) or "none"))
report = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "test-report.txt")
report.write_text("\n".join(out), encoding="utf-8")
print(out[-1]); print("Report saved to", report)
sys.exit(1 if failed else 0)

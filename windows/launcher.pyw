"""Windows launcher:  (no argument) open TRINITY | --install | --stop | --uninstall"""
import os, sys, time, socket, subprocess, pathlib, webbrowser, shutil

DIR = pathlib.Path(__file__).resolve().parents[2]          # %LOCALAPPDATA%\TrinityOS
APP = DIR / "app"
PYW = str(pathlib.Path(sys.executable).with_name("pythonw.exe"))
LINKS = {"TRINITY OS": "", "Stop TRINITY OS": "--stop", "Uninstall TRINITY OS": "--uninstall"}
NOWINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ps(script, **env):
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env={**os.environ, **env}, creationflags=NOWINDOW)


def install():
    for name, arg in LINKS.items():
        ps("foreach($f in 'Desktop','Programs'){$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
           "[Environment]::GetFolderPath($f)+'\\'+$env:N+'.lnk');$s.TargetPath=$env:P;$s.Arguments=$env:A;$s.Save()}",
           N=name, P=PYW, A=f'"{__file__}" {arg}')


def stop():
    ps("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Where-Object {$_.CommandLine -like '*-m trinity_core*'}"
       " | ForEach-Object {Stop-Process -Id $_.ProcessId -Force}")


def uninstall():
    import ctypes
    if ctypes.windll.user32.MessageBoxW(0, "Remove TRINITY OS? Your TRINITY files and settings are kept.", "Uninstall", 4) != 6:
        return
    stop()
    for name in LINKS:
        ps("foreach($f in 'Desktop','Programs'){Remove-Item ([Environment]::GetFolderPath($f)+'\\'+$env:N+'.lnk') -ErrorAction SilentlyContinue}", N=name)
    shutil.rmtree(APP, ignore_errors=True)


def running():
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", 7777)) == 0


def start():
    env = {**os.environ, "TRINITY_HOME": str(DIR / "data"), "TRINITY_USER_DIR": str(DIR / "home"),
           "PYTHONPATH": str(APP / "core"), "PYTHONUTF8": "1"}
    if not running():
        with open(DIR / "trinity.log", "a") as log:
            subprocess.Popen([PYW, "-m", "trinity_core"], env=env, stdout=log, stderr=log, creationflags=NOWINDOW)
        for _ in range(60):
            if running():
                break
            time.sleep(0.5)
        else:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, f"TRINITY did not start. See {DIR / 'trinity.log'}", "TRINITY OS", 0)
            return
    url = "http://127.0.0.1:7777/?t=" + (DIR / "data" / "session.token").read_text().strip()
    for root in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = pathlib.Path(os.environ.get(root, "C:\\"), "Microsoft", "Edge", "Application", "msedge.exe")
        if edge.exists():
            subprocess.Popen([str(edge), f"--app={url}", "--start-maximized"])
            return
    webbrowser.open(url)


{"--install": install, "--stop": stop, "--uninstall": uninstall}.get(sys.argv[-1], start)()

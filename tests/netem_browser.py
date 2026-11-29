"""Executa um smoke real do portal com perfil de Chrome temporário."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts/netem"))
from lab import Lab, Profile, cancel, lock, read_profile, run, write


def browser_smoke(lab, output):
    guard = lab.work/"lock"
    profile = read_profile(Path("scenarios/network/delay-25-both.json"))
    chrome = os.environ.get("EXPERIMENT_CHROME")
    node = os.environ.get("EXPERIMENT_NODE")
    windows_chrome = Path("/mnt/c/Program Files/Google/Chrome/Application/chrome.exe")
    default_win_node = shutil.which("node.exe")
    if chrome is None and default_win_node and windows_chrome.is_file():
        chrome = run("wslpath","-w",str(windows_chrome))
        node = default_win_node
    if not chrome or not node:
        return {"state":"not-run","reason":"Defina EXPERIMENT_NODE e EXPERIMENT_CHROME para repetir o Chrome."}
    test = Path("tests/netem_browser.cjs")
    if node.lower().endswith(".exe"):
        win_temp = run("powershell.exe","-NoProfile","-Command","[IO.Path]::GetTempPath()")
        directory = Path(tempfile.mkdtemp(prefix="minicdn-netem-browser-",dir=run("wslpath","-u",win_temp)))
        shutil.copy(test,directory/test.name)
        shutil.copy("tests/experiment-browser.cjs",directory/"experiment-browser.cjs")
        test_path = run("wslpath","-w",str(directory/test.name))
    else:
        test_path = str(test.resolve())
    with lock(guard):
        lab.apply(Profile({**profile.values,"link":"client-edge-01"}),"browser-smoke")
    try:
        result = subprocess.run([node,test_path],capture_output=True,text=True,stdin=subprocess.DEVNULL,timeout=60,
                                env={**os.environ,"EXPERIMENT_CHROME":chrome,
                                     "WSLENV":":".join(filter(None,(os.environ.get("WSLENV"), "EXPERIMENT_CHROME")))})
        (output/"chrome.stderr.txt").write_text(result.stderr)
        if result.returncode:
            if result.stdout:
                (output/"chrome.partial.json").write_text(result.stdout)
            return {"state":"failed","code":result.returncode}
        write(output/"chrome.json",json.loads(result.stdout))
        return {"state":"passed"}
    finally:
        with lock(guard,blocking=True):
            lab.reset("browser-smoke")


if __name__ == "__main__":
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        signal.signal(sig,cancel)
    lab=Lab(Path(sys.argv[1]))
    output=Path(sys.argv[2])
    output.mkdir()
    result=browser_smoke(lab,output)
    write(output/"result.json",result)
    if result["state"]!="passed":
        sys.exit(result["state"])

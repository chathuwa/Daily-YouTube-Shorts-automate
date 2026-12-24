"""Per-user Windows Task Scheduler integration. No stored password or admin rights."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from . import media
from .pipeline import Pipeline, ROOT, today

NAME = "Daily YouTube Shorts - English explainer"
CONFIG = ROOT/"data"/"schedule.json"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def codex_path():
    locations = [shutil.which("codex.exe")]
    if CONFIG.is_file():
        locations.append(media.read(CONFIG).get("codex"))
    # VS Code extension paths change when the extension updates.
    extensions = Path.home()/".vscode"/"extensions"
    locations.extend(sorted(extensions.glob("openai.chatgpt-*/bin/windows-*/codex.exe"),
                            key=lambda p: p.stat().st_mtime, reverse=True))
    for path in locations:
        if path and Path(path).is_file():
            return str(Path(path).resolve())
    raise RuntimeError("Codex CLI not found. Run on the computer with Codex installed.")


def install(at):
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at):
        raise ValueError("Choose a local time in HH:MM, e.g. 08:00.")
    runner = Path(sys.executable).with_name("pythonw.exe")
    if not runner.is_file():
        raise RuntimeError("Use the project's Windows virtual environment.")
    cli = codex_path()
    # Values such as filesystem paths are supplied through the process environment.
    script = r"""
    $ErrorActionPreference = 'Stop'
    if ((Get-TimeZone).Id -ne 'Sri Lanka Standard Time' -and
        [TimeZoneInfo]::Local.GetUtcOffset([DateTime]::Now).TotalMinutes -ne 330) {
        throw 'Choose a computer configured for Sri Lanka local time.'
    }
    $existing = Get-ScheduledTask -TaskName $env:SHORTS_TASK -ErrorAction SilentlyContinue
    if ($existing -and ($existing.Actions.WorkingDirectory -ne $env:SHORTS_ROOT -or
                        $existing.Actions.Arguments -ne '-m shorts.schedule --run')) {
        throw 'A different task already uses this name.'
    }
    $action = New-ScheduledTaskAction -Execute $env:SHORTS_PYTHON -Argument '-m shorts.schedule --run' -WorkingDirectory $env:SHORTS_ROOT
    $trigger = New-ScheduledTaskTrigger -Daily -At ([DateTime]::ParseExact($env:SHORTS_TIME, 'HH:mm', [Globalization.CultureInfo]::InvariantCulture))
    $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
    Register-ScheduledTask -TaskName $env:SHORTS_TASK -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Get-ScheduledTaskInfo -TaskName $env:SHORTS_TASK | Select-Object TaskName,NextRunTime
    """
    env = dict(os.environ, SHORTS_TASK=NAME, SHORTS_PYTHON=str(runner),
               SHORTS_ROOT=str(ROOT), SHORTS_TIME=at)
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                   check=True, env=env, creationflags=HIDDEN)
    CONFIG.parent.mkdir(exist_ok=True)
    media.save(CONFIG, {"time": at, "codex": cli, "task": NAME})


def run():
    day = today()
    folder = ROOT/"data"/"logs"
    folder.mkdir(exist_ok=True, parents=True)
    log = folder/f"{day}.json"
    summary = folder/f"{day}.txt"
    try:
        with closing(Pipeline()) as app:
            job = app.start()
            state = job["state"]
            draft_only = job.get("visibility") == "preview" or app.settings["mode"] == "draft"
            if (state not in ("draft", "rendered", "approved", "processing")
                    or (state == "approved" and draft_only)):
                media.save(log, {"day": day, "state": state, "action": "no work needed"})
                return 0
        command = [codex_path(), "exec", "--ephemeral", "--sandbox", "workspace-write",
                   "--web-search", "live", "-c", "sandbox_workspace_write.network_access=true",
                   "--output-last-message", str(summary), "-"]
        # Keep unfiltered tool traces, signed links and account details out of logs.
        result = subprocess.run(command, cwd=ROOT, input=(ROOT/"DAILY.md").read_bytes(),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=3300, creationflags=HIDDEN)
        with closing(Pipeline()) as app:
            job = app.job(day)
        incomplete = job["state"] in ("draft", "rendered", "uploading", "publishing",
                                      "unknown", "processing")
        code = result.returncode or int(incomplete or (job["state"] == "approved" and not draft_only))
        media.save(log, {"day": day, "job": job, "exit_code": code})
        return code
    except Exception as error:
        media.save(log, {"day": day, "state": "stopped", "reason": type(error).__name__})
        return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--install", metavar="HH:MM")
    action.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.install:
        install(args.install)
    else:
        return run()


if __name__ == "__main__":
    sys.exit(main())

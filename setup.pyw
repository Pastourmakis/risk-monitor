"""One-time setup, started by double-clicking this file.

Builds the dashboard, opens it, and registers a Windows scheduled task that refreshes it on weekdays
at 07:30 and 13:00 (catching up after a missed start). It runs only Python and Windows' own schtasks.exe,
both signed, so Windows Smart App Control lets it run where the old .bat and .ps1 launchers were blocked."""
import os
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASK = "Country Risk Monitor update"


def message(text, error=False):
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        (messagebox.showerror if error else messagebox.showinfo)("Country Risk Monitor", text)
        root.destroy()
    except Exception:
        print(text)


def pythonw():
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return w if w.exists() else exe


def task_xml(py, script, workdir):
    days = "<DaysOfWeek><Monday /><Tuesday /><Wednesday /><Thursday /><Friday /></DaysOfWeek>"
    trig = "".join(
        f"<CalendarTrigger><StartBoundary>2026-01-05T{t}:00</StartBoundary><Enabled>true</Enabled>"
        f"<ScheduleByWeek><WeeksInterval>1</WeeksInterval>{days}</ScheduleByWeek></CalendarTrigger>"
        for t in ("07:30", "13:00"))
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Refreshes the country risk monitor dashboards</Description></RegistrationInfo>
  <Triggers>{trig}</Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <ExecutionTimeLimit>PT20M</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author"><Exec><Command>{escape(str(py))}</Command><Arguments>&quot;{escape(str(script))}&quot;</Arguments><WorkingDirectory>{escape(str(workdir))}</WorkingDirectory></Exec></Actions>
</Task>
"""


def main():
    if sys.version_info < (3, 9):
        message("Python 3.9 or later is needed. Install it from https://www.python.org/downloads/ and run setup.pyw again.", error=True)
        return
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    built = subprocess.run([str(pythonw()), str(HERE / "update.py"), "--open"], cwd=HERE)
    xml = task_xml(pythonw(), HERE / "update.py", HERE)
    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-16") as f:
        f.write(xml)
    try:
        r = subprocess.run(["schtasks", "/Create", "/TN", TASK, "/XML", f.name, "/F"], capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    finally:
        os.unlink(f.name)
    lines = []
    lines.append("The dashboard is built and open in your browser." if built.returncode == 0 else
                 "The first build reported a problem. Details are in output\\update.log.")
    lines.append("It will refresh itself on weekdays at 07:30 and 13:00." if r.returncode == 0 else
                 "The weekday refresh could not be scheduled: " + (r.stderr or r.stdout).strip())
    lines.append("Open it any time with open_dashboard.pyw, or refresh now with update_now.pyw.")
    message("\n\n".join(lines), error=built.returncode != 0 or r.returncode != 0)


if __name__ == "__main__":
    main()

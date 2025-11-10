"""
setup_scheduler.py
Automatically writes a local task XML by detecting your project path.
"""
import os
from datetime import datetime, timedelta

project_path = os.getcwd().replace("\\", "\\\\")
xml_template = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Date>{now}</Date>
    <Author>{user}</Author>
    <Description>Dunning & Curing daily automation task</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{start}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Settings>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{project_path}\\venv\\Scripts\\python.exe</Command>
      <Arguments>scripts\\run_daily_workflow.py</Arguments>
      <WorkingDirectory>{project_path}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""

out_path = "task_generated.xml"
xml = xml_template.format(
    now=datetime.utcnow().isoformat(),
    start=(datetime.utcnow() + timedelta(minutes=5)).isoformat() + "Z",
    user=os.getenv("USERNAME", "unknown"),
    project_path=project_path
)

with open(out_path, "w", encoding="utf-16") as f:
    f.write(xml)

print(f"✅ Generated {out_path}. You can import it into Task Scheduler now.")

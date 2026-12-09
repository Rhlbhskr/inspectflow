# Power Automate Desktop

The Windows desktop flows call one Python command-line runner. The same runner is available on the Automation page through the local FastAPI service. Use the Python-only sequence to verify installation before running the Windows designer.

Install Python 3.11, the InspectFlow backend, Power Automate Desktop, and Excel if you want to automate Excel's local UI. Use a Windows account with access to the chosen folder. Confirm organizational licensing for cloud-triggered or unattended runs. The steps below use a locally started attended flow. [Power Automate Desktop actions](https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference) · [Run DOS command](https://learn.microsoft.com/en-us/power-automate/desktop-flows/actions-reference/scripting)

## Folder layout and variables

Set Root to the actual automation directory, for example C:\InspectFlow\workspace-data\automation. Set PythonExe to C:\InspectFlow\.venv\Scripts\python.exe and ProjectRoot to C:\InspectFlow. Use the same INSPECTFLOW_DATA_DIR for the browser and desktop runner.

| Folder or file | Use |
| --- | --- |
| inbox\BatchName\inspection.json | Ready marker plus ordered source filenames, kinds, reviewer, and checklist |
| processed\Reference | Organized originals and validated inspection JSON |
| review\Reference.zip and .json | Draft archive and current metadata |
| decisions\Reference.json | Reviewer decision, approved revision, and reason |
| archive | Approved inspection packages |
| corrections | Packages requiring corrections |
| tracker.xlsx | Filterable operational tracker |
| workflow-result.json | Machine-readable outcomes from the latest run |

## A. Watch for intake

1. Start the desktop flow manually with an attended polling loop. Use **Get files in folder** with Root\inbox, include subfolders, and filter on inspection.json. Stage each batch's files before committing its inspection.json. Use a unique input directory name.
2. When at least one ready manifest exists, use **Run DOS command** with Working folder set to ProjectRoot and a reasonable timeout for the number of source files.
3. Use **Read text from file** on Root\workflow-result.json, then **Convert JSON to custom object**. For each item in changes, log the reference and result. For failures, show a message or write a local log and preserve the source directory for correction.
4. Use **Launch Excel** on Root\tracker.xlsx. For a separate tracker, **Read from Excel worksheet** and **Write to Excel worksheet** using Reference as the unique key. Keep the output tracker closed while the runner replaces it.
5. In a monitoring loop, use **Wait** for at least five seconds before polling again.

```text
"%PythonExe%" -m inspectflow_cli workflow --folder "%Root%" --action intake
```

The runner verifies file signatures, hashes complete manifests and files for idempotency, creates or resumes a SQLite inspection, extracts evidence, applies the checklist, and saves organized results. Sequential native OCR or the configured fallback handles the documents locally.

## B. Prepare reports

1. Run the same DOS command with `--action prepare`. Read workflow-result.json to identify new drafts.
2. Use **Get files in folder** for Root\review with filter *.json, then **Read text from file** and **Convert JSON to custom object**. Use the reference to find the corresponding ZIP. Record the revision in the tracker.
3. Use **Display message** or a local handoff to direct the assigned reviewer to the Review Queue. The draft ZIP contains PDF, Word, Excel, originals, audit history, structured results, and a checksum manifest.

## C. Record an approval or rejection

1. Open a pending inspection in InspectFlow's Review Queue. Have the reviewer verify evidence, correct fields, and accept or override findings with reasons. Approval requires all findings to be resolved. Rejection requires a correction reason.
2. Run preparation again after any edits, then read the fresh review JSON. Use **Display input dialog** to collect the decision and reason. Build a JSON object using inspectionId and revision from that metadata and the assigned reviewer name. Write the object with **Write text to file** to Root\decisions\Reference.json, encoded as UTF-8. You can also record the approval in InspectFlow and use the runner for routing.
3. Run the DOS command with `--action archive`. Parse the result. Approved packages move to archive and rejected packages to corrections. The runner regenerates reports from the persisted decision and refreshes the tracker. Reusing a decision file does not reapply it.
4. On a stale-revision error, refresh and obtain a fresh decision. Resolve missing dependencies in Setup. Use ExitCode with the local summary. Exit 0 indicates the run completed without item failures, exit 1 indicates one or more item failures, and exit 2 indicates a command or workspace error.

[Intake example](../automation/example-payloads/intake.json) · [Decision example](../automation/example-payloads/decision.json)

## Test without the designer

```powershell
python scripts/stage_desktop_example.py
inspectflow workflow --action intake
inspectflow workflow --action prepare
inspectflow workflow --action archive
```

After preparation, review the inspection in the browser and use a matching decision JSON or the review form before running archival. A runner can monitor the same folder continuously with `inspectflow workflow --watch --interval 5`. If a process was forcibly terminated, confirm it has exited before removing the .workflow.lock file from the configured automation root. To test a replay, run intake again with the same files and check that the tracker contains one reference.

## Excel Power Query

Export analytics to Excel or CSV. In Excel, choose **Data → Get Data → From File**, choose the exported workbook or CSV, select the named table or data, set dates and numeric fields to the right types, and load the query to a workbook. Replace exports at the same path and use **Refresh All**. The generated tracker includes a named Excel table and a stable column order.


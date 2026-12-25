# QualTrack Excel upload

## Can I upload the April–October tracker after April–September?

Yes. Upload the full April–October `.xlsx` in **QualTrack → Quality → Upload Excel**. The October additions give it a different file hash, so QualTrack archives it as a separate workbook and checks its rows against complaints already in the database. Unchanged April–September rows are linked to the new upload. Each existing complaint keeps its shop task, status, and history.

| Row in the April–October tracker | What QualTrack does |
| --- | --- |
| An unchanged April–September complaint | Counts it as **Unchanged** and adds a source reference for the new workbook. |
| An earlier complaint edited in Excel with a confirmed matching **Complaint ID**, **Case ID**, or **Escalation ID** | Updates the existing complaint and refreshes the linked task details. The existing task status and history are preserved. |
| An edited row without a confirmed ID, where VIN and either escalation date or complaint text match an earlier record | Sends the row to **Import history and review**. Compare the incoming values with the proposed complaint and choose whether to update it or keep it separate. |
| A genuinely new October complaint | Creates a complaint and routes it by **Car line** when a matching shop exists. |
| A row whose **VOC** is blank or contains a recognized Excel error | Counts it as **Skipped**, provided the workbook has at least one valid complaint row. |
| An older complaint absent from the new workbook | Keeps the complaint and its task in QualTrack. Uploading is additive. |

For example, if the new workbook contains all **444 existing rows unchanged** and **50 new October complaints** with no candidate matches, the result is **444 Unchanged** and **50 Imported**. The two workbooks are available in import history, and the database contains **494 complaints**.

## How the two checks work

1. **Workbook check.** QualTrack calculates a SHA-256 hash of the file bytes. If those bytes have already been imported successfully with the current parser, QualTrack reuses that result. Renaming the file has no effect on this check.
2. **Complaint check.** For a different workbook, QualTrack calculates a fingerprint from the stored row values. It ignores **Sr. no**, blank cells, and QualTrack export metadata, so renumbering or moving rows does not create complaints. QualTrack checks both current complaint records and linked historical source rows for the fingerprint.
3. **Update and review.** If the row values changed, QualTrack looks for a matching complaint ID. A conflicting ID match goes to review. Without a usable ID match, QualTrack can flag a likely match using the VIN and either the escalation date or normalized VOC. Rows with no match become new complaints.

## Detailed escalation trackers and Business Insights

The uploader recognizes individual complaint sheets in multi-sheet escalation workbooks, including trackers with **Escalation Summary-VOC-Complaint Description**, **Administrative Reasons - Categories**, **VIN No.**, **KM**, and full model variant names. The original columns are retained in the complaint details.

The P2 graphs use recorded failure mode, New/Known, ASD, RAYBG, Software/Non-software, MCE and warranty classifications. A later basic tracker that omits one of these columns retains the previous recorded classification when updating a complaint. Missing classifications are shown as unknown.

Detailed trackers can use different escalation dates for the same VIN, so a matching VIN across imports or detailed sheets prompts review even if the dates differ. Compare the complaint details before deciding whether to link the row or create a separate complaint. The UIN field is retained in the source data because it can repeat.

The upload limit is 16 MiB, with a maximum of 5,000 populated rows across the recognized sheets. Formatting beyond the data rows is supported. Summary-only failure-mode matrices, such as the Sierra FM tracker, lack individual complaint records and require a separate source format.

## When duplicates are still possible

An edited row can become a second complaint if QualTrack can no longer match it. For example, if a row has no stable complaint ID and the VIN is missing, or both the escalation date and VOC changed, QualTrack may treat it as new. Changes to tracked cell values, including action notes or Excel status, can change the row fingerprint.

Use a stable, unique **Complaint ID** across workbook versions where available. A VIN identifies a vehicle and may legitimately occur on several different complaints.

## What to check after uploading

1. Check **Imported**, **Updated**, **Unchanged**, **Needs review**, and **Skipped** in the upload result.
2. Open **Import history and review** to resolve likely matches. Check **No matching shop** in Quality for rows with a missing or unknown car line.
3. Use the October date filter in **Insights Dashboard** to verify the new complaints. Spot-check prior work in the shop queues to confirm its status.

QualTrack stores the workbook archive, import results, complaint records, and source-row links in `backend/data/app_db/quality_assistant.db`. Complaint and task changes commit together, so a failed import leaves no partial shop assignments. The dashboard and **Export Excel** read from that database.

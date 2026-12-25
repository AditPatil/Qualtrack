# QualTrack guide

QualTrack is the complaint intake and shop-tracking service in the Quality Assistant portal. It turns an escalation tracker into complaint records and shop tasks. It also provides an Insights Dashboard, a read-only chatbot, and an editable one-pager for each complaint.

## Start here

1. Run `.\start_project.bat` from the project root on Windows. The launcher starts FastAPI with Uvicorn auto-reload on port **8000**, then starts the Vite frontend on port **5173**. See the [README](README.md) for setup, dependencies, and HTTPS. The portal starts with both AI model stacks stopped.
2. Open **QualTrack** from the portal. Select **Quality** to upload or review a tracker. Select a shop on the right to open that shop's queue. Select **Business Insights** to open the Insights Dashboard.
3. In **Quality**, upload the full tracker even when it overlaps a previous upload. Review the import counts and any possible duplicates under **Import history and review**.
4. Work the issue in its shop queue. Open **Open one-pager** to fill in case details, upload evidence, and export the report.
5. Use the floating **Ask QualTrack** panel for counts, filtered lists, or questions about similar complaints.

## Screens and navigation

| Screen | Route | What it contains |
| --- | --- | --- |
| Portal | `/` | Entry points for QualTrack and Defecto. |
| QualTrack landing page | `/qualtrack` | Quality, a monthly complaint preview, and links to the six current shops. |
| Quality | `/qualtrack/quality` | Upload, complaint cards, import history, review queue, all shops, and complaint-list Excel export. |
| Quality shop queue | `/qualtrack/quality/{shop}` | A shop queue with the Quality shop navigation. **Assigned** shows current work. **Outgoing** shows previous transfers when available. |
| Direct shop queue | `/qualtrack/shops/{shop}` | Tasks assigned to the selected shop, with priority and status filters. The chat is scoped to that shop. |
| Insights Dashboard | `/qualtrack/insights` | Complaint totals, workload, charts, shared filters, and complaint drill-downs. |
| One-pager | `/qualtrack/complaints/{id}/one-pager` | Editable complaint draft, separate photo panels, and single-issue Excel and PowerPoint exports. |
| Direct shop one-pager | `/qualtrack/shops/{shop}/complaints/{id}/one-pager` | The same one-pager with a back link to the shop queue. The page checks the complaint's current shop before showing the draft. |
| Inspection register | `/qualtrack/quality/inspections` | The separate inspection draft, approval, and workday export workflow. |

Navigation within QualTrack keeps the layout and floating chat mounted. Back and Forward work within that visit. Edits in the inspection and one-pager forms trigger a confirmation when leaving with unsaved work. The old `/qualtrack/tasks?shop={shop}` path still opens the corresponding Quality view.

## Excel complaint intake

### Workbook requirements

Upload an `.xlsx` in **QualTrack → Quality → Upload Excel**. The importer looks for a worksheet with **Car line**, **Model**, **Administrative Reason**, and **VOC** in the same header row. It checks up to the first **15 rows** and **96 columns** per sheet and uses the first matching sheet. Keep the full tracker data in that sheet. Summary or pivot sheets can also be present.

The upload limit is **12 MiB**. The expanded workbook limit is **96 MiB**. The matched worksheet can have up to **5,000 rows below the header**. The parser reads stored cell values and cached formula results. Excel recalculation takes place in Excel. Blank data rows are ignored, and rows with missing or recognized Excel-error VOCs are skipped. A workbook must have at least one valid complaint row.

### When you upload

1. QualTrack calculates a SHA-256 hash of the workbook bytes, archives the original file, and creates an import run with its filename, parser version, and start time.
2. An identical file previously imported successfully with the current parser is recorded as a duplicate run and linked to the earlier run. Renaming the file leaves its hash unchanged.
3. For a different file, QualTrack compares rows against current complaint fingerprints and linked historical source-row fingerprints. The fingerprint includes nonblank normalized-header values, excluding **Sr. no** and QualTrack export metadata. Moving or renumbering an unchanged row leaves its fingerprint unchanged.
4. Changed rows can update an existing complaint through a matching **Complaint ID**, **Case ID**, or **Escalation ID**. Multiple matching IDs, conflicting VINs, or multiple competing updates in one upload go to review. Without a confirmed ID match, the importer uses the VIN plus the same escalation date or normalized VOC to find possible matches against existing complaints. A valid row with no match becomes a new complaint.
5. QualTrack links processed rows to the source workbook and worksheet row. It creates tasks for newly routable complaints and refreshes action details and priority on existing tasks when the complaint changes. The current shop, task status, and status history survive a complaint update.
6. Complaint updates, source-row links, and task changes commit together. A failed processing step rolls them back. The archived workbook and a failed import record remain available in history.

Uploading an updated tracker adds new issues and keeps older issues that are absent from the new file. Changed rows without enough identifying information can still create duplicate complaints. Use a stable complaint ID whenever the tracker provides one. See the [Excel upload guide](QUALTRACK_EXCEL_UPLOAD.md) for the April–September to April–October example.

### Import counts and review

| Result | Meaning |
| --- | --- |
| Imported | New complaint records created. |
| Updated | Existing complaint records updated through a confirmed match during import. |
| Routed to shops | New shop tasks created during this run. |
| No matching shop | New or updated complaints that still have no linked shop task. |
| Unchanged | Rows matched to a current or historical record, or reused from an identical upload. |
| Needs review | Possible matches waiting for a decision. |
| Skipped | Rows that could not be imported because VOC was missing or contained a recognized Excel error. |

**Import history and review** shows the latest 20 import attempts and provides original workbook downloads. Review groups repeated pending rows by fingerprint. Compare the incoming Excel values against a candidate, then choose **Update complaint** or **Keep as a separate complaint**. Updating a complaint requires the current fingerprint of the candidate to guard against overwriting a newer edit. If another change wins first, refresh before reviewing again. Completed review decisions update the complaint queue. The import history still records what happened during the original upload.

### Complaint list and list export

**Quality** offers **All complaints**, **Assigned**, and **No matching shop**. Complaint cards show the model, issue number, priority or tracker reason, VOC preview, and current shop and status when available. **Show more** expands long VOC text. **Excel row details** shows the archived worksheet, row number, source fields, and workbook download when available. Lists and import review use pages of 25 records.

**Export Excel** in Quality exports the entire selected complaint view as a single workbook, including rows beyond the current page. The workbook contains the imported tracker columns and QualTrack metadata for complaint ID, shop, priority, live status, and source. It is a complaint register export. Per-complaint one-pagers have their own export buttons.

## Shops, priorities, and task status

| Shop | Key | Matching Car line examples |
| --- | --- | --- |
| Altroz / Punch | `punch_altroz` | Altroz, Punch, Altroz Punch, Punch Altroz |
| Harrier / Safari | `harrier_safari` | Harrier, Safari, Harrier Safari, Safari Harrier |
| Nexon | `nexon` | Nexon |
| Curvv | `curvv` | Curvv |
| Tiago / Tigor | `tiago_tigor` | Tiago, Tigor, Tiago Tigor, Tigor Tiago |
| Sierra | `sierra` | Sierra |

Routing uses normalized **Car line** from Excel. Punctuation and case are normalized, and separate EV or electric labels are ignored for this mapping. Unrecognized or blank car lines remain visible under **No matching shop**. The earlier combined **Nexon / Curvv** and **EV** queues can still appear in Quality when they contain old tasks.

The complaint list and shop queues rank priorities in this order:

1. **Early KMS Failure** from recognizable early-failure or early-mileage reasons.
2. **Repeat Complaint** from repeat, repeated, or repetitive reasons.
3. **Safety Issue** from safety reasons.
4. **Other reasons** in Insights. The complaint and queue cards retain the original **Administrative Reason** where available.

When reason text matches more than one rule, the classifier checks safety first, then early failure, then repeat. The display order above applies after classification. The priority is derived from Excel and displayed on the card. Editing an Administrative Reason in the one-pager affects that report's text. A source complaint update through Excel can refresh the derived task priority.

Tasks start **Open**. Use **Save status** to move between **Open**, **In Progress**, and **Completed**. Completed tasks remain in the database and show in **Completed** and **All statuses**. The current task status is separate from an Excel status cell and from the vehicle status on a one-pager. Each status change records a history event. The queue checks a version number and asks you to refresh when another update is already saved. Tasks keep their original association with the complaint. The current workflow creates and assigns tasks during import. **Outgoing** remains available in Quality for transfer history carried over from earlier versions.

## Complaint one-pager

Select **Open one-pager** on a complaint card in Quality, a shop queue, or an Insights drill-down. The form uses the current imported complaint as its starting point. Your saved edits take precedence when you reopen the one-pager or generate a new export.

### Fields and prefill

| Section | Values QualTrack can prefill | Fields filled in on the draft |
| --- | --- | --- |
| Customer Details | Model or car line, chassis no. or VIN, production batch and year, production plant, date of sale, odometer, dealership, dealership city, tracker escalation date | Customer name, customer complaint date, plant report date, escalated to |
| VOC | Voice of Customer and Administrative Reason | Background |
| Actions Taken / Planned | Vehicle action, plant actions, and dealer observations where a dedicated source value or recognizable headings are present | Planned actions and any missing observations or actions |
| Plant History | Available information stays in Customer Details | VIN generation date, dropping date, roll-out date, IOK date |
| Remarks | Manual section | ABP / BBP, failure mode, FY26 complaint count, FAF / FAF, vehicle status, other remarks |

A missing value appears as **Pending** in the editor and as a blank field in the report. Short fields allow up to **350 characters** and longer notes up to **12,000 characters**. Tracker escalation date, customer complaint date, and plant report date are separate fields. Enter missing plant history and the known or new failure mode during review.

### What gets saved

**Save draft** writes only one-pager field overrides to a draft record in `quality_assistant.db`. It leaves imported values, source rows, shop assignment, and task status intact. Later workbook updates can refresh the defaults for fields without saved overrides. Concurrent draft saves are protected by a version check.

**Complaint Photos** and **Plant Action Photos** each accept up to four photos. JPEG, PNG, and WebP uploads must be at most **10 MiB** and **24 megapixels** per photo. The backend fixes image orientation, fits the image within **1,600 × 1,600 pixels**, and stores a JPEG in the database. Photos save as soon as the upload finishes, independently of text edits. Use **Remove** to delete an attached photo from the draft evidence.

### Export one issue

Save any edited text, then choose **Export Excel** or **Export PowerPoint**. Each download uses the current saved field values and the attached photos.

- **Excel** creates an editable workbook with an A3 landscape **One-pager** sheet and a **Draft fields** sheet with full field values. The main sheet follows the five-column template with complaint photos on the left and plant action photos on the right.
- **PowerPoint** creates one editable landscape slide with native text boxes and separately movable photos. Full field text is in the speaker notes. Long values that overflow the slide preview are marked on the slide.
- External edits to the downloaded copy stay in that copy. Save changes in QualTrack when they need to carry into future exports. The list export in Quality and the single-complaint exports serve different workflows. The app currently exports one one-pager at a time.

## Insights Dashboard

The landing-page chart shows up to six calendar months ending with the latest stored escalation month. It fills intervening months with zero and omits complaints with missing dates from the preview. Click it to open the full dashboard.

| Dashboard view | How the count is calculated |
| --- | --- |
| Total and workload cards | Count complaint records once, grouped by current QualTrack task status. **No matching shop** represents the unassigned group. |
| Monthly escalations | Group by the typed **Escalation date**. Unparseable or missing dates can appear as **Missing date** without a date filter. |
| Complaints by shop and priority | Group by the current linked shop and derived Excel priority. **Other reasons** includes complaints outside the three priority groups. |
| Top reported aggregates | Rank the top eight groups by the tracker **Aggregate** field. Blank values can appear as **Unknown**. |

Filter by escalation date range, shop, priority, or status. Date boundaries are inclusive. Click a summary card or chart bar to open the matching complaint list with the same scope. Closing a task changes the workload totals, while the complaint remains in its original escalation month. The dashboard measures complaint counts. Sales or production totals would be needed to calculate failure rates.

## Ask QualTrack

Entering QualTrack starts Qwen. **Ask QualTrack** is open on the landing page and available as a floating panel on subpages. Minimizing the panel keeps the chat available. The transcript and draft question persist across pages in the current QualTrack visit. A fresh visit starts an empty transcript.

In Insights, chat uses the current dashboard filters. On a direct shop page, chat is restricted to that shop and shows only conversation turns in that shop's scope. In Quality, you can ask across shops. A conflicting question returns a message about the active filter. Answers show a quality summary, issue counts, key observations, recorded action examples, and applied scope. Expand supporting complaints to open individual records. Download Excel exports the six-column complaint list in the required reporting format. Download Detailed Analysis includes the full complaint snapshot and source references. Direct shop exports contain only the matching records within that shop.

Examples:

- “How many open safety issues does Nexon have?”
- “Which aggregate has the most repeat complaints?”
- “Show Curvv complaints under 1,000 km.”
- “Find complaints similar to gears taking too long to engage.”
- “Summarize plant actions for open transmission complaints.”
- “What are the recurring Nexon issues in the latest available month?”
- “Compare Nexon and Punch complaints.”

### How answers are produced

1. Qwen proposes a structured plan for a count, breakdown, list, summary, or similarity search. QualTrack validates that plan and applies the page scope.
2. The backend filters complaint and task records by vehicle model, car line, shop, priority, status, date, month, aggregate, VIN, complaint ID, and mileage. The latest two question-and-answer pairs include the applied filters for follow-ups. “This month” means the current calendar month. Ask for the latest available month to use the most recent imported escalation date.
3. For similarity search, QualTrack filters candidate complaints using the database, then combines keyword matches and CPU embeddings over VOC, tracker reason, aggregate, and available action notes. It caches embeddings by complaint ID, with a signature tied to the text and embedding model. A new scope or changed row can trigger additional embedding work.
4. QualTrack assigns one reported symptom category per complaint using symptom rules and Qwen-assisted classification. Classification results are cached against complaint text. Unclear symptoms remain unclassified. A first analysis of a large set can take longer as categories are prepared. All matching complaint records contribute to the calculated totals and breakdowns. Similarity searches report the number of likely matches; if semantic search fails, the chat reports that results use keyword matching.
5. For a single month, the backend compares the previous calendar month when data coverage and dashboard scope permit it. Partial months are compared using equivalent elapsed dates. The backend writes statistical claims from calculated values and Qwen selects relevant insights and summarizes documented dealer observations and plant actions. Action examples are a sample of the recorded notes.
6. Download Excel saves one Complaints worksheet with Sr.no, Plant, Model, Vin, Prod. Batch and KMs in that order. Download Detailed Analysis saves the answer snapshot with Summary, Issue Analysis, Breakdowns, Issue Trends, and Complaints worksheets, plus a Previous Period worksheet when a monthly comparison is available. The detailed workbook preserves complete VOC and original tracker fields for the matching records.

The answer tools are read-only. They use the imported complaint and task information, including original action notes. One-pager overrides and one-pager photos are report data and are outside the chat retrieval index.

### Model loading and shutdown

- Entering QualTrack starts its own `Qwen3.5-9B-Q4_K_M.gguf` llama-server process and Python worker. The text embedding model loads on CPU when similarity search first needs it.
- The backend runs one local model stack at a time. Opening Defecto stops the QualTrack chat runtime. An AI inspection action can temporarily borrow the Defecto runtime while keeping the QualTrack visit.
- The chat sends a heartbeat while open or minimized. Leaving QualTrack for the portal releases the session. Lost heartbeats expire after **30 seconds**. When a model operation is active, the backend allows up to **six seconds** of grace before stopping the processes.
- On Windows, the backend owns the managed llama-server, its model subprocesses, and the Python worker through a Windows job. Backend shutdown closes the job. An externally managed Defecto llama-server follows its own lifecycle.

## Inspection register

From Quality, open **Inspection register**. Select a workday to see approved inspections, open a draft, or start a new inspection. The inspection workflow can use a description, a photo, and available vehicle views or a position marker. An AI draft or recording transcription temporarily uses Defecto's models. Approval saves the final register record, and the register's Excel export covers approved inspections for the selected workday.

The register uses its own `inspections` table and image endpoints. Complaint one-pager photos belong to the complaint. Uploading a tracker does not create an inspection record. See [Inspection workflow](INSPECTION_WORKFLOW.md).

## Database and file storage

The application SQLite database is `backend/data/app_db/quality_assistant.db`. It is the source for the complaint queue, dashboard, drafts, and exports.

| Table | Purpose |
| --- | --- |
| `qualtrack_workbooks` | Original workbook bytes, unique SHA-256 hash, initial filename, and upload timestamp |
| `qualtrack_import_runs` | Workbook ID, upload filename, parser version, processing status, timestamps, outcome counts, errors, and any reused run |
| `qualtrack_complaint_source_rows` | Import ID, worksheet and row number, raw cell values, fingerprint, import outcome, review candidates, and linked complaint |
| `qualtrack_imported_complaints` | Current imported complaint details, source labels, raw worksheet fields, derived priority, typed date, mileage, vehicle age, VIN, external ID, and optional task link |
| `qualtrack_shop_tasks` | Assigned shop, original shop, status, priority, issue details, version, optional inspection link, and work timestamps |
| `qualtrack_shop_events` | Task creation, status transitions, and retained historical shop changes |
| `qualtrack_one_pagers` | One draft per complaint, saved field overrides, version, and update timestamp |
| `qualtrack_one_pager_photos` | Complaint or plant-action photo category, name, dimensions, and JPEG bytes tied to a complaint |
| `inspections` | Shared inspection register records, photos, vehicle position, workday, and approval status |

The complaint ID is the link between imported rows, its task, the one-pager, and its photos. A task has its own ID. Imports can retain many source revisions for one complaint. The one-pager stores a single current set of overrides and a version, while the task's history records task events.

`data/qualtrack_vectors.db` is a separate SQLite embedding cache. Its `complaint_embeddings` table holds a complaint ID, embedding signature, and vector bytes. The cache can be rebuilt from the imported complaint text and local embedding weights. Defecto uses its own `data/milvus.db`, independently of the QualTrack index.

FastAPI initializes the schema when the backend starts. Startup creates missing tables, upgrades older complaint columns, and can migrate older shop task history. When QualTrack is enabled, startup also synchronizes imported priorities and routes previously unassigned complaints with a supported car line.

## Configuration and operations

Use `launcher.local.cmd` to set paths for the local installation. Restart the backend after changing environment variables.

| Setting | What it controls |
| --- | --- |
| `LLM_DIR` | Folder containing `llama-server.exe` for managed local inference |
| `MODEL_PRESET` | Defecto's llama-server model preset |
| `QA_QUALTRACK_MODEL_PATH` | QualTrack's GGUF. Defaults to `models/Llama/Qwen3.5-9B-Q4_K_M.gguf` and is served as `qualtrack-qwen`. |
| `QA_QUALTRACK_EMBEDDING_PATH` | Optional QualTrack-specific local embedding model directory. Fallback order is `QA_BGE_MODEL_PATH`, then `models/bge-m3`. |
| `QA_QUALTRACK_TASKS_ENABLED` | Defaults to enabled. Set to `0` to disable QualTrack queues, complaint import/export, insights, one-pagers, and chat. The inspection register remains available and saved data is retained. |
| `QA_DEFECTO_EXTERNAL_LLM` and `QA_LLM_BASE_URL` | Optional external Defecto llama-server and endpoint. Its lifecycle is managed outside this app. |
| `QA_TLS_CERT_PATH` and `QA_TLS_KEY_PATH` | TLS certificate and key for the frontend. See the [README](README.md) for LAN access. |

QualTrack's direct shop scope is part of navigation and chat filtering. This local workflow has no role-based shop login. Use the backend's access controls and deployment boundary as the relevant distinction if access permissions are added later.

### Common checks

| What you see | What to check |
| --- | --- |
| Import failed | Check the workbook extension, header row, file size, and valid VOCs. Open **Import history and review** for the saved result and parser error when available. |
| The new monthly tracker added fewer complaints than expected | Compare **Unchanged**, **Updated**, **Needs review**, and **Skipped**. Earlier unchanged rows count as unchanged even when the new workbook hash differs. |
| A complaint is missing from a shop queue | Check **No matching shop**, confirm the tracker **Car line**, and check status and priority filters. |
| A completed task is still visible | **All statuses** includes completed work. Use **Open** or **In Progress** to show only active work. |
| The one-pager export option is unavailable | Finish the photo operation and save any edited fields. A draft conflict requires reloading the newer version. |
| A report is missing an uploaded photo | Wait for the preview and confirm the chosen evidence section. Generate a new export after the upload succeeds. Existing downloads are snapshots. |
| An Insights count differs from the overall total | Check the date range, shop, priority, and live status filters. Complaints with a missing escalation date are excluded by date filters. The landing preview is a limited date window. |
| The chat does not start | Confirm `LLM_DIR` and the Qwen GGUF path, and check whether the backend reports a model startup error. **Reconnect** creates a fresh session. A cold start can take time. |
| Chat only finds keyword matches | Confirm the local embedding model directory. The panel reports when semantic search is unavailable. |
| GPU memory stays in use after leaving | Check the managed runtime status and whether other GPU processes or an externally launched llama-server are still running. If the frontend stops while the backend is running, wait for the chat lease and active-operation grace period. |
| QualTrack reports an unavailable complaint API | Check that the frontend is proxying to the current FastAPI backend on port 8000. Verify `/api/health` and `/api/qualtrack/config`. |

## Developer reference

### Code entry points

- [QualTrack shell](frontend/src/features/qualtrack/Qualtrack.jsx) and [navigation](frontend/src/features/qualtrack/navigation.js)
- [Quality upload and complaint cards](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [import history and review](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx), and [shop queues](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)
- [One-pager editor](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx), [prefill and template fields](backend/app/features/qualtrack/one_pager/layout.py), and [Excel and PowerPoint renderers](backend/app/features/qualtrack/one_pager/exports.py)
- [Dashboard](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx), [monthly preview](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx), and [insight queries](backend/app/features/qualtrack/insights.py)
- [Floating chat](frontend/src/features/qualtrack/chat/QualtrackChat.jsx), [Qwen worker](backend/app/features/qualtrack/chat/worker.py), [chat query planner and tools](backend/app/features/qualtrack/chat/queries.py), and [embedding cache](backend/app/features/qualtrack/chat/index.py)
- [FastAPI application](backend/app/main.py), [SQLite initialization](backend/app/database/session.py), [QualTrack models](backend/app/features/qualtrack/models.py), and [model runtime](backend/app/runtime/model_runtime.py)
- [Workbook parsing](backend/app/features/qualtrack/intake/parser.py), [matching and review](backend/app/features/qualtrack/intake/workbooks.py), and [complaint and export routes](backend/app/features/qualtrack/complaints.py)

### API map

Unless otherwise shown, the routes below start with `/api/qualtrack`. The running FastAPI app exposes the full schemas at `/docs`.

| Method and path | Purpose |
| --- | --- |
| `GET /config` | Feature flag, shop names, legacy queues, priorities, and statuses |
| `POST /complaints/import` | Upload a workbook with multipart field `file` |
| `GET /complaints` | List complaints by view and filters, with pagination |
| `GET /complaints/imports` | Recent import history and outcome counts |
| `GET /complaints/workbooks/{workbook_id}` | Download the archived workbook |
| `GET /complaints/review` | Pending review rows and proposed matches |
| `POST /complaints/review/{row_id}` | Update a chosen candidate or create a separate complaint |
| `GET /complaints/export.xlsx` | Export the selected complaint list view |
| `GET /tasks` | List a shop's assigned tasks or historic outgoing tasks |
| `PATCH /tasks/{task_id}` | Update live task status using the current task version |
| `GET /tasks/{task_id}/history` | Read task events |
| `GET /insights` | Complaint counts grouped by month, shop, priority, aggregate, and workload |
| `GET /complaints/{id}/one-pager` | Prefill, saved overrides, version, and photo metadata |
| `PUT /complaints/{id}/one-pager` | Save draft overrides using the current draft version |
| `POST /complaints/{id}/one-pager/photos/{category}` | Upload an image as `complaint` or `plant_action` |
| `GET /complaints/{id}/one-pager/photos/{photo_id}` | Load a saved image |
| `DELETE /complaints/{id}/one-pager/photos/{photo_id}` | Remove a saved image |
| `GET /complaints/{id}/one-pager/export.xlsx` | Export the one-pager workbook |
| `GET /complaints/{id}/one-pager/export.pptx` | Export the editable one-pager slide |
| `POST /chat/sessions/{token}` | Open a chat lease using a UUID |
| `POST /chat/sessions/{token}/heartbeat` | Renew the chat lease and get model readiness |
| `POST /chat/sessions/{token}/end` | End the chat lease |
| `POST /chat` | Ask a question with an active session, current filters, and optional short history |
| `GET /api/model-runtime?service=qualtrack` | Inspect the QualTrack runtime state |
| `GET /api/health` | Check the backend. Its `model_loaded` field describes Defecto's runtime. |
| `GET /api/inspections` | Load the shared inspection register for a workday |

### Verification checklist

- Upload a tracker twice and confirm the second run does not create additional complaints or tasks. Upload an extended tracker and check unchanged, newly imported, and review counts.
- Resolve a changed row against an existing complaint and confirm its task status and saved one-pager edits survive.
- Change a task to Completed and confirm it stays in history, appears under Completed, and changes workload counts without moving escalation months.
- Save a one-pager field, add a photo in each category, and inspect both exported files for editability and correct photo placement.
- Ask a count question in chat and compare the result with the dashboard using the same filters. Ask for similar complaints and open a supporting source row.
- Navigate within QualTrack with chat open, then leave for the portal and verify the managed model processes stop. Test the lease expiry when the frontend is unavailable.

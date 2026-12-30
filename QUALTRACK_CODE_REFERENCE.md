# QualTrack — complete source code, relationships and workflows

This developer reference describes the current files in the Qualtrack working directory (29 December 2026). It follows the actual implementation, including the current uncommitted source files. Paths in this document are relative to the repository root. The guide covers application-owned Python, JavaScript/JSX, CSS, configuration, migration and test files, and the relationship of local binary assets to the code. Installed packages, compiled builds, live complaint data, model weights and executable binaries are described at their integration boundaries.

> This source inventory was captured before Alembic revision 0002. For the current master IDs, alias rules, schema and migration, see [DATABASE_EXPLAINED.md](DATABASE_EXPLAINED.md), [master_data.py](backend/app/database/master_data.py) and [master_rules_v1.py](backend/app/database/master_rules_v1.py). Line numbers and implementation details for the affected modules reflect the earlier snapshot.

## Contents

> Startup and model runtime changed after this source inventory was generated. The three independent startup commands and current ports are in [README.md](README.md). `model_runtime.py` now connects to the external llama.cpp API through `QA_LLM_BASE_URL`, and supervises only Python workers. The earlier process-spawning and dynamic-port descriptions below are historical.

1. [Architecture and startup](#1-architecture-and-startup)
2. [Database and domain relationships](#2-database-and-domain-relationships)
3. [End-to-end workflows](#3-end-to-end-workflows)
4. [HTTP API and frontend consumers](#4-http-api-and-frontend-consumers)
5. [Backend file and function reference](#5-backend-file-and-function-reference)
6. [Frontend file and function reference](#6-frontend-file-and-function-reference)
7. [Styles, assets, configuration and documentation](#7-styles-assets-configuration-and-documentation)
8. [Tests and maintenance](#8-tests-and-maintenance)
9. [Source inventory](#9-source-inventory)

## 1. Architecture and startup

QualTrack tracks vehicle quality escalations from Excel workbooks and manual issue entry through the responsible vehicle shop. The application has an operational register, task status history, a VIN timeline, vehicle defect marking, one-pager reporting, statistical dashboards and a locally hosted AI assistant.

```mermaid
flowchart TD
    User[Quality or shop user] --> Browser[React browser application]
    Browser --> Vite[Vite dev server :5174]
    Vite -->|/api proxy| API[FastAPI :8001]
    API --> Q[QualTrack feature routers]
    API --> V[Vehicle asset router]
    Q --> Intake[Excel and manual intake]
    Q --> Tasks[Shop tasks]
    Q --> History[Vehicle history]
    Q --> Report[One-pager and shop work]
    Q --> Insights[Insights calculations]
    Intake --> ORM[SQLAlchemy session and models]
    Tasks --> ORM
    History --> ORM
    Report --> ORM
    Insights --> ORM
    ORM --> DB[(data/qualtrack.db)]
    V --> Assets[car_model and inspection_images]
    Q --> Chat[Chat and attachment routes]
    Chat --> Runtime[Model runtime supervisor]
    Runtime --> QWorker[QualTrack Python worker]
    Runtime --> VWorker[Vision Python worker]
    QWorker --> ORM
    QWorker --> Cache[(qualtrack_vectors.db)]
    Chat --> TempDocs[(attachments.db and attachments files)]
    QWorker --> TempDocs
    QWorker --> LLM[Local llama-server + Qwen]
    VWorker --> VLM[Local vision llama-server]
```

### Folder map

| Location | Responsibility |
| --- | --- |
| `backend/main.py` | Uvicorn-compatible application import. |
| `backend/app/main.py` | FastAPI factory, lifespan, router registration and health endpoints. |
| `backend/app/core/` | Shared filesystem paths. |
| `backend/app/database/` | Engine, sessions, master ORM declarations and startup migrations. |
| `backend/migrations/` | Alembic schema revisions and migration environment. |
| `backend/app/features/qualtrack/` | Complaint, task, intake, analytics, report, chat and history business logic. |
| `backend/app/shared/vehicles/` | Versioned GLB/PNG discovery, validation and marked previews. |
| `backend/app/shared/vision/` | Local OCR, vision-model configuration and image QA. |
| `backend/app/runtime/` | Process supervision, GPU coordination, worker IPC and cleanup. |
| `backend/tests/` | Python unit and integration tests. |
| `frontend/src/` | React UI, API helper, client routing and styles. |
| `frontend/tests/` | Node tests for chat Excel exports. |
| `car_model/`, `inspection_images/` | Versioned vehicle geometry and four-side PNG images. |
| `data/` | Local SQLite databases, backups and session attachment artifacts. |
| `models/`, `runtime/` | Local model checkpoint files and llama-server distribution. |
| `venv/`, `frontend/node_modules/`, `frontend/dist/` | Installed dependencies and generated frontend build. |

### Startup sequence

1. `start_qualtrack.bat` determines its own directory (`%~dp0`), sets `LLM_DIR` and `MODEL_PRESET`, and optionally calls `launcher.local.cmd`. It verifies the local Python virtual environment and Vite command.
2. It checks `http://127.0.0.1:8001/api/health`. If there is no healthy API, it starts Uvicorn in `backend/` using `main:app --reload --host 127.0.0.1 --port 8001` and polls health up to 60 times.
3. `backend/main.py` imports the FastAPI application from `app.main`. `create_app()` registers the complaint, task, chat, one-pager and shared vehicle routers. `lifespan()` runs the database migration in a thread before accepting traffic.
4. `initialize_database()` applies Alembic to the operational database. For an existing SQLite database, it requires an `alembic_version` table and uses a writer lock. An unversioned legacy schema causes a startup error.
5. The launcher checks the frontend proxy health. It opens an already-running Vite frontend or runs `npm run dev -- --open /`. The development frontend uses port **5174** and forwards `/api` and `/ws` to the API on port **8001**.
6. `frontend/index.html` loads `src/main.jsx`. React mounts the root component and replaces the `/` URL with `/qualtrack`. `Qualtrack.jsx` requests `/config`, selects a page from the current browser location, lazy loads heavier screens, and mounts the AI chat component.
7. When enabled, the mounted chat component automatically opens a leased session and selects the text stack, including when its floating panel is closed. Vision starts on demand for attachment image questions. Complaint browsing, imports, tasks, reports and vehicle asset requests use the API and database directly, independently of model readiness.
8. On API shutdown the chat attachment lifecycle stops its cleanup task and sweeps expired documents, and the API lifetime closes both model runtimes.

### Major dependencies

| Technology | Where it is used |
| --- | --- |
| FastAPI, Pydantic, Uvicorn | HTTP routing, request validation, server startup, response errors and uploads. |
| SQLAlchemy, Alembic, SQLite | Operational entities, foreign keys, queries, versioned schema and transactions. |
| openpyxl | Tracker parsing, archived data exports, formatted one-pager Excel, attachment spreadsheet extraction. |
| python-pptx | One-pager PowerPoint and attachment slide processing. |
| Pillow, OpenCV, NumPy | Photo normalization, image mark previews, OCR preprocessing and embedding math. |
| PyMuPDF, unstructured | PDF and Office attachment parsing. |
| PaddleOCR, optional EasyOCR | Local text extraction from scanned pages. |
| sentence-transformers (BGE-M3) | CPU embeddings for semantic complaint/document retrieval, stored in separate SQLite caches. |
| llama-server / GGUF | Local OpenAI-compatible chat completion and visual question answering. |
| React, Vite | Browser components, development runtime and bundling. |
| ECharts | Escalation trend, failure mode and comparative graphs. |
| Three.js | GLB rendering, orbit camera, surface raycasting, door animation and saved marker previews. |
| SheetJS (`xlsx`) | Chat analysis workbooks generated in the browser. |

The installed versions are declared in `requirements.txt`, `frontend/package.json` and the npm lockfile. The package files also include dependencies that are not called by the current application source, such as voice activation packages.

## 2. Database and domain relationships

The operational schema is declared in `backend/app/database/models.py` (master records), `backend/app/features/qualtrack/models.py` (operational records) and the Alembic revision `0001_normalized_qualtrack_operational_schema.py`. See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) and [DATABASE_EXPLAINED.md](DATABASE_EXPLAINED.md) for the full column-level database explanations.

```mermaid
erDiagram
    SHOPS ||--o{ CAR_LINES : default_queue
    SHOPS ||--o{ SHOP_MODELS : default_queue
    VEHICLE_MODELS ||--o| SHOP_MODELS : maps
    VEHICLE_MODELS ||--o{ VEHICLES : model
    PLANTS ||--o{ VEHICLES : plant
    VEHICLES ||--o{ COMPLAINTS : receives
    CAR_LINES ||--o{ COMPLAINTS : classifies
    AGGREGATES ||--o{ COMPLAINTS : classifies
    ADMINISTRATIVE_REASONS ||--o{ COMPLAINTS : priority
    DEALERSHIPS ||--o{ COMPLAINTS : reports
    WORKBOOKS ||--o{ IMPORT_RUNS : archives
    IMPORT_RUNS o|--o{ SOURCE_RECORDS : contains
    COMPLAINTS o|--o{ SOURCE_RECORDS : revisions
    SOURCE_RECORDS ||--o{ REVIEW_CANDIDATES : has
    COMPLAINTS ||--o{ REVIEW_CANDIDATES : possible_match
    COMPLAINTS ||--|| COMPLAINT_CLASSIFICATIONS : metadata
    FAILURE_MODES ||--o{ COMPLAINT_CLASSIFICATIONS : label
    COMPLAINTS ||--o{ INVESTIGATIONS : tracker_and_shop
    FAILURE_MODES ||--o{ INVESTIGATIONS : findings
    COMPLAINTS ||--o| SHOP_TASKS : assignment
    SHOPS ||--o{ SHOP_TASKS : owns
    SHOP_TASKS ||--o{ TASK_EVENTS : history
    SHOP_TASKS ||--o{ TASK_AGENCIES : agency_links
    AGENCIES ||--o{ TASK_AGENCIES : links
    COMPLAINTS ||--o| VEHICLE_MARKS : position
    COMPLAINTS ||--o| ONE_PAGERS : overrides
    SHOP_TASKS ||--o{ SHOP_WORK : investigation_history
    COMPLAINTS ||--o{ PHOTOS : evidence
    SHOP_WORK o|--o{ PHOTOS : work_upload
    SHOP_WORK ||--o{ PHOTO_SELECTIONS : records
    PHOTOS ||--o{ PHOTO_SELECTIONS : selected
```

### Identity, ownership and precedence

- An internal complaint ID identifies exactly one accepted complaint occurrence. `external_id` carries a business ID from Excel or the stable `Manual-<UUID>` identifier generated by manual entry. `vehicle_id` points to a vehicle master row. A recognized 17-character VIN identifies a vehicle across complaints. When no valid VIN exists, a provisional vehicle row can exist independently.
- A model conflict for a known VIN is routed to review. Once accepted, `model_exception` can represent a complaint-specific model observation. `Complaint.model` and the SQL expression `MODEL` resolve the exception before the vehicle master model.
- `workbooks` holds original bytes deduplicated by SHA-256. `import_runs` records each attempt, parser version, status, counts, and reused run ID. `source_records` holds the original row fields, outcome, normalized fingerprint, location, and accepted revision. Manual sources have no workbook, sheet or row. `review_candidates` contains candidate complaint links for a pending row.
- `current_revision=True` identifies an authoritative source row. A replaced revision uses `NULL` for `current_revision`. Unique constraints enforce the single current source per complaint and current fingerprint. Historical rows still provide duplicate matching evidence.
- Complaint text, date, mileage, model, reason and other normalized data are written to relational columns. Original arbitrary Excel headers remain in source JSON for provenance and exports. The reason master provides derived priority.
- `complaint_classifications` stores tracker-supplied failure mode, new/known, ASD, RAYBG, software, MCE and warranty. Classifications drive advanced insights. `investigations` has a composite key `(complaint_id, origin)` with `tracker` and `shop` origins. `Complaint.finding(key)` uses a shop value when present (including an explicitly cleared string), otherwise falls back to the stored tracker value or failure mode classification.
- A complaint can have one shop task or remain unassigned. `shop_tasks.version` controls concurrency of status changes. `task_events` records the initial assignment and each successful status change. The agency tables support the normalized schema. The current status endpoint accepts only status and version.
- `one_pagers` stores presentation-field overrides, its own version and update time. Effective report values merge `layout.initial_values(complaint)` with saved overrides. Shop work saves authoritative shop findings for the selected fields and removes corresponding stale draft overrides. The report draft and operational task are independent versioned objects.
- `shop_work` and `photos` use complaint-local IDs. `shop_work.request_id` is globally unique for retry safety. `photo_selections` associates an immutable work record with the photos it selected. A work photo can later be excluded from report output without deleting its evidence history.
- `vehicle_marks` holds the saved mark model, geometry or normalized 2D position, PNG preview and ORM version. It is independent of the one-pager photos.

### Other local stores

| Store | Data and owner |
| --- | --- |
| `data/qualtrack.db` | Operational records and original tracker BLOBs. SQLAlchemy and Alembic own this store. |
| `data/qualtrack_vectors.db` | `complaint_embeddings` (complaint ID, model/text signature, float32 vector) and `complaint_issue_categories` (taxonomy/text signature and label). Chat workers create these caches when needed. |
| `data/attachments.db` | `documents`, `document_elements`, `document_assets`, `document_tables`, `document_chunks` and dynamically named normalized tables for authorized chat documents. |
| `data/attachment_vectors.db` | Embeddings for document chunks. Attached as the `vectors` SQLite schema by `attachment_store.database`. |
| `data/attachments/<UUID hex>/` | Original attachment files and extracted raw/preview images, removed with session cleanup. |
| `data/backup-before-3nf/` | Existing local backup directory. It is separate from the application’s default database connection. |

The attachment files and stores are created as needed. The current application schema uses only the first database for persistent complaint operations. The code reference is based on schemas and source code, without reading live complaint or attachment contents.

## 3. End-to-end workflows

### 3.1 Excel complaint import, including updates and review

```mermaid
sequenceDiagram
    participant U as QualityIntake
    participant R as complaints.upload_complaints
    participant W as workbooks.upload_tracker
    participant P as parser
    participant S as records
    participant T as tasks
    participant D as SQLite
    U->>R: POST /complaints/import (file)
    R->>W: filename + bytes
    W->>D: Archive workbook and create processing run, then commit
    W->>D: Check completed run with same hash/parser version
    alt Identical completed import
        W->>D: Mark duplicate and reuse prior run
    else New workbook
        W->>P: Validate and parse complaint rows
        W->>D: Acquire writer lock and recheck duplicate
        loop Each parsed row
            W->>D: Search fingerprint, external ID and VIN
            alt New or confirmed update
                W->>S: apply_snapshot and accept_source
                S->>D: Update master/complaint/classification/tracker records and revision
            else Duplicate, skipped or review
                W->>D: Store source outcome and review candidate links
            end
        end
        W->>T: Route changed complaints without tasks
        T->>D: Insert open task + event where routable
        W->>D: Mark completed and commit
    end
    W-->>U: Outcome counts
```

1. The upload REST endpoint checks the `.xlsx` suffix, strips directory components from the filename, reads at most 16 MiB + 1 byte and passes the file to `upload_tracker`. The parser separately limits expanded ZIP contents to 512 MiB.
2. The workbook archive (original bytes and SHA-256) and processing run are committed first. `PARSER_VERSION = "3"` controls duplicate reuse. A workbook with a completed run for the same parser can be recognized even if renamed. Its duplicate response reflects resolved or still-pending rows from the reused run.
3. `find_trackers()` scans the first 15 rows, up to 96 columns, in **each** worksheet. It accepts the traditional Car line/Model/Administrative Reason/VOC headers or a detailed tracker containing Model, Escalation date, a reason alias and VOC alias. `read_complaints()` processes all matching sheets, limits populated rows to 5,000 overall, checks for complaint data beyond the per-sheet bound, uses stored formula values, discards blank rows and flags missing/error VOC rows as skipped. At least one valid VOC is required.
4. Normalization lowercases and tokenizes headers and names, converts dates to typed fields, extracts a 17-character VIN, strips comma separators from numeric mileage/age, resolves external IDs and preserves the original spreadsheet field labels. Detailed trackers can reduce a variant string to a recognized car model. The SHA-256 row fingerprint excludes `Sr. no`, blank entries and exported QualTrack metadata columns.
5. Matching first checks historical or current linked fingerprints. A previously seen source is recorded as `duplicates` and does not overwrite the current record. Next it tests external IDs and vehicle consistency. A single external ID match can update the issue if its VIN is compatible and it has not already been touched in this run. Conflicting IDs/VINs/model observations and relevant same-VIN matches enter review. Detailed trackers use broader VIN matching across known occurrences. A row with no match creates a new complaint.
6. `apply_snapshot()` registers master records, identifies/reuses a vehicle, updates complaint fields, records explicitly present analysis classifications and refreshes tracker investigation fields. A linked task receives an updated version/timestamp. The accepted current source changes through `accept_source()` while retained history continues to identify old rows.
7. The importer routes newly changed issues without tasks in batches of 400. `route_complaints()` chooses the car-line default shop, then the model-to-shop mapping. It creates an `open` task and an initial event. Counts include imported, updated, assigned, unmapped, duplicates, review and skipped.
8. The accepted snapshot writes, linked source rows and new tasks commit together. An exception rolls back processing changes and records a failed run in a new transaction. The archive and attempt record remain readable.
9. On the UI, `QualityImportRecords` loads the 20 latest runs and the pending review groups (25 per page). A review item contains candidate IDs and fingerprints plus the incoming source fields. `ReviewItem.submit()` sends `update` and the target fingerprint, or `keep_separate`. `resolve_review()` takes the writer lock, checks pending status and current candidate fingerprint, links already-resolved identical sources or applies an accepted snapshot, resolves all pending rows sharing that fingerprint, routes the complaint, and commits. The Quality list reloads.

### 3.2 Manual issue creation

`ManualIssueForm` collects shop, vehicle model, aggregate, issue type, escalation date, VOC and optional mileage/age. It generates a stable UUID and sends `POST /api/qualtrack/complaints`. `ManualIssueInput` validates the values. `create_manual_issue()` uses the UUID as an external ID, builds a normalized source snapshot and shares the intake persistence functions. It creates a provisional vehicle when appropriate, a `manual` source and an explicitly selected shop task. A replay returns the existing issue if the fingerprint and priority agree. A conflicting replay produces HTTP 409. `QualityIntake.issueCreated()` prominently shows the created issue, resets paging, displays a notice and refreshes the list.

### 3.3 Complaint register and shop queues

`QualtrackFilters` maintains draft controls and applies them on form submit. `QualityIntake` calls `GET /complaints` with its applied filters plus `offset`; `ShopQueue` calls `GET /tasks` with the selected `shop`. Shared validators and SQL conditions cover text search, dates and assignment filters. Complaint pages are 25 entries, ordered by derived priority and descending complaint ID. Task queues are ordered by priority, updated time and task ID. Task results also examine action text in investigations.

The six standard shops are `punch_altroz`, `harrier_safari`, `nexon`, `curvv`, `tiago_tigor`, and `sierra`. Car line matching normalizes punctuation/case and removes standalone EV/electric words. Task display priorities sort Early KMS Failure, Repeat Complaint, Safety Issue, then others. Priority classification checks safety first, early failure second, repeat third. The original reason remains visible.

The issue card opens a detail dialog with complaint/task context, mark editor, vehicle history and a one-pager link. Assigned shop queues expose an editable status field and work editor. Outgoing queue views use transfer-event history and are read-only. `PATCH /tasks/{task_id}` checks the supplied task version, performs a conditional update, records the prior/current status in a task event and commits. Identical status returns 204 without a new event. Stale writes return 409. `GET /tasks/{task_id}/history` returns events newest first. `ShopQueue.showSaved()` refreshes after a successful patch.

### 3.4 Vehicle history and recurrence

Complaint and task responses carry a batched `vehicle_history` summary from `vehicle_summaries()`. `VehicleHistory.jsx` only requests the full timeline on demand. The backend checks that the complaint exists and has a VIN, then loads accepted complaints associated with that VIN, sorted by escalation date (undated last) and ID. It retrieves task events, previous shop work, effective failure modes and investigation milestones.

Repeat mode identity uses normalized aggregate and mode text. A mode on its first dated occurrence is `first`, a match on that original date is `same_day`, and a later date is `recurring`; missing date or mode gives `unknown`. Same-day normalized-VOC repetitions are flagged as possible duplicates. The summary counts complaints, open/in-progress tasks, first/latest dates and modes observed on multiple distinct dates. Pending tracker reviews that match a candidate or VIN are listed separately. They do not enter the accepted complaint summary. The one-pager's failure-mode override takes precedence in this view, followed by the investigation/classification finding.

### 3.5 One-pager, evidence and shop work

```mermaid
flowchart LR
    Source[Current accepted complaint revision] --> Defaults[initial_values]
    Vehicle[Vehicle and dealer masters] --> Defaults
    Tracker[Tracker investigation] --> Effective[Complaint.finding]
    Shop[Shop investigation] --> Effective
    Classification[Tracker classification] --> Effective
    Effective --> Defaults
    Defaults --> Merge[Draft values]
    Overrides[one_pagers.overrides] --> Merge
    Merge --> Form[One-pager editor]
    Merge --> ShopEditor[Shop work editor]
    Form -->|PUT version + overrides| Overrides
    ShopEditor -->|POST work + files| Shop
    ShopEditor -->|Work log + previous values| History[shop_work]
    ShopEditor -->|Select evidence| Photos[photos and photo_selections]
    Merge --> Export[Excel / PowerPoint export]
    Photos --> Export
    History --> Timeline[Vehicle history]
```

- `QualtrackOnePager` loads the draft, verifies the route's optional shop against `shop_id`, and builds dynamic forms from `layout.SECTIONS`. Sections are Customer Details, VOC, Actions Taken / Planned, Plant History and Remarks. `FIELD_LIMITS` assigns 12,000 characters to long notes and 350 to other fields. It displays saved defaults and overrides, marks unsaved edits, and registers browser/navigation guards while dirty or busy.
- Saving sends `version` and the complete revised override dictionary. Fields reset to defaults are removed from that dictionary. The server obtains a writer lock and conditionally updates or creates `ComplaintOnePager`. Successful responses supply fresh full draft data. Stale versions return 409.
- The two photo categories are `complaint` and `plant_action`. Each supports four included images. `photo_content()` accepts JPEG, PNG or WebP under the 10 MiB and 24-megapixel bounds, applies EXIF orientation, converts to RGB, thumbnails to 1600×1600 and saves optimized JPEG bytes. Ordinary photos are stored and deleted directly; a work-linked photo is excluded from the report using `included=False` and a draft version increment.
- `ShopWork.Editor` loads the same report values and limited investigation fields, verifies the shop, and keeps a local list of text edits, newly uploaded images and previously included work-photo IDs. It uses a UUID retry ID, sends multipart `payload` JSON plus `files`, and permits up to eight new evidence images per update. Selected work images plus included ordinary plant-action photos must fit the four-photo report limit.
- `save_shop_work()` validates and decodes all images before taking a write lock. It checks request identity, current task/shop, draft version, existing photo ownership and selection limits. It records changed fields as shop investigation findings, clears relevant presentation overrides, updates the draft version, adds the work history with previous values, persists new photos with caption/stage/inclusion, and records the selected photo associations. This is a single atomic transaction. Replaying a saved request ID for the same complaint returns current work data.
- `work_history()` reconstructs work changes and selected photo IDs for the editor, one-pager and VIN timeline. All work evidence remains visible in history even when excluded from the export.
- Export links are available when the browser draft has no unsaved changes. `export_one_pager()` uses current saved effective values and included photos. `exports.py` builds a formatted Excel worksheet or loads the bundled PPTX template, fits text and images to designated areas, and returns the resulting bytes with an attachment filename.

### 3.6 Vehicle defect marking

`IssueVehiclePosition` loads `/api/qualtrack/complaints/{id}/vehicle-position` and `/api/inspections/vehicles`. The matching vehicle ID is determined from the complaint's effective model or car line. `InspectionPosition` lets the user enter a 2D side-mark dialog or use `InspectionSurfaceDialog` for a versioned 3D asset. The latter sets up Three.js, loads a GLB, offers orbit/camera manipulation and applicable door animation, picks the surface using raycasting, stores a model-local point/normal and camera pose, and captures a PNG preview. A 2D selection stores side and relative `x`, `y` in [0,1].

The browser sends the complaint mark version, matching model ID, position JSON and optional PNG base64 via PUT. `position_values` validates the asset/version and either accepts a bounded valid 3D preview (700 KiB, at most 1024 pixels per dimension, single-frame PNG) or renders the 2D mark over the matching side image with Pillow. It stores the geometry and image bytes in `vehicle_marks`. The ORM version and unique complaint key protect concurrent writes. The marked image is read via a versioned URL. Clearing the mark stores a null position/preview. Saved marks are only shown when the recorded asset model still matches the complaint.

### 3.7 Insights dashboard and drill-down

`QualtrackInsights` holds the applied filters and queries `/insights` for the summary and `/insights/report` for the escalation and classification report. `insight_conditions()` builds SQL conditions shared by report queries, complaint drill-downs and chat. Filters can select date bounds, shop, priority, status, month, aggregate, vehicle, aggregate group or production batch.

`complaint_insights()` counts complaint occurrences by task status, month, shop/priority and the top eight aggregates. `report_insights()` derives available months and global date coverage, model/aggregate trends, production batch counts, averages for the prior two financial years and fiscal-quarter comparisons. The Indian financial year starts in April and is identified by its ending year. A recorded month with zero matches contributes zero; an uncovered month contributes null. The start date constrains selected trends, while historical comparisons can use earlier data through the selected end date.

`advanced_analysis()` reads classification occurrences and groups unique failure modes by `(vehicle, aggregate group, normalized failure-mode label)`. It retains latest non-unknown classification per selected mode, derives new/known by first occurrence and recorded class, computes ASD and RAYBG/software counts by unique mode, computes MCE and warranty by complaint occurrence, and produces a cumulative first-introduction waterfall by earlier fiscal years and current financial-year months. Every advanced metric associates its bucket with complaint IDs through a `selections` mapping.

Charts send a label and filter object to the dashboard. Advanced filters use `p2_metric`, `p2_bucket`, `p2_period`. `filtered_complaints()` recomputes analysis and selects the linked complaint IDs, including historical scope for waterfall bars. The drill-down is paginated. The complaint export API accepts these filters too. `InsightDisclosure` provides navigable collapsible sections and URL hash anchors. `EscalationCharts.Chart` renders ECharts and provides companion data tables for the corresponding values.

### 3.8 Ask QualTrack over complaint records

```mermaid
sequenceDiagram
    participant B as QualtrackChat
    participant R as chat.routes
    participant M as model_runtime
    participant W as chat.worker
    participant Q as AskQualtrack
    participant D as Operational database
    participant L as llama-server
    B->>R: Open session UUID and renew with periodic heartbeats
    R->>M: open_chat_session / lease
    M->>W: Start supervised worker if needed
    B->>R: POST /chat with question, filters, history
    R->>M: call("ask", ..., lease=UUID)
    M->>W: IPC operation tuple
    W->>Q: ask
    Q->>L: Structured query plan
    Q->>Q: Validate plan and intersect dashboard scope
    Q->>D: Read matching complaint rows
    Q->>Q: Optional semantic search and symptom classification
    Q->>Q: Compute counts, breakdowns and comparisons
    Q->>L: Select computed observations / summarize recorded notes
    Q-->>B: Answer, sources, filters, analysis and optional complaint rows
    B->>R: End session on retry/page exit
```

The chat component builds a UUID, opens a leased session and sends short conversation history and current dashboard/shop scope. `ChatRequest` accepts at most 700 characters in the question, four history turns (900 characters each) and eight attachment IDs. The API normalizes filters and de-duplicates attachment IDs.

`AskQualtrack.plan()` sends schema-like instructions to the text model and validates the model's structured JSON as `ChatPlan`. Allowed actions are count, breakdown, list, search, summarize and clarify. `normalize_vehicle_scope()` interprets named models in the context of the question, then `merge_scope()` enforces active page filters and intersects inclusive date ranges. `filtered_query()` constructs SQLAlchemy conditions from validated filters, including model lists, VIN, complaint ID and mileage bounds.

`complaint_records()` reads accepted complaint rows within scope and includes effective action notes. For explicit symptom questions, `ComplaintIndex.search()` combines lexical word overlap and BGE-M3 normalized cosine scores (threshold 0.48) by reciprocal rank. Missing embeddings are generated in CPU batches and cached by model identity and current search text. If semantic retrieval fails, keyword results are returned with a warning.

`analysis.py` classifies each reported symptom using ordered regular expressions, with a bounded model-assisted classification pass for unclear cases. It caches classifications using taxonomy version, aggregate and VOC. Categories with insufficient evidence remain unclassified. Python computes counts, rankings, issue distributions and previous-month comparisons (matching elapsed days for partial months, constrained by data coverage and dashboard scope). The final model call selects from precomputed observations and summarizes a small set of recorded action notes. The result includes source complaint IDs and workbook metadata so the UI can open actual issues. The client offers a complaint-row preview and SheetJS exports of matching rows or detailed analysis.

### 3.9 Ask QualTrack with attached documents

The attachment workflow accepts `.xlsx`, `.docx`, `.pptx`, `.pdf`, `.csv` up to 20 MiB each and eight files in a session. It is a separate document QA path.

1. `upload_attachment()` validates the session lease, filename, extension and size, checks for duplicates within the session, invokes `extract()` and stores the result. XLSX/CSV header-review can call the text worker; review errors defer the review while preserving extraction.
2. `attachment_extract` validates Office archives, extracts sheet rows/tables, document and slide elements, embedded images, PDF page text and CSV. It enforces 50,000 cells, 150 PDF pages, bounds on assets/bytes and expanded Office archives. Scanned pages can use local OCR. `Extraction.table()` preserves raw rows and only builds normalized SQL tables for a reliable table structure.
3. `attachment_store.save()` writes originals and previews into a UUID directory, stores elements, source-located text chunks and normalized tables (`doc_<uuid>_<number>`), and commits atomically. Its column names are generated (`c1`, `c2`, ...), with original labels/types stored as metadata. A savepoint isolates table normalization failures and text remains available.
4. The question request checks attachment IDs against the session. `attachment_qa.prepare()` inspects authorized documents, plans document/complaint/both scope, ranks tables and text, executes allowed structured aggregate queries, and prepares evidence. `run_query()` accepts only allowlisted operations, table/column identifiers and bound values. The explicit frequency path can answer a suitable spreadsheet frequency question deterministically. Document search combines text/embedding relevance. The response can ask a clarification or return a direct result.
5. For a relevant visual asset the response includes a preview pointer. The API switches via the runtime to the vision worker, passes authorized JPEG data and the question, then adds the visual observation as evidence before returning to the text worker to synthesize an answer. Ownership and lease checks surround model operations.
6. The answer contains source filename/location excerpts, optional computed rows, warnings and any tracker context. The frontend shows attachment chips and source evidence, and allows removal. The document database uses read-only connections for queries and a separate vector cache. Operational complaint queries are likewise read-only in chat.
7. Delete, explicit session end, periodic 10-second cleanup or shutdown remove expired session document rows, generated SQL tables, vector cache entries and UUID-owned asset directories. Sessions use 30-second leases. The frontend renews them while the session is open.

### 3.10 Model process lifecycle

`ServiceModelRuntime` manages a `qualtrack` and a `vision` stack with a condition variable, a process communication lock, global GPU lock and global operation lock. Service selection keeps a stack warm. Leases control access to a chat session, while temporary operations keep a requested stack alive for their duration. Only the selected/needed stack starts. The runtime obtains a GPU slot, starts a local llama-server with a loopback port (or connects to a configured external vision endpoint), waits for `/models`, spawns the Python worker and waits for ready IPC. Worker calls send `(operation, args, kwargs)` and receive status/payload. `call()` suspends the other stack around a model operation so a text-to-vision handoff can reuse the GPU. Limits are 240 seconds for startup, 360 seconds for an operation, a 30-second session lease and 6-second stop grace.

The supervisor handles failed startup, worker/server loss, interrupted startup, idle shutdown and cleanup of child processes. Windows uses a Job Object for process tree cleanup. A temporary generated vision preset may be used to include discovered local checkpoints. Closing the runtime joins the supervisor and releases all resources.

## 4. HTTP API and frontend consumers

All QualTrack business endpoints are under `/api/qualtrack`. Feature endpoints check `require_enabled()` (except configuration, which reports the flag). `/api/health`, `/api/model-runtime` and `/api/inspections` are registered at application/shared-router level. JSON operations use `qualtrackRequest` in the browser. Workbook, photo, model, PNG and report URLs return binary/file responses, usually accessed by a link or image/GLB loader.

| Method and endpoint | Backend function | Primary consumer / result |
| --- | --- | --- |
| `GET /api/health` | `app.main.health` | Launcher and proxy health, `{status: "ok"}`. |
| `GET /api/model-runtime` | `app.main.runtime_status` | Status of the QualTrack model stack. |
| `GET /config` | `tasks.config` | `Qualtrack`; shop labels, priorities, statuses, enabled flag. |
| `GET /tasks?shop=...` | `tasks.list_tasks` | `ShopQueue`; filtered task cards and summaries. |
| `PATCH /tasks/{task_id}` | `tasks.update_task` | `TaskDetails.save`; `{status, version}`, HTTP 204. |
| `GET /tasks/{task_id}/history` | `tasks.task_history` | `TaskDetails.toggleHistory`; history events. |
| `POST /complaints/import` | `complaints.upload_complaints` | `QualityIntake.upload`; multipart file, HTTP 201 counts. |
| `GET /complaints` | `complaints.list_complaints` | Quality register and Insights drill-down; `{total, limit, items}`. |
| `POST /complaints` | `complaints.create_manual_issue` | `ManualIssueForm`; JSON snapshot input, HTTP 201 issue. |
| `GET /complaints/imports` | `complaints.list_imports` | Import attempt history. |
| `GET /complaints/workbooks/{workbook_id}` | `complaints.download_workbook` | Original XLSX download. |
| `GET /complaints/review` | `complaints.list_review` | Pending review groups with candidate fields and fingerprints. |
| `POST /complaints/review/{row_id}` | `complaints.review_complaint` | `ReviewItem.submit`; update or separate decision. |
| `GET /complaints/export.xlsx` | `complaints.export_complaints` | Full filtered complaint register workbook. |
| `GET /complaints/{complaint_id}` | `complaints.get_complaint` | Chat issue dialog and source inspection. |
| `GET /complaints/{complaint_id}/vehicle-history` | `complaints.complaint_vehicle_history` | `VehicleHistory.Timeline`; full VIN history. |
| `GET /complaints/{complaint_id}/vehicle-position` | `complaints.get_complaint_vehicle_position` | `IssueVehiclePosition`; saved mark/model/version. |
| `PUT /complaints/{complaint_id}/vehicle-position` | `complaints.save_complaint_vehicle_position` | Save or clear a mark. |
| `GET /complaints/{complaint_id}/vehicle-position/image` | `complaints.get_complaint_vehicle_image` | PNG preview for saved mark. |
| `GET /insights` | `complaints.insights` | Basic counts; dashboard and home preview. |
| `GET /insights/report` | `complaints.insights_report` | Escalation and advanced classification chart data. |
| `GET /complaints/{complaint_id}/one-pager` | `one_pager.routes.get_one_pager` | Editor defaults, overrides, sections, photos and work history. |
| `PUT /complaints/{complaint_id}/one-pager` | `one_pager.routes.save_one_pager` | Save versioned draft overrides. |
| `POST /complaints/{complaint_id}/one-pager/photos/{category}` | `one_pager.routes.add_photo` | Upload one report image, HTTP 201. |
| `GET /complaints/{complaint_id}/one-pager/photos/{photo_id}` | `one_pager.routes.get_photo` | JPEG evidence. |
| `DELETE /complaints/{complaint_id}/one-pager/photos/{photo_id}` | `one_pager.routes.delete_photo` | Delete ordinary image/exclude work image, HTTP 204. |
| `GET /complaints/{complaint_id}/one-pager/shop-work` | `one_pager.routes.get_shop_work` | `ShopWork.Editor`; shared work fields and history. |
| `POST /complaints/{complaint_id}/one-pager/shop-work` | `one_pager.routes.save_shop_work` | Multipart work details/evidence, HTTP 201. |
| `GET /complaints/{complaint_id}/one-pager/export.{extension}` | `one_pager.routes.export_one_pager` | `xlsx` or `pptx` binary report. |
| `POST /chat/sessions/{token}` | `chat.routes.begin_session` | `useChatSession`; start and lease models. |
| `POST /chat/sessions/{token}/heartbeat` | `chat.routes.renew_session` | Keep session lease valid. |
| `POST /chat/sessions/{token}/end` | `chat.routes.end_session` | Release lease, sweep documents, HTTP 204. |
| `POST /chat/sessions/{token}/attachments` | `chat.routes.upload_attachment` | Session attachment upload, HTTP 201. |
| `DELETE /chat/sessions/{token}/attachments/{document_id}` | `chat.routes.remove_attachment` | Remove session-owned file, HTTP 204. |
| `POST /chat` | `chat.routes.ask` | Read-only question answering, sources and optional table analysis. |
| `GET /api/inspections/vehicles` | `shared.vehicles.routes.list_vehicles` | Asset discovery, names, view URLs and latest 3D version. |
| `GET /api/inspections/vehicles/{vehicle_model}/models/{version}` | `shared.vehicles.routes.get_vehicle_model` | Binary GLB. |
| `GET /api/inspections/vehicles/{vehicle_model}/{side}` | `shared.vehicles.routes.get_vehicle_view` | One side PNG. |

Relative endpoints above start at `/api/qualtrack` unless a full `/api/...` path is shown. FastAPI's interactive documentation is available at `http://localhost:8001/docs` when the application is running. Normal validation failures return 422, missing resources 404, oversize uploads 413, conflicts 409, and unavailable or failed inference can return 503 or 502. Mark validation uses 400 for incompatible model/preview data.

## 5. Backend file and function reference

For each module, the descriptions below identify its purpose, inputs, outputs, callers and important effects. The [source inventory](#9-source-inventory) provides precise source locations, signatures, local dependencies and model fields from the working tree.

### 5.1 Application entry and database infrastructure

#### [`backend/main.py`](backend/main.py)

One-line compatibility entry point that exposes `app.main.app` to Uvicorn. The launcher executes from the backend directory, so imports use the `app` package. It has no separate business functions.

#### [`backend/app/main.py`](backend/app/main.py)

| Function | Responsibility |
| --- | --- |
| `lifespan(app)` | Asynchronous context manager. Runs `initialize_database` in a thread before `yield`, then closes the text and vision runtimes concurrently on shutdown. |
| `create_app()` | Creates `FastAPI`, includes the feature and vehicle routers, installs two nested GET endpoints, and returns the application object. Called at module import to set `app`. |
| `create_app.health()` | Returns `{"status":"ok"}` when API startup has succeeded. The batch launcher uses it for readiness. |
| `create_app.runtime_status()` | Returns `qualtrack_runtime.status()` (service, phase and error). |

#### [`backend/app/core/paths.py`](backend/app/core/paths.py)

Central path definitions. Calculates the project root from the location of the module, sets `DATA_DIR` and `MODELS_DIR` (with `QA_DATA_DIR` and `QA_MODELS_DIR` environment overrides), creates the data directory, and exposes `APP_DATA_DIR`, `APP_DB_PATH`, `QUALTRACK_INDEX_PATH`, `VEHICLE_MODELS_DIR`, `INSPECTION_IMAGES_DIR`. Consumers include database/session, model runtime, chat cache/store, OCR and vehicle asset handling. No declared functions.

#### [`backend/app/database/session.py`](backend/app/database/session.py)

Creates `engine` for `sqlite:///.../qualtrack.db` with a 30-second busy timeout and `check_same_thread=False`. `SessionLocal` is a SQLAlchemy session factory with autoflush/autocommit disabled. `Base` is the shared `DeclarativeBase` used by all ORM entities.

| Function / class | Responsibility |
| --- | --- |
| `enable_sqlite_foreign_keys(dbapi_connection, connection_record)` | SQLAlchemy connection listener. Executes `PRAGMA foreign_keys=ON` for the application engine. |
| `Base` | SQLAlchemy metadata and mapped class root. |
| `get_db()` | FastAPI dependency generator. Creates a session, yields it to the route, then closes it. Route/service writes explicitly commit. |
| `begin_write(db)` | Acquires `BEGIN IMMEDIATE` for SQLite or a transaction advisory lock for PostgreSQL before read/compare/write sequences. Used by import, review, manual issue, one-pager and shop-work mutations. |

#### [`backend/app/database/migrations.py`](backend/app/database/migrations.py)

`initialize_database(engine=None)` constructs Alembic configuration from `backend/alembic.ini`, opens an engine transaction, obtains a SQLite writer lock, inspects existing tables, rejects an unversioned nonempty database, attaches the active connection to the config and upgrades to `head`. The optional engine supports isolated tests. `app.main.lifespan` calls it on startup.

#### [`backend/app/database/models.py`](backend/app/database/models.py)

Master entities, all extending `Base`. They have no manually defined behavior methods. The intake `records.register` and `identify_vehicle` functions create or reuse them, the task and insight queries join them, and the one-pager reads them.

| Class → SQL table | Fields / role |
| --- | --- |
| `Shop` → `shops` | `code` PK, unique `name`; seeded by migration as the six shop queues. |
| `CarLine` → `car_lines` | `name` PK, `default_shop` FK; car-line routing lookup. |
| `VehicleModel` → `vehicle_models` | `name` PK; distinct effective model names. |
| `ShopModel` → `shop_models` | `model` PK/FK, `shop` FK; default model routing fallback. |
| `Aggregate` → `aggregates` | `name` PK; component/aggregate dimension. |
| `Plant` → `plants` | `name` PK; production plant. |
| `Dealership` → `dealerships` | Integer PK and unique `(name, city)` pair. |
| `Agency` → `agencies` | `name` PK; referenced by task-agency links. |
| `Reason` → `administrative_reasons` | `description` PK, nullable controlled `priority`. |
| `Vehicle` → `vehicles` | Integer PK, unique optional uppercase VIN, model, plant, production year/month and sale date. Constraints enforce VIN length and valid production periods. |

#### [`backend/migrations/env.py`](backend/migrations/env.py)

`migrate(connection)` calls `context.configure` with the application metadata, enables SQLite batch-style schema operations and runs migrations in a transaction. Importing feature `models` registers operational and master models. Module-level code uses a connection passed by `initialize_database`, or opens the default engine connection for the CLI, acquiring the SQLite lock before migration.

#### [`backend/migrations/versions/0001_normalized_qualtrack_operational_schema.py`](backend/migrations/versions/0001_normalized_qualtrack_operational_schema.py)

Initial Alembic revision `0001`, with `down_revision=None`. `upgrade()` creates master tables, seeds six shop codes, creates normalized vehicle/complaint/source/task/investigation/report/evidence tables with foreign keys, uniqueness constraints, checks and indexes. `downgrade()` drops the indexes and tables in reverse dependency order. This is the schema definition that startup runs. The downgrade removes operational tables and their contents.

#### [`backend/migrations/script.py.mako`](backend/migrations/script.py.mako)

Alembic template for future revisions. Its placeholders render the revision identifiers, imports, message, date, `upgrade()` and `downgrade()` implementation. It is a template consumed by Alembic when generating revision scripts.

### 5.2 Complaint entities and shared filters

#### [`backend/app/features/qualtrack/models.py`](backend/app/features/qualtrack/models.py)

Operational ORM declarations used throughout the feature. The source fields and application-friendly properties bridge the normalized schema to JSON response shapes. `mapped_column`, constraints and relationships declare persistence, while `MODEL` and `complaint_query` provide consistent joins for SQL queries.

| Class → table | Key relationships and attributes |
| --- | --- |
| `ComplaintWorkbook` → `workbooks` | Unique hash, filename, deferred original binary bytes, upload timestamp. |
| `ComplaintImport` → `import_runs` | Workbook FK, parser version, attempts, processing status, JSON counts, error, optional earlier run, start/end timestamps. |
| `ReviewCandidate` → `review_candidates` | Composite PK links a pending source row to a candidate complaint. |
| `ComplaintSourceRow` → `source_records` | Run and complaint FKs, sheet/row coordinates, field JSON, fingerprint, outcome, current revision, note, joined run and ordered candidate relationships. |
| `FailureMode` → `failure_modes` | Master failure-mode label. |
| `Classification` → `complaint_classifications` | Complaint PK/FK, failure-mode FK and validated analysis categories. |
| `Investigation` → `investigations` | Complaint + origin composite PK, observations/actions/root cause/ICA/PCA and associated dates. |
| `QualityTask` → `shop_tasks` | Unique complaint FK, shop/status/version, created and updated timestamps, event relationship. |
| `TaskEvent` → `task_events` | Task FK, source and destination shop, previous and current status, timestamp. |
| `TaskAgency` → `task_agencies` | Composite link from task to agency. |
| `Complaint` → `complaints` | Vehicle FK and model exception, car line, aggregate, reason, dealership, VOC, typed date/mileage/age, external ID. Joined relationships to source, task, classification, investigations and master records. |
| `ComplaintVehiclePosition` → `vehicle_marks` | Complaint PK/FK, asset/model, position JSON, deferred preview BLOB, ORM version column. |
| `ComplaintOnePager` → `one_pagers` | Complaint PK/FK, JSON overrides, draft version and timestamp. |
| `ComplaintShopWork` → `shop_work` | Composite complaint/local ID, globally unique request ID, task/shop/author, changes and old values, timestamp, photo selections. |
| `ComplaintOnePagerPhoto` → `photos` | Composite complaint/local ID, photo category, filename, dimensions, deferred JPEG, optional work FK, stage/caption/inclusion. |
| `PhotoSelection` → `photo_selections` | Composite references from a work record to a photo of the same complaint. |

| Method / function | Behavior |
| --- | --- |
| `ComplaintSourceRow.candidate_ids` | Property that extracts complaint IDs from the normalized `candidates` relationship. The review list and resolver use it. |
| `Complaint.task_id` | Returns linked task ID or `None`. |
| `Complaint.vin` | Reads the linked vehicle's VIN. |
| `Complaint.model` | Resolves the complaint-specific model exception, then vehicle model, then empty string. |
| `Complaint.fields` | Returns current source JSON fields, used for workbook provenance, export and original display. |
| `Complaint.fingerprint` | Returns the current source fingerprint for revision checks and duplicate detection. |
| `Complaint.source_file` | Current run filename, or `Manual entry` for a manual source. |
| `Complaint.source_sheet` | Source sheet or empty string. |
| `Complaint.source_row` | Current source workbook row number, possibly null. |
| `Complaint.escalation_date` | Preserves original date text from the canonical/normalized escalation-date header when present, falling back to the typed date's ISO value. |
| `Complaint.finding(key)` | Returns a non-null shop value when available. For `failure_mode`, falls back to classification; for other keys, uses the tracker investigation. Used in task notes, one-pagers, history and chat. |
| `complaint_query(*columns)` | Builds `SELECT ... FROM Complaint` joined to vehicle, left joined to reason/task. When an ORM complaint entity is selected, uses eager options and the joined reason priority to populate it. Common base of lists, reports, task queues, history and chat. |

`Complaint.excel_priority` is a column property selecting `Reason.priority`. `MODEL` is a SQL `coalesce` corresponding to the Python effective model property. The distinction matters when filtering by model or priority in the database.

#### [`backend/app/features/qualtrack/filters.py`](backend/app/features/qualtrack/filters.py)

Shared Pydantic and SQL filters used by `complaints.py`, `tasks.py`, `insights.py` and chat query planning.

| Symbol | Behavior |
| --- | --- |
| `FilterText` | Annotated nonempty trimmed string, max length 255. |
| `EscalationDates` | Optional typed `date_from` and `date_to`, inherited by other filter models. |
| `EscalationDates.date_order()` | Model validator rejects inverted date ranges. |
| `ComplaintTextFilters` | Optional car line, model, reason, search and VIN text. |
| `escalation_date_conditions(filters)` | Returns inclusive lower/upper SQLAlchemy date predicates if present. |
| `complaint_text_conditions(filters, *extra_search)` | Returns case-insensitive contains predicates for specific columns plus a general OR search over VOC, car line, effective model, reason, aggregate, VIN and caller-supplied action predicates. Auto-escapes wildcard characters. |

#### [`backend/app/features/qualtrack/routes.py`](backend/app/features/qualtrack/routes.py)

Aggregator router that includes the routers defined in `tasks`, `complaints`, `chat.routes` and `one_pager.routes`. Included by the application factory. No business functions; the code executes router registration at import time.

### 5.3 Intake and complaint API

#### [`backend/app/features/qualtrack/intake/parser.py`](backend/app/features/qualtrack/intake/parser.py)

Pure/mostly pure Excel parsing and source normalization. Constants define upload/expanded bounds, column/row limits, accepted header aliases and the car-line shop mapping. Called by workbook import, manual issue creation, review, records persistence, classification and vehicle history.

| Function | Responsibility / return |
| --- | --- |
| `normalized(value)` | Removes zero-width spaces and extracts lowercase alphanumeric tokens joined by spaces. Header lookup, model/shop matching, reason classification and comparison keys use it. |
| `display(value)` | Converts Excel date/datetime to ISO display text, other values to stripped strings, and missing cells to empty strings. |
| `suggested_priority(reason)` | Matches safety, early failure/KMS or repeat reason tokens; returns priority key or `None`. |
| `car_line_shop(car_line)` | Removes standalone EV/electric tokens, maps a normalized recognized vehicle/car-line combination to a shop key. |
| `find_trackers(workbook)` | Generator yielding each matching worksheet, header row number and display header list. Scans the initial 15 rows/96 columns, stops header scanning on first match per sheet. |
| `first_value(values, *names)` | Returns first nonempty value from an ordered alias list, otherwise empty string. |
| `detailed_tracker(fields)` | Determines whether a source uses detailed VOC/failure-mode headers. Controls model normalization and broader duplicate review. |
| `complaint_values(fields)` | Builds a parsed snapshot with original fields, normalized effective model/car line, VOC/reason/aggregate/priority/display date and typed values. |
| `parse_date(raw_date)` | Tries ISO datetime first, then supported day-first slash/dash/dot/date-month-name formats. Returns Python `date` or `None`. |
| `typed_fields(fields)` | Normalizes date, mileage, vehicle age, VIN and external business ID. Rejects implausible/negative numeric values and hash-prefixed IDs. |
| `typed_fields.number(*names)` | Local numeric conversion helper; strips commas, converts to float and returns a value between zero and 1e12 or `None`. Age must also be integer. |
| `row_fingerprint(keys)` | SHA-256 of stable sorted JSON of nonblank normalized keys excluding `sr no`. The caller strips QualTrack export metadata first. |
| `read_complaints(data, filename)` | Validates ZIP size, opens workbook read-only/data-only, identifies all trackers, extracts bounded rows, handles bad/missing VOCs, builds dictionaries with row/source/fingerprint/skipped metadata, and closes the workbook in `finally`. Invalid/oversize/no-complaint files become HTTP errors. |

#### [`backend/app/features/qualtrack/intake/classifications.py`](backend/app/features/qualtrack/intake/classifications.py)

Transforms detailed tracker categories to controlled values. `records.update_classification` calls it during snapshot writes. `UNKNOWN` represents values that are absent or cannot be mapped.

| Function | Behavior |
| --- | --- |
| `lookup(fields, *names)` | Finds nonblank alias value excluding spreadsheet errors and placeholders such as N/A, TBD and Unknown. |
| `classification(value, aliases)` | Normalizes a string and resolves it from an alias dictionary, defaulting to `unknown`. |
| `asd_category(value)` | Resolves A/assembly, S/supplier and D/design, allowing combined categories and ordering their codes consistently. |
| `mce_category(value)` | Removes spaces and recognizes MCE or pre-MCE with optional numeric suffix. |
| `parse_classifications(fields)` | Returns ordered tuple of failure-mode label, new/known, ASD, RAYBG, software, MCE and warranty. Handles long RAYBG status phrases, common abbreviations and out-of-warranty yes/no flag semantics. |

#### [`backend/app/features/qualtrack/intake/records.py`](backend/app/features/qualtrack/intake/records.py)

Writes a parsed snapshot into relational master and operational entities inside the caller's transaction. Called by both workbook import and manual issues, and by review resolution. It also shares `register` with shop work.

| Function | Responsibility / effects |
| --- | --- |
| `split_observations(raw)` | Separates dealer observations and vehicle action when the combined tracker text follows the recognized two-heading structure. Dedicated fields take precedence. Returns observations and action text. |
| `register(db, table, **values)` | Inserts a master row using SQLite or PostgreSQL dialect insert with `ON CONFLICT DO NOTHING`; allows safe reuse of business keys. |
| `production_period(raw)` | Parses several batch date/month formats or a valid four-digit year and returns `(year, month)` with nullable parts. |
| `identify_vehicle(db, complaint, values, raw)` | Registers model and default model/shop mapping, finds existing vehicle by VIN, reuses a suitable provisional vehicle or creates one, sets model exception on a mismatch, fills consistent missing plant/batch/sale information, links complaint to vehicle. |
| `apply_snapshot(db, complaint, values)` | Calls `_apply_snapshot` under `db.no_autoflush` so partially built relationships do not flush prematurely. Returns the populated complaint. |
| `_apply_snapshot(db, complaint, values)` | Assigns typed complaint columns, registers aggregate/reason/car-line/dealership, refreshes classifications and observations, advances task version/timestamp if present, adds, flushes and expires priority for fresh lookup. |
| `accept_source(db, complaint, source)` | Clears the old current-revision flag when accepting an update/resolution, sets the new source complaint/current flag, flushes and expires the complaint source relationship. |
| `update_classification(db, complaint, raw)` | Creates or updates the classification object. Only headings present in the new source are applied, so absent columns retain existing values. Registers failure-mode labels, stores unknown/blank values as null. |
| `update_observations(complaint, raw)` | Refreshes the `tracker` investigation with observations, vehicle/plant/dealer actions, root cause/ICA/PCA, operation feedback and parsed milestone dates. Shop-origin values remain authoritative where explicitly present. |

#### [`backend/app/features/qualtrack/intake/workbooks.py`](backend/app/features/qualtrack/intake/workbooks.py)

Coordinates the full archive, run and accepted complaint update workflow. It owns `PARSER_VERSION` and `COUNT_KEYS` and decides transaction boundaries.

| Function | Responsibility / effects |
| --- | --- |
| `create_import(db, filename, data)` | Hashes bytes, inserts/reuses workbook archive, creates processing run, commits archive/run, returns run and workbook IDs. |
| `previous_import(db, workbook_id)` | Finds earliest completed import of the same workbook/parser version. |
| `complete_duplicate(db, run, previous)` | Computes duplicate/review/skipped counts from prior run plus current pending-review status, links reused run, calls `finish_import`. |
| `finish_import(db, run, counts, status)` | Sets run counts, completion status/time, builds response containing run ID plus counts and commits. |
| `upload_tracker(db, filename, data)` | Orchestrates run creation, duplicate checks, parser, writer lock, matching, source outcomes, routing and final counts. On any failure rolls back changes, marks run failed, commits and re-raises. |
| `match_row(db, row, new_ids, touched_ids)` | Returns `(outcome, complaint_or_none, candidate_ids, review_note)`. Handles missing VOC, historical fingerprint duplicates, external ID conflicts, VIN/model conflict, detailed vs ordinary VIN matching, confirmed updates and new snapshots. Sets `new_ids` and `touched_ids` only through its caller's bookkeeping. |
| `resolve_review(db, row_id, complaint_id, expected_fingerprint)` | Locks writes, validates pending row, detects earlier equivalent resolution, creates separate complaint or validates target and updates it, accepts source, resolves all same-fingerprint pending rows, routes and commits. Returns accepted complaint ID. |

#### [`backend/app/features/qualtrack/complaints.py`](backend/app/features/qualtrack/complaints.py)

Primary HTTP boundary for complaint register, import, manual issue, review, aggregate analytics, source download and vehicle marks. `PAGE_SIZE=25`. `ComplaintFilters` extends insight and text filters with assignment view and advanced drill-down fields; `ComplaintPageFilters` adds nonnegative offset. `ManualIssueInput`, `ReviewDecision` and `ComplaintVehicleEdit` are Pydantic write payloads.

| Function / model method | Responsibility |
| --- | --- |
| `upload_complaints(db, file)` | Checks `.xlsx` extension and upload size, normalizes filename, delegates to `upload_tracker`. |
| `complaint_statement(view)` | Base joined complaint query, selects shop and status, filters unassigned/assigned/all, orders by priority rank and ID descending. |
| `insights(db, filters)` | Route adapter returning `complaint_insights`. |
| `insights_report(db, filters)` | Combines `report_insights` with `advanced_analysis(..., report["months"])` under `advanced`. |
| `filtered_complaints(db, filters)` | Applies common insight and text conditions. Advanced drill-down obtains exact linked IDs from analysis selection map. Waterfall scope includes history before selected start. |
| `public_complaint(complaint, shop, status)` | Converts ORM relationship/property values into API complaint dictionary including ID, task, VIN, date, source fields and workbook ID. |
| `list_complaints(db, filters)` | Counts total matching rows, fetches page, computes VIN summaries, returns `{total, limit, items}`. |
| `create_manual_issue(payload, db)` | Locks database, builds stable manual external ID and snapshot, checks retry/fingerprint/priority, creates new complaint/source/task, commits and returns public complaint. |
| `list_imports(db)` | Latest 20 import attempts and status/count/error metadata. |
| `download_workbook(workbook_id, db)` | Loads archived BLOB by ID or raises 404; uses `spreadsheet_response`. |
| `list_review(db, offset)` | Groups review rows by fingerprint, counts groups, pages representatives, fetches candidates and returns original and candidate fields. |
| `ReviewDecision.check_target()` | Requires complaint ID and expected fingerprint for update. Separate action prohibits target details. |
| `review_complaint(row_id, decision, db)` | Delegates resolving the pending row to `resolve_review`. |
| `spreadsheet_response(contents, filename)` | Constructs XLSX `Response` with UTF-8 encoded download name. Shared by one-pager routes. |
| `export_complaints(db, filters)` | Reads full filtered register, combines original distinct normalized headers with required tracker fields and QualTrack metadata, fills missing required source fields from normalized snapshot, writes a streaming workbook with frozen header and string cells, returns download. |
| `existing_complaint(db, complaint_id)` | Fetches complaint or returns 404. Shared by mark and history endpoints. |
| `get_complaint(complaint_id, db)` | Single public complaint with VIN summary; 404 if absent. |
| `complaint_vehicle_history(complaint_id, db)` | Validates complaint/VIN and returns `vehicle_history`. Missing VIN returns 422. |
| `complaint_vehicle_model(complaint)` | Maps effective complaint model/car line to local asset ID. |
| `public_vehicle_position(complaint, row)` | Builds response version, asset/model names, saved position, GLB URL and mark preview URL only if model is compatible. |
| `get_complaint_vehicle_position(complaint_id, db)` | Retrieves mark row, serializes result including empty/default version 0. |
| `save_complaint_vehicle_position(complaint_id, payload, db)` | Checks expected version and model, skips identical unchanged positions without preview, calls `position_values`, inserts/updates row, commits and catches unique/version races as 409. |
| `get_complaint_vehicle_image(complaint_id, db)` | Verifies compatible model and valid stored mark/image, returns PNG with `Cache-Control: no-cache` or 404. |

### 5.4 Tasks, insights and VIN history

#### [`backend/app/features/qualtrack/tasks.py`](backend/app/features/qualtrack/tasks.py)

Defines `Shop`, `Priority`, `Status`, `Database` type aliases, priority labels/order and status labels. It supplies feature enablement, task assignment and current queue/status API. `TaskUpdate` is status/version only; `TaskFilters` adds required shop, assigned/outgoing view, optional priority/status to the shared date/text fields.

| Function | Behavior |
| --- | --- |
| `enabled()` | Reads `QA_QUALTRACK_TASKS_ENABLED` (enabled by default; accepts 1/true/yes/on). |
| `require_enabled()` | FastAPI dependency raising 404 when feature flag is disabled. |
| `now()` | Current UTC datetime stored without tzinfo, reattached in relevant output serializers. |
| `shop_names(db)` | Returns `dict` of shop code to name from master table. |
| `config(db)` | Public configuration including flag, shops, labels, priorities and statuses; current legacy-shop map is empty. |
| `route_complaints(db, complaint_ids=None)` | Finds issues lacking tasks, optionally limits IDs, uses line default or model fallback and calls `add_task`, flushes and returns count. The caller commits. |
| `add_task(complaint_id, shop, db)` | Constructs initial open task with timestamps and first `TaskEvent`. Adds to session and returns task. |
| `task_content(complaint)` | Derives part, truncated defect preview, empty sub-part and contextual notes from effective complaint, vehicle, date and investigation actions. |
| `list_tasks(db, filters)` | Queries assigned current shop or outgoing transfer history, filters priority/status/date/text including investigation actions, sorts by priority and update time, serializes task details and batched VIN summaries. |
| `update_task(task_id, payload, db)` | Loads task, validates status/version, skips no-op, performs optimistic conditional update, records event, commits or returns 409 for race. |
| `task_history(task_id, db)` | Returns newest-first status/assignment events with UTC timestamps; legacy agency fields are null in current output. |

#### [`backend/app/features/qualtrack/insights.py`](backend/app/features/qualtrack/insights.py)

SQL-based analytics and filtering. `InsightFilters` extends dates with shop, priority, status, month, aggregate, vehicle, aggregate group and batch. SQL expressions `MONTH`, `AGGREGATE`, `VEHICLE`, `AGGREGATE_GROUP`, `YEAR`, `PRODUCTION_BATCH` provide consistently normalized dimensions. SW becomes software, paint/rust aliases group together and CAB/HVAC becomes cab.

| Function | Responsibility |
| --- | --- |
| `insight_conditions(filters)` | Builds common SQL predicates for active filters. Handles special null buckets `unassigned`, `other`, `unknown`. |
| `fiscal_year(month)` | Parses YYYY-MM, returns ending financial year, adding one for April–December. |
| `fiscal_quarter(month)` | Maps April to Q1 through January to Q4. |
| `month_range(first, last)` | Generator of inclusive YYYY-MM across year boundaries. |
| `report_insights(db, filters)` | Computes global coverage and available dimension options, selected/monthly data, historical financial-year baselines, production batch counts, model and aggregate trend series and quarter totals. |
| `report_insights.groups(scope, *columns)` | Local grouped SQL count using supplied scope and dimensions. |
| `report_insights.averages(counter, key=None)` | Counts historical occurrences across covered months in each of the preceding two FYs, returning average and coverage length. |
| `report_insights.series(counter)` | Builds sorted dimension series aligned with selected months; uncovered months are null. |
| `complaint_insights(db, filters)` | Returns total, workload by status, monthly occurrence counts, shop/priority counts and top eight aggregates. |
| `complaint_insights.groups(*columns)` | Local grouped count limited to the current insight filters. |

#### [`backend/app/features/qualtrack/advanced_insights.py`](backend/app/features/qualtrack/advanced_insights.py)

Classification analytics performed over accepted relational complaint records. Category constant tuples define all valid buckets, including explicit `unknown` values. The report returns chart-ready dictionaries and an internal mapping of precise complaint IDs for drill-downs.

| Symbol | Behavior |
| --- | --- |
| `Occurrence` | Frozen dataclass containing complaint ID, date, unique mode tuple, display label and classification dimensions. |
| `Occurrence.month` | Date's YYYY-MM or `None`. |
| `occurrence_rows(db, filters)` | Joins complaints/classifications and normalized dimensions with insight scope; yields occurrence objects, maps missing categories to `unknown`, derives mode key from vehicle/aggregate/failure label. |
| `occurrence_order(item)` | Sort key `(date or date.min, id)`, used for first/latest determination. |
| `latest_classification(items, field)` | Selects latest occurrence with a known field value, or `unknown`; prevents a blank later occurrence from erasing a real recorded classification. |
| `failure_mode_waterfall(db, filters, items, months, recorded_months, selections)` | Establishes first dated occurrence per matching mode, incorporates earlier history through cutoff, separates undated modes, accumulates prior FY and current-month additions and updates linked selection IDs. |
| `advanced_analysis(db, filters, months=None)` | Reads global and scoped occurrences, establishes first global/monthly classified records, groups modes, builds trends/ASD/RAYBG/MCE/warranty/register/coverage, and accumulates `selections[(metric,bucket,period)]`. Returns `(report, selections)`. |
| `advanced_analysis.monthly(counts, categories)` | Aligns occurrence counts and totals to report months and nulls uncovered periods. |

#### [`backend/app/features/qualtrack/vehicle_history.py`](backend/app/features/qualtrack/vehicle_history.py)

VIN-centered read model used by complaint/task cards and the full timeline. It reads normalized source rows for unresolved candidates, the operation task/event tables, shop work and report overrides.

| Function | Responsibility |
| --- | --- |
| `mode_key(complaint, label)` | Normalizes aggregate, translates SW to software and folds failure-mode whitespace/case; returns tuple or no key. |
| `effective_mode(complaint, overrides)` | Uses a valid explicitly supplied one-pager failure-mode override, otherwise the complaint finding. Empty/placeholder overrides remove the mode from recurrence matching. |
| `summary(rows)` | Counts accepted rows, first/latest dates, open/in-progress statuses and mode keys appearing on more than one distinct date. |
| `vehicle_summaries(db, vins)` | De-duplicates nonempty VINs, queries batches of up to 400, groups accepted records and returns lookup by VIN. Limits eager loading of unused relationships. |
| `vehicle_history(db, vin)` | Loads ordered accepted occurrences, task events, shop work, matched pending reviews, duplicate warning keys, recurrence status and action milestones; returns `{vin, summary, complaints, pending_review}`. |

### 5.5 One-pager reports and shop work

#### [`backend/app/features/qualtrack/one_pager/layout.py`](backend/app/features/qualtrack/one_pager/layout.py)

Shared field definitions used by API, browser forms and reports. `SECTIONS` defines display order and labels. `LONG_FIELDS`, `FIELD_LIMITS`, `SHOP_WORK_FIELDS`, `PHOTO_LABELS` and `PHOTOS_PER_CATEGORY` control the allowed inputs. `initial_values(complaint)` creates all field defaults, populates vehicle/complaint/dealership values and effective investigation findings, and clears recognized Excel error strings. It converts stored numeric mileage and production period to presentation text.

#### [`backend/app/features/qualtrack/one_pager/work.py`](backend/app/features/qualtrack/one_pager/work.py)

`LABELS` derives report field labels from `SECTIONS`. This module centralizes read-only serialization of evidence and work history, shared between the one-pager and VIN history.

| Function | Behavior |
| --- | --- |
| `photo_info(photo)` | Serializes metadata (ID, category, filename, caption, stage, inclusion, work ID); image bytes use a separate endpoint. |
| `work_history(db, complaint_ids)` | Loads work records ordered by timestamp/ID, groups work-linked photos by composite key, returns a mapping from complaint ID to work entries including previous/current values, author/shop, selected IDs, associated task and UTC timestamp. |

#### [`backend/app/features/qualtrack/one_pager/routes.py`](backend/app/features/qualtrack/one_pager/routes.py)

API router under `/api/qualtrack/complaints/{complaint_id}/one-pager`. `DraftUpdate` validates version and overrides; `WorkPhoto` describes stage, caption and inclusion; `WorkUpdate` validates retry UUID, task/shop/version, author, selected photos and changed work fields. The module owns photo validation, versioned draft mutations, atomic work recording and export dispatch.

| Function / method | Behavior |
| --- | --- |
| `DraftUpdate.validate_fields(values)` | Validates every override key against `FIELD_LIMITS` and limits its length. |
| `find_complaint(db, complaint_id)` | Fetches ORM complaint or raises 404. |
| `photos_for(db, complaint_id)` | Reads only included photos, ordered by local ID. |
| `draft_data(db, complaint)` | Returns shop/model/ID, dynamic section definitions, merged effective values, defaults, overrides, version, category labels, limit, included photo metadata and work history. |
| `get_one_pager(complaint_id, db)` | Returns `draft_data` for a validated complaint. |
| `save_one_pager(complaint_id, payload, db)` | Writer lock, compare-and-update existing version or insert first draft, commit, return fresh normalized draft. |
| `next_id(db, table, complaint_id)` | Returns maximum local ID + 1 for this complaint; all its mutations hold the writer lock. |
| `photo_content(file)` | Reads bounded upload, validates recognized format and pixel count, applies EXIF orientation, thumbnails and returns dimensions/JPEG bytes. |
| `add_photo(complaint_id, category, file, db)` | Decodes and validates, locks writes, checks included category limit, creates complaint-scoped photo with safe filename and local ID, commits, returns metadata. |
| `find_photo(db, complaint_id, photo_id)` | Finds composite-key photo or raises 404. |
| `get_photo(complaint_id, photo_id, db)` | Returns stored JPEG bytes. |
| `delete_photo(complaint_id, photo_id, db, version=None)` | Locks, deletes ordinary photo or toggles linked work photo inclusion; linked exclusion optionally validates version and advances report version. Commits. |
| `WorkUpdate.validate_changes(values)` | Checks changed keys belong to `SHOP_WORK_FIELDS` and each value satisfies the field bound. |
| `work_data(db, complaint)` | Extends draft data with definitions for editable shop-work fields in configured order. |
| `get_shop_work(complaint_id, db)` | Returns work editor data for complaint. |
| `save_shop_work(complaint_id, db, payload, files=None)` | Validates JSON and matching file metadata, decodes images before locking, makes retries idempotent, checks task/shop/draft version/selection, applies changed findings and draft override cleanup, records old/new text, inserts evidence, updates inclusion flags and saves photo selections in one transaction. Returns fresh work data. |
| `export_one_pager(complaint_id, extension, db)` | Lazy imports export generators, reads effective saved values/included photos, chooses XLSX or PPTX and produces a download named by complaint ID. |

#### [`backend/app/features/qualtrack/one_pager/exports.py`](backend/app/features/qualtrack/one_pager/exports.py)

Formatted binary reports. `TEMPLATE` points to the bundled PowerPoint. `BLOCKS` maps fields to the main table's merge-origin cells, and color constants preserve the template’s palette. Pillow measures text; python-pptx writes the slide; openpyxl creates the matching report worksheet. Full field text is retained in supplementary notes/fields even if the fixed visual layout requires shortening.

| Function | Responsibility |
| --- | --- |
| `clean(value)` | Removes illegal spreadsheet/XML control characters from a string. |
| `template_shapes(presentation)` | Returns first slide and its four expected shapes in template order (main table, title, evidence table, marker). |
| `report_title(values)` | Builds cleaned, whitespace-normalized title from model and VOC. |
| `measuring_font(size)` | Cached Calibri bold font lookup, then DejaVu Sans fallback; returns font or `None`. |
| `text_width(text, size)` | Measures text with cached font or estimates width if a font cannot be loaded. |
| `wrapped_lines(text, width, size)` | Wraps paragraphs and reduces approximate character width until actual text fits measured width. |
| `shortened(line, width, size)` | Truncates characters until text plus ellipsis fits. |
| `field_text(key, label, values)` | Formats field label, value, multiline layout or blank placeholder for template blocks. |
| `fit_block(fields, values, width, height, largest, line_factor)` | Calculates available line capacity, reduces font size down to seven points, allocates lines across fields and ellipsizes as necessary. Returns font size and text/bold-prefix pairs. |
| `photo_caption(photo)` | Combines Before/After label and optional description. |
| `cells_for_photos(photos, width, height)` | Generator allocating one/two columns and one/two rows, scales each photo to fit its slot, centers without cropping. |
| `cell_dimensions(table, row, column)` | Computes merged-cell usable dimensions from row/column spans and margins, converts EMU to points. |
| `fill_powerpoint_cell(table, row, column, fields, values)` | Fits fields, resets text frame, adds paragraphs/runs with chosen Calibri size, spacing and bold labels. |
| `powerpoint_report(complaint_id, values, photos)` | Loads supplied template, fills issue ID, title and fixed grid, positions evidence and captions, writes full values to slide notes, returns PPTX bytes. |
| `write_range(sheet, first, last, top, bottom, value, fill, ...)` | Applies merged range, fill, border, text style, alignment and cleaned cell string to a worksheet block. |
| `add_excel_image(sheet, data, column, row, x, y, width, height)` | Adds JPEG image with a one-cell anchor plus pixel/EMU offsets and fitted dimensions. |
| `excel_report(complaint_id, values, photos)` | Creates formatted workbook using template dimensions, merged cells, fitted text, report evidence pictures/captions and complete draft-field sheet, returns XLSX bytes. |
| `excel_report.columns(left, right)` | Local Excel layout helper that translates template grid columns into worksheet coordinates. |

#### [`backend/app/features/qualtrack/one_pager/one_pager_template.pptx`](backend/app/features/qualtrack/one_pager/one_pager_template.pptx)

Binary report layout dependency, loaded by both report-generator template geometry logic and the PPTX generator. The first slide's shape order and table merge origins are expected by `template_shapes`, `BLOCKS` and the export routines. Changing that template requires checking the Excel and PowerPoint layout mappings.

### 5.6 Chat request planning, retrieval and deterministic analysis

#### [`backend/app/features/qualtrack/chat/routes.py`](backend/app/features/qualtrack/chat/routes.py)

Session and attachment HTTP API. `ChatTurn` validates role and turn content. `ChatRequest` validates UUID, question, `InsightFilters`, history and attachment ID count. The router registers an attachment lifecycle context manager to handle background cleanup.

| Function | Responsibility |
| --- | --- |
| `active_sessions()` | Locks runtime condition, expires leases and returns active UUIDs as strings for attachment cleanup. |
| `sweep_expired()` | Async loop calling `attachments.sweep(active_sessions)` in a worker thread, logging failures and sleeping 10 seconds between sweeps. |
| `attachment_lifecycle(_app)` | Starts sweeper during router lifespan, cancels/awaits it on shutdown and attempts a final empty-active-set cleanup. |
| `begin_session(token)` | Opens/selects QualTrack model stack with a session lease. |
| `renew_session(token)` | Extends an existing session's lease and reports runtime phase. |
| `end_session(token)` | Releases a lease and immediately sweeps expired attachments. |
| `upload_attachment(token, file)` | Checks lease and safe allowed filename/extension/size, checks duplicates under storage lock, extracts content, revalidates session, saves attachment, requests optional spreadsheet header review, returns ready metadata or a controlled error. |
| `remove_attachment(token, document_id)` | Checks lease and deletes matching session-owned attachment. |
| `verify_attachments(token, session, ids)` | Checks runtime lease, attachment DB existence and ownership/count of all requested documents through a read-only connection. |
| `ask(request)` | Serializes filters/history, deduplicates IDs. For no attachments calls `ask` worker operation. With files calls `prepare_attachments`, handles tracker-only/direct responses, optionally uses vision to inspect an asset preview, rechecks ownership and calls `answer_attachments`. Translates domain/runtime errors into HTTP 409/502. |

#### [`backend/app/features/qualtrack/chat/worker.py`](backend/app/features/qualtrack/chat/worker.py)

Text-model worker child-process entry. `MODEL_ALIAS="qualtrack-qwen"` corresponds to the llama-server model arguments in `model_runtime`.

| Function | Behavior |
| --- | --- |
| `complete(base_url, messages, max_tokens, structured=False, temperature=0.1, timeout=90)` | Sends OpenAI-compatible `/chat/completions` JSON through urllib, disables thinking, optionally asks for JSON object response, returns stripped content. Called by query planning, classification, header review and narrative generation. |
| `worker_main(connection, base_url)` | Creates `AskQualtrack` and `ComplaintIndex`, maps approved IPC operations (`ask`, `review_attachment`, `prepare_attachments`, `answer_attachments`), reports ready/startup failure, repeatedly receives operation/args and replies with `ok`, `ValueError` or controlled `error`. Exits on EOF. |

#### [`backend/app/features/qualtrack/chat/queries.py`](backend/app/features/qualtrack/chat/queries.py)

Read-only complaint question answering. `ChatFilters` extends insight filters with exact model/model list, car line, VIN, complaint ID and mileage limits. `ChatPlan` controls action/group/semantic terms/table intent. `ActionSummary` and `ChatNarrative` constrain the final model's observation IDs and note summaries. `PRIORITY_NAMES` and `STATUS_NAMES` provide response-friendly labels.

| Function / method | Responsibility |
| --- | --- |
| `show_complaint_table(plan, question)` | Respects explicit model-selected `show_complaints`; otherwise lists show tables, searches show tables except questions about counts/trends/actions/summaries. |
| `normalize_vehicle_scope(plan, question, models)` | Detects named available model names in the question and uses model/model-list filtering if the question does not explicitly refer to a shop/queue and no model scope is already set. |
| `merge_scope(dashboard, requested)` | Enforces active dashboard/shop/priority/status/dimension filters, intersects date bounds, rejects conflicting scopes. Returns validated `ChatFilters`. |
| `filtered_query(columns, filters)` | Extends shared insight conditions with case-insensitive aggregate/exact model list, car-line contains, VIN/complaint ID and min/max mileage. Returns composable select statement. |
| `complaint_records(db, filters, limit=None)` | Reads matching ordered rows, resolves effective investigation action notes and labels, emits source-aware complaint records and bounded search text. |
| `breakdown(db, filters, group)` | SQL counts grouped by supported dimension (shop, priority, status, aggregate, month, model); maps missing/display labels and sorts chronologically or by count. |
| `answer_facts(plan, filters, analysis, groups)` | Produces deterministic overview and candidate observation strings from computed totals, top groups/symptoms, period differences, repeat count, mileage and open safety count. |
| `AskQualtrack.__init__(base_url, index)` | Stores local model base URL and retrieval index instance shared within the worker. |
| `AskQualtrack.plan(question, history, dashboard, coverage, models, shops)` | Prompts local Qwen with allowed action/filter schema, available values, date coverage and current scope. Parses and validates JSON, repairs supported plan layout and supplies fallback behavior for invalid plans. |
| `AskQualtrack.ask(question, raw_filters, history)` | Validates scope, loads coverage and model/shop options, obtains plan and merges scope, reads accepted complaints, optionally compares prior period/searches symptoms, classifies current/prior rows, computes analysis, selects representative action notes and requests constrained narrative. Returns answer, scope, groups, warnings, metrics, sources, observations, actions and matching rows. |
| `AskQualtrack.result(answer, filters, sources, groups, total, warning)` | Standard result builder. Serializes filter values, strips source search-text and raw fields, supplies groups/sources lists and default table flag. |

#### [`backend/app/features/qualtrack/chat/index.py`](backend/app/features/qualtrack/chat/index.py)

`ComplaintIndex` encapsulates embeddings and retrieval, reused for attachment text search. `INDEX_PATH` is the separate complaint vector cache path. Model loading is lazy and local-only.

| Method | Behavior |
| --- | --- |
| `ComplaintIndex.__init__()` | Resolves embedding model path using `QA_QUALTRACK_EMBEDDING_PATH`, `QA_BGE_MODEL_PATH` or local BGE-M3, constructs model identity from path/config-file mtime, defers model creation. |
| `ComplaintIndex.encode(texts)` | Loads SentenceTransformer on CPU with local files only, encodes with normalized embeddings and NumPy output, batch size 12. |
| `ComplaintIndex.semantic_scores(query, records)` | Builds per-complaint signatures from model identity and search text, creates/reads cache table, embeds missing rows in batches of 48, upserts float32 vectors, embeds query and computes dot-product similarity. |
| `ComplaintIndex.search(query, records, limit=6)` | Token intersection keyword ranking plus semantic matches above 0.48, merges using reciprocal ranks `1/(20+rank)`, returns records and optional keyword-only fallback warning. |

#### [`backend/app/features/qualtrack/chat/analysis.py`](backend/app/features/qualtrack/chat/analysis.py)

Complaint-level symptom classification and deterministic reporting. `ISSUE_RULES` is an ordered set of compiled regex patterns for common vehicle symptoms, deliberately focused on VOC. `LABELS` extends the taxonomy, `TAXONOMY_VERSION` changes the classification cache identity.

| Function | Behavior |
| --- | --- |
| `classify_issue(voc, aggregate)` | Cached first-match regex classifier, returns `(label, True)` or `Unclassified (<aggregate>)` and `False`. |
| `classify_records(records)` | Mutates supplied row dictionaries with issue category and classification flag. |
| `classify_with_model(records, complete, base_url, cache_path)` | Applies deterministic rules, groups pending ambiguous text by SHA-256 signature, uses cached classifications, requests numbered allowed categories in batches of 20 within a 75-second budget, validates category indices, caches results and leaves unresolved rows unclassified. |
| `ranked_counts(values)` | Counts occurrences and returns sorted `{label,count}` rows, descending count with case-insensitive tie order. |
| `report(records, previous=None, comparison_period=None)` | Ensures classifications, computes issue/model/aggregate/month breakdowns, cross-dimensional issue counts, prior-period counts/percentage changes and metrics for repeat, mileage under 1000, open safety and unclassified. |
| `dimension_issues(records, dimension)` | Counts categories within a requested record dimension (model/month), sorted by dimension and count. |
| `selected_period(filters, today)` | Determines bounded selected calendar-month period from month or same-month date interval, clips end to today, returns range or `None`. |
| `previous_period(filters, today)` | Computes equivalent day range of preceding month, including full-month handling and short-month clipping. |

### 5.7 Chat attachment extraction, storage and QA

#### [`backend/app/features/qualtrack/chat/attachment_extract.py`](backend/app/features/qualtrack/chat/attachment_extract.py)

Local document parser. `EXTENSIONS`, `OFFICE_PARTS`, `MAX_BYTES`, `MAX_CELLS` and `MAX_PAGES` define accepted inputs and extraction limits. `Extraction` is a dataclass containing elements, normalized table tuples, assets, metadata, warnings, running asset bytes and cell counts. The route calls `extract`, and storage consumes its returned object.

| Function / method | Responsibility |
| --- | --- |
| `Extraction.element(kind, source, text, **metadata)` | Appends a located content element if text or metadata exists. |
| `Extraction.table(source, rows, marked_header=False, spreadsheet=False)` | Enforces cumulative cells and stores raw table rows as an element. For spreadsheets calls `spreadsheet_table`; for other tables verifies reliable headers/row widths and appends a normalized table when possible, else warns. |
| `Extraction.image(source, data, scan=False)` | Validates image pixel bounds, creates JPEG preview up to 2000×2000, enforces count/byte budget, stores original and preview. For scan pages tries local OCR and records text/warnings. |
| `numeric(value)` | Recognizes finite numeric cell values within SQLite integer bounds, preserves leading-zero identifiers as text, rejects bool and invalid/oversize numeric strings. |
| `has_value(value)` | Determines whether a cell is non-null/nonblank. |
| `header_labels(row, minimum, allow_duplicates)` | Validates enough populated textual column labels and optional duplicate restrictions; returns labels or `None`. |
| `spreadsheet_table(rows, marked_header)` | Finds reliable header row, tolerates preceding title when appropriate, removes blank data rows, normalizes missing/duplicate labels to unique names, pads variable-width rows and returns `(header_row, labels, body)`. Max 512 columns. |
| `validate_office(data, extension)` | Validates ZIP format/expected Office parts, entry count/expanded byte limits, no unsafe/encrypted paths, unsupported XML declarations, duplicate archive entries or excessive XLSX cells. |
| `workbook(data, result)` | Uses openpyxl for stored values and formula text in a second workbook, extracts structured Excel tables, table totals, remaining sheet blocks with styled headers, formulas and images. Records sheet/properties metadata and closes both books. |
| `workbook.styled_header(number, values)` | Checks that populated cells in a candidate row are bold; assists block header detection. |
| `add_partition(result, elements, location)` | Adds located Unstructured elements and translates reliable HTML tables via BeautifulSoup, avoiding merged/rowspan layouts for structured SQL. |
| `word_or_slides(data, extension, result)` | Uses python-docx or python-pptx plus `unstructured` partitioning to extract document/slide content, metadata, tables and embedded images with source locations. Enforces slide count. |
| `word_or_slides.images(shapes, source)` | Recursively walks PPTX groups/shapes and extracts image blobs. |
| `csv_document(data, result)` | Decodes UTF-8 with BOM support, validates text, sniffs comma/semicolon/tab dialect, retains precise CSV source lines and original strings, bounds cells, treats first row as header, adds Unstructured text/HTML when available. |
| `pdf_document(data, result)` | Verifies PDF signature/pages/encryption, extracts page text, tables and embedded images via PyMuPDF. For text-sparse pages renders bounded image and OCRs it. |
| `extract(data, extension)` | Checks format/size, validates Office containers, sets local parser environment options, dispatches format-specific parser, rejects empty extraction, returns `Extraction`. |

#### [`backend/app/features/qualtrack/chat/attachment_store.py`](backend/app/features/qualtrack/chat/attachment_store.py)

Session-scoped SQLite catalog and files. `SCHEMA` declares document metadata, elements/assets/tables/chunks and vector table. `storage_lock` is a process-local `RLock` guarding compound storage mutations. `MAX_ATTACHMENTS=8`.

| Function | Responsibility |
| --- | --- |
| `dumps(value)` | JSON serialization preserving Unicode and stringifying otherwise unsupported metadata values. |
| `database(readonly=False, vectors=False, initialize=False)` | Opens attachment DB using SQLite URI `ro`, `rw` or `rwc`, enables FKs, optionally attaches vector DB and creates schema, sets query-only or secure-delete options. Closes on setup error. |
| `asset_directory(document_id)` | Returns data/attachments/ valid UUID hex directory. |
| `delete_directory(directory)` | Ensures directory is a direct non-symlink child of the resolved attachment root, then removes it if present. |
| `description(row)` | Converts document catalog row to ready-status frontend metadata and decoded warnings. |
| `find_duplicate(db, session, digest)` | Finds a document within its session using the SHA-256 digest. |
| `duplicate(session, data, extension)` | Checks catalog existence, reads digest match, confirms matching original extension and returns metadata if duplicate. |
| `display_value(value)` | Converts document cell values for display; null becomes empty text. |
| `chunks(elements)` | Generator groups located prose into manageable excerpts, tracks headings, chunks spreadsheet rows in groups of six with original references, and uses overlapping excerpts for long text. |
| `chunks.flush()` | Local generator emits current location range + heading and joined text, then clears the accumulation. |
| `write_table(db, document_id, number, entry)` | Generates validated table identifier and cN columns, infers integer/real/text type with filled/distinct counts, inserts original row numbers and normalized values, records table metadata. |
| `save(session, filename, extension, data, extracted)` | Uses writer lock, duplicate and limit checks, UUID file directory, writes original/assets/catalog/chunks, normalizes tables in savepoints, updates warnings and commits. On failure removes newly created directory. |
| `with_table_savepoint(db, document_id, number, table)` | Runs `write_table` under SQLite savepoint, rolls back that table if it fails and releases savepoint. |
| `table_name(name)` | Whitelists dynamic SQL table names matching `doc_<32 hex>_<digits>`. |
| `remove(db, session, document_id)` | Checks ownership, drops generated tables, deletes associated vector entries and document row (cascading metadata). Returns whether removed. Caller manages commit and file cleanup. |
| `delete(session, document_id)` | Locks storage, begins writer transaction, invokes `remove`, then deletes UUID directory after successful database operation. |
| `sweep(active_sessions)` | Deletes records whose session is absent from active callback set, commits, then removes orphaned valid UUID asset directories. |
| `owned_documents(db, session, ids)` | Parameterized query returning only selected document IDs belonging to session. |
| `records(db, table, ids)` | Queries known attachment catalog table for authorized document IDs; callers choose fixed table names. |
| `image_preview(session, ids, asset_id)` | Verifies ownership, fetches asset, reads existing preview bytes if the asset belongs to an allowed document. |

#### [`backend/app/features/qualtrack/chat/attachment_qa.py`](backend/app/features/qualtrack/chat/attachment_qa.py)

Controlled query planning and evidence retrieval over attachment data. Pydantic models disallow arbitrary operations/extra fields in the restricted `Filter` and `Query`. `Plan` selects document, tracker or combined scope; `ColumnReview`/`HeaderReview` constrain inferred semantic column roles. `STOP_WORDS` and `VISUAL` support lexical retrieval and image-question detection.

| Function / helper | Responsibility |
| --- | --- |
| `review_attachment(chatbot, session, document_id)` | Loads authorized spreadsheet table metadata, asks model to classify batches of 48 header labels into roles/alternative terms, validates output and updates metadata only if the original columns/session still match. |
| `tokens(text)` | Lowercase word set excluding common stop words. |
| `run_query(db, query, table)` | Resolves allowed columns, compiles restricted rows/count/sum/avg/min/max SQL with grouping, filter, sort and bounded limit; validates measure types and identifiers, binds predicate values, emits source location and serialized result including `more`. |
| `run_query.canonical(value)` | Maps requested column name or original label to internal allowed column ID. |
| `run_query.column(name, numeric=False)` | Checks column membership and optional numeric type, returns quoted safe identifier. |
| `run_query.category_key(value)` | Local SQLite function to fold whitespace/case for grouped text categories while excluding blank groups. |
| `search(index, session, rows, text, documents, limit=6)` | Scores keyword overlap with source and filename; reads saved authorized document vectors, embeds up to 96 missing relevant chunks in batches of 24, uses threshold 0.43, fuses ranks and promotes at least one relevant chunk per selected document. Returns ranked rows and fallback warning. |
| `direct_answer(chatbot, message, sources=())` | Wraps deterministic result into `direct_answer` with attachment source list. |
| `explicit_frequency(chatbot, documents, tables, question)` | Detects exact most frequent/common/repeated column query, requires unique header match, calculates grouped counts over stored rows and produces top value/ties with source citation. |
| `explicit_frequency.normalized_label(label)` | Makes a normalized word string for exact column name comparison. |
| `prepare(chatbot, session, ids, question, raw_filters, history)` | Validates authorized catalog, retries header reviews, ranks top tables/images/columns, builds constrained model context, handles direct frequency and clarification, obtains `Plan`, executes up to three allowed table queries, retrieves relevant chunks, optionally selects image and obtains tracker analysis. Returns evidence, warnings, tracker result, image pointer or direct result. |
| `prepare.rank(items, description)` | Orders assets by overlap between question tokens and the supplied description. |
| `prepare.doc_name(row)` | Resolves document filename for an element/table/asset. |
| `prepare.relevance(column)` | Weights exact label token overlap more than alternative header review terms. |
| `prepare.entry(row, source, text, kind)` | Creates evidence dictionary with filename, source location, excerpt and evidence kind. |
| `answer(chatbot, question, prepared)` | Bounds evidence context and assigns A1/A2 references, includes optional compact tracker facts, calls local Qwen for evidence-grounded response or returns missing-evidence message, combines warnings and returns sources stripped of long excerpts. |

### 5.8 Shared vehicles and inspection assets

#### [`backend/app/shared/vehicles/positions.py`](backend/app/shared/vehicles/positions.py)

Shared models, file registry and position serialization. `VEHICLE_MODELS` maps public vehicle IDs to versions and exact GLB paths, `KNOWN_MODELS` adds known vehicle IDs, `SIDES` defines four static views. `DefectPosition` validates side and fractional coordinates. `CameraPose` stores position/target vectors. `SurfacePosition` validates kind `3d`, asset version, point, normal, camera and optional opening state of known doors. `InspectionPosition` is a union of the 2D and 3D types.

| Function / helper | Behavior |
| --- | --- |
| `vehicle_model_ids()` | Unions GLB mapping keys, known models, actual inspection image folders; sorted result. |
| `matching_vehicle_model(name)` | Searches model IDs using normalized name equality. |
| `matching_vehicle_model.key(value)` | Removes non-alphanumeric characters, folds case and removes leading `tata`. |
| `vehicle_model_path(model, version)` | Returns mapped GLB path if the expected file exists. |
| `latest_vehicle_model_version(model)` | Walks the mapping in reverse insertion order and returns newest available version. |
| `decode_surface_preview(encoded)` | Validates base64 length/data size and verifies a bounded single-frame PNG with Pillow, returning bytes or raising `ValueError`. |
| `vehicle_views(model)` | Validates model folder pattern, derives required side-image filenames, checks resolved paths and all four files. Returns side/path map or empty dict. |
| `render_marked_view(path, position)` | Opens PNG, applies image orientation, converts normalized coordinates to pixels, draws red/white circle/dot and returns PNG bytes. |
| `position_values(vehicle_model, position, preview=None)` | Handles clear/2D/3D position, checks matching asset availability, validates or creates marked PNG, returns fields for mark ORM row. Invalid position/preview produces HTTP 400. |

#### [`backend/app/shared/vehicles/routes.py`](backend/app/shared/vehicles/routes.py)

Shared `/api/inspections` asset router used by the QualTrack mark editor. It serves assets from explicit model/side lookups.

| Function | Behavior |
| --- | --- |
| `list_vehicles()` | Enumerates every vehicle ID, builds view URL map and latest available 3D asset metadata or null. |
| `model_url(vehicle_model, version)` | Builds a GLB fetch path. |
| `get_vehicle_model(vehicle_model, version)` | Resolves registered existing GLB, returns `FileResponse` as model/gltf-binary or 404. |
| `get_vehicle_view(vehicle_model, side)` | Resolves validated side PNG, returns `FileResponse` or 404. |

### 5.9 Runtime and vision

#### [`backend/app/runtime/model_runtime.py`](backend/app/runtime/model_runtime.py)

Supervises the local inference subprocesses and worker IPC. Global `gpu_slot` serializes GPU ownership, `operation_slot` serializes model operations across services, and `runtime_selection` protects warm-service selection. `vision_runtime` and `qualtrack_runtime` are module-owned `ServiceModelRuntime` objects.

| Function / method | Responsibility |
| --- | --- |
| `qualtrack_worker(connection, base_url)` | Lazy imports chat worker and starts its IPC loop. |
| `start_model_worker(connection, target, base_url)` | Waits for parent registration handshake before loading target worker, closes connection on exit. |
| `ServiceModelRuntime.__init__(service, label, target, prepare_operation=None)` | Initializes condition/IO lock, phase, selected/prepared flags, lease deadlines, temporary count, suspension count, process handles, thread and temporary preset state. |
| `ServiceModelRuntime.status()` | Returns service/phase/error, reports still loading until optional selected prepare operation completes. |
| `ServiceModelRuntime.select(selected, prepare=True)` | Sets warm-service flags and requests startup when selected; wakes supervisor and returns status. |
| `ServiceModelRuntime.expire_leases()` | Removes timed-out UUIDs using monotonic clock. Called under condition locking. |
| `ServiceModelRuntime.lease(token, open_session=False)` | Validates existing session or opens new one, extends deadline by 30 seconds, optionally starts runtime and returns service status. |
| `ServiceModelRuntime.check_lease(token)` | Rejects closed/expired/missing session with 409. |
| `ServiceModelRuntime.release_lease(token)` | Removes token, wakes supervisor. |
| `ServiceModelRuntime.request_start()` | Transitions stopped/failed to loading, clears error and creates daemon supervisor thread if absent. |
| `ServiceModelRuntime.wanted()` | Determines desired running state from closed/suspended/selected/temporary counters, while expiring leases. |
| `ServiceModelRuntime.check_start(deadline)` | Stops startup if no longer wanted or startup deadline exceeded. |
| `ServiceModelRuntime.start_stack()` | Acquires GPU lock, optionally creates Windows job, chooses configured vision external endpoint or local llama-server executable/model/preset, reserves loopback port, starts process and polls model readiness, spawns IPC worker and waits for `ready`. |
| `ServiceModelRuntime.stop_stack()` | Resets prepare state, closes job/connection, joins/terminates/kills worker and llama-server as needed, cleans preset temp directory and releases GPU lock. |
| `ServiceModelRuntime.supervise()` | Thread loop deciding start/prepare/stop/wait based on desired state, subprocess health and active operations; handles grace period, updates phase/error and signals waiters. |
| `ServiceModelRuntime.call(operation, *args, lease=None, **kwargs)` | Acquires cross-service operation lock, validates lease, suspends other model stack, invokes temporary `_call`, resumes other stack in `finally`. |
| `ServiceModelRuntime._call(operation, *args, temporary=False, lease=None, preparing=False, **kwargs)` | Keeps temporary stack alive, waits for ready/fail, serializes IPC access, checks permission/lease/phase, sends operation tuple, waits with timeouts, handles broken connection and translates worker result statuses. Ensures temporary/active counters restored. |
| `ServiceModelRuntime.close()` | Marks runtime closed, notifies supervisor and joins its thread to clean up. |
| `select_service()` | With selection lock, checks feature enablement, deselects vision, selects QualTrack. Currently available helper; chat uses `open_chat_session`. |
| `open_chat_session(token)` | Atomically deselects vision, selects QualTrack and opens a lease. The selected service stays warm independently of individual chat leases. |

#### [`backend/app/runtime/windows_process_job.py`](backend/app/runtime/windows_process_job.py)

Windows process-group cleanup through ctypes. `BasicLimits` and `ExtendedLimits` mirror Win32 Job Object structures. `WindowsProcessJob.__init__()` configures kernel32 API signatures, creates Job Object and sets `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`. `WindowsProcessJob.add(pid)` opens a process handle with assignment rights, assigns it to the job and closes the temporary handle. `WindowsProcessJob.close()` closes the job handle, triggering cleanup of all assigned processes. Used only on Windows by the runtime.

#### [`backend/app/runtime/vision_worker.py`](backend/app/runtime/vision_worker.py)

`worker_main(connection, base_url)` sends ready, accepts only `ask_image` IPC operation, calls the shared image QA module and reports `ok` or controlled error. It exits on connection EOF. Started by `vision_runtime`.

#### [`backend/app/shared/vision/client.py`](backend/app/shared/vision/client.py)

`image_data_url(image, media_type)` base64-encodes image bytes in a MIME data URL for multimodal completion. `create_completion(base_url, payload, timeout=...)` posts JSON to the local OpenAI-compatible `/chat/completions` endpoint with Requests. Used by `question_answering.ask_image`.

#### [`backend/app/shared/vision/question_answering.py`](backend/app/shared/vision/question_answering.py)

`ask_image(base_url, image, media_type, question, history, model_name=None)` supplies image-question instructions and multimodal user content, selects explicit model or `QA_LLM_MODEL` (`vlm2` default), calls the vision endpoint at temperature 0.1 with 800 output tokens and `QA_LLM_TIMEOUT` fallback 180 seconds, checks HTTP status and returns nonempty text. Called by vision worker for authorized document-image previews.

#### [`backend/app/shared/vision/models.py`](backend/app/shared/vision/models.py)

Local vision model preset inspection. `CHECKPOINTS` lists known Qwen3-VL weight/projector filenames and aliases.

| Function | Behavior |
| --- | --- |
| `default_vision_model()` | Reads `QA_LLM_MODEL` or returns `vlm2`. |
| `inspect_preset(preset)` | Parses INI without interpolation, resolves model/mmproj entries and aliases, chooses template options, scans known checkpoint pairs in relevant preset directories and returns existing labels plus available additions. |
| `available_vision_models()` | Uses `MODEL_PRESET` to report available aliases and display labels; limits to configured default for the external Defecto-compatible setting, ensures default exists. |
| `managed_vision_preset(preset, output_directory)` | Returns original INI when no additions, otherwise appends discovered checkpoint sections into `vision-models.ini` in supplied directory and returns its path. Used by runtime before launching vision server. |

#### [`backend/app/shared/vision/ocr.py`](backend/app/shared/vision/ocr.py)

Local image OCR preprocessing and reader caching. `OCRLine` is a named tuple of text, confidence and bounding box. Local model paths and exact expected checkpoint filenames are specified at module level. An internal lock protects lazy initialized PaddleOCR and EasyOCR readers.

| Function | Behavior |
| --- | --- |
| `requests_image_text(query)` | Detects OCR/transcription/text-label/serial-number intent using a compiled request pattern. |
| `paddle_models_available()` | Checks detection and recognition checkpoint directories for all expected model files. |
| `easyocr_models_available()` | Checks expected EasyOCR weight files. |
| `available_ocr_models()` | Reports installed OCR libraries only when matching local weight files exist. |
| `read_image_text(source, engine="paddleocr")` | Opens image, limits pixels to 24 million, applies orientation/RGB→BGR, initializes selected CPU reader from local checkpoints, performs OCR while holding reader lock and returns text/confidence/box tuples. Missing engine files/unsupported engine cause errors. |
| `format_ocr_lines(lines)` | Joins text lines and appends `[uncertain]` for confidence below 0.75. Used in scanned attachment extraction. |

### 5.10 Python package markers

The following `__init__.py` files make folders importable Python packages or contain only a package description. They define no application functions. Package initialization enables the module paths used in imports and Uvicorn.

- `backend/app/__init__.py`
- `backend/app/core/__init__.py`
- `backend/app/database/__init__.py`
- `backend/app/features/__init__.py`
- `backend/app/features/qualtrack/__init__.py`
- `backend/app/features/qualtrack/intake/__init__.py`
- `backend/app/features/qualtrack/chat/__init__.py`
- `backend/app/features/qualtrack/one_pager/__init__.py`
- `backend/app/runtime/__init__.py`
- `backend/app/shared/__init__.py`
- `backend/app/shared/vehicles/__init__.py`
- `backend/app/shared/vision/__init__.py`

## 6. Frontend file and function reference

The frontend uses functional React components with local state and hooks. Data flows down through props (`config`, `filters`, `task`, `item`, `draft`) and user events flow back up through callback props (`onApply`, `onSaved`, `onResolved`, `onSelect`, `onChange`). Components use AbortController when requests depend on screen/path state, versioned payloads for mutations, and loading/busy/error state to prevent conflicting local submissions. Reusable functions below have separate meanings from inline rendering/event callbacks, whose source locations and context are included in the inventory.

### 6.1 Entry point, API client and navigation

#### [`frontend/src/main.jsx`](frontend/src/main.jsx)

Browser bootstrap. Imports React, ReactDOM, root `Qualtrack` component and shared CSS. Replaces the root URL with `/qualtrack` while preserving query/hash, then creates a React root under `#root` in `index.html` and renders `<Qualtrack />` in StrictMode.

#### [`frontend/src/features/qualtrack/Qualtrack.jsx`](frontend/src/features/qualtrack/Qualtrack.jsx)

`Qualtrack()` is the persistent top-level screen controller. It uses `useQualtrackNavigation()` to determine Quality, shop, Insights, home or one-pager route. It requests configuration once using an abortable effect, sets document title according to screen, handles unknown/disabled shops, constructs Quality navigation, renders the appropriate screen and keeps `QualtrackChat` mounted for the enabled feature. The home page shows Quality, six shop links and `QualtrackInsightsPreview`; the chat is inline there and floating elsewhere. `Insights` and `OnePager` are React `lazy` imports inside Suspense boundaries. The chat receives `{shop}` for direct shop pages, `insightFilters` for Insights and an empty scope for other views. Invalid insight dates disable asking.

#### [`frontend/src/features/qualtrack/api.js`](frontend/src/features/qualtrack/api.js)

`qualtrackRequest(path, {method="GET", body, signal}={})` prefixes `/api/qualtrack`, forwards optional AbortSignal, sends FormData without overriding browser multipart headers or JSON with `Content-Type: application/json`, returns null for 204 and parsed JSON on success. Handles malformed JSON, API validation-error arrays and unavailable complaint import routes, throws `Error` with server detail or fallback HTTP message. This is the common JSON API helper; `QualtrackTasks.jsx` re-exports it for existing callers. Binary assets, downloads and the shared vehicle catalog use direct URLs/fetch.

#### [`frontend/src/features/qualtrack/navigation.js`](frontend/src/features/qualtrack/navigation.js)

Custom browser history navigation. `ROOT`, `QUALITY`, `SHOP_PATH` define route prefixes. The root component calls this hook instead of using an external router.

| Function | Behavior |
| --- | --- |
| `isQualtrackPath(pathname)` | Returns true for `/qualtrack` and descendants. |
| `onePagerPath(id, shop)` | Builds complaint one-pager URL with optional direct shop prefix. |
| `readLocation()` | Reads pathname and query string. |
| `routeFor(location)` | Parses URL and optional trailing slash, identifies one-pager ID, direct shop, quality/legacy task queue, or insights flags and shop value. |
| `canLeave()` | Dispatches cancelable `qualtrack:before-navigate` event and returns whether navigation may continue. |
| `useQualtrackNavigation()` | Tracks browser location and history index using state/ref. Installs `popstate` listener and returns parsed route fields plus click handler. |
| `useQualtrackNavigation.pop(event)` | Handles Back/Forward, uses history index to undo a disallowed traversal, updates current URL and route state. |
| `useQualtrackNavigation.navigate(event)` | Intercepts ordinary same-origin QualTrack anchor clicks only; allows modified/new-tab/download/hash links their usual behavior, checks leave guard, pushes state and scrolls top. |

| Browser route | Screen |
| --- | --- |
| `/` | Replaced with `/qualtrack` by main entry. |
| `/qualtrack` | Home, Quality, shops, Insights preview, inline chat. |
| `/qualtrack/quality` | Intake, manual creation, import review, complaint cards. |
| `/qualtrack/quality/{shop}` | Quality navigation and assigned/outgoing shop queue. |
| `/qualtrack/shops/{shop}` | Direct assigned-only shop queue, shop-scoped chat. |
| `/qualtrack/insights` | Dashboard with report navigation, charts and drill-down. |
| `/qualtrack/complaints/{id}/one-pager` | General complaint draft. |
| `/qualtrack/shops/{shop}/complaints/{id}/one-pager` | Shop-specific back route and assignment match in editor. |
| `/qualtrack/tasks?shop={shop}` | Legacy URL mapped to Quality shop view. |

#### [`frontend/src/features/qualtrack/hooks/useQualtrackData.js`](frontend/src/features/qualtrack/hooks/useQualtrackData.js)

`useQualtrackData(path)` uses an effect to fetch a given relative path, creates an abort controller, stores `{path, data}` or `{path, error}`, aborts old requests on cleanup and returns result only if it belongs to the current path. Falsy path disables fetching and yields null. Used by Insights, complaint drill-down, preview and related data displays.

#### [`frontend/src/features/qualtrack/dates.js`](frontend/src/features/qualtrack/dates.js)

Central date presentation, imported by intake, tasks, filters, history, one-pager, chat and insights. Canonical API date filters remain ISO values while display dates can be formatted.

| Function | Behavior |
| --- | --- |
| `dateLabel(year, month, day, fallback)` | Creates UTC date, round-trips components to validate actual calendar date, returns `DD-MMM-YYYY` uppercase or original fallback. |
| `formatDate(value)` | Supports ISO date/datetime text or day-first numeric/named-month strings with optional two-digit years; leaves other values unchanged. |
| `formatDateTime(value)` | Parses timestamp, formats local date/time using date label; falls back to date formatting on invalid parsing. |
| `formatDateField(label, value)` | Applies `formatDate` only to labels containing `date` or exactly `DOS`. |

### 6.2 Intake and complaint register

#### [`frontend/src/features/qualtrack/intake/QualityIntake.jsx`](frontend/src/features/qualtrack/intake/QualityIntake.jsx)

Quality intake page and reusable complaint cards, also consumed by insights/chat. Holds selected panel (manual entry, upload, import records), applied filters, offset, revision, current fetch/error, selected file, upload flags, new issue and notice. A `query/revision` key ensures a response only belongs to the current list. It mounts `ManualIssueForm`, `QualityImportRecords`, `QualtrackFilters` and `ComplaintCard` as needed.

| Function | Behavior |
| --- | --- |
| `ComplaintCard({item, config, showShop})` | Maps complaint result into generic `IssueCard` (model, ID, status, priority, VOC and VIN summary), renders `ComplaintDetails` within its dialog. |
| `ComplaintDetails({item, config, showWorkbook, shopScope})` | Renders complaint facts, assigned shop/task link, `IssueVehiclePosition`, `VehicleHistory`, original Excel field disclosure/workbook link and shop-appropriate one-pager path. |
| `QualityIntake({config, children})` | Main intake controller, fetches paginated filtered complaints and renders filter/export/pagination, panel controls and status. `children` provides shop navigation. |
| `QualityIntake.togglePanel(next)` | Toggles one selected intake panel or collapses current panel. |
| `QualityIntake.issueCreated(issue)` | Closes manual entry, places new issue above current list, displays notice, resets page and increments revision. |
| `QualityIntake.upload(event)` | Validates selected file and busy state, posts FormData, formats all import counts, resets form/offset, increments revision even after a failed import to update run history, maintains error/busy state. |

#### [`frontend/src/features/qualtrack/intake/ManualIssueForm.jsx`](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx)

`today()` returns local calendar date in ISO input format by adjusting timezone offset. `ManualIssueForm({config,onCreated,onCancel})` renders controls with selected-shop model suggestions, escalation date, reason/priority, description and optional numeric fields. It uses `requestId` and `submitting` refs for retry identity and immediate double-submit protection. `submit(event)` reads FormData, trims text, converts optional numbers or null, obtains stable request UUID, posts `/complaints`, passes returned issue to `onCreated`, and reports errors while restoring busy state. The parent owns whether the form remains visible.

#### [`frontend/src/features/qualtrack/intake/QualityImportRecords.jsx`](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx)

Import audit and possible-duplicate review UI. Fetches run list and review groups, shows original workbook downloads and outcomes, supports review pagination and completion messages. A selected candidate carries its fingerprint so an outdated review cannot overwrite newer data.

| Function | Behavior |
| --- | --- |
| `Fields({fields})` | Renders original source field name/value list, applying date-field display formatting. |
| `ReviewItem({item, onResolved})` | Displays incoming row/source, matching candidates/fields, selected action and error/busy state. |
| `ReviewItem.submit(event)` | Builds update or keep-separate decision, includes target ID/fingerprint for update, calls review endpoint and notifies parent with accepted complaint message. |
| `QualityImportRecords({revision,onResolved})` | Loads import/review data keyed by current revision/offset, displays history and mapped review items, manages paging and refresh. |
| `QualityImportRecords.resolved(message)` | Refreshes/repositions review state and forwards decision notification to `QualityIntake`. |

### 6.3 Issue cards, filters and task queues

#### [`frontend/src/features/qualtrack/components/QualtrackFilters.jsx`](frontend/src/features/qualtrack/components/QualtrackFilters.jsx)

Shared filter toolbar for Quality and shop queue. `textFields` defines search inputs. Priority selects include `other`; optional view selects allow assignment/outgoing filtering; optional export link is supplied by the parent.

| Function | Behavior |
| --- | --- |
| `FilterSelect({name,label,all,options,draft,update})` | Generic labeled select with blank/all choice and options from configuration; connects change to shared update. |
| `QualtrackFilters({config,showShop,views,applied,onApply,onRefresh,exportHref})` | Holds draft and disclosure state, displays applied-filter count and date validation. Renders refresh and optional export links. |
| `QualtrackFilters.update(name,value)` | Updates draft key using immutable state. |
| `QualtrackFilters.apply(event)` | Prevents native submit, validates date order, trims values, drops blank ones and calls parent `onApply`. |
| `QualtrackFilters.clear()` | Clears draft and parent applied query. |

#### [`frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx`](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx)

Generic visual component shared by complaint intake and task queues. `IssueCard` displays model/title, ID, shop/status, clamped issue text, VIN summary and priority/reason badge. Clicking View issue sets local open state and mounts `IssueDialog` with detailed children. `IssueDialog` creates a native modal dialog, opens it in effect and provides a header/close controls with accessible IDs and labels. Nested `IssueDialog.close()` calls dialog.close then parent's `onClose`. The `onCancel` handler checks event target to avoid intercepting unrelated nested dialog cancellation.

#### [`frontend/src/features/qualtrack/components/IssuePreview.jsx`](frontend/src/features/qualtrack/components/IssuePreview.jsx)

`IssuePreview({text})` is a small reusable long-text preview with expanded state. It considers text over 100 characters or containing newlines expandable, applies a clamping class and toggles Show more/Show less through the button's callback. Current cards use their own clamped preview; this module remains available for standalone use.

#### [`frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx`](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

Shop queue and task cards. Imports/re-exports `qualtrackRequest` for compatibility with other component imports. `taskViews` describes assigned/outgoing options. Uses `IssueCard`, `VehicleHistory`, `ShopWork`, shared filters and mark editor.

| Function | Behavior |
| --- | --- |
| `Options({values})` | Converts config key/label dictionary to `<option>` elements. |
| `TaskCard({task,config,editable,onSaved,assignedOnly})` | Adapts task into generic issue card, derives one-pager URL using direct shop when assigned-only, displays context/priority/status/VIN summary, includes `TaskDetails`. |
| `TaskDetails({task,config,editable,onSaved,onePagerHref})` | Renders task/complaint details, mark editor, vehicle history, work editor, notes, current status form and history disclosure. Owns local status/history and busy/error states. |
| `TaskDetails.save(event)` | Sends PATCH with current selected status and received `task.version`; calls parent `onSaved` on success. Busy/error state handles concurrent interactions. |
| `TaskDetails.toggleHistory()` | Closes already loaded history or fetches `/tasks/{id}/history` and shows events with formatted dates and shop/status transitions. |
| `ShopQueue({shop,config,assignedOnly=false})` | Fetches filtered tasks with `shop`, uses query/revision keyed result, displays loading/error/empty state, mounts keyed task cards using ID/version (forces fresh editor when version changes). Hides outgoing view selection when direct shop page. |
| `ShopQueue.showSaved(id)` | Displays saved status notice and reloads queue using revision state. |

### 6.4 Vehicle history, shop work and report forms

#### [`frontend/src/features/qualtrack/components/VehicleHistory.jsx`](frontend/src/features/qualtrack/components/VehicleHistory.jsx)

`VehicleHistory({complaintId,vin,summary,config})` renders VIN and summary counts, with lazy opening of a native `IssueDialog` containing the full accepted vehicle timeline. When the full view is opened, `Timeline({complaintId,config})` requests `/complaints/{id}/vehicle-history` and shows ordered occurrences, recurrence labels, possible-duplicate info, current issue marker, investigation milestone/action text, task status events, previous shop work and pending import reviews. It reuses `ShopWorkHistory` with the relevant complaint ID. Status, shop and dates are rendered from config and the shared date helpers.

#### [`frontend/src/features/qualtrack/components/ShopWorkHistory.jsx`](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx)

`photoURL(complaintId, photoId)` generates the complaint-scoped one-pager evidence URL. `stageLabel(stage)` converts `before`/`after` to labels and other to work evidence. `ShopWorkHistory({complaintId,records,config})` renders each recorded work update, time, shop, task/author, previous and current field values, evidence images/captions/stage and current inclusion. Used by `ShopWork`, `VehicleHistory` and `QualtrackOnePager`.

#### [`frontend/src/features/qualtrack/components/ShopWork.jsx`](frontend/src/features/qualtrack/components/ShopWork.jsx)

The editor writes back to shared investigation fields and report-selected plant-action photographs. It tracks draft, changes, author, upload list, selected historic photo IDs, pending state, notice/error, reload revision, retry UUID and browser object URLs. Derived `selectedCount`, `changes`, `selectionChanged`, `dirty`, `canEdit` ensure save controls correspond to real edits and the current shop.

| Function | Behavior |
| --- | --- |
| `Editor({task,config,editable})` | Loads `.../one-pager/shop-work`, renders editable work fields/evidence only for matching assigned shop, tracks state and displays work history. |
| `Editor.load(data)` | Replaces server draft, clears field edits, sets selected historic photo IDs from included history and clears retry identifier. |
| `Editor.clearUploads()` | Revokes all generated object URLs, clears ref set and upload list. |
| `Editor.changed()` | Resets prior request ID and notice when a user changes the pending submission. |
| `Editor.addFiles(event)` | Reads selected files, enforces eight-photo/10 MiB limits, creates object preview URLs, initializes captions/stage and auto-selects as many within remaining report slots. |
| `Editor.updatePhoto(url,patch)` | Updates metadata/inclusion for a pending photo and marks submission changed. |
| `Editor.removePhoto(url)` | Revokes preview object URL, removes pending item and marks submission changed. |
| `Editor.save(event)` | Checks busy/dirty/photo cap, creates stable request UUID, writes FormData (`payload` JSON and repeated `files`), POSTs work update, clears uploads/reloads draft and shows success or errors. |
| `Editor.reload()` | Prompts before discarding unsaved work, cleans previews, clears current draft/errors, increments revision to refetch. |
| `ShopWork({task,config,editable})` | Disclosure for shop work. Mounts editor only after first opening, keeps it mounted while hidden, omits panel for tasks without complaint IDs. |

The cleanup effect releases all object URLs when the editor unmounts, even when a save fails. Existing photos are included by toggling IDs, and every new upload has a separate description and stage property. Backend enforces the same selected-photo total and actual image validity.

#### [`frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx`](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx)

Main report editor. Reads dynamic layout from backend, keeps field edits local until Save draft, uses the current draft version, supports photo uploads/removal and downloads, and displays previous shop work. A route containing a shop is checked against server `shop_id`.

| Function | Behavior |
| --- | --- |
| `PhotoPanel({category,title,draft,path,busy,onUpload,onRemove})` | Filters category photos, displays count and file input capped at limit, displays preview links/stage/captions and remove button appropriate for ordinary or work-linked photos. |
| `QualtrackOnePager({id,shop})` | Fetches one-pager, derives dirty and wrong-shop states, renders sections/fields, save toolbar, photo panels and history. Sets unload/navigation guards while dirty or busy. |
| `QualtrackOnePager.beforeUnload(event)` | Browser-native warning for leaving with unsaved/busy draft. |
| `QualtrackOnePager.beforeNavigate(event)` | Intercepts custom navigation event, uses confirmation and cancels if user declines. |
| `QualtrackOnePager.run(label,operation)` | Shared async wrapper that sets busy label, clears errors/notices, awaits operation, handles errors and restores busy. |
| `QualtrackOnePager.save(event)` | Merges local field edits into prior override map, removes override when value equals default, PUTs version/overrides, stores fresh server data, clears edits. |
| `QualtrackOnePager.upload(category,file)` | Posts a multipart image, appends returned photo metadata into draft state on success. |
| `QualtrackOnePager.remove(photoId)` | DELETEs photo with draft version, removes it from included photo list, adjusts local draft version when linked work photo is excluded and updates work-history inclusion metadata. |
| Field `onChange` callback | Writes the edited field value by key using a state-updater function. Each input uses its server-supplied limit and multiline flag. |

#### [`frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx`](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx)

The complaint-level bridge between reusable inspection UI and persisted mark API. It holds both `saved` server state and editable `draft`; a different object reference indicates a pending change. Keeps model selector locked to complaint model in `InspectionPosition`.

| Function | Behavior |
| --- | --- |
| `IssueVehiclePosition({complaintId,vehicleName})` | Initializes loads, finds current asset, renders mark viewer or unavailable message, supplies Save/Discard when draft differs. |
| `IssueVehiclePosition.load()` | Effect-scoped async function parallel-fetches vehicle asset catalog and saved complaint mark, applies both as initial saved/draft state and respects aborted signal. |
| `IssueVehiclePosition.change(model,position,preview)` | Builds unsaved mark state, including GLB URL for 3D geometry, and clears notices/errors. |
| `IssueVehiclePosition.save()` | PUTs saved version plus draft geometry/preview, replaces saved and draft with response, shows status/error. |

### 6.5 Reusable inspection UI (2D and 3D)

#### [`frontend/src/features/inspections/InspectionPosition.jsx`](frontend/src/features/inspections/InspectionPosition.jsx)

Reusable position chooser and 2D marking. Exported `SurfaceDialog` is a lazy import of the heavier Three.js viewer. `SIDES` selects front/back/left/right. The UI may be locked to an existing model, read saved model version, show preview, select a vehicle or clear a mark.

| Function | Behavior |
| --- | --- |
| `sideLabel(side)` | Capitalizes side name for controls. |
| `withinImage(value)` | Clamps normalized image coordinate to [0,1]. |
| `MarkDefectDialog({vehicle,position,onUse,onCancel,onModelView})` | Native 2D side-view modal with selected side, provisional marker, loading/error status, keyboard/pointer input, use/clear/cancel and switch-to-3D controls. |
| `MarkDefectDialog.selectSide(nextSide)` | Changes active side when different, resets loading state. |
| `MarkDefectDialog.place(event)` | Places marker using pointer relative to image bounding rect; keyboard click initializes center mark if absent. |
| `MarkDefectDialog.move(event)` | Arrow keys move marker by 1%, or 5% with Shift; clamps coordinates, prevents scroll on handled keys. |
| `InspectionPosition(props)` | Selects current vehicle and saved/available GLB version, chooses whether to show thumbnail, opens 2D or 3D view, displays mark/clear actions. Acts as reusable renderer receiving storage callbacks from parent. |
| `InspectionPosition.accept(mark,png)` | Calls `onChange(model,mark,png)` and closes active view. |

#### [`frontend/src/features/inspections/InspectionSurfaceDialog.jsx`](frontend/src/features/inspections/InspectionSurfaceDialog.jsx)

Three.js scene and surface marking. Imports scene/camera/material/geometries, GLTFLoader and OrbitControls. `DOOR_IDS`, door animation duration and camera presets recognize relevant model metadata. The viewer holds refs to canvas host, dialog, runtime object and pointer gesture plus readiness/error/marking state. It can render read-only interactive views, read-only thumbnails or editable mark dialogs.

| Function / method | Responsibility |
| --- | --- |
| `doorId(object)` | Maps door metadata/name to supported stable door ID. |
| `disposeVehicle(vehicle)` | Traverses meshes, disposes geometry/material/textures to release GPU resources. |
| `createMarker(radius)` | Creates visible multi-part marker mesh/group for selected defect point. |
| `InspectionSurfaceDialog({model,position,onUse,onCancel,readOnly,thumbnail})` | Initializes dialog/viewer, loads model, restores saved camera/doors/mark when available, renders controls and captures confirm state. Cleans up WebGL renderer, controls, ResizeObserver, animation frames and assets on effect cleanup. |
| `render()` | Effect-scoped scene rendering through current renderer and camera. |
| `resize()` | Updates camera aspect/projection and renderer display dimensions to host size, renders. |
| `updateMarker()` | Transforms stored local mark point into world coordinates relative to vehicle or door, offsets along surface normal, aligns quaternion. Follows moving doors. |
| `showMarker(value)` | Sets current marker position/visibility, updates and renders. |
| `setDoorOpening(door,opening)` | Restores closed quaternion then rotates by opening fraction times configured hinge angle. |
| `animateDoors(now)` | Smooth-step interpolation of active door motions, updates marker and renderer, schedules frames while motion remains. |
| `pickSurface(event)` | Converts pointer to normalized device coordinates, raycasts vehicle meshes, finds hit face and checks ancestor doors for attachment anchor. |
| `loadModel()` | Creates antialiased renderer/lights, loads GLB, bounds model and checks radius, discovers hinge metadata, initializes controls/marker/resize observer and viewer methods, restores view or preset, reports readiness/errors. |
| `viewer.current.preset(direction)` | Places camera around model bounding center at scaled distance, targets center, updates/render. |
| `viewer.current.hit(event)` | Uses raycast hit, derives face normal and flips toward clicked side if needed, transforms door normal into door space, records local point, model version and optional door ID. |
| `viewer.current.toggleDoor(event)` | Finds clicked door, toggles target between closed/open and starts animation. |
| `viewer.current.capture(value)` | Saves camera pose, temporarily rescales render to at most 768 pixels on longest side, captures PNG base64 and door opening fractions, restores renderer dimensions and returns `{position,png}`. |
| `close()` | Closes native dialog and calls cancel callback. |
| `setMode(nextMarking)` | Resets pointer gesture, enables/disables orbit controls depending on mark mode, sets mode state. |
| `startGesture(event)` | Records eligible primary mark gesture (right click or left mark mode) or door toggle gesture, including pointer ID/button/coordinates. |
| `cancelGestureOnDrag(event)` | Clears gesture if pointer moves over eight pixels, separating orbit drag from marking/toggling. |
| `finishGesture(event)` | Verifies matching pointer gesture. Toggles door for non-mark gesture or picks hit and updates marker state. |
| `confirm()` | Captures current marked view, reports error if capture fails, closes dialog and calls `onUse` with geometry and PNG. |

### 6.6 Insights and visualization components

#### [`frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx`](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx)

`recentMonths(rows,today)` filters undated rows, maps counts, builds up to six completed calendar months ending before the current month and fills absent counts with zero after the first known month. `monthComparison(latest,previous)` formats difference between two month counts. `QualtrackInsightsPreview({enabled})` uses `useQualtrackData('/insights')`, draws small accessible bars, displays latest count and comparison, and links to dashboard with loading/empty/error states.

#### [`frontend/src/features/qualtrack/insights/QualtrackInsights.jsx`](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx)

Main dashboard, receives shared filter state from `Qualtrack`. Loads filtered `/insights`, unfiltered full report for available dimension choices and filtered report for charts. Shares current filters with the chat through parent props. It renders workload summary, top aggregates, escalation overview, historical trends, advanced charts and a selected drill-down.

| Function | Behavior |
| --- | --- |
| `reportIndex(data,report)` | Builds report navigation tree from available basic/advanced data and actual aggregate groups, marking filters/overview as non-disclosure anchors. |
| `Choices({options})` | Produces select option elements from label mapping. |
| `BarChart({title,rows,onSelect,color,showTitle})` | Builds simple proportional count bars with accessible buttons, invokes supplied selection label/filter on click. |
| `ShopChart({rows,shops,priorities,onSelect,showTitle})` | Groups shop counts by priority, builds stacked segments and legend, attaches shop/priority drill-down filters. |
| `Drilldown({config,filters,selection,anchor,onClose})` | Merges base filters with selected chart filters and offset, loads complaint page, renders `ComplaintCard` grid and page controls, exposes focusable section and close. |
| `QualtrackInsights({config,filters,setFilters})` | Controls chart/data requests, financial-year selector, global filters, active chart selection and loading/error states. |
| `QualtrackInsights.change(event)` | Writes or removes one named filter and clears drill-down. |
| `QualtrackInsights.select(label,filter)` | Memoized callback setting chart-selection state; effect focuses the new list using ref. |
| `QualtrackInsights.changeYear(event)` | Sets Apr 1–Mar 31 boundaries for chosen ending FY or removes date bounds for all years, clears selection. |
| `QualtrackInsights.reset()` | Clears all applied filters and selected drill-down. |

#### [`frontend/src/features/qualtrack/insights/InsightDisclosure.jsx`](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx)

Collapsible report navigation. A React context holds expanded states. Report index and sections share stable encoded anchor IDs, active location and ancestor expansion paths.

| Function | Behavior |
| --- | --- |
| `insightAnchorId(sectionId)` | Encodes section ID into an `insight-` DOM anchor. |
| `anchorHref(sectionId)` | Produces encoded hash href for that anchor. |
| `findIndexEntry(entries,hash,ancestors=[])` | Recursively searches navigation tree; returns entry and disclosure ancestor path for matching hash. |
| `IndexLinks({entries,active,onNavigate,branches,setBranches,ancestors})` | Recursively renders links and branch expansion buttons, tracks active item, handles plain clicks and unfolds children. |
| `InsightIndex({entries,active,onNavigate})` | Responsive report index with mobile disclosure and branch states, delegates recursive tree to IndexLinks. |
| `InsightSections({children,index})` | Context/provider and dashboard layout, tracks expanded/active/destination and handled hash. Listens for hash changes and focuses/scrolls matching target with reduced-motion support. |
| `InsightSections.navigateTo(entry,path)` | Memoized callback expands ancestor sections, sets active/destination, updates hash using replaceState. |
| `InsightSections.followHash()` | Effect-local hash handler resolves matching index entry and invokes `navigateTo` if not already handled. |
| `InsightDisclosure({sectionId,title,description,defaultOpen,nested,children})` | Context-controlled disclosure with accessible heading and expanded state, mounts section content only while open. |

#### [`frontend/src/features/qualtrack/insights/EscalationCharts.jsx`](frontend/src/features/qualtrack/insights/EscalationCharts.jsx)

Shared ECharts setup and escalation reports. Registers only required chart/component/render modules. Units are complaint occurrence counts. Charts support zoom, line/bar/pie series, optional waterfall layout and drill-down callback per data point. `Chart` mounts the chart instance in an effect, resizes with ResizeObserver, disposes on cleanup, changes options with current props and installs/removes click handler.

| Function / callback | Behavior |
| --- | --- |
| `barLabels(item,series,chart)` | Computes labels for bar values, distinguishes stacked versus independent bars, controls visibility/layout so small segments remain legible. |
| `barLabels.formatter` | Formats positive bar counts; empty label for zero/missing values. |
| `categoryLabel(key)` | Maps normalized known categories to friendly display names, title-cases others. |
| `fyLabel(year)` | Formats ending financial year label. |
| `monthLabel(month)` | Formats YYYY-MM as month/year using UTC date. |
| `batchLabel(batch)` | Produces month/year, plain year or unknown production batch display. |
| `Chart(props)` | Reusable chart panel and source-value table from categories and series, handles empty data, axis/legend/tooltips/zoom, click drilldowns, accessibility and responsive sizing. |
| `Chart` waterfall tooltip `formatter` | Reports additional failure-mode value for second stacked series at selected month. |
| `Chart` waterfall axis `formatter` | Inserts line break into month label for compact axis. |
| `Chart.click({seriesIndex,dataIndex})` | Retrieves matching series-specific drilldown and calls `onSelect(label,filter)`. |
| `averageSeries(averages,months)` | Generates dashed constant historical FY-average lines for years with covered months, includes coverage label. |
| `monthlySeries(name,counts,months,filter,type)` | Generates monthly chart series with point-specific month filter callback and base filter. |
| `monthlySeries.drilldown(index)` | Returns label and filters for non-null monthly data point. |
| `quarterRange(year,quarter,cutoff)` | Produces start/end ISO dates for April-based financial quarter and bounds end to cutoff. |
| `EscalationOverview({report,onSelect})` | Compact chart for latest six selected report months. |
| `EscalationCharts({report,filters,onSelect})` | Memoized grouped dashboard sections for monthly totals/baselines, model trends, fiscal comparison, batch and aggregate trends. Quarter drilldown uses quarterRange; batch drilldown uses production_batch. |

`Chart` also produces a `View chart data` disclosure whose values use the same drilldown logic as plotted points. It passes `drilldown` functions separately from ECharts series configuration.

#### [`frontend/src/features/qualtrack/insights/AdvancedCharts.jsx`](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx)

Memoized advanced analysis view consuming `report.advanced`. Chart selection filters use advanced metric/bucket/period from backend to associate unique mode and classification counts with actual complaint rows. Category label mappings match ASD and RAYBG status colors/terms.

| Function / callback | Behavior |
| --- | --- |
| `selection(metric,bucket,period,label)` | Packs label and `p2_metric`, `p2_bucket`, `p2_period` filter. |
| `trendSeries(metric,rows,key,name,color,type,stack)` | Converts monthly category rows into chart data, builds per-index drilldown for non-null counts. |
| `RaybgTable({rows,vehicle,onSelect})` | Computes total and software/non-software RAYBG matrix, shows unknown-status/software reconciliation and clickable metric counts. |
| `RaybgTable.knownTotal(row)` | Sums recorded R/A/Y/B/G categories, treating absent counts as zero. |
| `RaybgTable.countLink(count,bucket,software,label)` | Returns zero text or button selecting precise RAYBG bucket/status scope. |
| `FailureWaterfall({report,onSelect})` | Builds prior-FY and month labels, transparent baseline and additional count stack, cumulative data table, missing-undated note. Uses positive introductions as chart drilldowns. |
| `FailureWaterfall` formatter/drilldown | Labels positive introduction counts and produces `failure_waterfall/introduced/<period>` filter. |
| `FailureModeList({rows,onSelect})` | Pages unique mode register 20 at a time, displays vehicle, aggregate, classifications and selectable occurrence count. |
| `AdvancedCharts({report,vehicle,onSelect})` | Builds failure-mode coverage, RAYBG matrix, waterfall, new/known trend, ASD pie, failure register, MCE and warranty sections. Pie and monthly series attach precise selection filters. |

### 6.7 Chat panel and spreadsheet exports

#### [`frontend/src/features/qualtrack/chat/QualtrackChat.jsx`](frontend/src/features/qualtrack/chat/QualtrackChat.jsx)

Root chat panel and response components. Constants define maximum files, accepted attachment types and example questions. The complaint preview has a local page size of ten. The component tracks open/fullscreen, session UUID, drafts by shop/all scope, turns by scope, pending request, selected issue, error/busy, attachment status and upload cancellation. It keeps chat mounted across route changes. `useChatSession(session)` is called on mount, so the selected text model can warm before the user sends their first question. Attachment IDs and sorted attachment key distinguish conversation context when attached-file selection changes.

| Function | Behavior |
| --- | --- |
| `Scope({filters,config})` | Displays friendly applied query scope and labels. |
| `ComplaintBreakdown({analysis})` | Displays side-by-side model, aggregate and month breakdown counts from backend analysis. Issue and comparison metrics are rendered by `Answer`. |
| `ComplaintPreview({complaints})` | Memoizes six-column `chatComplaintRows`, shows matching record preview and pagination controls. |
| `Answer({result,question,config,onOpenIssue})` | Renders answer, scope, observations, recorded actions, analysis metrics/groups, optional table/export controls, source issue and attachment references, and warnings. |
| `Answer.renderReferences(text)` | Splits formatted complaint references from answer/action text, matches IDs against result complaints and renders buttons that open corresponding issue. |
| `Answer.download(format)` | Dispatches six-column or detailed-analysis XLSX export, manages pending/export error. |
| `ChatIssueDialog({source,config,shopPage,shop,onClose})` | Loads current complaint by source ID and embeds `ComplaintDetails` in reusable IssueDialog, preserves direct shop back link where applicable. |
| `newSessionId()` | Generates RFC-style random UUID from 16 bytes, explicitly sets version and variant bits. |
| `endSession(session)` | Posts session end using `sendBeacon` or fallback keepalive fetch. |
| `useChatSession(session)` | Starts token-bound `/chat/sessions/{id}`, stores result associated with same session, cleans abort/timer on session change. |
| `useChatSession.status(result)` | Updates phase state, schedules heartbeat after 1 second while loading or 8 seconds when ready, stops after failed status. |
| `useChatSession.reportError(error)` | Marks current session as failed with error unless aborted. |
| `QualtrackChat({filters,config,shopPage,disabled,inline})` | Controls panel/inline display, transcript, active scope, model status, file controls, question submission and issue dialog. Effects handle page/session lifecycle, focus, fullscreen inert background, scroll and response focus. |
| `QualtrackChat.resetAttachments()` | Cancels reference to current upload batch, clears attachment chips and upload state. |
| `QualtrackChat.leaving()` | Pagehide handler aborting current question and ending session. |
| `QualtrackChat.restored(event)` | On back-forward-cache restoration generates new session, clears old turns/drafts/attachments/pending/error, resets panel state. |
| `QualtrackChat.setQuestion(value)` | Writes draft text for current scope only. |
| `QualtrackChat.openChat()` | Opens floating panel, clears error and retries if runtime failed. |
| `QualtrackChat.minimize()` | Leaves fullscreen, closes floating panel and returns keyboard focus to launcher. Session stays mounted. |
| `QualtrackChat.clearChat()` | Aborts pending question in current scope, clears that scope’s turns/question/error and selected issue. Keeps current session/files available. |
| `QualtrackChat.retry()` | Aborts request, clears pending/error, ends current session, drops attachments and attachment-bound turns, generates new session. |
| `QualtrackChat.addAttachments(event)` | Enforces number of available slots, queues file chips, uploads sequentially, handles duplicate/preexisting files and errors, supports cancellation while a file is processing and deletes newly uploaded canceled documents if necessary. |
| `QualtrackChat.removeAttachment(item)` | Cancels an unsaved queued item or calls DELETE on persisted document, manages removal/failed/recovered status. |
| `QualtrackChat.submit(event)` | Validates question, readiness, scope and attachment processing state; captures last two compatible conversation turns as four history entries; POSTs session/question/filters/history/attachment IDs with AbortSignal. Appends response to the originating scope and clears submitted draft or shows error. |

The frontend does not execute model-generated SQL. It displays validated API results and uses existing source IDs to load an accepted complaint. The `fullscreen` effect marks surrounding DOM siblings inert, locks body scrolling, then restores previous state when closed.

#### [`frontend/src/features/qualtrack/chat/chatExport.js`](frontend/src/features/qualtrack/chat/chatExport.js)

SheetJS export utilities loaded dynamically. They use the exact matching complaint and analysis response already in browser memory. `chatComplaintColumns` defines the compact six-column required order. Full analysis retains normalized and original tracker fields.

| Function | Behavior |
| --- | --- |
| `chatComplaintRows(complaints)` | Normalizes source header names, assigns sequential Sr.no, extracts Plant, raw/fallback Model, VIN as string, production batch as string and numeric mileage or original KMS text. |
| `buildChatComplaintWorkbook(result)` | Dynamically imports xlsx, builds a single `Complaints` sheet from compact rows, widths and autofilter, returns workbook. |
| `exportChatComplaints(result)` | Builds compact workbook and writes dated `qualtrack-complaints-YYYY-MM-DD.xlsx` browser download. |
| `buildChatWorkbook(question,result)` | Builds `Summary`, `Issue Analysis`, `Breakdowns`, `Issue Trends`, `Complaints` and conditional `Previous Period` tabs. Includes answer, applied filters, metrics, comparison, source notes, warnings and full tracker fields. Returns workbook. |
| `buildChatWorkbook.addSheet(name,rows,widths)` | Creates AOA sheet, column widths, autofilter for multi-row non-summary tabs, appends to workbook. |
| `buildChatWorkbook.addComplaints(name,complaints)` | Creates detailed complaint rows with ID/source/provenance/classifications/actions plus union of original tracker headers shared across periods. |
| `exportChatAnswer(question,result)` | Builds detailed workbook and writes dated `qualtrack-chat-YYYY-MM-DD.xlsx`. |

## 7. Styles, assets, configuration and documentation

### 7.1 CSS file relationships

CSS is loaded through JS imports and defines presentation, layout and responsive behavior. The JSX owns interaction, state, networking and event handling. Styles have shared theme variables plus feature-specific selectors; specificity and import order determine how they compose.

| File | Imported by | Responsibilities |
| --- | --- | --- |
| [`frontend/src/styles/index.css`](frontend/src/styles/index.css) | `main.jsx` | Global theme variables, body/root styles, typography, base UI controls and shared shell/message/log/assistant styles inherited from the wider quality UI. Some older selectors have no current JSX consumers. Responsive styles and general modal/input behavior are also present. |
| [`frontend/src/app/servicePortal.css`](frontend/src/app/servicePortal.css) | `main.jsx` | `.service-portal`, `.service-portal-content`, `.service-card`, `.service-back` and associated navigation/grid/card typography, color, spacing and small-screen layout. QualTrack's home and workspace use these base classes. |
| [`frontend/src/features/qualtrack/Qualtrack.css`](frontend/src/features/qualtrack/Qualtrack.css) | `Qualtrack.jsx` | Main QualTrack-specific rules for home/workspace/shop links, complaint/task grid, cards/dialogs, priority/status badges, form and filter disclosure, manual intake, workbook fields, one-pager toolbar/sections/photo grid, vehicle mark integration, common chat floating/inline/fullscreen panels, transcript/tables/attachment chips and responsive variants. |
| [`frontend/src/features/qualtrack/components/ShopWork.css`](frontend/src/features/qualtrack/components/ShopWork.css) | `ShopWork.jsx` | Work form grid, author/comments, evidence upload, photo selection controls, photo previews, history, error/status and mobile column layout. Shared work-history class rules also style displays in timeline and report. |
| [`frontend/src/features/qualtrack/components/VehicleHistory.css`](frontend/src/features/qualtrack/components/VehicleHistory.css) | `VehicleHistory.jsx` | VIN summary, timeline, date/status metadata, current occurrence, pending-review and recurrence warning, action/event disclosures and responsive stats. |
| [`frontend/src/features/qualtrack/insights/QualtrackInsights.css`](frontend/src/features/qualtrack/insights/QualtrackInsights.css) | `QualtrackInsights.jsx` | Report index/anchor and disclosure layout, filters, totals, bar/stack legends, chart and table sizing, waterfall and RAYBG table, failure-mode pagination, responsive report index, drill-down styles. |
| [`frontend/src/features/inspections/Inspection.css`](frontend/src/features/inspections/Inspection.css) | `IssueVehiclePosition.jsx` | Inspection form/style family, model preview/canvas, side picker, image marker dot, native dialogs, mode/action controls, status/error and mobile overlay layouts. |

### 7.2 Vehicle binary assets and mapping

The source code accesses 3D files through `VEHICLE_MODELS` in `positions.py`. These files are GLB geometry/material assets; no application Python or JS is contained in them. The mapping's insertion order determines the default latest available version, and saved marks retain the exact selected version so local point coordinates can be restored against the same geometry.

| Public vehicle ID | Asset version → file under `car_model/` |
| --- | --- |
| `Tata_Altroz` | v4 `Tata_Altroz/tata_altroz_360_moulded-v4.glb`, v5 `Tata_Altroz/tata_altroz_360_moulded-v5.glb` |
| `Tata_Punch` | v1 `Tata_Punch/tata_punch_360_moulded.glb`, v2 `Tata_Punch/tata_punch_360_moulded-v2.glb` |
| `Tata_Harrier` | v2 `Tara_Harrier/tata_harrier_360_moulded-v2.glb`, v3 `Tara_Harrier/tata_harrier_360_moulded-v3.glb` (folder spelling is `Tara_Harrier` in repository) |
| `Tata_Safari` | v1 `Tata_Safari/tata_safari_360_moulded.glb`, v2 `Tata_Safari/tata_safari_360_moulded-v2.glb` |
| `Tata_Nexon` | v1 `Tata_Nexon/tata_nexon_with_interior_rhd.glb` |
| `Tata_Curvv` | v1 `Tata_Curvv/tata_curvv_with_interior_rhd.glb` |
| `Tata_Sierra` | v1 `Tata_Sierra/tata_sierra_360_moulded.glb` |
| `Tata_Tiago` | v1 `Tata_Tiago/tata_tiago_360_moulded.glb`, v2 `Tata_Tiago/tata_tiago_with_interior_rhd.glb`, v3 `Tata_Tiago/tata_tiago_with_interior_rhd-v2.glb` |
| `Tata_Tigor` | v1 `Tata_Tigor/tata_tigor_with_interior_rhd.glb` |

The 2D `vehicle_views` registry automatically requires four valid files per model using the folder-derived name. Each row lists all four side PNGs consumed by the editor and backend Pillow rendering.

| Folder under `inspection_images/` | Image files |
| --- | --- |
| `Tata_Altroz/` | `altroz_left.png`, `altroz_right.png`, `altroz_front.png`, `altroz_back.png` |
| `Tata_Punch/` | `punch_left.png`, `punch_right.png`, `punch_front.png`, `punch_back.png` |
| `Tata_Harrier/` | `harrier_left.png`, `harrier_right.png`, `harrier_front.png`, `harrier_back.png` |
| `Tata_Safari/` | `safari_left.png`, `safari_right.png`, `safari_front.png`, `safari_back.png` |

Additional assets `inspection_images/Tata_Harrier/harrier_grey.glb`, `inspection_images/Tata_Harrier/harrier_left_grey_preview.png`, and `inspection_images/Tata_Safari/safari_left_grey_preview.png` are present. The current registry selects the exact standard side names and the GLBs in `car_model`, so these additional preview files have no explicit current route mapping.

Known model IDs without a registered existing GLB or complete four-side set remain selectable/discoverable in the API catalog, though the mark editor can report that an asset is unavailable. The matching function requires normalized equality of the complaint model/car line and a public asset ID.

### 7.3 Root and frontend/backend configuration

| File | Purpose and connection |
| --- | --- |
| [`start_qualtrack.bat`](start_qualtrack.bat) | Windows process launcher described in section 1. Default text/vision server location and preset, health probes, local application startup. |
| [`launcher.example.cmd`](launcher.example.cmd) | Sample override file setting the same default `LLM_DIR`, `MODEL_PRESET`. The actual optional `launcher.local.cmd` is ignored by Git and loaded by the launcher if present. |
| [`requirements.txt`](requirements.txt) | Pinned Python package dependencies and spaCy model dependency declaration. Used to prepare the local backend environment. |
| [`pyrightconfig.json`](pyrightconfig.json) | Includes the `backend` source and module path; type checking mode off. Used by editor/language tooling. |
| [`.gitignore`](.gitignore) | Excludes virtual environment, Node packages, generated builds/pycache, local databases/model/runtime directories, launcher override, env and TLS keys. |
| [`backend/alembic.ini`](backend/alembic.ini) | Alembic configuration locating `backend/migrations`; prepends backend path so `app` imports resolve. Connection supplied by `migrations.initialize_database` or `env.py`. |
| [`frontend/index.html`](frontend/index.html) | HTML skeleton with UTF-8, responsive viewport/title, `#root` and module script `/src/main.jsx`. |
| [`frontend/package.json`](frontend/package.json) | Defines private ESM frontend, `dev`, `build`, `preview` scripts and React, Vite, ECharts, Three.js, SheetJS and voice package versions. |
| [`frontend/package-lock.json`](frontend/package-lock.json) | npm dependency resolution and integrity lockfile for `npm ci`. Generated metadata consumed by npm. |
| [`frontend/vite.config.js`](frontend/vite.config.js) | Exports `defineConfig(({command}) => ...)` with React plugin. Development callback requires either both TLS env overrides or neither, optionally uses `certs/lan.pem` and `certs/lan-key.pem`, chooses host `0.0.0.0` with HTTPS or `127.0.0.1` otherwise, strict port 5174, proxies `/api` HTTP and `/ws` websocket to 8001. Build config uses plugin only. |

### 7.4 Configuration variables used by the application

These are the names referenced in source and launcher. Their values can change local execution behavior. This reference was made from the code, without reading local secrets or external paths.

| Variable | Used by | Default / meaning |
| --- | --- | --- |
| `QA_DATA_DIR` | `app/core/paths.py` | `data/`; database, archive, vector and attachment storage root. |
| `QA_MODELS_DIR` | `app/core/paths.py` | `models/`; weights/checkpoint root. |
| `QA_QUALTRACK_TASKS_ENABLED` | `tasks.enabled` | `1`; enables feature endpoints and frontend feature UI. |
| `LLM_DIR` | launcher and `model_runtime.start_stack` | application `runtime/llama-server`; contains `llama-server.exe`. |
| `MODEL_PRESET` | launcher, runtime and vision model discovery | `models/Llama/vision.ini`; INI containing vision weights and projector paths. |
| `QA_QUALTRACK_MODEL_PATH` | text runtime | `models/Llama/Qwen3.5-9B-Q4_K_M.gguf`; text model override. |
| `QA_QUALTRACK_EMBEDDING_PATH` | `ComplaintIndex` | Optional model-specific embedding directory. |
| `QA_BGE_MODEL_PATH` | `ComplaintIndex` | Secondary embedding path override; otherwise `models/bge-m3`. |
| `QA_VISION_EXTERNAL_LLM` | vision runtime | `1` selects existing vision endpoint instead of spawning local llama-server. |
| `QA_LLM_BASE_URL` | external vision runtime | `http://127.0.0.1:8082/v1`. |
| `QA_LLM_MODEL` | vision model discovery and QA | `vlm2`; model alias. |
| `QA_LLM_TIMEOUT` | image QA | `180` seconds. |
| `QA_DEFECTO_EXTERNAL_LLM` | `available_vision_models` | Compatibility flag for available-model listing in shared vision code. |
| `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK` | `read_image_text` | Set to True if missing before initializing local PaddleOCR. |
| `SCARF_NO_ANALYTICS`, `UNSTRUCTURED_DISABLE_NOTICE` | `attachment_extract.extract` | Set to `1` before document parsing. |
| `QA_TLS_CERT_PATH`, `QA_TLS_KEY_PATH` | Vite config | Optional matching certificate/key paths for HTTPS development server. |
| `WINDIR` | `exports.measuring_font` | Windows directory for Calibri font measurement. Default `C:/Windows` if unset. |

### 7.5 Local installed and generated directories

- `venv/` provides Python interpreter and dependency modules. `frontend/node_modules/` provides npm runtime/build dependencies. These contain third-party implementation code and are treated as dependencies of the application.
- `frontend/dist/` is Vite's generated production build. `__pycache__` directories contain generated Python bytecode. They can be regenerated from the source.
- `models/bge-m3/`, `models/Llama/`, `models/paddleocr/` contain local machine-learning artifacts. The app invokes these through the configured model/runtime paths. EasyOCR has an optional `models/easyocr/` integration if configured files/library exist.
- `runtime/llama-server/` contains the local native inference server distribution. Backend worker and runtime functions form the application-side interface to it.
- `data/` contains durable operational and cache state, not application source. The application creates attachment subdirectories and databases when required. The existing `backup-before-3nf/` directory is a local backup artifact.

### 7.6 Existing documentation files

| File | Relationship to this reference |
| --- | --- |
| [`README.md`](README.md) | Standalone app setup, startup ports, requirements and development verification. |
| [`QUALTRACK_GUIDE.md`](QUALTRACK_GUIDE.md) | User-facing feature guide including import, tasks, reporting, and chat. Some descriptions reflect a previous portal implementation. |
| [`QUALTRACK_EXCEL_UPLOAD.md`](QUALTRACK_EXCEL_UPLOAD.md) | Example-oriented tracker upload and re-upload behavior. |
| [`DATABASE_SCHEMA.md`](DATABASE_SCHEMA.md) | Detailed table/schema reference, constraints and migration commands. |
| [`DATABASE_EXPLAINED.md`](DATABASE_EXPLAINED.md) | More extensive relational database explanation and domain examples. |
| `QUALTRACK_CODE_REFERENCE.md` | This developer-oriented source map, function reference, relationship diagrams and current implementation workflows. |

Current source should take precedence when other documents describe older behavior. In particular, this standalone launcher uses `start_qualtrack.bat` and ports 8001/5174; the current tracker parser supports multiple worksheets and has 16 MiB upload and 512 MiB expanded-workbook limits. Current task routing has a model fallback, and `/config` returns an empty legacy-shop mapping.

## 8. Tests and maintenance

Tests in the backend exercise API, relational persistence and analytical calculations using in-memory or temporary test databases and workbooks. The frontend Node test exercises generated Excel content by round-tripping an in-memory SheetJS workbook. These tests are part of the existing codebase, and the descriptions here are based on their source.

### [`backend/tests/test_standalone.py`](backend/tests/test_standalone.py)

`StandaloneTests.test_api_and_data()` runs a standalone integration scenario using FastAPI TestClient and an in-memory database. If the local operational database exists, it creates an in-memory copy by opening the original read-only. It checks service health/configuration, complaint and task lists, export, vehicle catalog, analytics totals and chart drill-down parity. It mocks model operations and classification to compare chat summary/list results to the dashboard counts, checks SQLite integrity and restores the original session binding when complete.

### [`backend/tests/test_relational_intake.py`](backend/tests/test_relational_intake.py)

`RelationalIntakeTests` is an isolated database/API fixture focused on the normalized relational intake and evidence workflow.

| Function / method | Scenario |
| --- | --- |
| `setUp()` | Creates in-memory SQLite engine, applies migrations, sets up dependency override and test client, registers resource cleanup. |
| `setUp.database()` | Local FastAPI dependency generator that yields fixture DB session and closes it. |
| `upload(rows)` | Builds an XLSX byte buffer from supplied fixture row tuples (business ID, VIN, model, root cause, mileage). |
| `submit(data)` | Posts workbook bytes to the complaint import endpoint and asserts HTTP 201 before returning import counts. |
| `test_manual_investigation_survives_revisions_and_retries()` | Checks duplicate import, optimistic task status, preserved shop findings and status across source revisions, shared vehicle identity, current tracker values, effective chat search text and source uniqueness. |
| `test_vehicle_conflicts_and_provisional_identity()` | Verifies separate provisional vehicle identities and review of conflicting model/VIN snapshots. |
| `test_draft_and_evidence_round_trip()` | Tests one-pager override persistence, stale version conflict, ordinary photo upload/download/delete and vehicle mark/preview/version round-trip. |
| `test_manual_issue_retry_and_failed_import()` | Checks same manual UUID retry and failed workbook import remaining recorded without partial complaint acceptance. |

### [`backend/tests/test_shop_work.py`](backend/tests/test_shop_work.py)

`ShopWorkTests` exercises the work editor's persistence boundary through FastAPI TestClient with a test source complaint and valid small images.

| Function / method | Scenario |
| --- | --- |
| `setUp()` | Initializes isolated database, complaint/task, test image and dependency override. |
| `setUp.database()` | Yields and closes a session bound to fixture database. |
| `tearDown()` | Cleans fixture/client/resources. |
| `submit(version,changes,photos,selected,request_id,shop)` | Helper for multipart work submission with supplied version, metadata/files, selected evidence and request ID. |
| `test_shop_work_updates_one_pager_and_vehicle_history()` | Verifies saved operational findings, draft changes, previous values, selected evidence, retry behavior, version conflict, changing selection and work visibility in VIN history. |
| `test_photo_limit_and_invalid_upload_are_atomic()` | Verifies limit and invalid-image failures do not partially save work, photos or draft edits. |

### [`backend/tests/test_advanced_insights.py`](backend/tests/test_advanced_insights.py)

Defines test workbook/row helpers and `AdvancedInsightsTests` using a migrated isolated store. Exercises actual reports, query filters and classification persistence.

| Function / method | Scenario |
| --- | --- |
| `workbook_bytes(sheets)` | Constructs an in-memory multi-sheet workbook with provided rows and returns bytes for import. |
| `raw_row(day,model,serial,mode,new,asd,raybg,mce,warranty,software)` | Fixture detailed-tracker row with source date/model/classification columns. |
| `setUp()` | Initializes isolated database/session and schema. |
| `add_complaint(values,fingerprint)` | Creates a complaint with a fixture source and typed values for analysis. |
| `tearDown()` | Releases session/database resources. |
| `test_report_counts_modes_and_links_complaints()` | Validates advanced mode vs occurrence counts and complaint ID drill-down links. |
| `test_detailed_import_review_and_classification_retention()` | Tests detailed tracker parsing/matching/review and retaining classifications absent from subsequent source columns. |
| `test_waterfall_historical_totals_new_known_and_raybg_matrix()` | Tests historical first-introduction counts, new/known logic, RAYBG and linked metric buckets. |
| `test_new_known_respects_partial_month_cutoff()` | Tests selected end-date cutoff within month. |
| `test_vehicle_history_orders_occurrences_and_excludes_pending_review()` | Tests VIN history ordering and accepted-vs-pending count separation. |

### [`backend/tests/test_chat_analysis.py`](backend/tests/test_chat_analysis.py)

`complaint(voc,model,aggregate,priority,status,mileage)` creates a deterministic complaint record fixture. `ChatAnalysisTests` tests query intent and analytics without requiring a live Qwen process.

| Method | Scenario |
| --- | --- |
| `test_complaint_table_follows_question_intent()` | Checks plan/table intent for list, search, count and narrative requests. |
| `test_counts_comparison_and_uncertain_categories()` | Checks category counts, previous period, unknown classification, repeat/low-mileage/open safety metric behavior. |
| `test_full_month_and_partial_month_comparisons()` | Checks prior period bounds for full vs partial months. |
| `test_cached_model_classification_and_unknown()` | Uses test model completion response and temporary classification cache to verify reuse and unknown category handling. |
| `test_model_filters_keep_shop_scope()` | Verifies named model detection and preserved dashboard/direct-shop scope intersections. |

### [`frontend/tests/chatExport.test.js`](frontend/tests/chatExport.test.js)

`readWorkbook(workbook)` writes workbook to an XLSX buffer and reads it back for assertions with SheetJS. Two anonymous async callbacks registered with Node's `test()` verify the compact `Complaints` sheet has six required ordered columns and exact matching records, preserves leading-zero VIN/batch values as strings, preserves numeric mileage, and the detailed-analysis output retains original tracker fields and all expected sheets.

### Development commands and typical change locations

From the Qualtrack root, `start_qualtrack.bat` launches the application. Existing verification commands in the project are `..\venv\Scripts\python.exe -m unittest discover -s tests -v` from `backend/`, and `npm run build` or `node --test tests/chatExport.test.js` from `frontend/`. They are listed for future development. This documentation task did not start the app or alter a live database.

| Desired development change | Source files to inspect together |
| --- | --- |
| Add a recognized Excel source column | Intake parser aliases/typed fields, classifications or records mapping, ORM model and migration if persisted as a new authoritative field, source serializer/export and intake tests. |
| Change duplicate/review behavior | `intake/workbooks.py`, `records.py`, `models.py`, review request/response in `complaints.py`, `QualityImportRecords.jsx`, relational intake tests. |
| Add/modify shop or priority | `tasks.py` types/labels/order, migration/master routing, parser car-line mapping, report/chat filter types, UI config consumers and tests. |
| Change queue search or status | `filters.py`, `tasks.py`, `QualtrackFilters.jsx`, `QualtrackTasks.jsx`, API/test fixtures. |
| Add one-pager field / shop-work field | `one_pager/layout.py`, `Complaint.finding`/investigation entity if needed, one-pager write validators, `exports.py` template mapping, dynamic editors and evidence tests. |
| Change classification dashboard | parser/classification mapping, `advanced_insights.py` calculations and selection IDs, filters, `AdvancedCharts.jsx`, report tests. |
| Modify VIN recurrence | `vehicle_history.py`, current failure mode precedence, vehicle identity logic, `VehicleHistory.jsx`, relational/history tests. |
| Add vehicle GLB version / PNG views | `shared/vehicles/positions.py`, appropriate matching folder/files, `InspectionSurfaceDialog.jsx` metadata recognition and mark editor. |
| Change chat response intent or metrics | `chat/queries.py`, `chat/analysis.py`, `chat/index.py`, `QualtrackChat.jsx`, `chatExport.js`, chat analysis/export tests. |
| Add chat attachment format | Route extension/size, `attachment_extract.py`, `attachment_store.py`, `attachment_qa.py`, frontend `attachmentTypes`, required libraries and format tests. |
| Change inference hardware/runtime | `model_runtime.py`, vision/text worker functions, local launcher settings and model path/preset declarations. |
| Change design or responsiveness | JSX structure, appropriate feature CSS and base styles; verify selectors and responsive breakpoints. |

## 9. Source inventory

The entries below are extracted directly from application-owned source files. Named declarations include original line links, signatures, and called functions/methods or field declarations. Local import lists identify the dependencies that wire modules together. Callback lists include the inline functions and their surrounding operation. Line numbers describe the working tree at the time of writing and will shift after subsequent code edits.



### 9.1 Python declaration and import index

#### `backend/app/__init__.py`

[__init__.py](backend/app/__init__.py) ? 0 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/core/__init__.py`

[__init__.py](backend/app/core/__init__.py) ? 0 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/core/paths.py`

[paths.py](backend/app/core/paths.py) ? 12 lines.

**Internal imports** None.

**Imported by** [backend/app/database/session.py](backend/app/database/session.py), [backend/app/features/qualtrack/chat/analysis.py](backend/app/features/qualtrack/chat/analysis.py), [backend/app/features/qualtrack/chat/attachment_store.py](backend/app/features/qualtrack/chat/attachment_store.py), [backend/app/features/qualtrack/chat/index.py](backend/app/features/qualtrack/chat/index.py), [backend/app/runtime/model_runtime.py](backend/app/runtime/model_runtime.py), [backend/app/shared/vehicles/positions.py](backend/app/shared/vehicles/positions.py), [backend/app/shared/vision/ocr.py](backend/app/shared/vision/ocr.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

**Other imports** `os`, `pathlib`.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/database/__init__.py`

[__init__.py](backend/app/database/__init__.py) ? 0 lines.

**Internal imports** None.

**Imported by** [backend/app/database/migrations.py](backend/app/database/migrations.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/database/migrations.py`

[migrations.py](backend/app/database/migrations.py) ? 21 lines.

**Internal imports** [app.database](backend/app/database/__init__.py), [app.database.session](backend/app/database/session.py)

**Imported by** [backend/app/main.py](backend/app/main.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py), [backend/tests/test_relational_intake.py](backend/tests/test_relational_intake.py), [backend/tests/test_shop_work.py](backend/tests/test_shop_work.py)

**Other imports** `alembic`, `alembic.config`, `pathlib`, `sqlalchemy`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [11](backend/app/database/migrations.py#L11) | `initialize_database(engine=None)` | Calls: `Path(__file__).resolve`, `Path`, `Config`, `str`, `(engine or session.engine).begin`, `connection.exec_driver_sql`, `inspect(connection).get_table_names`, `inspect`, `RuntimeError`, `command.upgrade` |

#### `backend/app/database/models.py`

[models.py](backend/app/database/models.py) ? 77 lines.

**Internal imports** [app.database.session](backend/app/database/session.py)

**Imported by** [backend/app/features/qualtrack/intake/records.py](backend/app/features/qualtrack/intake/records.py), [backend/app/features/qualtrack/intake/workbooks.py](backend/app/features/qualtrack/intake/workbooks.py), [backend/app/features/qualtrack/models.py](backend/app/features/qualtrack/models.py), [backend/app/features/qualtrack/tasks.py](backend/app/features/qualtrack/tasks.py)

**Other imports** `datetime`, `sqlalchemy`, `sqlalchemy.orm`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [10](backend/app/database/models.py#L10) | `class Shop(Base)` | `code: Mapped[str]`; `name: Mapped[str]` Metadata: `__tablename__` |
| [16](backend/app/database/models.py#L16) | `class CarLine(Base)` | `name: Mapped[str]`; `default_shop: Mapped[str \| None]` Metadata: `__tablename__` |
| [22](backend/app/database/models.py#L22) | `class VehicleModel(Base)` | `name: Mapped[str]` Metadata: `__tablename__` |
| [27](backend/app/database/models.py#L27) | `class ShopModel(Base)` | `model: Mapped[str]`; `shop: Mapped[str]` Metadata: `__tablename__` |
| [34](backend/app/database/models.py#L34) | `class Aggregate(Base)` | `name: Mapped[str]` Metadata: `__tablename__` |
| [39](backend/app/database/models.py#L39) | `class Plant(Base)` | `name: Mapped[str]` Metadata: `__tablename__` |
| [44](backend/app/database/models.py#L44) | `class Dealership(Base)` | `id: Mapped[int]`; `name: Mapped[str]`; `city: Mapped[str]` Metadata: `__tablename__`, `__table_args__` |
| [52](backend/app/database/models.py#L52) | `class Agency(Base)` | `name: Mapped[str]` Metadata: `__tablename__` |
| [57](backend/app/database/models.py#L57) | `class Reason(Base)` | `description: Mapped[str]`; `priority: Mapped[str \| None]` Metadata: `__tablename__`, `__table_args__` |
| [64](backend/app/database/models.py#L64) | `class Vehicle(Base)` | `id: Mapped[int]`; `vin: Mapped[str \| None]`; `model: Mapped[str \| None]`; `plant: Mapped[str \| None]`; `production_year: Mapped[int \| None]`; `production_month: Mapped[int \| None]`; `sale_date: Mapped[date \| None]` Metadata: `__tablename__`, `__table_args__` |

#### `backend/app/database/session.py`

[session.py](backend/app/database/session.py) ? 45 lines.

**Internal imports** [app.core.paths](backend/app/core/paths.py)

**Imported by** [backend/app/database/migrations.py](backend/app/database/migrations.py), [backend/app/database/models.py](backend/app/database/models.py), [backend/app/features/qualtrack/chat/queries.py](backend/app/features/qualtrack/chat/queries.py), [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/app/features/qualtrack/intake/workbooks.py](backend/app/features/qualtrack/intake/workbooks.py), [backend/app/features/qualtrack/models.py](backend/app/features/qualtrack/models.py), [backend/app/features/qualtrack/one_pager/routes.py](backend/app/features/qualtrack/one_pager/routes.py), [backend/app/features/qualtrack/tasks.py](backend/app/features/qualtrack/tasks.py), [backend/migrations/env.py](backend/migrations/env.py), [backend/tests/test_relational_intake.py](backend/tests/test_relational_intake.py), [backend/tests/test_shop_work.py](backend/tests/test_shop_work.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

**Other imports** `sqlalchemy`, `sqlalchemy.orm`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [18](backend/app/database/session.py#L18) | `enable_sqlite_foreign_keys(dbapi_connection, connection_record)` | `@event.listens_for(engine, 'connect')` ? Calls: `dbapi_connection.cursor`, `cursor.execute`, `cursor.close`, `event.listens_for` |
| [29](backend/app/database/session.py#L29) | `class Base(DeclarativeBase)` | No annotated fields. |
| [32](backend/app/database/session.py#L32) | `get_db()` | Calls: `SessionLocal`, `db.close` |
| [40](backend/app/database/session.py#L40) | `begin_write(db)` | Serialize read/compare/write operations before reading mutable state. Calls: `db.get_bind`, `db.execute`, `text` |

#### `backend/app/features/__init__.py`

[__init__.py](backend/app/features/__init__.py) ? 0 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/features/qualtrack/__init__.py`

[__init__.py](backend/app/features/qualtrack/__init__.py) ? 1 lines.

**Internal imports** None.

**Imported by** [backend/migrations/env.py](backend/migrations/env.py)

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/features/qualtrack/advanced_insights.py`

[advanced_insights.py](backend/app/features/qualtrack/advanced_insights.py) ? 222 lines.

**Internal imports** [app.features.qualtrack.insights](backend/app/features/qualtrack/insights.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py)

**Imported by** [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py)

**Other imports** `collections`, `dataclasses`, `datetime`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [18](backend/app/features/qualtrack/advanced_insights.py#L18) | `class Occurrence()` | `id: int`; `on: date \| None`; `mode: tuple[str, str, str] \| None`; `label: str`; `new_known: str`; `asd: str`; `raybg: str`; `software: str`; `mce: str`; `warranty: str` |
| [31](backend/app/features/qualtrack/advanced_insights.py#L31) | `Occurrence.month(self)` | `@property` ? Calls: `self.on.isoformat` |
| [35](backend/app/features/qualtrack/advanced_insights.py#L35) | `occurrence_rows(db, filters)` | Calls: `complaint_query(Complaint.id, Complaint.escalated_on, VEHICLE, AGGREGATE_GROUP, Classif...`, `complaint_query`, `insight_conditions`, `db.execute`, `' '.join`, `label.casefold().split`, `label.casefold`, `items.append`, `Occurrence` |
| [50](backend/app/features/qualtrack/advanced_insights.py#L50) | `occurrence_order(item)` | Calls: No direct calls. |
| [54](backend/app/features/qualtrack/advanced_insights.py#L54) | `latest_classification(items, field)` | Calls: `getattr`, `max` |
| [60](backend/app/features/qualtrack/advanced_insights.py#L60) | `failure_mode_waterfall(db, filters, items, months, recorded_months, selections)` | Calls: `fiscal_year`, `filters.model_copy`, `occurrence_rows`, `defaultdict`, `linked[item.mode].append`, `Counter`, `linked.values`, `min`, `selections['failure_waterfall', 'introduced', period].update`, `sorted`, `periods.append`, `month_range` |
| [104](backend/app/features/qualtrack/advanced_insights.py#L104) | `advanced_analysis(db, filters, months=None)` | Calls: `occurrence_rows`, `InsightFilters`, `filters.model_dump`, `filters.date_from.isoformat`, `filters.date_to.isoformat`, `sorted`, `list`, `month_range`, `set`, `defaultdict`, `groups[item.mode].append`, `first_global.setdefault`, `first_classified.setdefault`, `Counter` (+28 others) |
| [198](backend/app/features/qualtrack/advanced_insights.py#L198) | `advanced_analysis.monthly(counts, categories)` | Calls: No direct calls. |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [221](backend/app/features/qualtrack/advanced_insights.py#L221) | `advanced_analysis` | `key` | `lambda row: (-row['occurrences'], row['vehicle'], row['label'].casefold())` |

#### `backend/app/features/qualtrack/chat/__init__.py`

[__init__.py](backend/app/features/qualtrack/chat/__init__.py) ? 1 lines.

**Internal imports** None.

**Imported by** [backend/app/features/qualtrack/chat/attachment_qa.py](backend/app/features/qualtrack/chat/attachment_qa.py), [backend/app/features/qualtrack/chat/routes.py](backend/app/features/qualtrack/chat/routes.py), [backend/app/features/qualtrack/chat/worker.py](backend/app/features/qualtrack/chat/worker.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/features/qualtrack/chat/analysis.py`

[analysis.py](backend/app/features/qualtrack/chat/analysis.py) ? 220 lines.

**Internal imports** [app.core.paths](backend/app/core/paths.py)

**Imported by** [backend/app/features/qualtrack/chat/queries.py](backend/app/features/qualtrack/chat/queries.py), [backend/tests/test_chat_analysis.py](backend/tests/test_chat_analysis.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

**Other imports** `calendar`, `collections`, `contextlib`, `datetime`, `functools`, `hashlib`, `json`, `logging`, `re`, `sqlite3`, `time`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [59](backend/app/features/qualtrack/chat/analysis.py#L59) | `classify_issue(voc, aggregate)` | `@lru_cache(maxsize=20000)` ? Calls: `pattern.search`, `aggregate.strip().title`, `aggregate.strip`, `lru_cache` |
| [66](backend/app/features/qualtrack/chat/analysis.py#L66) | `classify_records(records)` | Calls: `classify_issue` |
| [82](backend/app/features/qualtrack/chat/analysis.py#L82) | `classify_with_model(records, complete, base_url, cache_path=QUALTRACK_INDEX_PATH)` | Calls: `classify_records`, `hashlib.sha256(f"{TAXONOMY_VERSION}\n{row['aggregate']}\n{row['voc']}".encode()).hexdigest`, `hashlib.sha256`, `f"{TAXONOMY_VERSION}\n{row['aggregate']}\n{row['voc']}".encode`, `pending.setdefault(signature, []).append`, `pending.setdefault`, `closing`, `sqlite3.connect`, `db.execute`, `cached.items`, `pending.pop`, `list`, `time.monotonic`, `range` (+14 others) |
| [145](backend/app/features/qualtrack/chat/analysis.py#L145) | `ranked_counts(values)` | Calls: `sorted`, `Counter(values).items`, `Counter` |
| [150](backend/app/features/qualtrack/chat/analysis.py#L150) | `report(records, previous=None, comparison_period=None)` | Calls: `any`, `classify_records`, `Counter`, `ranked_counts`, `issues.extend`, `sorted`, `prior.keys`, `round`, `row['aggregate'].strip().title`, `row['aggregate'].strip`, `dimension_issues`, `len`, `sum` |
| [184](backend/app/features/qualtrack/chat/analysis.py#L184) | `dimension_issues(records, dimension)` | Calls: `Counter`, `sorted`, `counts.items` |
| [190](backend/app/features/qualtrack/chat/analysis.py#L190) | `selected_period(filters, today)` | Calls: `date.fromisoformat`, `date`, `monthrange`, `max`, `min` |
| [208](backend/app/features/qualtrack/chat/analysis.py#L208) | `previous_period(filters, today)` | Compare full calendar months or equivalent elapsed days for partial months. Calls: `selected_period`, `start.replace`, `timedelta`, `prior_last.replace`, `monthrange`, `min` |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [147](backend/app/features/qualtrack/chat/analysis.py#L147) | `ranked_counts` | `key` | `lambda pair: (-pair[1], pair[0].casefold())` |
| [169](backend/app/features/qualtrack/chat/analysis.py#L169) | `report` | `key` | `lambda item: item['label']` |
| [187](backend/app/features/qualtrack/chat/analysis.py#L187) | `dimension_issues` | `key` | `lambda item: (item[0][0], -item[1], item[0][1])` |

#### `backend/app/features/qualtrack/chat/attachment_extract.py`

[attachment_extract.py](backend/app/features/qualtrack/chat/attachment_extract.py) ? 423 lines.

**Internal imports** [app.shared.vision.ocr](backend/app/shared/vision/ocr.py)

**Imported by** [backend/app/features/qualtrack/chat/attachment_qa.py](backend/app/features/qualtrack/chat/attachment_qa.py), [backend/app/features/qualtrack/chat/attachment_store.py](backend/app/features/qualtrack/chat/attachment_store.py), [backend/app/features/qualtrack/chat/routes.py](backend/app/features/qualtrack/chat/routes.py)

**Other imports** `PIL`, `bs4`, `csv`, `dataclasses`, `docx`, `docx.oxml.ns`, `docx.parts.image`, `io`, `logging`, `math`, `openpyxl`, `openpyxl.utils.cell`, `os`, `pathlib`, `pptx`, `pymupdf`, `re`, `unstructured.partition.csv`, `unstructured.partition.docx`, `unstructured.partition.pptx`, `unstructured.partition.text`, `zipfile`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [28](backend/app/features/qualtrack/chat/attachment_extract.py#L28) | `class Extraction()` | `elements: list`; `tables: list`; `assets: list`; `metadata: dict`; `warnings: set`; `asset_bytes: int`; `cells: int` |
| [37](backend/app/features/qualtrack/chat/attachment_extract.py#L37) | `Extraction.element(self, kind, source, text, **metadata)` | Calls: `self.elements.append` |
| [41](backend/app/features/qualtrack/chat/attachment_extract.py#L41) | `Extraction.table(self, source, rows, *, marked_header=False, spreadsheet=False)` | Keep the raw table regardless of whether its rows qualify for SQL. Calls: `sum`, `len`, `ValueError`, `self.element`, `spreadsheet_table`, `self.tables.append`, `self.warnings.add`, `all`, `isinstance`, `name.strip`, `any`, `char.isalpha`, `str(name).strip().casefold`, `str(name).strip` (+2 others) |
| [74](backend/app/features/qualtrack/chat/attachment_extract.py#L74) | `Extraction.image(self, source, data, *, scan=False)` | Calls: `Image.open`, `BytesIO`, `ValueError`, `image.thumbnail`, `image.convert('RGB').save`, `image.convert`, `output.getvalue`, `self.warnings.add`, `len`, `self.assets.append`, `format_ocr_lines`, `read_image_text`, `self.element`, `log.exception` |
| [104](backend/app/features/qualtrack/chat/attachment_extract.py#L104) | `numeric(value)` | Calls: `isinstance`, `value.strip`, `len`, `re.fullmatch`, `float`, `int`, `math.isfinite` |
| [119](backend/app/features/qualtrack/chat/attachment_extract.py#L119) | `has_value(value)` | Calls: `isinstance`, `bool`, `value.strip` |
| [123](backend/app/features/qualtrack/chat/attachment_extract.py#L123) | `header_labels(row, *, minimum=2, allow_duplicates=False)` | Calls: `isinstance`, `value.strip`, `has_value`, `len`, `all`, `any`, `char.isalpha`, `value.casefold` |
| [136](backend/app/features/qualtrack/chat/attachment_extract.py#L136) | `spreadsheet_table(rows, marked_header)` | Calls: `len`, `sum`, `has_value`, `min`, `enumerate`, `header_labels`, `any`, `map`, `max`, `set`, `range`, `label.casefold`, `labels.append`, `used.add` |
| [172](backend/app/features/qualtrack/chat/attachment_extract.py#L172) | `validate_office(data, extension)` | Calls: `ZipFile`, `BytesIO`, `archive.infolist`, `archive.namelist`, `len`, `sum`, `ValueError`, `PurePosixPath`, `path.is_absolute`, `archive.read(part).replace`, `archive.read`, `re.search`, `re.finditer` |
| [197](backend/app/features/qualtrack/chat/attachment_extract.py#L197) | `workbook(data, result)` | Calls: `load_workbook`, `BytesIO`, `getattr`, `ValueError`, `set`, `sheet.tables.values`, `range_boundaries`, `list`, `enumerate`, `sheet.iter_rows`, `result.table`, `len`, `int`, `bool` (+13 others) |
| [224](backend/app/features/qualtrack/chat/attachment_extract.py#L224) | `workbook.styled_header(number, values)` | Calls: `enumerate`, `has_value`, `bool`, `all`, `sheet.cell` |
| [260](backend/app/features/qualtrack/chat/attachment_extract.py#L260) | `add_partition(result, elements, location)` | Calls: `enumerate`, `element.metadata.to_dict`, `location`, `metadata.get`, `result.element`, `BeautifulSoup`, `cell.get_text`, `row.find_all`, `table.find_all`, `table.find`, `result.table` |
| [279](backend/app/features/qualtrack/chat/attachment_extract.py#L279) | `word_or_slides(data, extension, result)` | Calls: `Document`, `BytesIO`, `result.metadata.update`, `getattr`, `add_partition`, `partition_docx`, `enumerate`, `document.element.body.xpath`, `paragraph.xpath`, `document.part.rels.get`, `blip.get`, `qn`, `locations.setdefault`, `isinstance` (+8 others) |
| [314](backend/app/features/qualtrack/chat/attachment_extract.py#L314) | `word_or_slides.images(shapes, source)` | Calls: `hasattr`, `result.image`, `images` |
| [325](backend/app/features/qualtrack/chat/attachment_extract.py#L325) | `csv_document(data, result)` | Calls: `data.decode`, `text.strip`, `any`, `ord`, `ValueError`, `StringIO`, `csv.Sniffer().sniff`, `csv.Sniffer`, `csv.reader`, `next`, `len`, `rows.append`, `result.table`, `partition_csv` (+5 others) |
| [360](backend/app/features/qualtrack/chat/attachment_extract.py#L360) | `pdf_document(data, result)` | Calls: `data.startswith`, `ValueError`, `pymupdf.open`, `len`, `result.metadata.update`, `page.get_text(sort=True).strip`, `page.get_text`, `add_partition`, `partition_text`, `table.extract`, `page.find_tables`, `log.exception`, `result.warnings.add`, `enumerate` (+11 others) |
| [401](backend/app/features/qualtrack/chat/attachment_extract.py#L401) | `extract(data, extension)` | Calls: `ValueError`, `len`, `validate_office`, `Extraction`, `workbook`, `csv_document`, `pdf_document`, `word_or_slides` |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [290](backend/app/features/qualtrack/chat/attachment_extract.py#L290) | `word_or_slides` | `add_partition` | `lambda page, n: f'Page {page}, element {n}' if page else f'Document element {n}'` |
| [312](backend/app/features/qualtrack/chat/attachment_extract.py#L312) | `word_or_slides` | `add_partition` | `lambda page, n: f'Slide {page}, element {n}' if page else f'Presentation element {n}'` |
| [378](backend/app/features/qualtrack/chat/attachment_extract.py#L378) | `pdf_document` | `add_partition` | `lambda _, n: f'{source}, element {n}'` |

#### `backend/app/features/qualtrack/chat/attachment_qa.py`

[attachment_qa.py](backend/app/features/qualtrack/chat/attachment_qa.py) ? 512 lines.

**Internal imports** [app.features.qualtrack.chat](backend/app/features/qualtrack/chat/__init__.py), [app.features.qualtrack.chat.attachment_extract](backend/app/features/qualtrack/chat/attachment_extract.py), [app.features.qualtrack.chat.attachment_store](backend/app/features/qualtrack/chat/attachment_store.py), [app.features.qualtrack.chat.worker](backend/app/features/qualtrack/chat/worker.py), [app.features.qualtrack.insights](backend/app/features/qualtrack/insights.py)

**Imported by** [backend/app/features/qualtrack/chat/worker.py](backend/app/features/qualtrack/chat/worker.py)

**Other imports** `collections`, `contextlib`, `json`, `logging`, `math`, `numpy`, `pathlib`, `pydantic`, `re`, `sqlite3`, `typing`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [25](backend/app/features/qualtrack/chat/attachment_qa.py#L25) | `class Filter(BaseModel)` | `column: str`; `op: Literal['eq', 'ne', 'lt', 'le', 'gt', 'ge', 'contains']`; `value: str \| int \| float` Metadata: `model_config` |
| [32](backend/app/features/qualtrack/chat/attachment_qa.py#L32) | `class Query(BaseModel)` | `table: int`; `operation: Literal['rows', 'count', 'sum', 'avg', 'min', 'max']`; `columns: list[str]`; `measure: str \| None`; `group: str \| None`; `filters: list[Filter]`; `order: str \| None`; `descending: bool`; `limit: int` Metadata: `model_config` |
| [45](backend/app/features/qualtrack/chat/attachment_qa.py#L45) | `class Plan(BaseModel)` | `scope: Literal['documents', 'complaints', 'both']`; `tracker_question: str`; `terms: str`; `files: list[int]`; `queries: list[Query]`; `image: int \| None`; `clarification: str` |
| [55](backend/app/features/qualtrack/chat/attachment_qa.py#L55) | `class ColumnReview(BaseModel)` | `id: int`; `role: Literal['category', 'identifier', 'date', 'measure', 'free text', 'unknown']`; `terms: str` |
| [61](backend/app/features/qualtrack/chat/attachment_qa.py#L61) | `class HeaderReview(BaseModel)` | `columns: list[ColumnReview]` |
| [68](backend/app/features/qualtrack/chat/attachment_qa.py#L68) | `review_attachment(chatbot, session, document_id)` | Calls: `closing`, `store.database`, `store.owned_documents`, `PurePosixPath`, `store.records`, `json.loads`, `enumerate`, `range`, `len`, `complete`, `store.dumps`, `entry.model_dump`, `HeaderReview.model_validate_json`, `reviewed.get` (+1 others) |
| [108](backend/app/features/qualtrack/chat/attachment_qa.py#L108) | `tokens(text)` | Calls: `set`, `re.findall`, `text.casefold` |
| [112](backend/app/features/qualtrack/chat/attachment_qa.py#L112) | `run_query(db, query, table)` | Compile a restricted query into one parameterized SELECT. Calls: `json.loads`, `entry['label'].strip().casefold`, `entry['label'].strip`, `allowed.items`, `canonical`, `query.model_copy`, `condition.model_copy`, `store.table_name`, `list`, `', '.join`, `column`, `ValueError`, `query.operation.upper`, `db.create_function` (+12 others) |
| [117](backend/app/features/qualtrack/chat/attachment_qa.py#L117) | `run_query.canonical(value)` | Calls: `value.strip().casefold`, `value.strip`, `aliases.get` |
| [134](backend/app/features/qualtrack/chat/attachment_qa.py#L134) | `run_query.column(name, numeric=False)` | Calls: `ValueError` |
| [158](backend/app/features/qualtrack/chat/attachment_qa.py#L158) | `run_query.category_key(value)` | Calls: `' '.join(value.split()).casefold`, `' '.join`, `value.split` |
| [220](backend/app/features/qualtrack/chat/attachment_qa.py#L220) | `search(index, session, rows, text, documents, limit=6)` | Calls: `tokens`, `len`, `Counter`, `index.encode`, `closing`, `store.database`, `db.execute`, `np.frombuffer`, `sorted`, `by_id.keys`, `saved.keys`, `range`, `min`, `saved.update` (+11 others) |
| [279](backend/app/features/qualtrack/chat/attachment_qa.py#L279) | `direct_answer(chatbot, message, sources=())` | Calls: `chatbot.result`, `InsightFilters`, `list` |
| [283](backend/app/features/qualtrack/chat/attachment_qa.py#L283) | `explicit_frequency(chatbot, documents, tables, question)` | Calls: `re.fullmatch`, `question.strip`, `normalized_label`, `json.loads`, `len`, `Query`, `closing`, `store.database`, `run_query`, `direct_answer`, `str(value).strip`, `str`, `', '.join` |
| [291](backend/app/features/qualtrack/chat/attachment_qa.py#L291) | `explicit_frequency.normalized_label(label)` | Calls: `' '.join`, `re.findall`, `label.casefold` |
| [322](backend/app/features/qualtrack/chat/attachment_qa.py#L322) | `prepare(chatbot, session, ids, question, raw_filters, history)` | Calls: `closing`, `store.database`, `store.owned_documents`, `len`, `ValueError`, `documents.items`, `PurePosixPath`, `review_attachment`, `log.debug`, `store.records`, `enumerate`, `tokens`, `explicit_frequency`, `sorted` (+24 others) |
| [341](backend/app/features/qualtrack/chat/attachment_qa.py#L341) | `prepare.rank(items, description)` | Calls: `sorted` |
| [344](backend/app/features/qualtrack/chat/attachment_qa.py#L344) | `prepare.doc_name(row)` | Calls: No direct calls. |
| [355](backend/app/features/qualtrack/chat/attachment_qa.py#L355) | `prepare.relevance(column)` | Calls: `len`, `tokens`, `column.get('review', {}).get`, `column.get` |
| [425](backend/app/features/qualtrack/chat/attachment_qa.py#L425) | `prepare.entry(row, source, text, kind='extracted_text')` | Calls: `doc_name` |
| [466](backend/app/features/qualtrack/chat/attachment_qa.py#L466) | `answer(chatbot, question, prepared)` | Calls: `len`, `store.dumps`, `references.append`, `complete`, `chatbot.result`, `InsightFilters`, `tracker.get`, `source.items`, `' '.join`, `dict.fromkeys` |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [246](backend/app/features/qualtrack/chat/attachment_qa.py#L246) | `search` | `key` | `lambda key: (-matches.get(key, 0), key)` |
| [269](backend/app/features/qualtrack/chat/attachment_qa.py#L269) | `search` | `key` | `lambda key: (-ranks[key], key)` |
| [342](backend/app/features/qualtrack/chat/attachment_qa.py#L342) | `prepare.rank` | `key` | `lambda row: -len(tokens(description(row)) & question_words)` |
| [360](backend/app/features/qualtrack/chat/attachment_qa.py#L360) | `prepare` | `key` | `lambda row: -(len(tokens(row['source'] + ' ' + doc_name(row)) & question_words) + max((relevance(column) for column in json.loads(row['columns'])), default=0))` |
| [364](backend/app/features/qualtrack/chat/attachment_qa.py#L364) | `prepare` | `rank` | `lambda row: row['source'] + doc_name(row)` |
| [368](backend/app/features/qualtrack/chat/attachment_qa.py#L368) | `prepare` | `key` | `lambda column: -relevance(column)` |
| [380](backend/app/features/qualtrack/chat/attachment_qa.py#L380) | `prepare` | `key` | `lambda table: len(table['columns'])` |

#### `backend/app/features/qualtrack/chat/attachment_store.py`

[attachment_store.py](backend/app/features/qualtrack/chat/attachment_store.py) ? 304 lines.

**Internal imports** [app.core.paths](backend/app/core/paths.py), [app.features.qualtrack.chat.attachment_extract](backend/app/features/qualtrack/chat/attachment_extract.py)

**Imported by** [backend/app/features/qualtrack/chat/attachment_qa.py](backend/app/features/qualtrack/chat/attachment_qa.py), [backend/app/features/qualtrack/chat/routes.py](backend/app/features/qualtrack/chat/routes.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

**Other imports** `contextlib`, `hashlib`, `json`, `re`, `shutil`, `sqlite3`, `threading`, `uuid`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [51](backend/app/features/qualtrack/chat/attachment_store.py#L51) | `dumps(value)` | Calls: `json.dumps` |
| [55](backend/app/features/qualtrack/chat/attachment_store.py#L55) | `database(*, readonly=False, vectors=False, initialize=False)` | Calls: `DATA.mkdir`, `sqlite3.connect`, `filename.as_uri`, `db.execute`, `(DATA / 'attachment_vectors.db').as_uri`, `db.executescript`, `db.close` |
| [80](backend/app/features/qualtrack/chat/attachment_store.py#L80) | `asset_directory(document_id)` | Calls: `UUID` |
| [84](backend/app/features/qualtrack/chat/attachment_store.py#L84) | `delete_directory(directory)` | Calls: `(DATA / 'attachments').resolve`, `directory.is_symlink`, `directory.resolve`, `ValueError`, `directory.is_dir`, `shutil.rmtree` |
| [92](backend/app/features/qualtrack/chat/attachment_store.py#L92) | `description(row)` | Calls: `json.loads` |
| [97](backend/app/features/qualtrack/chat/attachment_store.py#L97) | `find_duplicate(db, session, digest)` | Calls: `db.execute('SELECT * FROM documents WHERE session = ? AND sha256 = ?', (session, digest...`, `db.execute` |
| [101](backend/app/features/qualtrack/chat/attachment_store.py#L101) | `duplicate(session, data, extension)` | Calls: `(DATA / 'attachments.db').is_file`, `closing`, `database`, `find_duplicate`, `hashlib.sha256(data).hexdigest`, `hashlib.sha256`, `description` |
| [109](backend/app/features/qualtrack/chat/attachment_store.py#L109) | `display_value(value)` | Calls: `str` |
| [113](backend/app/features/qualtrack/chat/attachment_store.py#L113) | `chunks(elements)` | Group nearby prose by section, and keep spreadsheet row references useful. Calls: `re.sub`, `flush`, `' \| '.join`, `map`, `range`, `len`, `'\n'.join`, `text.strip`, `sum`, `current.append` |
| [119](backend/app/features/qualtrack/chat/attachment_store.py#L119) | `chunks.flush()` | Calls: `'\n'.join`, `current.clear` |
| [159](backend/app/features/qualtrack/chat/attachment_store.py#L159) | `write_table(db, document_id, number, entry)` | Calls: `UUID`, `enumerate`, `numeric`, `all`, `any`, `isinstance`, `len`, `str(value).strip().casefold`, `str(value).strip`, `str`, `columns.append`, `', '.join`, `db.execute`, `range` (+3 others) |
| [183](backend/app/features/qualtrack/chat/attachment_store.py#L183) | `save(session, filename, extension, data, extracted)` | Calls: `hashlib.sha256(data).hexdigest`, `hashlib.sha256`, `str`, `uuid4`, `asset_directory`, `closing`, `database`, `db.execute`, `find_duplicate`, `description`, `db.execute('SELECT COUNT(*) FROM documents WHERE session = ?', (session,)).fetchone`, `ValueError`, `directory.mkdir`, `(directory / original).write_bytes` (+10 others) |
| [228](backend/app/features/qualtrack/chat/attachment_store.py#L228) | `with_table_savepoint(db, document_id, number, table)` | Calls: `db.execute`, `write_table` |
| [239](backend/app/features/qualtrack/chat/attachment_store.py#L239) | `table_name(name)` | Calls: `re.fullmatch`, `ValueError` |
| [245](backend/app/features/qualtrack/chat/attachment_store.py#L245) | `remove(db, session, document_id)` | Calls: `db.execute('SELECT id FROM documents WHERE session = ? AND id = ?', (session, document_...`, `db.execute`, `table_name` |
| [257](backend/app/features/qualtrack/chat/attachment_store.py#L257) | `delete(session, document_id)` | Calls: `(DATA / 'attachments.db').is_file`, `closing`, `database`, `db.execute`, `remove`, `delete_directory`, `asset_directory` |
| [268](backend/app/features/qualtrack/chat/attachment_store.py#L268) | `sweep(active_sessions)` | Drop expired sessions and retry removal of directories left by interrupted writes. Calls: `(DATA / 'attachments.db').is_file`, `closing`, `database`, `db.execute`, `active_sessions`, `db.execute('SELECT id, session FROM documents').fetchall`, `remove`, `UUID`, `(DATA / 'attachments').glob`, `directory.is_dir`, `directory.is_symlink`, `re.fullmatch`, `delete_directory` |
| [286](backend/app/features/qualtrack/chat/attachment_store.py#L286) | `owned_documents(db, session, ids)` | Calls: `', '.join`, `db.execute(f'SELECT * FROM documents WHERE session = ? AND id IN ({marks}) ORDER BY fil...`, `db.execute` |
| [292](backend/app/features/qualtrack/chat/attachment_store.py#L292) | `records(db, table, ids)` | Calls: `', '.join`, `db.execute(f'SELECT * FROM {table} WHERE document_id IN ({marks})', ids).fetchall`, `db.execute` |
| [298](backend/app/features/qualtrack/chat/attachment_store.py#L298) | `image_preview(session, ids, asset_id)` | Calls: `closing`, `database`, `owned_documents`, `db.execute('SELECT * FROM document_assets WHERE id = ?', (asset_id,)).fetchone`, `db.execute`, `(asset_directory(asset['document_id']) / asset['preview']).read_bytes`, `asset_directory` |

#### `backend/app/features/qualtrack/chat/index.py`

[index.py](backend/app/features/qualtrack/chat/index.py) ? 77 lines.

**Internal imports** [app.core.paths](backend/app/core/paths.py)

**Imported by** [backend/app/features/qualtrack/chat/worker.py](backend/app/features/qualtrack/chat/worker.py)

**Other imports** `contextlib`, `hashlib`, `numpy`, `os`, `pathlib`, `re`, `sentence_transformers`, `sqlite3`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [13](backend/app/features/qualtrack/chat/index.py#L13) | `class ComplaintIndex()` | No annotated fields. |
| [14](backend/app/features/qualtrack/chat/index.py#L14) | `ComplaintIndex.__init__(self)` | Calls: `Path`, `os.getenv`, `self.model_path.joinpath('config.json').is_file`, `self.model_path.joinpath`, `self.model_path.resolve`, `self.model_path.joinpath('config.json').stat`, `str` |
| [21](backend/app/features/qualtrack/chat/index.py#L21) | `ComplaintIndex.encode(self, texts)` | Calls: `SentenceTransformer`, `str`, `self.model.encode` |
| [29](backend/app/features/qualtrack/chat/index.py#L29) | `ComplaintIndex.semantic_scores(self, query, records)` | Calls: `hashlib.sha256(f'{self.identity}\n{value}'.encode()).hexdigest`, `hashlib.sha256`, `f'{self.identity}\n{value}'.encode`, `texts.items`, `INDEX_PATH.parent.mkdir`, `closing`, `sqlite3.connect`, `db.execute`, `signatures.get`, `np.frombuffer`, `range`, `len`, `zip`, `self.encode` (+5 others) |
| [57](backend/app/features/qualtrack/chat/index.py#L57) | `ComplaintIndex.search(self, query, records, limit=6)` | Calls: `set`, `re.findall`, `query.casefold`, `record['search_text'].casefold`, `len`, `self.semantic_scores(query, records).items`, `self.semantic_scores`, `print`, `type`, `enumerate`, `sorted`, `scores.items`, `combined.get` |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [74](backend/app/features/qualtrack/chat/index.py#L74) | `ComplaintIndex.search` | `key` | `lambda item: -item[1]` |

#### `backend/app/features/qualtrack/chat/queries.py`

[queries.py](backend/app/features/qualtrack/chat/queries.py) ? 351 lines.

**Internal imports** [app.database.session](backend/app/database/session.py), [app.features.qualtrack.chat.analysis](backend/app/features/qualtrack/chat/analysis.py), [app.features.qualtrack.chat.worker](backend/app/features/qualtrack/chat/worker.py), [app.features.qualtrack.filters](backend/app/features/qualtrack/filters.py), [app.features.qualtrack.insights](backend/app/features/qualtrack/insights.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py)

**Imported by** [backend/app/features/qualtrack/chat/worker.py](backend/app/features/qualtrack/chat/worker.py), [backend/tests/test_chat_analysis.py](backend/tests/test_chat_analysis.py), [backend/tests/test_relational_intake.py](backend/tests/test_relational_intake.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

**Other imports** `datetime`, `json`, `pydantic`, `re`, `sqlalchemy`, `typing`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [19](backend/app/features/qualtrack/chat/queries.py#L19) | `class ChatFilters(InsightFilters)` | `model: FilterText \| None`; `models: list[FilterText]`; `car_line: FilterText \| None`; `vin: str \| None`; `complaint_id: int \| None`; `max_kms: float \| None`; `min_kms: float \| None` |
| [29](backend/app/features/qualtrack/chat/queries.py#L29) | `class ChatPlan(BaseModel)` | `action: Literal['count', 'breakdown', 'list', 'search', 'summarize', 'clarify']`; `filters: ChatFilters`; `group: Literal['shop', 'priority', 'status', 'aggregate', 'month', 'model', 'issue'] \| None`; `terms: str`; `show_complaints: bool \| None` |
| [37](backend/app/features/qualtrack/chat/queries.py#L37) | `show_complaint_table(plan, question)` | Calls: `bool`, `re.search` |
| [47](backend/app/features/qualtrack/chat/queries.py#L47) | `normalize_vehicle_scope(plan, question, models)` | Calls: `re.search`, `re.escape`, `len`, `plan.model_copy`, `plan.filters.model_copy` |
| [59](backend/app/features/qualtrack/chat/queries.py#L59) | `merge_scope(dashboard, requested)` | Calls: `requested.model_dump`, `getattr`, `str(values[key]).casefold`, `str`, `str(selected).casefold`, `ValueError`, `compare`, `values.get`, `ChatFilters.model_validate` |
| [76](backend/app/features/qualtrack/chat/queries.py#L76) | `filtered_query(columns, filters)` | Calls: `insight_conditions`, `filters.model_copy`, `conditions.append`, `func.lower`, `filters.aggregate.strip().lower`, `filters.aggregate.strip`, `or_`, `func.trim`, `name.casefold`, `Complaint.car_line.icontains`, `complaint_query(*columns).where`, `complaint_query` |
| [96](backend/app/features/qualtrack/chat/queries.py#L96) | `complaint_records(db, filters, limit=None)` | Calls: `filtered_query([Complaint, QualityTask.shop, QualityTask.status], filters).order_by`, `filtered_query`, `Complaint.escalated_on.desc().nulls_last`, `Complaint.escalated_on.desc`, `Complaint.id.desc`, `statement.limit`, `shop_names`, `db.execute`, `key.replace('_', ' ').title`, `key.replace`, `issue.finding`, `records.append`, `issue.escalated_on.strftime`, `shops.get` (+4 others) |
| [125](backend/app/features/qualtrack/chat/queries.py#L125) | `breakdown(db, filters, group)` | Calls: `shop_names`, `func.count`, `count.desc`, `db.execute`, `filtered_query([column, count], filters).group_by(column).order_by`, `filtered_query([column, count], filters).group_by`, `filtered_query`, `labels.get` |
| [140](backend/app/features/qualtrack/chat/queries.py#L140) | `answer_facts(plan, filters, analysis, groups)` | Render statistical claims from computed values, with model-selected emphasis. Calls: `', '.join`, `date.fromisoformat`, `item['label'].startswith`, `max`, `top['label'].lower`, `set`, `observations.append`, `compared.add`, `len`, `observations.extend`, `list`, `dict.fromkeys` |
| [182](backend/app/features/qualtrack/chat/queries.py#L182) | `class AskQualtrack()` | No annotated fields. |
| [183](backend/app/features/qualtrack/chat/queries.py#L183) | `AskQualtrack.__init__(self, base_url, index)` | Calls: No direct calls. |
| [187](backend/app/features/qualtrack/chat/queries.py#L187) | `AskQualtrack.plan(self, question, history, dashboard, coverage, models=(), shops=None)` | Calls: `json.dumps`, `date.today().isoformat`, `date.today`, `list`, `dashboard.model_dump_json`, `complete`, `json.loads`, `isinstance`, `raw.get`, `raw['filters'].pop`, `normalize_vehicle_scope`, `ChatPlan.model_validate`, `ChatPlan` |
| [228](backend/app/features/qualtrack/chat/queries.py#L228) | `AskQualtrack.ask(self, question, raw_filters, history)` | Calls: `InsightFilters.model_validate`, `SessionLocal`, `db.execute(select(func.min(Complaint.escalated_on), func.max(Complaint.escalated_on))).one`, `db.execute`, `select`, `func.min`, `func.max`, `shop_names`, `db.scalars(select(MODEL).select_from(Complaint).join(Vehicle).distinct().order_by(MODEL...`, `db.scalars`, `select(MODEL).select_from(Complaint).join(Vehicle).distinct().order_by`, `select(MODEL).select_from(Complaint).join(Vehicle).distinct`, `select(MODEL).select_from(Complaint).join`, `select(MODEL).select_from` (+44 others) |
| [336](backend/app/features/qualtrack/chat/queries.py#L336) | `AskQualtrack.result(answer, filters, *, sources=None, groups=None, total=None, warning=None)` | `@staticmethod` ? Calls: `filters.model_dump`, `row.items` |
| [344](backend/app/features/qualtrack/chat/queries.py#L344) | `class ActionSummary(BaseModel)` | `complaint_id: int`; `summary: str` |
| [349](backend/app/features/qualtrack/chat/queries.py#L349) | `class ChatNarrative(BaseModel)` | `observation_ids: list[int]`; `actions: list[ActionSummary]` |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [156](backend/app/features/qualtrack/chat/queries.py#L156) | `answer_facts` | `key` | `lambda item: item['count']` |
| [287](backend/app/features/qualtrack/chat/queries.py#L287) | `AskQualtrack.ask` | `key` | `lambda row: (not bool(row['actions']), not row['classified'], -issue_counts[row['issue_category']])` |

#### `backend/app/features/qualtrack/chat/routes.py`

[routes.py](backend/app/features/qualtrack/chat/routes.py) ? 186 lines.

**Internal imports** [app.features.qualtrack.chat](backend/app/features/qualtrack/chat/__init__.py), [app.features.qualtrack.chat.attachment_extract](backend/app/features/qualtrack/chat/attachment_extract.py), [app.features.qualtrack.chat.attachment_store](backend/app/features/qualtrack/chat/attachment_store.py), [app.features.qualtrack.insights](backend/app/features/qualtrack/insights.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py), [app.runtime.model_runtime](backend/app/runtime/model_runtime.py)

**Imported by** [backend/app/features/qualtrack/routes.py](backend/app/features/qualtrack/routes.py)

**Other imports** `asyncio`, `contextlib`, `fastapi`, `logging`, `pathlib`, `pydantic`, `typing`, `uuid`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [20](backend/app/features/qualtrack/chat/routes.py#L20) | `active_sessions()` | Calls: `qualtrack_runtime.expire_leases`, `str` |
| [26](backend/app/features/qualtrack/chat/routes.py#L26) | `async sweep_expired()` | Calls: `asyncio.to_thread`, `log.exception`, `asyncio.sleep` |
| [36](backend/app/features/qualtrack/chat/routes.py#L36) | `async attachment_lifecycle(_app)` | `@asynccontextmanager` ? Calls: `asyncio.create_task`, `sweep_expired`, `task.cancel`, `suppress`, `asyncio.to_thread`, `log.exception` |
| [53](backend/app/features/qualtrack/chat/routes.py#L53) | `class ChatTurn(BaseModel)` | `role: Literal['user', 'assistant']`; `content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=900)]` |
| [58](backend/app/features/qualtrack/chat/routes.py#L58) | `class ChatRequest(BaseModel)` | `session_id: UUID`; `question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=700)]`; `filters: InsightFilters`; `history: list[ChatTurn]`; `attachment_ids: list[UUID]` |
| [67](backend/app/features/qualtrack/chat/routes.py#L67) | `begin_session(token: UUID)` | `@router.post('/chat/sessions/{token}')` ? Calls: `open_chat_session`, `router.post` |
| [72](backend/app/features/qualtrack/chat/routes.py#L72) | `renew_session(token: UUID)` | `@router.post('/chat/sessions/{token}/heartbeat')` ? Calls: `qualtrack_runtime.lease`, `router.post` |
| [77](backend/app/features/qualtrack/chat/routes.py#L77) | `end_session(token: UUID)` | `@router.post('/chat/sessions/{token}/end', status_code=204)` ? Calls: `qualtrack_runtime.release_lease`, `attachments.sweep`, `router.post` |
| [83](backend/app/features/qualtrack/chat/routes.py#L83) | `upload_attachment(token: UUID, file: UploadFile)` | `@router.post('/chat/sessions/{token}/attachments', status_code=201)` ? Calls: `qualtrack_runtime.check_lease`, `PurePosixPath`, `(file.filename or '').replace`, `len`, `any`, `ord`, `HTTPException`, `PurePosixPath(filename).suffix.casefold`, `file.file.read`, `str`, `attachments.duplicate`, `extract`, `log.exception`, `detail.startswith` (+5 others) |
| [132](backend/app/features/qualtrack/chat/routes.py#L132) | `remove_attachment(token: UUID, document_id: UUID)` | `@router.delete('/chat/sessions/{token}/attachments/{document_id}', status_code=204)` ? Calls: `qualtrack_runtime.check_lease`, `attachments.delete`, `str`, `router.delete` |
| [137](backend/app/features/qualtrack/chat/routes.py#L137) | `verify_attachments(token, session, ids)` | Calls: `qualtrack_runtime.check_lease`, `(attachments.DATA / 'attachments.db').is_file`, `HTTPException`, `closing`, `attachments.database`, `len`, `attachments.owned_documents` |
| [147](backend/app/features/qualtrack/chat/routes.py#L147) | `ask(request: ChatRequest)` | `@router.post('/chat')` ? Calls: `request.filters.model_dump`, `turn.model_dump`, `tuple`, `dict.fromkeys`, `map`, `qualtrack_runtime.call`, `str`, `verify_attachments`, `prepared.pop`, `attachments.image_preview`, `asset.pop`, `vision_runtime.call`, `prepared['evidence'].insert`, `prepared['warnings'].append` (+2 others) |

#### `backend/app/features/qualtrack/chat/worker.py`

[worker.py](backend/app/features/qualtrack/chat/worker.py) ? 55 lines.

**Internal imports** [app.features.qualtrack.chat](backend/app/features/qualtrack/chat/__init__.py), [app.features.qualtrack.chat.attachment_qa](backend/app/features/qualtrack/chat/attachment_qa.py), [app.features.qualtrack.chat.index](backend/app/features/qualtrack/chat/index.py), [app.features.qualtrack.chat.queries](backend/app/features/qualtrack/chat/queries.py)

**Imported by** [backend/app/features/qualtrack/chat/attachment_qa.py](backend/app/features/qualtrack/chat/attachment_qa.py), [backend/app/features/qualtrack/chat/queries.py](backend/app/features/qualtrack/chat/queries.py), [backend/app/runtime/model_runtime.py](backend/app/runtime/model_runtime.py)

**Other imports** `functools`, `json`, `traceback`, `urllib.request`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [10](backend/app/features/qualtrack/chat/worker.py#L10) | `complete(base_url, messages, max_tokens, structured=False, *, temperature=0.1, timeout=90)` | Calls: `Request`, `json.dumps(payload).encode`, `json.dumps`, `urlopen`, `json.load(response)['choices'][0]['message'].get`, `json.load`, `(content or '').strip` |
| [24](backend/app/features/qualtrack/chat/worker.py#L24) | `worker_main(connection, base_url)` | Calls: `AskQualtrack`, `ComplaintIndex`, `partial`, `connection.send`, `traceback.print_exc`, `connection.recv`, `operations[name]`, `str` |

#### `backend/app/features/qualtrack/complaints.py`

[complaints.py](backend/app/features/qualtrack/complaints.py) ? 374 lines.

**Internal imports** [app.database.session](backend/app/database/session.py), [app.features.qualtrack.advanced_insights](backend/app/features/qualtrack/advanced_insights.py), [app.features.qualtrack.filters](backend/app/features/qualtrack/filters.py), [app.features.qualtrack.insights](backend/app/features/qualtrack/insights.py), [app.features.qualtrack.intake.parser](backend/app/features/qualtrack/intake/parser.py), [app.features.qualtrack.intake.records](backend/app/features/qualtrack/intake/records.py), [app.features.qualtrack.intake.workbooks](backend/app/features/qualtrack/intake/workbooks.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py), [app.features.qualtrack.vehicle_history](backend/app/features/qualtrack/vehicle_history.py), [app.shared.vehicles.positions](backend/app/shared/vehicles/positions.py)

**Imported by** [backend/app/features/qualtrack/one_pager/routes.py](backend/app/features/qualtrack/one_pager/routes.py), [backend/app/features/qualtrack/routes.py](backend/app/features/qualtrack/routes.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py)

**Other imports** `datetime`, `fastapi`, `fastapi.responses`, `io`, `openpyxl`, `openpyxl.cell`, `openpyxl.cell.cell`, `pydantic`, `sqlalchemy`, `sqlalchemy.exc`, `sqlalchemy.orm`, `sqlalchemy.orm.exc`, `typing`, `urllib.parse`, `uuid`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [39](backend/app/features/qualtrack/complaints.py#L39) | `upload_complaints(db: Database, file: UploadFile)` | `@router.post('/complaints/import', status_code=201, dependencies=[Depends(require_enabled)])` ? Calls: `(file.filename or '').replace('\\', '/').rsplit`, `(file.filename or '').replace`, `filename.lower().endswith`, `filename.lower`, `HTTPException`, `file.file.read`, `len`, `upload_tracker`, `router.post`, `Depends` |
| [49](backend/app/features/qualtrack/complaints.py#L49) | `complaint_statement(view)` | Calls: `case`, `len`, `complaint_query`, `statement.where`, `QualityTask.id.is_`, `QualityTask.id.is_not`, `statement.order_by`, `Complaint.id.desc` |
| [60](backend/app/features/qualtrack/complaints.py#L60) | `insights(db: Database, filters: Annotated[InsightFilters, Query()])` | `@router.get('/insights', dependencies=[Depends(require_enabled)])` ? Calls: `Query`, `complaint_insights`, `router.get`, `Depends` |
| [65](backend/app/features/qualtrack/complaints.py#L65) | `insights_report(db: Database, filters: Annotated[InsightFilters, Query()])` | `@router.get('/insights/report', dependencies=[Depends(require_enabled)])` ? Calls: `Query`, `report_insights`, `advanced_analysis`, `router.get`, `Depends` |
| [71](backend/app/features/qualtrack/complaints.py#L71) | `class ComplaintFilters(InsightFilters, ComplaintTextFilters)` | `view: ComplaintView`; `p2_metric: Literal['failure_modes', 'failure_waterfall', 'new_known', 'asd', 'raybg', 'mce', 'warranty', 'mode'] \| None`; `p2_bucket: str`; `p2_period: str` |
| [78](backend/app/features/qualtrack/complaints.py#L78) | `class ComplaintPageFilters(ComplaintFilters)` | `offset: int` |
| [82](backend/app/features/qualtrack/complaints.py#L82) | `filtered_complaints(db, filters)` | Calls: `filters.model_copy`, `complaint_statement(filters.view).where`, `complaint_statement`, `insight_conditions`, `complaint_text_conditions`, `InsightFilters.model_validate`, `filters.model_dump`, `advanced_analysis`, `selections.get`, `set`, `statement.where`, `Complaint.id.in_`, `sorted` |
| [94](backend/app/features/qualtrack/complaints.py#L94) | `public_complaint(complaint, shop, status)` | Calls: No direct calls. |
| [107](backend/app/features/qualtrack/complaints.py#L107) | `list_complaints(db: Database, filters: Annotated[ComplaintPageFilters, Query()])` | `@router.get('/complaints', dependencies=[Depends(require_enabled)])` ? Calls: `Query`, `filtered_complaints`, `db.scalar`, `select(func.count()).select_from`, `select`, `func.count`, `statement.order_by(None).subquery`, `statement.order_by`, `db.execute(statement.offset(filters.offset).limit(PAGE_SIZE)).all`, `db.execute`, `statement.offset(filters.offset).limit`, `statement.offset`, `vehicle_summaries`, `public_complaint` (+3 others) |
| [118](backend/app/features/qualtrack/complaints.py#L118) | `class ManualIssueInput(BaseModel)` | `request_id: UUID`; `shop: Shop`; `model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]`; `complaint: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]`; `aggregate: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]`; `priority: Priority \| None`; `escalation_date: date`; `mileage_km: float \| None`; `vehicle_age_days: int \| None` Metadata: `model_config` |
| [133](backend/app/features/qualtrack/complaints.py#L133) | `create_manual_issue(payload: ManualIssueInput, db: Database)` | `@router.post('/complaints', status_code=201, dependencies=[Depends(require_enabled)])` ? Calls: `begin_write`, `str`, `PRIORITIES.get`, `shop_names`, `payload.escalation_date.isoformat`, `row_fingerprint`, `normalized`, `fields.items`, `db.scalar`, `select(Complaint).where`, `select`, `HTTPException`, `public_complaint`, `apply_snapshot` (+8 others) |
| [169](backend/app/features/qualtrack/complaints.py#L169) | `list_imports(db: Database)` | `@router.get('/complaints/imports', dependencies=[Depends(require_enabled)])` ? Calls: `db.scalars`, `select(ComplaintImport).order_by(ComplaintImport.id.desc()).limit`, `select(ComplaintImport).order_by`, `select`, `ComplaintImport.id.desc`, `router.get`, `Depends` |
| [177](backend/app/features/qualtrack/complaints.py#L177) | `download_workbook(workbook_id: int, db: Database)` | `@router.get('/complaints/workbooks/{workbook_id}', dependencies=[Depends(require_enabled)])` ? Calls: `db.get`, `HTTPException`, `spreadsheet_response`, `router.get`, `Depends` |
| [185](backend/app/features/qualtrack/complaints.py#L185) | `list_review(db: Database, offset: Annotated[int, Query(ge=0)]=0)` | `@router.get('/complaints/review', dependencies=[Depends(require_enabled)])` ? Calls: `Query`, `select(func.min(ComplaintSourceRow.id).label('id')).where(ComplaintSourceRow.outcome ==...`, `select(func.min(ComplaintSourceRow.id).label('id')).where`, `select`, `func.min(ComplaintSourceRow.id).label`, `func.min`, `db.scalar`, `select(func.count()).select_from`, `func.count`, `db.execute(select(ComplaintSourceRow, ComplaintImport.filename).options(selectinload(Co...`, `db.execute`, `select(ComplaintSourceRow, ComplaintImport.filename).options(selectinload(ComplaintSour...`, `select(ComplaintSourceRow, ComplaintImport.filename).options`, `selectinload` (+7 others) |
| [207](backend/app/features/qualtrack/complaints.py#L207) | `class ReviewDecision(BaseModel)` | `action: Literal['update', 'keep_separate']`; `complaint_id: int \| None`; `expected_fingerprint: str \| None` Metadata: `model_config` |
| [215](backend/app/features/qualtrack/complaints.py#L215) | `ReviewDecision.check_target(self)` | `@model_validator(mode='after')` ? Calls: `ValueError`, `model_validator` |
| [225](backend/app/features/qualtrack/complaints.py#L225) | `review_complaint(row_id: int, decision: ReviewDecision, db: Database)` | `@router.post('/complaints/review/{row_id}', dependencies=[Depends(require_enabled)])` ? Calls: `resolve_review`, `router.post`, `Depends` |
| [229](backend/app/features/qualtrack/complaints.py#L229) | `spreadsheet_response(contents, filename)` | Calls: `Response`, `quote` |
| [235](backend/app/features/qualtrack/complaints.py#L235) | `export_complaints(db: Database, filters: Annotated[ComplaintFilters, Query()])` | `@router.get('/complaints/export.xlsx', dependencies=[Depends(require_enabled)])` ? Calls: `Query`, `db.execute(filtered_complaints(db, filters)).all`, `db.execute`, `filtered_complaints`, `shop_names`, `normalized`, `key.startswith`, `columns.setdefault`, `Workbook`, `workbook.create_sheet`, `sheet.append`, `columns.values`, `complaint.fields.items`, `raw.get` (+14 others) |
| [273](backend/app/features/qualtrack/complaints.py#L273) | `class ComplaintVehicleEdit(BaseModel)` | `version: int`; `vehicle_model: Annotated[str, StringConstraints(max_length=80)] \| None`; `defect_position: InspectionPosition \| None`; `position_preview: Annotated[str, StringConstraints(max_length=MAX_PREVIEW_LENGTH)] \| None` Metadata: `model_config` |
| [282](backend/app/features/qualtrack/complaints.py#L282) | `existing_complaint(db, complaint_id)` | Calls: `db.get`, `HTTPException` |
| [290](backend/app/features/qualtrack/complaints.py#L290) | `get_complaint(complaint_id: int, db: Database)` | `@router.get('/complaints/{complaint_id}', dependencies=[Depends(require_enabled)])` ? Calls: `db.execute(complaint_statement('all').where(Complaint.id == complaint_id)).one_or_none`, `db.execute`, `complaint_statement('all').where`, `complaint_statement`, `HTTPException`, `public_complaint`, `vehicle_summaries(db, [row[0].vin]).get`, `vehicle_summaries`, `router.get`, `Depends` |
| [300](backend/app/features/qualtrack/complaints.py#L300) | `complaint_vehicle_history(complaint_id: int, db: Database)` | `@router.get('/complaints/{complaint_id}/vehicle-history', dependencies=[Depends(require_enabled)])` ? Calls: `existing_complaint`, `HTTPException`, `vehicle_history`, `router.get`, `Depends` |
| [307](backend/app/features/qualtrack/complaints.py#L307) | `complaint_vehicle_model(complaint)` | Calls: `matching_vehicle_model` |
| [311](backend/app/features/qualtrack/complaints.py#L311) | `public_vehicle_position(complaint, row)` | Calls: `complaint_vehicle_model`, `position.get` |
| [331](backend/app/features/qualtrack/complaints.py#L331) | `get_complaint_vehicle_position(complaint_id: int, db: Database)` | `@router.get('/complaints/{complaint_id}/vehicle-position', dependencies=[Depends(require_enabled)])` ? Calls: `existing_complaint`, `public_vehicle_position`, `db.get`, `router.get`, `Depends` |
| [337](backend/app/features/qualtrack/complaints.py#L337) | `save_complaint_vehicle_position(complaint_id: int, payload: ComplaintVehicleEdit, db: Database)` | `@router.put('/complaints/{complaint_id}/vehicle-position', dependencies=[Depends(require_enabled)])` ? Calls: `existing_complaint`, `db.get`, `HTTPException`, `complaint_vehicle_model`, `payload.defect_position.model_dump`, `public_vehicle_position`, `position_values`, `ComplaintVehiclePosition`, `db.add`, `values.items`, `setattr`, `db.commit`, `db.rollback`, `db.refresh` (+2 others) |
| [369](backend/app/features/qualtrack/complaints.py#L369) | `get_complaint_vehicle_image(complaint_id: int, db: Database)` | `@router.get('/complaints/{complaint_id}/vehicle-position/image', dependencies=[Depends(require_enabled)])` ? Calls: `existing_complaint`, `db.get`, `complaint_vehicle_model`, `HTTPException`, `Response`, `router.get`, `Depends` |

#### `backend/app/features/qualtrack/filters.py`

[filters.py](backend/app/features/qualtrack/filters.py) ? 55 lines.

**Internal imports** [app.features.qualtrack.models](backend/app/features/qualtrack/models.py)

**Imported by** [backend/app/features/qualtrack/chat/queries.py](backend/app/features/qualtrack/chat/queries.py), [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/app/features/qualtrack/insights.py](backend/app/features/qualtrack/insights.py), [backend/app/features/qualtrack/tasks.py](backend/app/features/qualtrack/tasks.py)

**Other imports** `datetime`, `pydantic`, `sqlalchemy`, `typing`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [12](backend/app/features/qualtrack/filters.py#L12) | `class EscalationDates(BaseModel)` | `date_from: date \| None`; `date_to: date \| None` |
| [17](backend/app/features/qualtrack/filters.py#L17) | `EscalationDates.date_order(self)` | `@model_validator(mode='after')` ? Calls: `ValueError`, `model_validator` |
| [23](backend/app/features/qualtrack/filters.py#L23) | `class ComplaintTextFilters(BaseModel)` | `car_line: FilterText \| None`; `model: FilterText \| None`; `reason: FilterText \| None`; `search: FilterText \| None`; `vin: FilterText \| None` |
| [31](backend/app/features/qualtrack/filters.py#L31) | `escalation_date_conditions(filters)` | Calls: `conditions.append` |
| [40](backend/app/features/qualtrack/filters.py#L40) | `complaint_text_conditions(filters, *extra_search)` | Calls: `conditions.append`, `column.icontains`, `or_` |

#### `backend/app/features/qualtrack/insights.py`

[insights.py](backend/app/features/qualtrack/insights.py) ? 171 lines.

**Internal imports** [app.features.qualtrack.filters](backend/app/features/qualtrack/filters.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py)

**Imported by** [backend/app/features/qualtrack/advanced_insights.py](backend/app/features/qualtrack/advanced_insights.py), [backend/app/features/qualtrack/chat/attachment_qa.py](backend/app/features/qualtrack/chat/attachment_qa.py), [backend/app/features/qualtrack/chat/queries.py](backend/app/features/qualtrack/chat/queries.py), [backend/app/features/qualtrack/chat/routes.py](backend/app/features/qualtrack/chat/routes.py), [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py), [backend/tests/test_chat_analysis.py](backend/tests/test_chat_analysis.py)

**Other imports** `collections`, `datetime`, `pydantic`, `sqlalchemy`, `typing`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [13](backend/app/features/qualtrack/insights.py#L13) | `class InsightFilters(EscalationDates)` | `shop: Shop \| Literal['unassigned'] \| None`; `priority: Priority \| Literal['other'] \| None`; `status: Status \| Literal['unassigned'] \| None`; `month: str \| None`; `aggregate: str \| None`; `vehicle: str \| None`; `aggregate_group: str \| None`; `production_batch: str \| None` |
| [39](backend/app/features/qualtrack/insights.py#L39) | `insight_conditions(filters)` | Calls: `escalation_date_conditions`, `conditions.append`, `field.is_` |
| [58](backend/app/features/qualtrack/insights.py#L58) | `fiscal_year(month)` | Calls: `map`, `month.split` |
| [63](backend/app/features/qualtrack/insights.py#L63) | `fiscal_quarter(month)` | Calls: `int` |
| [67](backend/app/features/qualtrack/insights.py#L67) | `month_range(first, last)` | Calls: `map`, `first.split` |
| [74](backend/app/features/qualtrack/insights.py#L74) | `report_insights(db, filters)` | Calls: `sorted`, `groups`, `InsightFilters`, `db.execute(select(func.min(Complaint.escalated_on), func.max(Complaint.escalated_on))).one`, `db.execute`, `select`, `func.min`, `func.max`, `filters.model_copy`, `filters.date_from.isoformat`, `filters.date_to.isoformat`, `list`, `month_range`, `set` (+11 others) |
| [75](backend/app/features/qualtrack/insights.py#L75) | `report_insights.groups(scope, *columns)` | Calls: `db.execute(complaint_query(*columns, func.count()).where(*insight_conditions(scope)).gr...`, `db.execute`, `complaint_query(*columns, func.count()).where(*insight_conditions(scope)).group_by`, `complaint_query(*columns, func.count()).where`, `complaint_query`, `func.count`, `insight_conditions` |
| [110](backend/app/features/qualtrack/insights.py#L110) | `report_insights.averages(counter, key=None)` | Calls: `fiscal_year`, `sum`, `result.append`, `round`, `len` |
| [119](backend/app/features/qualtrack/insights.py#L119) | `report_insights.series(counter)` | Calls: `sorted` |
| [150](backend/app/features/qualtrack/insights.py#L150) | `complaint_insights(db, filters)` | Calls: `dict`, `groups`, `sorted`, `sum`, `statuses.values`, `statuses.items` |
| [151](backend/app/features/qualtrack/insights.py#L151) | `complaint_insights.groups(*columns)` | Calls: `complaint_query(*columns, func.count()).where(*insight_conditions(filters)).group_by`, `complaint_query(*columns, func.count()).where`, `complaint_query`, `func.count`, `insight_conditions`, `db.execute(query).all`, `db.execute` |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [120](backend/app/features/qualtrack/insights.py#L120) | `report_insights.series` | `key` | `lambda key: (-sum((counter[key, m] for m in months)), key)` |
| [160](backend/app/features/qualtrack/insights.py#L160) | `complaint_insights` | `key` | `lambda row: row[0] or 'unknown'` |
| [161](backend/app/features/qualtrack/insights.py#L161) | `complaint_insights` | `key` | `lambda row: (-row[1], row[0].casefold())` |

#### `backend/app/features/qualtrack/intake/__init__.py`

[__init__.py](backend/app/features/qualtrack/intake/__init__.py) ? 1 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/features/qualtrack/intake/classifications.py`

[classifications.py](backend/app/features/qualtrack/intake/classifications.py) ? 66 lines.

**Internal imports** [app.features.qualtrack.intake.parser](backend/app/features/qualtrack/intake/parser.py)

**Imported by** [backend/app/features/qualtrack/intake/records.py](backend/app/features/qualtrack/intake/records.py)

**Other imports** `re`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [11](backend/app/features/qualtrack/intake/classifications.py#L11) | `lookup(fields, *names)` | Calls: `str(fields.get(name) or '').strip`, `str`, `fields.get`, `value.startswith`, `value.casefold` |
| [21](backend/app/features/qualtrack/intake/classifications.py#L21) | `classification(value, aliases)` | Calls: `aliases.get`, `normalized` |
| [25](backend/app/features/qualtrack/intake/classifications.py#L25) | `asd_category(value)` | Calls: `normalized(value).split`, `normalized`, `any`, `'/'.join`, `{'a': 'assembly', 's': 'supplier', 'd': 'design'}.get` |
| [34](backend/app/features/qualtrack/intake/classifications.py#L34) | `mce_category(value)` | Calls: `normalized(value).replace`, `normalized`, `re.fullmatch` |
| [43](backend/app/features/qualtrack/intake/classifications.py#L43) | `parse_classifications(fields)` | Calls: `lookup`, `classification`, `asd_category`, `mce_category` |

#### `backend/app/features/qualtrack/intake/parser.py`

[parser.py](backend/app/features/qualtrack/intake/parser.py) ? 207 lines.

**Internal imports** None.

**Imported by** [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/app/features/qualtrack/intake/classifications.py](backend/app/features/qualtrack/intake/classifications.py), [backend/app/features/qualtrack/intake/records.py](backend/app/features/qualtrack/intake/records.py), [backend/app/features/qualtrack/intake/workbooks.py](backend/app/features/qualtrack/intake/workbooks.py), [backend/app/features/qualtrack/models.py](backend/app/features/qualtrack/models.py), [backend/app/features/qualtrack/vehicle_history.py](backend/app/features/qualtrack/vehicle_history.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py), [backend/tests/test_shop_work.py](backend/tests/test_shop_work.py)

**Other imports** `datetime`, `fastapi`, `hashlib`, `io`, `json`, `openpyxl`, `openpyxl.utils.exceptions`, `re`, `xml.etree.ElementTree`, `zipfile`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [34](backend/app/features/qualtrack/intake/parser.py#L34) | `normalized(value)` | Calls: `' '.join`, `re.findall`, `str(value or '').replace('\u200b', '').casefold`, `str(value or '').replace`, `str` |
| [38](backend/app/features/qualtrack/intake/parser.py#L38) | `display(value)` | Calls: `isinstance`, `any`, `value.date().isoformat`, `value.date`, `value.isoformat`, `str(value).strip`, `str` |
| [46](backend/app/features/qualtrack/intake/parser.py#L46) | `suggested_priority(reason)` | Calls: `normalized`, `re.search` |
| [69](backend/app/features/qualtrack/intake/parser.py#L69) | `car_line_shop(car_line)` | Calls: `normalized(car_line).split`, `normalized`, `CAR_LINE_SHOPS.get`, `' '.join` |
| [74](backend/app/features/qualtrack/intake/parser.py#L74) | `find_trackers(workbook)` | Calls: `enumerate`, `sheet.iter_rows`, `normalized`, `REQUIRED.issubset`, `{'model', 'escalation date'}.issubset`, `headers.intersection`, `display` |
| [86](backend/app/features/qualtrack/intake/parser.py#L86) | `first_value(values, *names)` | Calls: `next`, `values.get` |
| [90](backend/app/features/qualtrack/intake/parser.py#L90) | `detailed_tracker(fields)` | Calls: `normalized`, `bool`, `keys.intersection` |
| [95](backend/app/features/qualtrack/intake/parser.py#L95) | `complaint_values(fields)` | Calls: `normalized`, `fields.items`, `keys.get`, `detailed_tracker`, `re.findall`, `matches[0].title`, `car_line_shop`, `first_value`, `suggested_priority`, `typed_fields` |
| [117](backend/app/features/qualtrack/intake/parser.py#L117) | `parse_date(raw_date)` | Calls: `datetime.fromisoformat(raw_date).date`, `datetime.fromisoformat`, `datetime.strptime(raw_date, pattern).date`, `datetime.strptime` |
| [133](backend/app/features/qualtrack/intake/parser.py#L133) | `typed_fields(fields)` | Calls: `normalized`, `fields.items`, `values.get`, `parse_date`, `number`, `re.search`, `first_value(values, 'vin', 'vin no', 'vin number').strip().upper`, `first_value(values, 'vin', 'vin no', 'vin number').strip`, `first_value`, `next`, `age.is_integer`, `int`, `vin.group`, `external_id.startswith` |
| [138](backend/app/features/qualtrack/intake/parser.py#L138) | `typed_fields.number(*names)` | Calls: `float`, `first_value(values, *names).replace`, `first_value` |
| [157](backend/app/features/qualtrack/intake/parser.py#L157) | `row_fingerprint(keys)` | Calls: `sha256(json.dumps({key: value for key, value in keys.items() if key != 'sr no' and valu...`, `sha256`, `json.dumps({key: value for key, value in keys.items() if key != 'sr no' and value}, sor...`, `json.dumps`, `keys.items` |
| [164](backend/app/features/qualtrack/intake/parser.py#L164) | `read_complaints(data, filename)` | Calls: `ZipFile`, `io.BytesIO`, `sum`, `archive.infolist`, `HTTPException`, `load_workbook`, `list`, `find_trackers`, `max`, `enumerate`, `min`, `sheet.iter_rows`, `display`, `zip` (+11 others) |

#### `backend/app/features/qualtrack/intake/records.py`

[records.py](backend/app/features/qualtrack/intake/records.py) ? 151 lines.

**Internal imports** [app.database.models](backend/app/database/models.py), [app.features.qualtrack.intake.classifications](backend/app/features/qualtrack/intake/classifications.py), [app.features.qualtrack.intake.parser](backend/app/features/qualtrack/intake/parser.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py)

**Imported by** [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/app/features/qualtrack/intake/workbooks.py](backend/app/features/qualtrack/intake/workbooks.py), [backend/app/features/qualtrack/one_pager/routes.py](backend/app/features/qualtrack/one_pager/routes.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py), [backend/tests/test_shop_work.py](backend/tests/test_shop_work.py)

**Other imports** `datetime`, `re`, `sqlalchemy`, `sqlalchemy.dialects.postgresql`, `sqlalchemy.dialects.sqlite`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [18](backend/app/features/qualtrack/intake/records.py#L18) | `split_observations(raw)` | Calls: `raw.get`, `list`, `ACTION_LABEL.finditer`, `match.group(1).casefold().startswith`, `match.group(1).casefold`, `match.group`, `vehicle_action[:headings[0].start()].strip`, `headings[0].start`, `vehicle_action[headings[0].end():headings[1].start()].strip`, `headings[0].end`, `headings[1].start`, `vehicle_action[headings[1].end():].strip`, `headings[1].end` |
| [29](backend/app/features/qualtrack/intake/records.py#L29) | `register(db, table, **values)` | Calls: `db.get_bind`, `db.execute`, `insert(table).values(**values).on_conflict_do_nothing`, `insert(table).values`, `insert` |
| [34](backend/app/features/qualtrack/intake/records.py#L34) | `production_period(raw)` | Calls: `first_value`, `datetime.strptime`, `re.fullmatch`, `int` |
| [47](backend/app/features/qualtrack/intake/records.py#L47) | `identify_vehicle(db, complaint, values, raw)` | Calls: `register`, `car_line_shop`, `db.scalar`, `select(Vehicle).where`, `select`, `Vehicle`, `vehicle.model.casefold`, `model.casefold`, `raw.get`, `production_period`, `parse_date`, `first_value` |
| [79](backend/app/features/qualtrack/intake/records.py#L79) | `apply_snapshot(db, complaint, values)` | Calls: `_apply_snapshot` |
| [84](backend/app/features/qualtrack/intake/records.py#L84) | `_apply_snapshot(db, complaint, values)` | Calls: `normalized`, `values['fields'].items`, `identify_vehicle`, `setattr`, `register`, `car_line_shop`, `raw.get`, `first_value`, `db.scalar`, `select(Dealership).filter_by`, `select`, `update_classification`, `update_observations`, `now` (+3 others) |
| [115](backend/app/features/qualtrack/intake/records.py#L115) | `accept_source(db, complaint, source)` | Calls: `db.flush`, `db.add`, `db.expire` |
| [126](backend/app/features/qualtrack/intake/records.py#L126) | `update_classification(db, complaint, raw)` | Calls: `Classification`, `zip`, `parse_classifications`, `raw.keys().isdisjoint`, `raw.keys`, `register`, `setattr` |
| [138](backend/app/features/qualtrack/intake/records.py#L138) | `update_observations(complaint, raw)` | Calls: `Investigation`, `split_observations`, `first_value`, `setattr`, `raw.get`, `key.replace`, `parse_date` |

#### `backend/app/features/qualtrack/intake/workbooks.py`

[workbooks.py](backend/app/features/qualtrack/intake/workbooks.py) ? 188 lines.

**Internal imports** [app.database.models](backend/app/database/models.py), [app.database.session](backend/app/database/session.py), [app.features.qualtrack.intake.parser](backend/app/features/qualtrack/intake/parser.py), [app.features.qualtrack.intake.records](backend/app/features/qualtrack/intake/records.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py)

**Imported by** [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py)

**Other imports** `fastapi`, `hashlib`, `sqlalchemy`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [17](backend/app/features/qualtrack/intake/workbooks.py#L17) | `create_import(db, filename, data)` | Calls: `sha256(data).hexdigest`, `sha256`, `register`, `now`, `db.scalar`, `select(ComplaintWorkbook.id).where`, `select`, `ComplaintImport`, `db.add`, `db.flush`, `db.commit` |
| [30](backend/app/features/qualtrack/intake/workbooks.py#L30) | `previous_import(db, workbook_id)` | Calls: `db.scalar`, `select(ComplaintImport).where(ComplaintImport.workbook_id == workbook_id, ComplaintImpo...`, `select(ComplaintImport).where`, `select` |
| [37](backend/app/features/qualtrack/intake/workbooks.py#L37) | `complete_duplicate(db, run, previous)` | Calls: `dict.fromkeys`, `db.scalar`, `select(func.count()).select_from(ComplaintSourceRow).where`, `select(func.count()).select_from`, `select`, `func.count`, `finish_import` |
| [50](backend/app/features/qualtrack/intake/workbooks.py#L50) | `finish_import(db, run, counts, status)` | Calls: `now`, `db.commit` |
| [59](backend/app/features/qualtrack/intake/workbooks.py#L59) | `upload_tracker(db, filename, data)` | Calls: `create_import`, `previous_import`, `complete_duplicate`, `db.get`, `db.rollback`, `read_complaints`, `begin_write`, `dict.fromkeys`, `set`, `match_row`, `ComplaintSourceRow`, `ReviewCandidate`, `accept_source`, `db.add` (+19 others) |
| [112](backend/app/features/qualtrack/intake/workbooks.py#L112) | `match_row(db, row, new_ids, touched_ids)` | Calls: `row.items`, `db.scalar`, `select(ComplaintSourceRow.complaint_id).where(ComplaintSourceRow.fingerprint == fingerp...`, `select(ComplaintSourceRow.complaint_id).where`, `select`, `ComplaintSourceRow.complaint_id.is_not`, `db.get`, `list`, `db.scalars`, `select(Complaint).where`, `select(Vehicle).filter_by`, `vehicle.model.casefold`, `values['model'].casefold`, `select(Complaint.id).filter_by` (+8 others) |
| [158](backend/app/features/qualtrack/intake/workbooks.py#L158) | `resolve_review(db, row_id, complaint_id, expected_fingerprint)` | Calls: `begin_write`, `db.get`, `HTTPException`, `db.scalar`, `select(Complaint).join(ComplaintSourceRow).where`, `select(Complaint).join`, `select`, `complaint_values`, `apply_snapshot`, `Complaint`, `accept_source`, `db.execute`, `update(ComplaintSourceRow).where(ComplaintSourceRow.fingerprint == row.fingerprint, Com...`, `update(ComplaintSourceRow).where` (+4 others) |

#### `backend/app/features/qualtrack/models.py`

[models.py](backend/app/features/qualtrack/models.py) ? 338 lines.

**Internal imports** [app.database.models](backend/app/database/models.py), [app.database.session](backend/app/database/session.py), [app.features.qualtrack.intake.parser](backend/app/features/qualtrack/intake/parser.py)

**Imported by** [backend/app/features/qualtrack/advanced_insights.py](backend/app/features/qualtrack/advanced_insights.py), [backend/app/features/qualtrack/chat/queries.py](backend/app/features/qualtrack/chat/queries.py), [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/app/features/qualtrack/filters.py](backend/app/features/qualtrack/filters.py), [backend/app/features/qualtrack/insights.py](backend/app/features/qualtrack/insights.py), [backend/app/features/qualtrack/intake/records.py](backend/app/features/qualtrack/intake/records.py), [backend/app/features/qualtrack/intake/workbooks.py](backend/app/features/qualtrack/intake/workbooks.py), [backend/app/features/qualtrack/one_pager/routes.py](backend/app/features/qualtrack/one_pager/routes.py), [backend/app/features/qualtrack/one_pager/work.py](backend/app/features/qualtrack/one_pager/work.py), [backend/app/features/qualtrack/tasks.py](backend/app/features/qualtrack/tasks.py), [backend/app/features/qualtrack/vehicle_history.py](backend/app/features/qualtrack/vehicle_history.py), [backend/migrations/env.py](backend/migrations/env.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py), [backend/tests/test_relational_intake.py](backend/tests/test_relational_intake.py), [backend/tests/test_shop_work.py](backend/tests/test_shop_work.py)

**Other imports** `datetime`, `sqlalchemy`, `sqlalchemy.orm`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [15](backend/app/features/qualtrack/models.py#L15) | `class ComplaintWorkbook(Base)` | `id: Mapped[int]`; `sha256: Mapped[str]`; `filename: Mapped[str]`; `contents: Mapped[bytes]`; `uploaded_at: Mapped[datetime]` Metadata: `__tablename__` |
| [24](backend/app/features/qualtrack/models.py#L24) | `class ComplaintImport(Base)` | `id: Mapped[int]`; `workbook_id: Mapped[int]`; `filename: Mapped[str]`; `parser_version: Mapped[str]`; `status: Mapped[str]`; `counts: Mapped[dict \| None]`; `error: Mapped[str \| None]`; `reused_run_id: Mapped[int \| None]`; `started_at: Mapped[datetime]`; `finished_at: Mapped[datetime \| None]` Metadata: `__tablename__`, `__table_args__` |
| [44](backend/app/features/qualtrack/models.py#L44) | `class ReviewCandidate(Base)` | `source_id: Mapped[int]`; `complaint_id: Mapped[int]` Metadata: `__tablename__` |
| [50](backend/app/features/qualtrack/models.py#L50) | `class ComplaintSourceRow(Base)` | `id: Mapped[int]`; `run_id: Mapped[int \| None]`; `complaint_id: Mapped[int \| None]`; `sheet: Mapped[str \| None]`; `row_number: Mapped[int \| None]`; `fields: Mapped[dict]`; `fingerprint: Mapped[str]`; `outcome: Mapped[str]`; `current_revision: Mapped[bool \| None]`; `review_note: Mapped[str \| None]`; `run: Mapped[ComplaintImport \| None]`; `candidates: Mapped[list[ReviewCandidate]]` Metadata: `__tablename__`, `__table_args__` |
| [78](backend/app/features/qualtrack/models.py#L78) | `ComplaintSourceRow.candidate_ids(self)` | `@property` ? Calls: No direct calls. |
| [82](backend/app/features/qualtrack/models.py#L82) | `class FailureMode(Base)` | `name: Mapped[str]` Metadata: `__tablename__` |
| [87](backend/app/features/qualtrack/models.py#L87) | `class Classification(Base)` | `complaint_id: Mapped[int]`; `failure_mode: Mapped[str \| None]`; `new_known: Mapped[str \| None]`; `asd: Mapped[str \| None]`; `raybg: Mapped[str \| None]`; `software: Mapped[str \| None]`; `mce: Mapped[str \| None]`; `warranty: Mapped[str \| None]` Metadata: `__tablename__`, `__table_args__` |
| [107](backend/app/features/qualtrack/models.py#L107) | `class Investigation(Base)` | `complaint_id: Mapped[int]`; `origin: Mapped[str]`; `background: Mapped[str \| None]`; `dealer_observations: Mapped[str \| None]`; `dealer_action: Mapped[str \| None]`; `operation_feedback: Mapped[str \| None]`; `vehicle_action: Mapped[str \| None]`; `plant_action: Mapped[str \| None]`; `planned_action: Mapped[str \| None]`; `failure_mode: Mapped[str \| None]`; `root_cause: Mapped[str \| None]`; `ica: Mapped[str \| None]`; `pca: Mapped[str \| None]`; `remarks: Mapped[str \| None]`; `ica_date: Mapped[date \| None]`; `pca_date: Mapped[date \| None]`; `plant_response: Mapped[date \| None]`; `vehicle_reported: Mapped[date \| None]`; `delivered: Mapped[date \| None]`; `closed: Mapped[date \| None]` Metadata: `__tablename__`, `__table_args__` |
| [133](backend/app/features/qualtrack/models.py#L133) | `class QualityTask(Base)` | `id: Mapped[int]`; `complaint_id: Mapped[int]`; `shop: Mapped[str]`; `status: Mapped[str]`; `version: Mapped[int]`; `created_at: Mapped[datetime]`; `updated_at: Mapped[datetime]`; `events: Mapped[list['TaskEvent']]` Metadata: `__tablename__`, `__table_args__` |
| [150](backend/app/features/qualtrack/models.py#L150) | `class TaskEvent(Base)` | `id: Mapped[int]`; `task_id: Mapped[int]`; `from_shop: Mapped[str \| None]`; `to_shop: Mapped[str]`; `previous_status: Mapped[str \| None]`; `status: Mapped[str]`; `created_at: Mapped[datetime]` Metadata: `__tablename__`, `__table_args__` |
| [166](backend/app/features/qualtrack/models.py#L166) | `class TaskAgency(Base)` | `task_id: Mapped[int]`; `agency: Mapped[str]` Metadata: `__tablename__` |
| [172](backend/app/features/qualtrack/models.py#L172) | `class Complaint(Base)` | `id: Mapped[int]`; `vehicle_id: Mapped[int]`; `model_exception: Mapped[str \| None]`; `car_line: Mapped[str \| None]`; `aggregate: Mapped[str \| None]`; `reason: Mapped[str \| None]`; `dealership_id: Mapped[int \| None]`; `complaint: Mapped[str]`; `escalated_on: Mapped[date \| None]`; `mileage_km: Mapped[float \| None]`; `vehicle_age_days: Mapped[int \| None]`; `external_id: Mapped[str \| None]`; `vehicle: Mapped[Vehicle]`; `dealership: Mapped[Dealership \| None]`; `classification: Mapped[Classification]`; `task: Mapped[QualityTask \| None]`; `source: Mapped[ComplaintSourceRow]`; `tracker: Mapped[Investigation]`; `findings: Mapped[Investigation \| None]` Metadata: `__tablename__`, `__table_args__` |
| [212](backend/app/features/qualtrack/models.py#L212) | `Complaint.task_id(self)` | `@property` ? Calls: No direct calls. |
| [216](backend/app/features/qualtrack/models.py#L216) | `Complaint.vin(self)` | `@property` ? Calls: No direct calls. |
| [220](backend/app/features/qualtrack/models.py#L220) | `Complaint.model(self)` | `@property` ? Calls: No direct calls. |
| [224](backend/app/features/qualtrack/models.py#L224) | `Complaint.fields(self)` | `@property` ? Calls: No direct calls. |
| [228](backend/app/features/qualtrack/models.py#L228) | `Complaint.fingerprint(self)` | `@property` ? Calls: No direct calls. |
| [232](backend/app/features/qualtrack/models.py#L232) | `Complaint.source_file(self)` | `@property` ? Calls: No direct calls. |
| [236](backend/app/features/qualtrack/models.py#L236) | `Complaint.source_sheet(self)` | `@property` ? Calls: No direct calls. |
| [240](backend/app/features/qualtrack/models.py#L240) | `Complaint.source_row(self)` | `@property` ? Calls: No direct calls. |
| [244](backend/app/features/qualtrack/models.py#L244) | `Complaint.escalation_date(self)` | `@property` ? Calls: `next`, `self.fields.items`, `normalized`, `self.escalated_on.isoformat` |
| [251](backend/app/features/qualtrack/models.py#L251) | `Complaint.finding(self, key)` | Calls: `getattr` |
| [263](backend/app/features/qualtrack/models.py#L263) | `complaint_query(*columns)` | Calls: `select(*columns).select_from(Complaint).join(Complaint.vehicle).outerjoin(Reason, Compl...`, `select(*columns).select_from(Complaint).join(Complaint.vehicle).outerjoin`, `select(*columns).select_from(Complaint).join`, `select(*columns).select_from`, `select`, `any`, `statement.options`, `contains_eager`, `with_expression` |
| [274](backend/app/features/qualtrack/models.py#L274) | `class ComplaintVehiclePosition(Base)` | `complaint_id: Mapped[int]`; `vehicle_model: Mapped[str \| None]`; `defect_position: Mapped[dict \| None]`; `marked_image_data: Mapped[bytes \| None]`; `version: Mapped[int]` Metadata: `__tablename__`, `__table_args__`, `__mapper_args__` |
| [285](backend/app/features/qualtrack/models.py#L285) | `class ComplaintOnePager(Base)` | `complaint_id: Mapped[int]`; `overrides: Mapped[dict]`; `version: Mapped[int]`; `updated_at: Mapped[datetime]` Metadata: `__tablename__`, `__table_args__` |
| [294](backend/app/features/qualtrack/models.py#L294) | `class ComplaintShopWork(Base)` | `complaint_id: Mapped[int]`; `id: Mapped[int]`; `request_id: Mapped[str]`; `shop: Mapped[str]`; `author: Mapped[str]`; `changes: Mapped[dict]`; `previous_values: Mapped[dict]`; `created_at: Mapped[datetime]`; `task: Mapped[QualityTask]`; `selections: Mapped[list['PhotoSelection']]` Metadata: `__tablename__` |
| [308](backend/app/features/qualtrack/models.py#L308) | `class ComplaintOnePagerPhoto(Base)` | `complaint_id: Mapped[int]`; `id: Mapped[int]`; `category: Mapped[str]`; `filename: Mapped[str]`; `width: Mapped[int]`; `height: Mapped[int]`; `image: Mapped[bytes]`; `work_id: Mapped[int \| None]`; `caption: Mapped[str]`; `stage: Mapped[str]`; `included: Mapped[bool]` Metadata: `__tablename__`, `__table_args__` |
| [330](backend/app/features/qualtrack/models.py#L330) | `class PhotoSelection(Base)` | `complaint_id: Mapped[int]`; `work_id: Mapped[int]`; `photo_id: Mapped[int]` Metadata: `__tablename__`, `__table_args__` |

#### `backend/app/features/qualtrack/one_pager/__init__.py`

[__init__.py](backend/app/features/qualtrack/one_pager/__init__.py) ? 1 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/features/qualtrack/one_pager/exports.py`

[exports.py](backend/app/features/qualtrack/one_pager/exports.py) ? 464 lines.

**Internal imports** [app.features.qualtrack.one_pager.layout](backend/app/features/qualtrack/one_pager/layout.py)

**Imported by** [backend/app/features/qualtrack/one_pager/routes.py](backend/app/features/qualtrack/one_pager/routes.py)

**Other imports** `PIL`, `functools`, `io`, `openpyxl`, `openpyxl.cell.cell`, `openpyxl.drawing.image`, `openpyxl.drawing.spreadsheet_drawing`, `openpyxl.drawing.xdr`, `openpyxl.styles`, `openpyxl.utils`, `openpyxl.utils.units`, `os`, `pathlib`, `pptx`, `pptx.dml.color`, `pptx.enum.text`, `pptx.util`, `textwrap`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [61](backend/app/features/qualtrack/one_pager/exports.py#L61) | `clean(value)` | Calls: `ILLEGAL_CHARACTERS_RE.sub` |
| [65](backend/app/features/qualtrack/one_pager/exports.py#L65) | `template_shapes(presentation)` | Calls: No direct calls. |
| [70](backend/app/features/qualtrack/one_pager/exports.py#L70) | `report_title(values)` | Calls: `' '.join`, `clean(values['voc']).split`, `clean` |
| [76](backend/app/features/qualtrack/one_pager/exports.py#L76) | `measuring_font(size)` | `@lru_cache(maxsize=64)` ? Calls: `Path`, `os.getenv`, `str`, `ImageFont.truetype`, `round`, `lru_cache` |
| [86](backend/app/features/qualtrack/one_pager/exports.py#L86) | `text_width(text, size)` | Calls: `measuring_font`, `font.getlength`, `len` |
| [91](backend/app/features/qualtrack/one_pager/exports.py#L91) | `wrapped_lines(text, width, size)` | Calls: `max`, `int`, `text.split`, `wrap`, `all`, `text_width` |
| [101](backend/app/features/qualtrack/one_pager/exports.py#L101) | `shortened(line, width, size)` | Calls: `text_width`, `line.rstrip` |
| [107](backend/app/features/qualtrack/one_pager/exports.py#L107) | `field_text(key, label, values)` | Calls: `clean(values.get(key, '')).strip`, `clean`, `values.get` |
| [118](backend/app/features/qualtrack/one_pager/exports.py#L118) | `fit_block(fields, values, width, height, largest=10.5, line_factor=1.12)` | Fit a template cell without resizing its rows or hiding another field. Calls: `field_text`, `max`, `int`, `wrapped_lines`, `sum`, `map`, `len`, `any`, `zip`, `enumerate`, `shortened`, `min`, `lines.append` |
| [150](backend/app/features/qualtrack/one_pager/exports.py#L150) | `photo_caption(photo)` | Calls: `photo.stage.title`, `' · '.join`, `filter` |
| [155](backend/app/features/qualtrack/one_pager/exports.py#L155) | `cells_for_photos(photos, width, height)` | Evenly spaced evidence slots, fitted to each photo without cropping. Calls: `min`, `len`, `enumerate` |
| [169](backend/app/features/qualtrack/one_pager/exports.py#L169) | `cell_dimensions(table, row, column)` | Calls: `table.cell`, `sum`, `range` |
| [176](backend/app/features/qualtrack/one_pager/exports.py#L176) | `fill_powerpoint_cell(table, row, column, fields, values)` | Calls: `table.cell`, `cell_dimensions`, `fit_block`, `frame.clear`, `enumerate`, `frame.add_paragraph`, `Pt`, `paragraph.add_run`, `RGBColor.from_string` |
| [198](backend/app/features/qualtrack/one_pager/exports.py#L198) | `powerpoint_report(complaint_id, values, photos)` | Calls: `Presentation`, `template_shapes`, `table.cell`, `str`, `Pt`, `BLOCKS.items`, `fill_powerpoint_cell`, `report_title`, `text_width`, `shortened`, `enumerate`, `sum`, `range`, `any` (+14 others) |
| [273](backend/app/features/qualtrack/one_pager/exports.py#L273) | `write_range(sheet, first, last, top, bottom, value, fill, size=10.5, header=False, centered=False, bordered=True)` | Calls: `sheet.cell`, `clean`, `PatternFill`, `Side`, `Border`, `Font`, `Alignment`, `sheet.merge_cells` |
| [288](backend/app/features/qualtrack/one_pager/exports.py#L288) | `add_excel_image(sheet, data, column, row, x, y, width, height)` | Calls: `ExcelImage`, `BytesIO`, `get_column_letter`, `max`, `round`, `AnchorMarker`, `pixels_to_EMU`, `OneCellAnchor`, `XDRPositiveSize2D`, `sheet.add_image` |
| [310](backend/app/features/qualtrack/one_pager/exports.py#L310) | `excel_report(complaint_id, values, photos)` | Calls: `Presentation`, `template_shapes`, `Workbook`, `edges.append`, `any`, `photo_caption`, `sorted`, `set`, `enumerate`, `zip`, `get_column_letter`, `max`, `sum`, `len` (+33 others) |
| [339](backend/app/features/qualtrack/one_pager/exports.py#L339) | `excel_report.columns(left, right)` | Calls: `boundaries.index` |

#### `backend/app/features/qualtrack/one_pager/layout.py`

[layout.py](backend/app/features/qualtrack/one_pager/layout.py) ? 54 lines.

**Internal imports** None.

**Imported by** [backend/app/features/qualtrack/one_pager/exports.py](backend/app/features/qualtrack/one_pager/exports.py), [backend/app/features/qualtrack/one_pager/routes.py](backend/app/features/qualtrack/one_pager/routes.py), [backend/app/features/qualtrack/one_pager/work.py](backend/app/features/qualtrack/one_pager/work.py)

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [38](backend/app/features/qualtrack/one_pager/layout.py#L38) | `initial_values(complaint)` | Calls: `dict.fromkeys`, `values.update`, `' '.join`, `str`, `vehicle.sale_date.isoformat`, `complaint.finding`, `values.items`, `value.upper` |

#### `backend/app/features/qualtrack/one_pager/routes.py`

[routes.py](backend/app/features/qualtrack/one_pager/routes.py) ? 304 lines.

**Internal imports** [app.database.session](backend/app/database/session.py), [app.features.qualtrack.complaints](backend/app/features/qualtrack/complaints.py), [app.features.qualtrack.intake.records](backend/app/features/qualtrack/intake/records.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.one_pager.exports](backend/app/features/qualtrack/one_pager/exports.py), [app.features.qualtrack.one_pager.layout](backend/app/features/qualtrack/one_pager/layout.py), [app.features.qualtrack.one_pager.work](backend/app/features/qualtrack/one_pager/work.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py)

**Imported by** [backend/app/features/qualtrack/routes.py](backend/app/features/qualtrack/routes.py)

**Other imports** `PIL`, `fastapi`, `fastapi.responses`, `io`, `pathlib`, `pydantic`, `sqlalchemy`, `typing`, `uuid`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [28](backend/app/features/qualtrack/one_pager/routes.py#L28) | `class DraftUpdate(BaseModel)` | `version: int`; `overrides: dict[str, str]` |
| [34](backend/app/features/qualtrack/one_pager/routes.py#L34) | `DraftUpdate.validate_fields(cls, values)` | `@field_validator('overrides')`, `@classmethod` ? Calls: `values.items`, `len`, `ValueError`, `field_validator` |
| [41](backend/app/features/qualtrack/one_pager/routes.py#L41) | `find_complaint(db, complaint_id)` | Calls: `db.get`, `HTTPException` |
| [48](backend/app/features/qualtrack/one_pager/routes.py#L48) | `photos_for(db, complaint_id)` | Calls: `db.scalars(select(ComplaintOnePagerPhoto).where(ComplaintOnePagerPhoto.complaint_id == ...`, `db.scalars`, `select(ComplaintOnePagerPhoto).where(ComplaintOnePagerPhoto.complaint_id == complaint_i...`, `select(ComplaintOnePagerPhoto).where`, `select`, `ComplaintOnePagerPhoto.included.is_` |
| [56](backend/app/features/qualtrack/one_pager/routes.py#L56) | `draft_data(db, complaint)` | Calls: `db.get`, `initial_values`, `shop_names(db).get`, `shop_names`, `photo_info`, `photos_for`, `work_history` |
| [77](backend/app/features/qualtrack/one_pager/routes.py#L77) | `get_one_pager(complaint_id: int, db: Database)` | `@router.get('')` ? Calls: `draft_data`, `find_complaint`, `router.get` |
| [82](backend/app/features/qualtrack/one_pager/routes.py#L82) | `save_one_pager(complaint_id: int, payload: DraftUpdate, db: Database)` | `@router.put('')` ? Calls: `begin_write`, `find_complaint`, `update(ComplaintOnePager).where(ComplaintOnePager.complaint_id == complaint_id, Complai...`, `update(ComplaintOnePager).where`, `update`, `now`, `db.execute`, `HTTPException`, `db.get`, `db.add`, `ComplaintOnePager`, `db.commit`, `draft_data`, `router.put` |
| [99](backend/app/features/qualtrack/one_pager/routes.py#L99) | `next_id(db, table, complaint_id)` | Calls: `db.scalar`, `select(func.max(table.id)).where`, `select`, `func.max` |
| [105](backend/app/features/qualtrack/one_pager/routes.py#L105) | `photo_content(file)` | Calls: `file.file.read`, `len`, `HTTPException`, `Image.open`, `BytesIO`, `ImageOps.exif_transpose(original).convert`, `ImageOps.exif_transpose`, `image.thumbnail`, `image.save`, `output.getvalue` |
| [123](backend/app/features/qualtrack/one_pager/routes.py#L123) | `add_photo(complaint_id: int, category: PhotoCategory, file: UploadFile, db: Database)` | `@router.post('/photos/{category}', status_code=201)` ? Calls: `photo_content`, `begin_write`, `find_complaint`, `db.scalar`, `select(func.count()).select_from(ComplaintOnePagerPhoto).where`, `select(func.count()).select_from`, `select`, `func.count`, `ComplaintOnePagerPhoto.included.is_`, `HTTPException`, `PurePath`, `(file.filename or 'Photo').replace`, `ComplaintOnePagerPhoto`, `next_id` (+4 others) |
| [142](backend/app/features/qualtrack/one_pager/routes.py#L142) | `find_photo(db, complaint_id, photo_id)` | Calls: `db.get`, `HTTPException` |
| [150](backend/app/features/qualtrack/one_pager/routes.py#L150) | `get_photo(complaint_id: int, photo_id: int, db: Database)` | `@router.get('/photos/{photo_id}')` ? Calls: `Response`, `find_photo`, `router.get` |
| [155](backend/app/features/qualtrack/one_pager/routes.py#L155) | `delete_photo(complaint_id: int, photo_id: int, db: Database, version: int \| None=None)` | `@router.delete('/photos/{photo_id}', status_code=204)` ? Calls: `begin_write`, `find_photo`, `db.get`, `HTTPException`, `db.execute`, `update(ComplaintOnePager).where(ComplaintOnePager.complaint_id == complaint_id).values`, `update(ComplaintOnePager).where`, `update`, `now`, `db.delete`, `db.commit`, `router.delete` |
| [171](backend/app/features/qualtrack/one_pager/routes.py#L171) | `class WorkPhoto(BaseModel)` | `caption: str`; `stage: Literal['before', 'after', 'other']`; `included: bool` |
| [177](backend/app/features/qualtrack/one_pager/routes.py#L177) | `class WorkUpdate(BaseModel)` | `request_id: UUID`; `version: int`; `task_id: int`; `shop: str`; `author: str`; `changes: dict[str, str]`; `selected_existing: list[int]`; `photos: list[WorkPhoto]` |
| [189](backend/app/features/qualtrack/one_pager/routes.py#L189) | `WorkUpdate.validate_changes(cls, values)` | `@field_validator('changes')`, `@classmethod` ? Calls: `values.items`, `len`, `ValueError`, `field_validator` |
| [196](backend/app/features/qualtrack/one_pager/routes.py#L196) | `work_data(db, complaint)` | Calls: `draft_data` |
| [203](backend/app/features/qualtrack/one_pager/routes.py#L203) | `get_shop_work(complaint_id: int, db: Database)` | `@router.get('/shop-work')` ? Calls: `work_data`, `find_complaint`, `router.get` |
| [208](backend/app/features/qualtrack/one_pager/routes.py#L208) | `save_shop_work(complaint_id: int, db: Database, payload: Annotated[str, Form()], files: Annotated[list[UploadFile] \| None, File()]=None)` | `@router.post('/shop-work', status_code=201)` ? Calls: `Form`, `File`, `WorkUpdate.model_validate_json`, `HTTPException`, `len`, `photo_content`, `begin_write`, `find_complaint`, `db.scalar`, `select(ComplaintShopWork).where`, `select`, `str`, `db.rollback`, `work_data` (+32 others) |
| [293](backend/app/features/qualtrack/one_pager/routes.py#L293) | `export_one_pager(complaint_id: int, extension: Literal['xlsx', 'pptx'], db: Database)` | `@router.get('/export.{extension}')` ? Calls: `find_complaint`, `draft_data`, `photos_for`, `spreadsheet_response`, `excel_report`, `Response`, `powerpoint_report`, `router.get` |

#### `backend/app/features/qualtrack/one_pager/work.py`

[work.py](backend/app/features/qualtrack/one_pager/work.py) ? 39 lines.

**Internal imports** [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.one_pager.layout](backend/app/features/qualtrack/one_pager/layout.py)

**Imported by** [backend/app/features/qualtrack/one_pager/routes.py](backend/app/features/qualtrack/one_pager/routes.py), [backend/app/features/qualtrack/vehicle_history.py](backend/app/features/qualtrack/vehicle_history.py)

**Other imports** `collections`, `datetime`, `sqlalchemy`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [13](backend/app/features/qualtrack/one_pager/work.py#L13) | `photo_info(photo)` | Calls: No direct calls. |
| [18](backend/app/features/qualtrack/one_pager/work.py#L18) | `work_history(db, complaint_ids)` | Calls: `defaultdict`, `db.scalars(select(ComplaintShopWork).where(ComplaintShopWork.complaint_id.in_(complaint...`, `db.scalars`, `select(ComplaintShopWork).where(ComplaintShopWork.complaint_id.in_(complaint_ids)).orde...`, `select(ComplaintShopWork).where`, `select`, `ComplaintShopWork.complaint_id.in_`, `select(ComplaintOnePagerPhoto).where(ComplaintOnePagerPhoto.complaint_id.in_(complaint_...`, `select(ComplaintOnePagerPhoto).where`, `ComplaintOnePagerPhoto.complaint_id.in_`, `ComplaintOnePagerPhoto.work_id.is_not`, `photos[photo.complaint_id, photo.work_id].append`, `photo_info`, `history[record.complaint_id].append` (+5 others) |

#### `backend/app/features/qualtrack/routes.py`

[routes.py](backend/app/features/qualtrack/routes.py) ? 14 lines.

**Internal imports** [app.features.qualtrack.chat.routes](backend/app/features/qualtrack/chat/routes.py), [app.features.qualtrack.complaints](backend/app/features/qualtrack/complaints.py), [app.features.qualtrack.one_pager.routes](backend/app/features/qualtrack/one_pager/routes.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py)

**Imported by** [backend/app/main.py](backend/app/main.py)

**Other imports** `fastapi`.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/features/qualtrack/tasks.py`

[tasks.py](backend/app/features/qualtrack/tasks.py) ? 174 lines.

**Internal imports** [app.database.models](backend/app/database/models.py), [app.database.session](backend/app/database/session.py), [app.features.qualtrack.filters](backend/app/features/qualtrack/filters.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.vehicle_history](backend/app/features/qualtrack/vehicle_history.py)

**Imported by** [backend/app/features/qualtrack/chat/queries.py](backend/app/features/qualtrack/chat/queries.py), [backend/app/features/qualtrack/chat/routes.py](backend/app/features/qualtrack/chat/routes.py), [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/app/features/qualtrack/insights.py](backend/app/features/qualtrack/insights.py), [backend/app/features/qualtrack/intake/records.py](backend/app/features/qualtrack/intake/records.py), [backend/app/features/qualtrack/intake/workbooks.py](backend/app/features/qualtrack/intake/workbooks.py), [backend/app/features/qualtrack/one_pager/routes.py](backend/app/features/qualtrack/one_pager/routes.py), [backend/app/features/qualtrack/routes.py](backend/app/features/qualtrack/routes.py), [backend/app/runtime/model_runtime.py](backend/app/runtime/model_runtime.py), [backend/tests/test_shop_work.py](backend/tests/test_shop_work.py)

**Other imports** `datetime`, `fastapi`, `os`, `pydantic`, `sqlalchemy`, `sqlalchemy.orm`, `typing`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [30](backend/app/features/qualtrack/tasks.py#L30) | `enabled()` | Calls: `os.getenv('QA_QUALTRACK_TASKS_ENABLED', '1').strip().lower`, `os.getenv('QA_QUALTRACK_TASKS_ENABLED', '1').strip`, `os.getenv` |
| [34](backend/app/features/qualtrack/tasks.py#L34) | `require_enabled()` | Calls: `enabled`, `HTTPException` |
| [39](backend/app/features/qualtrack/tasks.py#L39) | `now()` | Calls: `datetime.now(timezone.utc).replace`, `datetime.now` |
| [43](backend/app/features/qualtrack/tasks.py#L43) | `class TaskUpdate(BaseModel)` | `status: Status`; `version: int` Metadata: `model_config` |
| [50](backend/app/features/qualtrack/tasks.py#L50) | `shop_names(db)` | Calls: `dict`, `db.execute(select(ShopRecord.code, ShopRecord.name)).all`, `db.execute`, `select` |
| [55](backend/app/features/qualtrack/tasks.py#L55) | `config(db: Database)` | `@router.get('/config')` ? Calls: `shop_names`, `enabled`, `router.get` |
| [61](backend/app/features/qualtrack/tasks.py#L61) | `route_complaints(db: Session, complaint_ids: list[int] \| None=None)` | Calls: `select(Complaint.id, CarLine.default_shop, ShopModel.shop).join(Complaint.vehicle).oute...`, `select(Complaint.id, CarLine.default_shop, ShopModel.shop).join`, `select`, `Complaint.task.has`, `statement.where`, `Complaint.id.in_`, `db.execute(statement).all`, `db.execute`, `add_task`, `db.flush` |
| [79](backend/app/features/qualtrack/tasks.py#L79) | `add_task(complaint_id, shop, db)` | Calls: `now`, `QualityTask`, `task.events.append`, `TaskEvent`, `db.add` |
| [87](backend/app/features/qualtrack/tasks.py#L87) | `task_content(complaint)` | Calls: `len`, `context.append`, `context.extend`, `complaint.finding`, `complaint.complaint[:500].strip`, `'\n\n'.join` |
| [102](backend/app/features/qualtrack/tasks.py#L102) | `class TaskFilters(ComplaintTextFilters, EscalationDates)` | `shop: Shop`; `view: Literal['assigned', 'outgoing']`; `priority: Priority \| Literal['other'] \| None`; `status: Status \| None` |
| [110](backend/app/features/qualtrack/tasks.py#L110) | `list_tasks(db: Database, filters: Annotated[TaskFilters, Query()])` | `@router.get('/tasks', dependencies=[Depends(require_enabled)])` ? Calls: `Query`, `complaint_query(Complaint, QualityTask).where`, `complaint_query`, `QualityTask.id.is_not`, `statement.where`, `select(TaskEvent.task_id).where`, `select`, `QualityTask.id.in_`, `Reason.priority.is_`, `select(Investigation.complaint_id).where`, `Investigation.vehicle_action.icontains`, `Investigation.plant_action.icontains`, `extra_search.append`, `Complaint.id.in_` (+14 others) |
| [144](backend/app/features/qualtrack/tasks.py#L144) | `update_task(task_id: int, payload: TaskUpdate, db: Database)` | `@router.patch('/tasks/{task_id}', status_code=204, dependencies=[Depends(require_enabled)])` ? Calls: `db.get`, `HTTPException`, `now`, `TaskEvent`, `db.execute`, `update(QualityTask).where(QualityTask.id == task_id, QualityTask.version == payload.ver...`, `update(QualityTask).where`, `update`, `db.add`, `db.commit`, `router.patch`, `Depends` |
| [166](backend/app/features/qualtrack/tasks.py#L166) | `task_history(task_id: int, db: Database)` | `@router.get('/tasks/{task_id}/history', dependencies=[Depends(require_enabled)])` ? Calls: `db.get`, `HTTPException`, `db.scalars`, `select(TaskEvent).where(TaskEvent.task_id == task_id).order_by`, `select(TaskEvent).where`, `select`, `TaskEvent.id.desc`, `event.created_at.replace`, `router.get`, `Depends` |

#### `backend/app/features/qualtrack/vehicle_history.py`

[vehicle_history.py](backend/app/features/qualtrack/vehicle_history.py) ? 101 lines.

**Internal imports** [app.features.qualtrack.intake.parser](backend/app/features/qualtrack/intake/parser.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.one_pager.work](backend/app/features/qualtrack/one_pager/work.py)

**Imported by** [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/app/features/qualtrack/tasks.py](backend/app/features/qualtrack/tasks.py), [backend/tests/test_advanced_insights.py](backend/tests/test_advanced_insights.py)

**Other imports** `collections`, `datetime`, `sqlalchemy`, `sqlalchemy.orm`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [12](backend/app/features/qualtrack/vehicle_history.py#L12) | `mode_key(complaint, label)` | Calls: `normalized`, `' '.join`, `label.casefold().split`, `label.casefold` |
| [19](backend/app/features/qualtrack/vehicle_history.py#L19) | `effective_mode(complaint, overrides)` | Calls: `overrides['failure_mode'].strip`, `normalized`, `complaint.finding` |
| [26](backend/app/features/qualtrack/vehicle_history.py#L26) | `summary(rows)` | Calls: `defaultdict`, `mode_key`, `effective_mode`, `modes[key].add`, `len`, `min`, `max`, `sum`, `modes.values` |
| [38](backend/app/features/qualtrack/vehicle_history.py#L38) | `vehicle_summaries(db, vins)` | Calls: `defaultdict`, `sorted`, `range`, `len`, `db.execute`, `complaint_query(Complaint, QualityTask.status, ComplaintOnePager.overrides).outerjoin(C...`, `complaint_query(Complaint, QualityTask.status, ComplaintOnePager.overrides).outerjoin`, `complaint_query`, `lazyload`, `Vehicle.vin.in_`, `groups[complaint.vin].append`, `summary`, `groups.items` |
| [51](backend/app/features/qualtrack/vehicle_history.py#L51) | `vehicle_history(db, vin)` | Calls: `list`, `db.execute`, `complaint_query(Complaint, QualityTask.status, QualityTask.shop, ComplaintOnePager.over...`, `complaint_query`, `Complaint.escalated_on.is_`, `defaultdict`, `db.scalars`, `select(TaskEvent).where(TaskEvent.task_id.in_(task_ids)).order_by`, `select(TaskEvent).where`, `select`, `TaskEvent.task_id.in_`, `events[event.task_id].append`, `event.created_at.replace`, `work_history` (+16 others) |

#### `backend/app/main.py`

[main.py](backend/app/main.py) ? 36 lines.

**Internal imports** [app.database.migrations](backend/app/database/migrations.py), [app.features.qualtrack.routes](backend/app/features/qualtrack/routes.py), [app.runtime.model_runtime](backend/app/runtime/model_runtime.py), [app.shared.vehicles.routes](backend/app/shared/vehicles/routes.py)

**Imported by** [backend/main.py](backend/main.py), [backend/tests/test_relational_intake.py](backend/tests/test_relational_intake.py), [backend/tests/test_shop_work.py](backend/tests/test_shop_work.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

**Other imports** `asyncio`, `contextlib`, `fastapi`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [12](backend/app/main.py#L12) | `async lifespan(app)` | `@asynccontextmanager` ? Calls: `asyncio.to_thread`, `asyncio.gather` |
| [20](backend/app/main.py#L20) | `create_app()` | Calls: `FastAPI`, `app.include_router` |
| [26](backend/app/main.py#L26) | `create_app.health()` | `@app.get('/api/health')` ? Calls: `app.get` |
| [30](backend/app/main.py#L30) | `create_app.runtime_status()` | `@app.get('/api/model-runtime')` ? Calls: `qualtrack_runtime.status`, `app.get` |

#### `backend/app/runtime/__init__.py`

[__init__.py](backend/app/runtime/__init__.py) ? 0 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/runtime/model_runtime.py`

[model_runtime.py](backend/app/runtime/model_runtime.py) ? 436 lines.

**Internal imports** [app.core.paths](backend/app/core/paths.py), [app.features.qualtrack.chat.worker](backend/app/features/qualtrack/chat/worker.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py), [app.runtime.vision_worker](backend/app/runtime/vision_worker.py), [app.runtime.windows_process_job](backend/app/runtime/windows_process_job.py), [app.shared.vision.models](backend/app/shared/vision/models.py)

**Imported by** [backend/app/features/qualtrack/chat/routes.py](backend/app/features/qualtrack/chat/routes.py), [backend/app/main.py](backend/app/main.py), [backend/tests/test_standalone.py](backend/tests/test_standalone.py)

**Other imports** `fastapi`, `multiprocessing`, `os`, `pathlib`, `signal`, `socket`, `subprocess`, `tempfile`, `threading`, `time`, `urllib.error`, `urllib.request`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [31](backend/app/runtime/model_runtime.py#L31) | `qualtrack_worker(connection, base_url)` | Calls: `worker_main` |
| [37](backend/app/runtime/model_runtime.py#L37) | `start_model_worker(connection, target, base_url)` | Calls: `connection.recv`, `target` |
| [47](backend/app/runtime/model_runtime.py#L47) | `class ServiceModelRuntime()` | No annotated fields. |
| [48](backend/app/runtime/model_runtime.py#L48) | `ServiceModelRuntime.__init__(self, service, label, target, *, prepare_operation=None)` | Calls: `threading.Condition`, `threading.Lock` |
| [75](backend/app/runtime/model_runtime.py#L75) | `ServiceModelRuntime.status(self)` | Calls: No direct calls. |
| [82](backend/app/runtime/model_runtime.py#L82) | `ServiceModelRuntime.select(self, selected, *, prepare=True)` | Calls: `bool`, `self.request_start`, `self.condition.notify_all`, `self.status` |
| [91](backend/app/runtime/model_runtime.py#L91) | `ServiceModelRuntime.expire_leases(self)` | Calls: `time.monotonic`, `tuple`, `self.leases.items` |
| [97](backend/app/runtime/model_runtime.py#L97) | `ServiceModelRuntime.lease(self, token, *, open_session=False)` | Calls: `self.expire_leases`, `HTTPException`, `time.monotonic`, `self.request_start`, `self.condition.notify_all`, `self.status` |
| [113](backend/app/runtime/model_runtime.py#L113) | `ServiceModelRuntime.check_lease(self, token)` | Calls: `self.expire_leases`, `HTTPException` |
| [119](backend/app/runtime/model_runtime.py#L119) | `ServiceModelRuntime.release_lease(self, token)` | Calls: `self.leases.pop`, `self.condition.notify_all` |
| [125](backend/app/runtime/model_runtime.py#L125) | `ServiceModelRuntime.request_start(self)` | Calls: `threading.Thread`, `self.thread.start` |
| [133](backend/app/runtime/model_runtime.py#L133) | `ServiceModelRuntime.wanted(self)` | Calls: `self.expire_leases` |
| [137](backend/app/runtime/model_runtime.py#L137) | `ServiceModelRuntime.check_start(self, deadline)` | Calls: `self.wanted`, `InterruptedError`, `time.monotonic`, `TimeoutError` |
| [144](backend/app/runtime/model_runtime.py#L144) | `ServiceModelRuntime.start_stack(self)` | Calls: `time.monotonic`, `self.check_start`, `gpu_slot.acquire`, `WindowsProcessJob`, `os.getenv`, `os.getenv('QA_LLM_BASE_URL', 'http://127.0.0.1:8082/v1').rstrip`, `Path`, `executable.is_file`, `RuntimeError`, `Path(preset).is_file`, `TemporaryDirectory`, `managed_vision_preset`, `Path(preset).resolve`, `str` (+21 others) |
| [217](backend/app/runtime/model_runtime.py#L217) | `ServiceModelRuntime.stop_stack(self)` | Calls: `self.process_job.close`, `self.connection.close`, `self.worker.join`, `self.worker.is_alive`, `self.worker.terminate`, `self.worker.kill`, `self.worker.close`, `os.killpg`, `self.llama.poll`, `self.llama.terminate`, `self.llama.wait`, `self.llama.kill`, `self.preset_directory.cleanup`, `gpu_slot.release` |
| [262](backend/app/runtime/model_runtime.py#L262) | `ServiceModelRuntime.supervise(self)` | Calls: `self.wanted`, `self.worker.is_alive`, `self.llama.poll`, `self.condition.wait`, `time.monotonic`, `min`, `self.condition.notify_all`, `self.start_stack`, `self.stop_stack`, `str`, `self._call`, `isinstance` |
| [332](backend/app/runtime/model_runtime.py#L332) | `ServiceModelRuntime.call(self, operation, *args, lease=None, **kwargs)` | Calls: `self.check_lease`, `other.condition.notify_all`, `self._call` |
| [350](backend/app/runtime/model_runtime.py#L350) | `ServiceModelRuntime._call(self, operation, *args, temporary=False, lease=None, preparing=False, **kwargs)` | Calls: `HTTPException`, `self.request_start`, `self.condition.notify_all`, `self.condition.wait_for`, `self.expire_leases`, `connection.send`, `time.monotonic`, `connection.poll`, `self.check_start`, `TimeoutError`, `connection.recv`, `FileExistsError`, `FileNotFoundError`, `ValueError` (+1 others) |
| [409](backend/app/runtime/model_runtime.py#L409) | `ServiceModelRuntime.close(self)` | Calls: `self.condition.notify_all`, `self.thread.join` |
| [421](backend/app/runtime/model_runtime.py#L421) | `select_service()` | Calls: `enabled`, `vision_runtime.select`, `qualtrack_runtime.select` |
| [430](backend/app/runtime/model_runtime.py#L430) | `open_chat_session(token)` | Calls: `vision_runtime.select`, `qualtrack_runtime.select`, `qualtrack_runtime.lease` |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [362](backend/app/runtime/model_runtime.py#L362) | `ServiceModelRuntime._call` | `self.condition.wait_for` | `lambda : self.phase in {'ready', 'failed'} or self.closed` |

#### `backend/app/runtime/vision_worker.py`

[vision_worker.py](backend/app/runtime/vision_worker.py) ? 20 lines.

**Internal imports** [app.shared.vision.question_answering](backend/app/shared/vision/question_answering.py)

**Imported by** [backend/app/runtime/model_runtime.py](backend/app/runtime/model_runtime.py)

**Other imports** `functools`, `traceback`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [6](backend/app/runtime/vision_worker.py#L6) | `worker_main(connection, base_url)` | Calls: `connection.send`, `connection.recv`, `ValueError`, `ask_image`, `traceback.print_exc` |

#### `backend/app/runtime/windows_process_job.py`

[windows_process_job.py](backend/app/runtime/windows_process_job.py) ? 57 lines.

**Internal imports** None.

**Imported by** [backend/app/runtime/model_runtime.py](backend/app/runtime/model_runtime.py)

**Other imports** `ctypes`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [5](backend/app/runtime/windows_process_job.py#L5) | `class BasicLimits(ctypes.Structure)` | No annotated fields. Metadata: `_fields_` |
| [15](backend/app/runtime/windows_process_job.py#L15) | `class ExtendedLimits(ctypes.Structure)` | No annotated fields. Metadata: `_fields_` |
| [23](backend/app/runtime/windows_process_job.py#L23) | `class WindowsProcessJob()` | No annotated fields. |
| [24](backend/app/runtime/windows_process_job.py#L24) | `WindowsProcessJob.__init__(self)` | Calls: `ctypes.WinDLL`, `kernel.CreateJobObjectW`, `ctypes.WinError`, `ctypes.get_last_error`, `ExtendedLimits`, `kernel.SetInformationJobObject`, `ctypes.byref`, `ctypes.sizeof`, `self.close` |
| [43](backend/app/runtime/windows_process_job.py#L43) | `WindowsProcessJob.add(self, pid)` | Calls: `self.kernel.OpenProcess`, `ctypes.WinError`, `ctypes.get_last_error`, `self.kernel.AssignProcessToJobObject`, `self.kernel.CloseHandle` |
| [54](backend/app/runtime/windows_process_job.py#L54) | `WindowsProcessJob.close(self)` | Calls: `self.kernel.CloseHandle` |

#### `backend/app/shared/__init__.py`

[__init__.py](backend/app/shared/__init__.py) ? 0 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/shared/vehicles/__init__.py`

[__init__.py](backend/app/shared/vehicles/__init__.py) ? 0 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/shared/vehicles/positions.py`

[positions.py](backend/app/shared/vehicles/positions.py) ? 198 lines.

**Internal imports** [app.core.paths](backend/app/core/paths.py)

**Imported by** [backend/app/features/qualtrack/complaints.py](backend/app/features/qualtrack/complaints.py), [backend/app/shared/vehicles/routes.py](backend/app/shared/vehicles/routes.py)

**Other imports** `PIL`, `base64`, `binascii`, `fastapi`, `io`, `pathlib`, `pydantic`, `re`, `typing`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [55](backend/app/shared/vehicles/positions.py#L55) | `class DefectPosition(BaseModel)` | `side: VehicleSide`; `x: float`; `y: float` Metadata: `model_config` |
| [63](backend/app/shared/vehicles/positions.py#L63) | `class CameraPose(BaseModel)` | `position: Vector3`; `target: Vector3` |
| [68](backend/app/shared/vehicles/positions.py#L68) | `class SurfacePosition(BaseModel)` | `kind: Literal['3d']`; `version: Annotated[str, StringConstraints(max_length=32)]`; `point: Vector3`; `normal: Vector3`; `camera: CameraPose`; `door: VehicleDoor \| None`; `door_positions: dict[VehicleDoor, DoorOpening] \| None` |
| [81](backend/app/shared/vehicles/positions.py#L81) | `vehicle_model_ids() -> list[str]` | Calls: `set`, `IMAGE_ROOT.is_dir`, `models.update`, `IMAGE_ROOT.iterdir`, `folder.is_dir`, `sorted` |
| [88](backend/app/shared/vehicles/positions.py#L88) | `matching_vehicle_model(name: str) -> str \| None` | Calls: `key`, `next`, `vehicle_model_ids` |
| [89](backend/app/shared/vehicles/positions.py#L89) | `matching_vehicle_model.key(value)` | Calls: `re.sub('[^a-z0-9]', '', value.casefold()).removeprefix`, `re.sub`, `value.casefold` |
| [96](backend/app/shared/vehicles/positions.py#L96) | `vehicle_model_path(model: str \| None, version: str) -> Path \| None` | Calls: `VEHICLE_MODELS.get(model, {}).get`, `VEHICLE_MODELS.get`, `path.is_file` |
| [101](backend/app/shared/vehicles/positions.py#L101) | `latest_vehicle_model_version(model: str) -> str \| None` | Calls: `next`, `reversed`, `VEHICLE_MODELS.get`, `vehicle_model_path` |
| [109](backend/app/shared/vehicles/positions.py#L109) | `decode_surface_preview(encoded: str) -> bytes` | Calls: `len`, `ValueError`, `base64.b64decode`, `Image.open`, `BytesIO`, `max`, `getattr`, `image.load` |
| [125](backend/app/shared/vehicles/positions.py#L125) | `vehicle_views(model: str) -> dict[str, Path]` | Calls: `VEHICLE_FOLDER.fullmatch`, `IMAGE_ROOT.resolve`, `match.group(1).lower`, `match.group`, `(folder / f'{name}_{side}.png').resolve`, `path.is_file` |
| [142](backend/app/shared/vehicles/positions.py#L142) | `render_marked_view(path: Path, position: DefectPosition) -> bytes` | Calls: `Image.open`, `ImageOps.exif_transpose(original).convert`, `ImageOps.exif_transpose`, `round`, `max`, `min`, `ImageDraw.Draw`, `draw.ellipse`, `BytesIO`, `image.save`, `output.getvalue` |
| [169](backend/app/shared/vehicles/positions.py#L169) | `position_values(vehicle_model: str \| None, position: InspectionPosition \| None, preview: str \| None=None) -> dict` | Calls: `vehicle_views`, `HTTPException`, `isinstance`, `vehicle_model_path`, `decode_surface_preview`, `render_marked_view`, `position.model_dump` |

#### `backend/app/shared/vehicles/routes.py`

[routes.py](backend/app/shared/vehicles/routes.py) ? 45 lines.

**Internal imports** [app.shared.vehicles.positions](backend/app/shared/vehicles/positions.py)

**Imported by** [backend/app/main.py](backend/app/main.py)

**Other imports** `fastapi`, `fastapi.responses`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [13](backend/app/shared/vehicles/routes.py#L13) | `list_vehicles()` | `@router.get('/vehicles')` ? Calls: `vehicle_model_ids`, `vehicle_views`, `latest_vehicle_model_version`, `vehicles.append`, `model.replace`, `model_url`, `router.get` |
| [27](backend/app/shared/vehicles/routes.py#L27) | `model_url(vehicle_model: str, version: str) -> str` | Calls: No direct calls. |
| [32](backend/app/shared/vehicles/routes.py#L32) | `get_vehicle_model(vehicle_model: str, version: str)` | `@router.get('/vehicles/{vehicle_model}/models/{version}')` ? Calls: `vehicle_model_path`, `HTTPException`, `FileResponse`, `router.get` |
| [40](backend/app/shared/vehicles/routes.py#L40) | `get_vehicle_view(vehicle_model: str, side: VehicleSide)` | `@router.get('/vehicles/{vehicle_model}/{side}')` ? Calls: `vehicle_views(vehicle_model).get`, `vehicle_views`, `HTTPException`, `FileResponse`, `router.get` |

#### `backend/app/shared/vision/__init__.py`

[__init__.py](backend/app/shared/vision/__init__.py) ? 0 lines.

**Internal imports** None.

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/app/shared/vision/client.py`

[client.py](backend/app/shared/vision/client.py) ? 14 lines.

**Internal imports** None.

**Imported by** [backend/app/shared/vision/question_answering.py](backend/app/shared/vision/question_answering.py)

**Other imports** `base64`, `requests`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [8](backend/app/shared/vision/client.py#L8) | `image_data_url(image: bytes, media_type: str) -> str` | Calls: `b64encode(image).decode`, `b64encode` |
| [13](backend/app/shared/vision/client.py#L13) | `create_completion(base_url, payload, *, timeout)` | Calls: `requests.post` |

#### `backend/app/shared/vision/models.py`

[models.py](backend/app/shared/vision/models.py) ? 92 lines.

**Internal imports** None.

**Imported by** [backend/app/runtime/model_runtime.py](backend/app/runtime/model_runtime.py)

**Other imports** `configparser`, `os`, `pathlib`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [16](backend/app/shared/vision/models.py#L16) | `default_vision_model()` | Calls: `os.getenv` |
| [20](backend/app/shared/vision/models.py#L20) | `inspect_preset(preset)` | Calls: `ConfigParser`, `config.read`, `set`, `config.sections`, `dict`, `values.get`, `Path`, `model.is_absolute`, `model.resolve`, `value.strip`, `alias.split`, `next`, `configured_weights.add`, `directories.append` (+8 others) |
| [68](backend/app/shared/vision/models.py#L68) | `available_vision_models()` | Calls: `default_vision_model`, `os.getenv`, `Path(preset).is_file`, `Path`, `inspect_preset`, `Path(preset).resolve`, `options.get`, `options.setdefault`, `options.items` |
| [82](backend/app/shared/vision/models.py#L82) | `managed_vision_preset(preset: Path, output_directory: Path) -> Path` | Calls: `inspect_preset`, `preset.read_text(encoding='utf-8-sig').rstrip`, `preset.read_text`, `additions.items`, `'\n'.join`, `values.items`, `output.write_text` |

#### `backend/app/shared/vision/ocr.py`

[ocr.py](backend/app/shared/vision/ocr.py) ? 132 lines.

**Internal imports** [app.core.paths](backend/app/core/paths.py)

**Imported by** [backend/app/features/qualtrack/chat/attachment_extract.py](backend/app/features/qualtrack/chat/attachment_extract.py)

**Other imports** `PIL`, `cv2`, `easyocr`, `importlib.util`, `numpy`, `os`, `paddleocr`, `re`, `threading`, `typing`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [36](backend/app/shared/vision/ocr.py#L36) | `class OCRLine(NamedTuple)` | `text: str`; `confidence: float`; `box: list[list[int]]` |
| [42](backend/app/shared/vision/ocr.py#L42) | `requests_image_text(query: str) -> bool` | Calls: `bool`, `TEXT_REQUEST.search` |
| [46](backend/app/shared/vision/ocr.py#L46) | `paddle_models_available()` | Calls: `all`, `(MODEL_DIR / model / filename).is_file` |
| [51](backend/app/shared/vision/ocr.py#L51) | `easyocr_models_available()` | Calls: `all`, `(EASYOCR_MODEL_DIR / weight).is_file` |
| [55](backend/app/shared/vision/ocr.py#L55) | `available_ocr_models()` | Calls: `find_spec`, `paddle_models_available`, `models.append`, `easyocr_models_available` |
| [64](backend/app/shared/vision/ocr.py#L64) | `read_image_text(source: str \| BinaryIO, engine='paddleocr') -> list[OCRLine]` | Calls: `Image.open`, `ValueError`, `np.asarray`, `ImageOps.exif_transpose(image).convert`, `ImageOps.exif_transpose`, `cv2.cvtColor`, `easyocr_models_available`, `FileNotFoundError`, `easyocr.Reader`, `str`, `OCRLine`, `text.strip`, `float`, `round` (+8 others) |
| [128](backend/app/shared/vision/ocr.py#L128) | `format_ocr_lines(lines: list[OCRLine]) -> str` | Calls: `'\n'.join` |

#### `backend/app/shared/vision/question_answering.py`

[question_answering.py](backend/app/shared/vision/question_answering.py) ? 31 lines.

**Internal imports** [app.shared.vision.client](backend/app/shared/vision/client.py)

**Imported by** [backend/app/runtime/vision_worker.py](backend/app/runtime/vision_worker.py)

**Other imports** `os`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [13](backend/app/shared/vision/question_answering.py#L13) | `ask_image(base_url, image, media_type, question, history, model_name=None)` | Calls: `image_data_url`, `create_completion`, `os.getenv`, `int`, `response.raise_for_status`, `response.json()['choices'][0]['message']['content'].strip`, `response.json`, `RuntimeError` |

#### `backend/main.py`

[main.py](backend/main.py) ? 1 lines.

**Internal imports** [app.main](backend/app/main.py)

No class or named function declarations. Module-level imports, constants or initialization are described above.

#### `backend/migrations/env.py`

[env.py](backend/migrations/env.py) ? 21 lines.

**Internal imports** [app.database.session](backend/app/database/session.py), [app.features.qualtrack](backend/app/features/qualtrack/__init__.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py)

**Other imports** `alembic`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [7](backend/migrations/env.py#L7) | `migrate(connection)` | Calls: `context.configure`, `context.begin_transaction`, `context.run_migrations` |

#### `backend/migrations/versions/0001_normalized_qualtrack_operational_schema.py`

[0001_normalized_qualtrack_operational_schema.py](backend/migrations/versions/0001_normalized_qualtrack_operational_schema.py) ? 419 lines.

**Internal imports** None.

**Other imports** `alembic`, `sqlalchemy`, `typing`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [21](backend/migrations/versions/0001_normalized_qualtrack_operational_schema.py#L21) | `upgrade() -> None` | Upgrade schema. Calls: `op.create_table`, `sa.Column`, `sa.String`, `sa.CheckConstraint`, `sa.PrimaryKeyConstraint`, `sa.Integer`, `sa.UniqueConstraint`, `op.bulk_insert`, `sa.table`, `sa.column`, `sa.LargeBinary`, `sa.DateTime`, `sa.ForeignKeyConstraint`, `sa.JSON` (+6 others) |
| [358](backend/migrations/versions/0001_normalized_qualtrack_operational_schema.py#L358) | `downgrade() -> None` | Downgrade schema. Calls: `op.drop_table`, `op.batch_alter_table`, `batch_op.drop_index`, `batch_op.f` |

#### `backend/tests/test_advanced_insights.py`

[test_advanced_insights.py](backend/tests/test_advanced_insights.py) ? 199 lines.

**Internal imports** [app.database.migrations](backend/app/database/migrations.py), [app.features.qualtrack.advanced_insights](backend/app/features/qualtrack/advanced_insights.py), [app.features.qualtrack.complaints](backend/app/features/qualtrack/complaints.py), [app.features.qualtrack.insights](backend/app/features/qualtrack/insights.py), [app.features.qualtrack.intake.parser](backend/app/features/qualtrack/intake/parser.py), [app.features.qualtrack.intake.records](backend/app/features/qualtrack/intake/records.py), [app.features.qualtrack.intake.workbooks](backend/app/features/qualtrack/intake/workbooks.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.vehicle_history](backend/app/features/qualtrack/vehicle_history.py)

**Other imports** `datetime`, `io`, `openpyxl`, `sqlalchemy`, `sqlalchemy.orm`, `unittest`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [25](backend/tests/test_advanced_insights.py#L25) | `workbook_bytes(sheets)` | Calls: `Workbook`, `workbook.remove`, `sheets.items`, `workbook.create_sheet`, `sheet.append`, `BytesIO`, `workbook.save`, `output.getvalue` |
| [38](backend/tests/test_advanced_insights.py#L38) | `raw_row(day, model, serial, mode, new, asd, raybg, mce, warranty, software='Non-Software')` | Calls: No direct calls. |
| [43](backend/tests/test_advanced_insights.py#L43) | `class AdvancedInsightsTests(unittest.TestCase)` | No annotated fields. |
| [44](backend/tests/test_advanced_insights.py#L44) | `AdvancedInsightsTests.setUp(self)` | Calls: `create_engine`, `initialize_database`, `Session` |
| [49](backend/tests/test_advanced_insights.py#L49) | `AdvancedInsightsTests.add_complaint(self, values, fingerprint)` | Calls: `apply_snapshot`, `Complaint`, `accept_source`, `ComplaintSourceRow` |
| [55](backend/tests/test_advanced_insights.py#L55) | `AdvancedInsightsTests.tearDown(self)` | Calls: `self.db.close`, `self.engine.dispose` |
| [59](backend/tests/test_advanced_insights.py#L59) | `AdvancedInsightsTests.test_report_counts_modes_and_links_complaints(self)` | Calls: `workbook_bytes`, `raw_row`, `date`, `read_complaints`, `self.assertEqual`, `self.add_complaint`, `self.db.commit`, `advanced_analysis`, `InsightFilters`, `len`, `self.db.execute(filtered_complaints(self.db, ComplaintFilters(p2_metric='asd', p2_bucke...`, `self.db.execute`, `filtered_complaints`, `ComplaintFilters` |
| [98](backend/tests/test_advanced_insights.py#L98) | `AdvancedInsightsTests.test_detailed_import_review_and_classification_retention(self)` | Calls: `self.add_complaint`, `complaint_values`, `self.db.commit`, `workbook_bytes`, `raw_row`, `date`, `upload_tracker`, `self.assertEqual`, `self.db.scalar`, `select(ComplaintSourceRow).filter_by`, `select`, `resolve_review`, `apply_snapshot`, `advanced_analysis` (+1 others) |
| [119](backend/tests/test_advanced_insights.py#L119) | `AdvancedInsightsTests.test_waterfall_historical_totals_new_known_and_raybg_matrix(self)` | Calls: `workbook_bytes`, `raw_row`, `date`, `read_complaints`, `self.add_complaint`, `self.db.commit`, `InsightFilters`, `advanced_analysis`, `self.assertEqual`, `self.assertIsNone`, `self.db.execute(filtered_complaints(self.db, ComplaintFilters(**filters.model_dump(), p...`, `self.db.execute`, `filtered_complaints`, `ComplaintFilters` (+2 others) |
| [161](backend/tests/test_advanced_insights.py#L161) | `AdvancedInsightsTests.test_new_known_respects_partial_month_cutoff(self)` | Calls: `workbook_bytes`, `raw_row`, `date`, `read_complaints`, `self.add_complaint`, `self.db.commit`, `advanced_analysis`, `InsightFilters`, `self.assertEqual` |
| [175](backend/tests/test_advanced_insights.py#L175) | `AdvancedInsightsTests.test_vehicle_history_orders_occurrences_and_excludes_pending_review(self)` | Calls: `workbook_bytes`, `raw_row`, `date`, `read_complaints`, `self.add_complaint`, `self.db.commit`, `upload_tracker`, `self.assertEqual`, `vehicle_history`, `vehicle_summaries`, `len` |

#### `backend/tests/test_chat_analysis.py`

[test_chat_analysis.py](backend/tests/test_chat_analysis.py) ? 83 lines.

**Internal imports** [app.features.qualtrack.chat.analysis](backend/app/features/qualtrack/chat/analysis.py), [app.features.qualtrack.chat.queries](backend/app/features/qualtrack/chat/queries.py), [app.features.qualtrack.insights](backend/app/features/qualtrack/insights.py)

**Other imports** `datetime`, `json`, `pathlib`, `tempfile`, `unittest`, `unittest.mock`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [13](backend/tests/test_chat_analysis.py#L13) | `complaint(voc, *, model='Nexon', aggregate='Engine', priority=None, status=None, mileage=None)` | Calls: No direct calls. |
| [18](backend/tests/test_chat_analysis.py#L18) | `class ChatAnalysisTests(unittest.TestCase)` | No annotated fields. |
| [19](backend/tests/test_chat_analysis.py#L19) | `ChatAnalysisTests.test_complaint_table_follows_question_intent(self)` | Calls: `self.subTest`, `self.assertEqual`, `show_complaint_table`, `ChatPlan`, `self.assertFalse`, `self.assertTrue` |
| [34](backend/tests/test_chat_analysis.py#L34) | `ChatAnalysisTests.test_counts_comparison_and_uncertain_categories(self)` | Calls: `complaint`, `report`, `self.assertEqual`, `sum`, `len`, `ChatPlan`, `answer_facts`, `self.assertIn` |
| [53](backend/tests/test_chat_analysis.py#L53) | `ChatAnalysisTests.test_full_month_and_partial_month_comparisons(self)` | Calls: `ChatFilters`, `self.assertEqual`, `previous_period`, `date`, `self.assertIsNone` |
| [59](backend/tests/test_chat_analysis.py#L59) | `ChatAnalysisTests.test_cached_model_classification_and_unknown(self)` | Calls: `LABELS.index`, `Mock`, `json.dumps`, `tempfile.TemporaryDirectory`, `Path`, `range`, `complaint`, `classify_with_model`, `self.assertEqual`, `self.assertFalse` |
| [73](backend/tests/test_chat_analysis.py#L73) | `ChatAnalysisTests.test_model_filters_keep_shop_scope(self)` | Calls: `merge_scope`, `InsightFilters`, `ChatFilters`, `self.assertEqual`, `self.assertRaises`, `ChatPlan`, `normalize_vehicle_scope`, `self.assertIsNone` |

#### `backend/tests/test_relational_intake.py`

[test_relational_intake.py](backend/tests/test_relational_intake.py) ? 140 lines.

**Internal imports** [app.database.migrations](backend/app/database/migrations.py), [app.database.session](backend/app/database/session.py), [app.features.qualtrack.chat.queries](backend/app/features/qualtrack/chat/queries.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.main](backend/app/main.py)

**Other imports** `PIL`, `fastapi.testclient`, `io`, `json`, `openpyxl`, `sqlalchemy`, `sqlalchemy.exc`, `sqlalchemy.orm`, `sqlalchemy.pool`, `unittest`, `uuid`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [22](backend/tests/test_relational_intake.py#L22) | `class RelationalIntakeTests(unittest.TestCase)` | No annotated fields. |
| [23](backend/tests/test_relational_intake.py#L23) | `RelationalIntakeTests.setUp(self)` | Calls: `create_engine`, `self.addCleanup`, `event.listen`, `initialize_database`, `create_app`, `TestClient` |
| [29](backend/tests/test_relational_intake.py#L29) | `RelationalIntakeTests.setUp.database()` | Calls: `Session` |
| [39](backend/tests/test_relational_intake.py#L39) | `RelationalIntakeTests.upload(self, rows)` | Calls: `Workbook`, `sheet.append`, `BytesIO`, `book.save`, `data.getvalue` |
| [51](backend/tests/test_relational_intake.py#L51) | `RelationalIntakeTests.submit(self, data)` | Calls: `self.client.post`, `self.assertEqual`, `response.json` |
| [56](backend/tests/test_relational_intake.py#L56) | `RelationalIntakeTests.test_manual_investigation_survives_revisions_and_retries(self)` | Calls: `self.upload`, `self.assertEqual`, `self.submit`, `self.client.get(self.url).json`, `self.client.get`, `self.client.get('/api/qualtrack/tasks?shop=nexon').json`, `self.client.patch`, `len`, `self.client.get(path + '/history').json`, `str`, `uuid4`, `self.client.post`, `json.dumps`, `self.client.get(pager).json` (+14 others) |
| [93](backend/tests/test_relational_intake.py#L93) | `RelationalIntakeTests.test_vehicle_conflicts_and_provisional_identity(self)` | Calls: `self.submit`, `self.upload`, `self.assertEqual`, `self.client.get(self.url + '/review').json`, `self.client.get`, `self.client.post`, `Session`, `len`, `db.scalars(select(Vehicle)).all`, `db.scalars`, `select`, `db.scalar`, `select(Vehicle).filter_by`, `db.get` (+5 others) |
| [107](backend/tests/test_relational_intake.py#L107) | `RelationalIntakeTests.test_draft_and_evidence_round_trip(self)` | Calls: `self.submit`, `self.upload`, `self.client.get(self.url).json`, `self.client.get`, `self.assertEqual`, `self.client.put(pager, json=edit).json`, `self.client.put`, `BytesIO`, `Image.new('RGB', (40, 30), 'red').save`, `Image.new`, `self.client.post`, `image.getvalue`, `str`, `photo.json` (+2 others) |
| [131](backend/tests/test_relational_intake.py#L131) | `RelationalIntakeTests.test_manual_issue_retry_and_failed_import(self)` | Calls: `str`, `uuid4`, `self.client.post`, `self.assertEqual`, `self.client.post(self.url, json=body).json`, `first.json`, `self.client.get(self.url + '/imports').json`, `self.client.get`, `self.client.get(self.url).json` |

#### `backend/tests/test_shop_work.py`

[test_shop_work.py](backend/tests/test_shop_work.py) ? 124 lines.

**Internal imports** [app.database.migrations](backend/app/database/migrations.py), [app.database.session](backend/app/database/session.py), [app.features.qualtrack.intake.parser](backend/app/features/qualtrack/intake/parser.py), [app.features.qualtrack.intake.records](backend/app/features/qualtrack/intake/records.py), [app.features.qualtrack.models](backend/app/features/qualtrack/models.py), [app.features.qualtrack.tasks](backend/app/features/qualtrack/tasks.py), [app.main](backend/app/main.py)

**Other imports** `PIL`, `fastapi.testclient`, `io`, `json`, `openpyxl`, `pptx`, `sqlalchemy`, `sqlalchemy.orm`, `sqlalchemy.pool`, `unittest`, `uuid`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [23](backend/tests/test_shop_work.py#L23) | `class ShopWorkTests(unittest.TestCase)` | No annotated fields. |
| [24](backend/tests/test_shop_work.py#L24) | `ShopWorkTests.setUp(self)` | Calls: `create_engine`, `event.listen`, `initialize_database`, `Session`, `apply_snapshot`, `Complaint`, `complaint_values`, `accept_source`, `ComplaintSourceRow`, `route_complaints`, `db.commit`, `create_app`, `TestClient`, `BytesIO` (+3 others) |
| [39](backend/tests/test_shop_work.py#L39) | `ShopWorkTests.setUp.database()` | Calls: `Session` |
| [50](backend/tests/test_shop_work.py#L50) | `ShopWorkTests.tearDown(self)` | Calls: `self.client.close`, `self.engine.dispose` |
| [54](backend/tests/test_shop_work.py#L54) | `ShopWorkTests.submit(self, version=0, changes=None, photos=None, selected=None, request_id=None, shop='nexon')` | Calls: `str`, `uuid4`, `self.client.post`, `json.dumps`, `range`, `len` |
| [62](backend/tests/test_shop_work.py#L62) | `ShopWorkTests.test_shop_work_updates_one_pager_and_vehicle_history(self)` | Calls: `str`, `uuid4`, `self.submit`, `self.assertEqual`, `first.json`, `len`, `next`, `self.client.get`, `duplicate.json`, `second.json`, `self.client.get(self.path).json`, `self.client.get(f'/api/qualtrack/complaints/{self.complaint_id}/vehicle-history').json`, `load_workbook`, `BytesIO` (+6 others) |
| [112](backend/tests/test_shop_work.py#L112) | `ShopWorkTests.test_photo_limit_and_invalid_upload_are_atomic(self)` | Calls: `str`, `range`, `self.assertEqual`, `self.submit`, `self.client.get(self.path).json`, `self.client.get`, `uuid4`, `self.client.post`, `json.dumps` |

#### `backend/tests/test_standalone.py`

[test_standalone.py](backend/tests/test_standalone.py) ? 90 lines.

**Internal imports** [app.core.paths](backend/app/core/paths.py), [app.database](backend/app/database/__init__.py), [app.database.session](backend/app/database/session.py), [app.features.qualtrack.chat](backend/app/features/qualtrack/chat/__init__.py), [app.features.qualtrack.chat.analysis](backend/app/features/qualtrack/chat/analysis.py), [app.features.qualtrack.chat.attachment_store](backend/app/features/qualtrack/chat/attachment_store.py), [app.features.qualtrack.chat.queries](backend/app/features/qualtrack/chat/queries.py), [app.main](backend/app/main.py), [app.runtime.model_runtime](backend/app/runtime/model_runtime.py)

**Other imports** `contextlib`, `fastapi.testclient`, `sqlalchemy`, `sqlalchemy.pool`, `sqlite3`, `unittest`, `unittest.mock`, `uuid`.

| Line | Declaration / signature | Fields, decorators and direct calls |
| --- | --- | --- |
| [20](backend/tests/test_standalone.py#L20) | `class StandaloneTests(unittest.TestCase)` | No annotated fields. |
| [21](backend/tests/test_standalone.py#L21) | `StandaloneTests.test_api_and_data(self)` | Calls: `create_engine`, `event.listen`, `session.SessionLocal.configure`, `APP_DB_PATH.is_file`, `closing`, `sqlite3.connect`, `APP_DB_PATH.as_uri`, `engine.raw_connection`, `source.backup`, `target.close`, `patch.object`, `TestClient`, `create_app`, `self.assertEqual` (+23 others) |

Inline Python functions (lambdas).

| Line | Owning scope | Callback context | Expression |
| --- | --- | --- | --- |
| [69](backend/tests/test_standalone.py#L69) | `StandaloneTests.test_api_and_data` | `side_effect` | `lambda operation, *args, **kwargs: bot.ask(*args)` |
| [71](backend/tests/test_standalone.py#L71) | `StandaloneTests.test_api_and_data` | `side_effect` | `lambda rows, *_: classify_records(rows)` |


### 9.2 JavaScript and JSX declarations, imports and callback index

#### `frontend/vite.config.js`

[vite.config.js](frontend/vite.config.js) ? 41 lines.

**Internal imports** None.

**Package imports** `vite`, `@vitejs/plugin-react`, `node:fs`, `node:path`.

No named function declarations.

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [6](frontend/vite.config.js#L6) | `<module>` | `defineConfig callback` | `({ command }) => { const config = { plugins: [react()] }; if (command !== "serve") return config; const { QA_TLS_CERT_PATH, QA_TLS_KEY_PATH } = process.env; if (Boo...` |

#### `frontend/src/features/inspections/InspectionPosition.jsx`

[InspectionPosition.jsx](frontend/src/features/inspections/InspectionPosition.jsx) ? 218 lines.

**Internal imports** [frontend/src/features/inspections/InspectionSurfaceDialog.jsx](frontend/src/features/inspections/InspectionSurfaceDialog.jsx)

**Imported by** [frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [3](frontend/src/features/inspections/InspectionPosition.jsx#L3) | `SurfaceDialog()` | `import` |
| [7](frontend/src/features/inspections/InspectionPosition.jsx#L7) | `sideLabel(side)` | `side[0].toUpperCase`, `side.slice` |
| [11](frontend/src/features/inspections/InspectionPosition.jsx#L11) | `withinImage(value)` | `Math.max`, `Math.min` |
| [15](frontend/src/features/inspections/InspectionPosition.jsx#L15) | `MarkDefectDialog({ vehicle, position, onUse, onCancel, onModelView })` | `useState`, `useRef`, `useEffect`, `SIDES.map` |
| [27](frontend/src/features/inspections/InspectionPosition.jsx#L27) | `MarkDefectDialog.selectSide(nextSide)` | `setImageState`, `setSide` |
| [33](frontend/src/features/inspections/InspectionPosition.jsx#L33) | `MarkDefectDialog.place(event)` | `setMarker`, `image.current.getBoundingClientRect`, `withinImage` |
| [47](frontend/src/features/inspections/InspectionPosition.jsx#L47) | `MarkDefectDialog.move(event)` | `event.preventDefault`, `setMarker`, `withinImage` |
| [140](frontend/src/features/inspections/InspectionPosition.jsx#L140) | `InspectionPosition({ vehicles, catalogError, disabled, model, position, onChange, savedModelUrl, previewUrl, openModelLabel, lockModel = false, showModelPreview = false, })` | `useState`, `vehicles?.find`, `Object.keys`, `model?.replaceAll`, `Boolean`, `vehicles?.map`, `sideLabel` |
| [155](frontend/src/features/inspections/InspectionPosition.jsx#L155) | `InspectionPosition.accept(mark, png)` | `onChange`, `setView` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [23](frontend/src/features/inspections/InspectionPosition.jsx#L23) | `MarkDefectDialog` | `useEffect callback` | `() => { if (!dialog.current.open) dialog.current.showModal(); }` |
| [69](frontend/src/features/inspections/InspectionPosition.jsx#L69) | `MarkDefectDialog` | `onCancel handler` | `(event) => { event.preventDefault(); onCancel(); }` |
| [79](frontend/src/features/inspections/InspectionPosition.jsx#L79) | `MarkDefectDialog` | `SIDES.map callback` | `(item) => <button type="button" key={item} aria-pressed={side === item} onClick={() => selectSide(item)} > {sideLabel(item)} </button>` |
| [84](frontend/src/features/inspections/InspectionPosition.jsx#L84) | `MarkDefectDialog` | `onClick handler` | `() => selectSide(item)` |
| [108](frontend/src/features/inspections/InspectionPosition.jsx#L108) | `MarkDefectDialog` | `onLoad handler` | `() => setImageState("ready")` |
| [109](frontend/src/features/inspections/InspectionPosition.jsx#L109) | `MarkDefectDialog` | `onError handler` | `() => setImageState("error")` |
| [122](frontend/src/features/inspections/InspectionPosition.jsx#L122) | `MarkDefectDialog` | `onClick handler` | `() => { dialog.current.close(); onModelView(); }` |
| [126](frontend/src/features/inspections/InspectionPosition.jsx#L126) | `MarkDefectDialog` | `onClick handler` | `() => setMarker(null)` |
| [131](frontend/src/features/inspections/InspectionPosition.jsx#L131) | `MarkDefectDialog` | `onClick handler` | `() => onUse(visibleMarker)` |
| [145](frontend/src/features/inspections/InspectionPosition.jsx#L145) | `InspectionPosition` | `vehicles?.find callback` | `(item) => item.id === model` |
| [167](frontend/src/features/inspections/InspectionPosition.jsx#L167) | `InspectionPosition` | `onChange handler` | `(event) => onChange(event.target.value \|\| null, null)` |
| [171](frontend/src/features/inspections/InspectionPosition.jsx#L171) | `InspectionPosition` | `vehicles?.map callback` | `(item) => <option key={item.id} value={item.id}>{item.name}</option>` |
| [176](frontend/src/features/inspections/InspectionPosition.jsx#L176) | `InspectionPosition` | `onClick handler` | `() => { setView(surfaceModel && (hasModelPreview \|\| !hasPhotoViews \|\| isSurface \|\| !position) ? "3d" : "photo"); }` |
| [190](frontend/src/features/inspections/InspectionPosition.jsx#L190) | `InspectionPosition` | `onClick handler` | `() => onChange(model, null)` |
| [199](frontend/src/features/inspections/InspectionPosition.jsx#L199) | `InspectionPosition` | `onCancel handler` | `() => setView(null)` |
| [201](frontend/src/features/inspections/InspectionPosition.jsx#L201) | `InspectionPosition` | `ConditionalExpression callback` | `() => setView("3d")` |
| [209](frontend/src/features/inspections/InspectionPosition.jsx#L209) | `InspectionPosition` | `onCancel handler` | `() => setView(null)` |
| [211](frontend/src/features/inspections/InspectionPosition.jsx#L211) | `InspectionPosition` | `ConditionalExpression callback` | `() => setView("photo")` |

#### `frontend/src/features/inspections/InspectionSurfaceDialog.jsx`

[InspectionSurfaceDialog.jsx](frontend/src/features/inspections/InspectionSurfaceDialog.jsx) ? 450 lines.

**Internal imports** None.

**Imported by** [frontend/src/features/inspections/InspectionPosition.jsx](frontend/src/features/inspections/InspectionPosition.jsx)

**Package imports** `react`, `three`, `three/addons/loaders/GLTFLoader.js`, `three/addons/controls/OrbitControls.js`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [26](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L26) | `doorId(object)` | No direct calls. |
| [30](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L30) | `disposeVehicle(vehicle)` | `Set`, `vehicle.traverse`, `textures.forEach` |
| [48](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L48) | `createMarker(radius)` | `Group`, `MeshBasicMaterial`, `Mesh`, `TorusGeometry`, `CircleGeometry`, `marker.add` |
| [61](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L61) | `InspectionSurfaceDialog({ model, position, onUse, onCancel, onPhotoViews, fallbackUrl, readOnly = false, thumbnail = false, })` | `useRef`, `useState`, `useEffect`, `Object.entries(VIEWS).map`, `Object.entries` |
| [95](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L95) | `InspectionSurfaceDialog.render()` | `renderer.render` |
| [99](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L99) | `InspectionSurfaceDialog.resize()` | `camera.updateProjectionMatrix`, `renderer.setSize`, `render` |
| [108](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L108) | `InspectionSurfaceDialog.updateMarker()` | `doors.get`, `markerMesh.position.copy`, `anchor.localToWorld`, `new Vector3().fromArray`, `Vector3`, `new Vector3().fromArray(markerPosition.normal).normalize`, `normal.transformDirection`, `markerMesh.position.addScaledVector`, `markerMesh.quaternion.setFromUnitVectors` |
| [119](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L119) | `InspectionSurfaceDialog.showMarker(value)` | `Boolean`, `updateMarker`, `render` |
| [126](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L126) | `InspectionSurfaceDialog.setDoorOpening(door, opening)` | `door.object.quaternion.copy`, `door.object.rotateY` |
| [132](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L132) | `InspectionSurfaceDialog.animateDoors(now)` | `doors.values`, `Math.min`, `setDoorOpening`, `updateMarker`, `render`, `[...doors.values()].some`, `requestAnimationFrame` |
| [149](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L149) | `InspectionSurfaceDialog.pickSurface(event)` | `renderer.domElement.getBoundingClientRect`, `raycaster.setFromCamera`, `Vector2`, `raycaster.intersectObject`, `doors.get`, `doorId` |
| [165](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L165) | `async InspectionSurfaceDialog.loadModel()` | `WebGLRenderer`, `renderer.setPixelRatio`, `Math.min`, `renderer.domElement.setAttribute`, `container.appendChild`, `Color`, `scene.add`, `AmbientLight`, `DirectionalLight`, `key.position.set`, `fill.position.set`, `new GLTFLoader().loadAsync` (+24 others) |
| [225](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L225) | `InspectionSurfaceDialog.loadModel.preset(direction)` | `controls.target.copy`, `camera.position.copy(center).addScaledVector`, `camera.position.copy`, `new Vector3(...direction).normalize`, `Vector3`, `controls.update`, `render` |
| [231](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L231) | `InspectionSurfaceDialog.loadModel.hit(event)` | `pickSurface`, `hit.face.normal.clone().transformDirection`, `hit.face.normal.clone`, `normal.dot`, `normal.negate`, `normal.applyQuaternion`, `anchor.getWorldQuaternion(anchor.quaternion.clone()).invert`, `anchor.getWorldQuaternion`, `anchor.quaternion.clone`, `anchor.worldToLocal(hit.point.clone()).toArray`, `anchor.worldToLocal`, `hit.point.clone` (+1 others) |
| [247](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L247) | `InspectionSurfaceDialog.loadModel.toggleDoor(event)` | `pickSurface`, `performance.now`, `requestAnimationFrame` |
| [254](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L254) | `InspectionSurfaceDialog.loadModel.capture(value)` | `camera.position.toArray`, `controls.target.toArray`, `renderer.getSize`, `renderer.getPixelRatio`, `Math.min`, `Math.max`, `renderer.setPixelRatio`, `renderer.setSize`, `Math.round`, `render`, `renderer.domElement.toDataURL("image/png").split`, `renderer.domElement.toDataURL` (+4 others) |
| [318](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L318) | `InspectionSurfaceDialog.close()` | `dialog.current.close`, `onCancel` |
| [323](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L323) | `InspectionSurfaceDialog.setMode(nextMarking)` | `setMarking` |
| [329](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L329) | `InspectionSurfaceDialog.startGesture(event)` | No direct calls. |
| [343](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L343) | `InspectionSurfaceDialog.cancelGestureOnDrag(event)` | `Math.hypot` |
| [350](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L350) | `InspectionSurfaceDialog.finishGesture(event)` | `cancelGestureOnDrag`, `viewer.current.toggleDoor`, `viewer.current.hit`, `viewer.current.showMarker`, `setMarker`, `setStatus` |
| [366](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L366) | `InspectionSurfaceDialog.confirm()` | `viewer.current.capture`, `setStatus`, `dialog.current.close`, `onUse` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [32](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L32) | `disposeVehicle` | `vehicle.traverse callback` | `(object) => { if (!object.isMesh) return; object.geometry.dispose(); for (const material of [object.material].flat()) { for (const value of Object.values(mater...` |
| [42](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L42) | `disposeVehicle` | `textures.forEach callback` | `(texture) => { texture.dispose(); texture.image?.close?.(); }` |
| [73](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L73) | `InspectionSurfaceDialog` | `useEffect callback` | `() => { if (!thumbnail && !dialog.current.open) dialog.current.showModal(); }` |
| [77](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L77) | `InspectionSurfaceDialog` | `useEffect callback` | `() => { const container = host.current; setReady(false); setStatus("Loading 3D model..."); let cancelled = false; let vehicle; let markerMesh; let render...` |
| [144](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L144) | `InspectionSurfaceDialog.animateDoors` | `[...doors.values()].some callback` | `(door) => door.motion` |
| [193](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L193) | `InspectionSurfaceDialog.loadModel` | `vehicle.traverse callback` | `(object) => { const { inspectionDoorDirection, part_type, hinge_axis, open_angle_deg } = object.userData; let openAngle; if (inspectionDoorDirection === 1 \|\|...` |
| [270](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L270) | `InspectionSurfaceDialog.loadModel.capture` | `[...doors].map callback` | `([name, door]) => [name, door.opening]` |
| [304](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L304) | `InspectionSurfaceDialog` | `returned cleanup/callback` | `() => { cancelled = true; viewer.current = null; if (frameId !== undefined) cancelAnimationFrame(frameId); observer?.disconnect(); controls?.dispose(); i...` |
| [389](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L389) | `InspectionSurfaceDialog` | `onCancel handler` | `(event) => { event.preventDefault(); close(); }` |
| [390](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L390) | `InspectionSurfaceDialog` | `onClick handler` | `(event) => { if (!readOnly \|\| event.target !== dialog.current) return; const bounds = dialog.current.getBoundingClientRect(); if (event.clientX < bounds.lef...` |
| [403](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L403) | `InspectionSurfaceDialog` | `Object.entries(VIEWS).map callback` | `([name, direction]) => <button type="button" key={name} onClick={() => viewer.current.preset(direction)}>{name}</button>` |
| [404](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L404) | `InspectionSurfaceDialog` | `onClick handler` | `() => viewer.current.preset(direction)` |
| [410](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L410) | `InspectionSurfaceDialog` | `onClick handler` | `() => setMode(false)` |
| [411](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L411) | `InspectionSurfaceDialog` | `onClick handler` | `() => setMode(true)` |
| [425](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L425) | `InspectionSurfaceDialog` | `ConditionalExpression callback` | `(event) => event.preventDefault()` |
| [429](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L429) | `InspectionSurfaceDialog` | `onPointerCancel handler` | `() => { gesture.current = null; }` |
| [430](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L430) | `InspectionSurfaceDialog` | `onPointerLeave handler` | `() => { gesture.current = null; }` |
| [438](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L438) | `InspectionSurfaceDialog` | `onClick handler` | `() => { dialog.current.close(); onPhotoViews(); }` |
| [439](frontend/src/features/inspections/InspectionSurfaceDialog.jsx#L439) | `InspectionSurfaceDialog` | `onClick handler` | `() => { viewer.current.showMarker(null); setMarker(null); }` |

#### `frontend/src/features/qualtrack/Qualtrack.jsx`

[Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx) ? 145 lines.

**Internal imports** [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx), [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx), [frontend/src/features/qualtrack/Qualtrack.css](frontend/src/features/qualtrack/Qualtrack.css), [frontend/src/features/qualtrack/chat/QualtrackChat.jsx](frontend/src/features/qualtrack/chat/QualtrackChat.jsx), [frontend/src/features/qualtrack/navigation.js](frontend/src/features/qualtrack/navigation.js), [frontend/src/features/qualtrack/insights/QualtrackInsights.jsx](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx), [frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx)

**Imported by** [frontend/src/main.jsx](frontend/src/main.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [9](frontend/src/features/qualtrack/Qualtrack.jsx#L9) | `Insights()` | `import` |
| [10](frontend/src/features/qualtrack/Qualtrack.jsx#L10) | `OnePager()` | `import` |
| [12](frontend/src/features/qualtrack/Qualtrack.jsx#L12) | `Qualtrack()` | `useQualtrackNavigation`, `useState`, `Object.hasOwn`, `Object.entries(config.shops).map`, `Object.entries`, `useEffect`, `Object.keys`, `Object.entries(config.legacy_shops).map` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [24](frontend/src/features/qualtrack/Qualtrack.jsx#L24) | `Qualtrack` | `Object.entries(config.shops).map callback` | `([id, label]) => <a key={id} href={QUALITY + "/" + id} aria-current={id === shop ? "page" : undefined}> {label} </a>` |
| [32](frontend/src/features/qualtrack/Qualtrack.jsx#L32) | `Qualtrack` | `useEffect callback` | `() => { const controller = new AbortController(); qualtrackRequest("/config", { signal: controller.signal }) .then((value) => { if (controller.signal.abo...` |
| [35](frontend/src/features/qualtrack/Qualtrack.jsx#L35) | `Qualtrack` | `qualtrackRequest("/config", { signal: controller.signal }) .then callback` | `(value) => { if (controller.signal.aborted) return; setConfig(value); }` |
| [39](frontend/src/features/qualtrack/Qualtrack.jsx#L39) | `Qualtrack` | `qualtrackRequest("/config", { signal: controller.signal }) .th... callback` | `(err) => { if (!controller.signal.aborted) setError(err.message); }` |
| [40](frontend/src/features/qualtrack/Qualtrack.jsx#L40) | `Qualtrack` | `returned cleanup/callback` | `() => controller.abort()` |
| [43](frontend/src/features/qualtrack/Qualtrack.jsx#L43) | `Qualtrack` | `useEffect callback` | `() => { document.title = complaintId ? "Complaint #" + complaintId + " \| QualTrack" : showInsights ? "Insights \| QualTrack" : shopLabel ? shopLabel + "...` |
| [98](frontend/src/features/qualtrack/Qualtrack.jsx#L98) | `Qualtrack` | `Object.entries(config.legacy_shops).map callback` | `([id, label]) => <a key={id} href={QUALITY + "/" + id} aria-current={id === shop ? "page" : undefined}> {label} (previous queue) </a>` |
| [123](frontend/src/features/qualtrack/Qualtrack.jsx#L123) | `Qualtrack` | `Object.entries(config.shops).map callback` | `([id, label]) => <li key={id}> <a href={SHOP_PATH + id}>{label}<span aria-hidden="true">→</span></a> </li>` |

#### `frontend/src/features/qualtrack/api.js`

[api.js](frontend/src/features/qualtrack/api.js) ? 33 lines.

**Internal imports** None.

**Imported by** [frontend/src/features/qualtrack/chat/QualtrackChat.jsx](frontend/src/features/qualtrack/chat/QualtrackChat.jsx), [frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx), [frontend/src/features/qualtrack/components/ShopWork.jsx](frontend/src/features/qualtrack/components/ShopWork.jsx), [frontend/src/features/qualtrack/hooks/useQualtrackData.js](frontend/src/features/qualtrack/hooks/useQualtrackData.js), [frontend/src/features/qualtrack/intake/ManualIssueForm.jsx](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [1](frontend/src/features/qualtrack/api.js#L1) | `async qualtrackRequest(path, { method = "GET", body, signal } = {})` | `fetch`, `JSON.stringify`, `response.headers.get("content-type")?.includes`, `response.headers.get`, `response.json`, `path.startsWith`, `Error`, `Array.isArray` |

#### `frontend/src/features/qualtrack/chat/QualtrackChat.jsx`

[QualtrackChat.jsx](frontend/src/features/qualtrack/chat/QualtrackChat.jsx) ? 626 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/api.js](frontend/src/features/qualtrack/api.js), [frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx), [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/chat/chatExport.js](frontend/src/features/qualtrack/chat/chatExport.js)

**Imported by** [frontend/src/features/qualtrack/Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx)

**Package imports** `react`, `react-dom`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [18](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L18) | `Scope({ filters, config })` | `Object.entries`, `values.map(([key, value]) => [names[key], Array.isArray(value) ? value.join("...`, `values.map` |
| [32](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L32) | `ComplaintBreakdown({ analysis })` | `Math.max`, `columns.map`, `Array.from` |
| [59](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L59) | `ComplaintPreview({ complaints })` | `useState`, `useMemo`, `Math.ceil`, `Math.min`, `useEffect`, `chatComplaintColumns.map`, `rows.slice(start, end).map`, `rows.slice` |
| [94](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L94) | `Answer({ result, question, config, onOpenIssue })` | `useState`, `renderReferences`, `Boolean`, `[["Complaints", analysis.metrics.total], ["Repeat flagged", analysis.metrics....`, `[["Model", analysis.models, analysis.issues_by_model], ["Month", analysis.mon...`, `result.groups.map`, `(result.attachment_sources ?? []).map`, `complaints.slice(0, visibleCount).map`, `complaints.slice` |
| [100](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L100) | `Answer.renderReferences(text)` | `text.split(/((?:\bComplaints?\s*)?#\s*\d+)/gi).map`, `text.split` |
| [109](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L109) | `async Answer.download(format)` | `setExporting`, `setExportError`, `exportChatComplaints`, `exportChatAnswer` |
| [183](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L183) | `ChatIssueDialog({ source, config, shopPage, shop, onClose })` | `useState`, `useEffect` |
| [210](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L210) | `newSessionId()` | `crypto.getRandomValues`, `Uint8Array`, `Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join`, `Array.from`, `[hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex...`, `hex.slice` |
| [218](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L218) | `endSession(session)` | `navigator.sendBeacon`, `fetch(url, { method: "POST", keepalive: true }).catch`, `fetch` |
| [226](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L226) | `useChatSession(session)` | `useState`, `useEffect` |
| [233](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L233) | `useChatSession.status(result)` | `setResult`, `setTimeout` |
| [242](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L242) | `useChatSession.reportError(error)` | `setResult` |
| [255](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L255) | `QualtrackChat({ filters, config, shopPage, disabled, inline })` | `useState`, `useRef`, `turns.filter`, `useChatSession`, `attachments.filter((item) => item.status === "ready").map`, `attachments.filter`, `[...attachmentIds].sort().join`, `[...attachmentIds].sort`, `attachments.some`, `useEffect`, `useLayoutEffect`, `(filters.shop ? ["How many open issues does this shop have?", examples[1]] : ...` (+4 others) |
| [289](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L289) | `QualtrackChat.resetAttachments()` | `setUploading`, `setAttachments` |
| [296](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L296) | `QualtrackChat.leaving()` | `request.current?.abort`, `endSession` |
| [300](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L300) | `QualtrackChat.restored(event)` | `setSession`, `newSessionId`, `setOpen`, `setFullscreen`, `setBusy`, `setPendingQuestion`, `setDrafts`, `setTurns`, `resetAttachments`, `setError` |
| [374](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L374) | `QualtrackChat.setQuestion(value)` | `setDrafts` |
| [378](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L378) | `QualtrackChat.openChat()` | `setOpen`, `setError`, `retry` |
| [384](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L384) | `QualtrackChat.minimize()` | `setFullscreen`, `setOpen`, `requestAnimationFrame` |
| [390](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L390) | `QualtrackChat.clearChat()` | `request.current?.abort`, `setBusy`, `setPendingQuestion`, `setTurns`, `setQuestion`, `setSelectedIssue`, `setError`, `questionInput.current?.focus` |
| [405](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L405) | `QualtrackChat.retry()` | `request.current?.abort`, `setBusy`, `setPendingQuestion`, `setError`, `endSession`, `resetAttachments`, `setTurns`, `setSession`, `newSessionId` |
| [417](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L417) | `async QualtrackChat.addAttachments(event)` | `Array.from`, `setError`, `chosen.slice`, `Set`, `setUploading`, `files.map`, `setAttachments`, `files.entries`, `batch.canceled.has`, `FormData`, `body.append`, `qualtrackRequest` |
| [481](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L481) | `async QualtrackChat.removeAttachment(item)` | `uploadBatch.current?.canceled.add`, `setAttachments`, `setError`, `qualtrackRequest` |
| [501](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L501) | `async QualtrackChat.submit(event)` | `event.preventDefault`, `question.trim`, `AbortController`, `setBusy`, `setError`, `setPendingQuestion`, `visibleTurns.filter((turn) => !turn.attachmentKey \|\| turn.attachmentKey ===...`, `visibleTurns.filter`, `qualtrackRequest`, `setTurns`, `setQuestion` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [27](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L27) | `Scope` | `values.map callback` | `([key, value]) => [names[key], Array.isArray(value) ? value.join(", ") : labels[key]?.[value] \|\| (key === "date_from" \|\| key === "date_to" ? formatDate(value) : ...` |
| [34](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L34) | `ComplaintBreakdown` | `columns.map callback` | `([, items]) => items.length` |
| [41](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L41) | `ComplaintBreakdown` | `columns.map callback` | `([label]) => <th scope="col" key={label}>{label}</th>` |
| [43](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L43) | `ComplaintBreakdown` | `Array.from callback` | `(_, index) => <tr key={index}> {columns.map(([label, items]) => <td key={label}> {items[index] && <div className="chat-breakdown-cell"> <span>{items[index].label...` |
| [45](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L45) | `ComplaintBreakdown` | `columns.map callback` | `([label, items]) => <td key={label}> {items[index] && <div className="chat-breakdown-cell"> <span>{items[index].label}</span><strong>{items[index].count}</strong> </di...` |
| [62](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L62) | `ComplaintPreview` | `useMemo callback` | `() => chatComplaintRows(complaints)` |
| [68](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L68) | `ComplaintPreview` | `useEffect callback` | `() => { setPage(0); }` |
| [75](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L75) | `ComplaintPreview` | `chatComplaintColumns.map callback` | `(column) => <th key={column} scope="col">{column}</th>` |
| [77](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L77) | `ComplaintPreview` | `rows.slice(start, end).map callback` | `(row) => <tr key={row[0]}> {row.map((value, column) => <td key={column}>{value}</td>)} </tr>` |
| [78](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L78) | `ComplaintPreview` | `row.map callback` | `(value, column) => <td key={column}>{value}</td>` |
| [86](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L86) | `ComplaintPreview` | `onClick handler` | `() => setPage(currentPage - 1)` |
| [87](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L87) | `ComplaintPreview` | `onClick handler` | `() => setPage(currentPage + 1)` |
| [100](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L100) | `Answer.renderReferences` | `text.split(/((?:\bComplaints?\s*)?#\s*\d+)/gi).map callback` | `(part, index) => { const reference = part.match(/^(?:Complaints?\s*)?#\s*(\d+)$/i); const source = reference && complaints.find((item) => item.id === Number(referen...` |
| [102](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L102) | `Answer.renderReferences` | `complaints.find callback` | `(item) => item.id === Number(reference[1])` |
| [105](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L105) | `Answer.renderReferences` | `onClick handler` | `() => onOpenIssue(source)` |
| [131](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L131) | `Answer` | `onClick handler` | `() => download("complaints")` |
| [132](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L132) | `Answer` | `onClick handler` | `() => download("analysis")` |
| [140](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L140) | `Answer` | `[["Complaints", analysis.metrics.total], ["Repeat flagged", an... callback` | `([label, count]) => <div key={label}><strong>{count}</strong><span>{label}</span></div>` |
| [148](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L148) | `Answer` | `[["Model", analysis.models, analysis.issues_by_model], ["Month... callback` | `([, categories]) => categories.length > 1` |
| [148](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L148) | `Answer` | `[["Model", analysis.models, analysis.issues_by_model], ["Month... callback` | `([label, , items]) => <section key={label}> <h4>{label}</h4><div className="chat-analysis-table-wrap"><table className="chat-analysis-table"> <thead><tr><th>{label}</th>...` |
| [151](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L151) | `Answer` | `items.map callback` | `(item) => <tr key={?${item.dimension}-${item.label}?}><td>{item.dimension}</td><td>{item.label}</td><td>{item.count}</td></tr>` |
| [158](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L158) | `Answer` | `result.groups.map callback` | `({ label, count }) => <div key={label}><dt>{label}</dt><dd>{count}</dd></div>` |
| [161](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L161) | `Answer` | `(result.attachment_sources ?? []).map callback` | `(source) => <p key={source.id} className="insights-chat-scope"> [{source.id}] {source.filename} · {source.location} · Unverified attachment </p>` |
| [168](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L168) | `Answer` | `complaints.slice(0, visibleCount).map callback` | `(source) => <button key={source.id} type="button" className="insights-chat-source" aria-haspopup="dialog" onClick={() => onOpenIssue(source)}> <strong>{source....` |
| [170](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L170) | `Answer` | `onClick handler` | `() => onOpenIssue(source)` |
| [177](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L177) | `Answer` | `onClick handler` | `() => setVisibleCount((count) => count + 10)` |
| [177](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L177) | `Answer` | `setVisibleCount callback` | `(count) => count + 10` |
| [187](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L187) | `ChatIssueDialog` | `useEffect callback` | `() => { const controller = new AbortController(); qualtrackRequest("/complaints/" + source.id, { signal: controller.signal }) .then((data) => { if (!cont...` |
| [190](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L190) | `ChatIssueDialog` | `qualtrackRequest("/complaints/" + source.id, { signal: control... callback` | `(data) => { if (!controller.signal.aborted) setItem(data); }` |
| [191](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L191) | `ChatIssueDialog` | `qualtrackRequest("/complaints/" + source.id, { signal: control... callback` | `(err) => { if (!controller.signal.aborted) setError(err.message); }` |
| [192](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L192) | `ChatIssueDialog` | `returned cleanup/callback` | `() => controller.abort()` |
| [214](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L214) | `newSessionId` | `Array.from callback` | `(byte) => byte.toString(16).padStart(2, "0")` |
| [222](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L222) | `endSession` | `fetch(url, { method: "POST", keepalive: true }).catch callback` | `() => {}` |
| [228](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L228) | `useChatSession` | `useEffect callback` | `() => { if (!session) return; const controller = new AbortController(); const path = "/chat/sessions/" + session; let timer; function status(result) { if...` |
| [237](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L237) | `useChatSession.status` | `setTimeout callback` | `() => { qualtrackRequest(path + "/heartbeat", { method: "POST", signal: controller.signal }) .then(status).catch(reportError); }` |
| [246](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L246) | `useChatSession` | `returned cleanup/callback` | `() => { controller.abort(); clearTimeout(timer); }` |
| [280](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L280) | `QualtrackChat` | `turns.filter callback` | `(turn) => turn.scope === scope` |
| [285](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L285) | `QualtrackChat` | `attachments.filter callback` | `(item) => item.status === "ready"` |
| [285](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L285) | `QualtrackChat` | `attachments.filter((item) => item.status === "ready").map callback` | `(item) => item.id` |
| [287](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L287) | `QualtrackChat` | `attachments.some callback` | `(item) => item.status === "removing"` |
| [295](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L295) | `QualtrackChat` | `useEffect callback` | `() => { function leaving() { request.current?.abort(); endSession(session); } function restored(event) { if (!event.persisted) return; setSession(newSess...` |
| [315](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L315) | `QualtrackChat` | `returned cleanup/callback` | `() => { window.removeEventListener("pagehide", leaving); window.removeEventListener("pageshow", restored); request.current?.abort(); }` |
| [322](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L322) | `QualtrackChat` | `useEffect callback` | `() => { if (open && !inline) title.current?.focus(); }` |
| [326](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L326) | `QualtrackChat` | `useEffect callback` | `() => { setSelectedIssue(null); }` |
| [330](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L330) | `QualtrackChat` | `useEffect callback` | `() => { setFullscreen(false); }` |
| [334](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L334) | `QualtrackChat` | `useEffect callback` | `() => { if (!fullscreen \|\| !panel.current) return; fullscreenButton.current?.focus({ preventScroll: true }); const previousOverflow = document.body.sty...` |
| [349](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L349) | `QualtrackChat` | `returned cleanup/callback` | `() => { document.body.style.overflow = previousOverflow; background.forEach((element) => { element.inert = false; }); }` |
| [351](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L351) | `QualtrackChat` | `background.forEach callback` | `(element) => { element.inert = false; }` |
| [355](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L355) | `QualtrackChat` | `useLayoutEffect callback` | `() => { const container = transcript.current; if (!chatVisible \|\| !container) return; const latest = container.lastElementChild; if (!latest) { contain...` |
| [367](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L367) | `QualtrackChat` | `useLayoutEffect callback` | `() => { if (busy \|\| focusAfterSend.current === null) return; const submittedScope = focusAfterSend.current; focusAfterSend.current = null; if (submitte...` |
| [375](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L375) | `QualtrackChat.setQuestion` | `setDrafts callback` | `(previous) => { ...previous, [scope]: value }` |
| [387](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L387) | `QualtrackChat.minimize` | `requestAnimationFrame callback` | `() => launcher.current?.focus()` |
| [398](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L398) | `QualtrackChat.clearChat` | `setTurns callback` | `(previous) => previous.filter((turn) => turn.scope !== scope)` |
| [398](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L398) | `QualtrackChat.clearChat` | `previous.filter callback` | `(turn) => turn.scope !== scope` |
| [413](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L413) | `QualtrackChat.retry` | `setTurns callback` | `(previous) => previous.filter((turn) => !turn.attachmentKey)` |
| [413](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L413) | `QualtrackChat.retry` | `previous.filter callback` | `(turn) => !turn.attachmentKey` |
| [428](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L428) | `QualtrackChat.addAttachments` | `files.map callback` | `(file) => { key: newSessionId(), filename: file.name, status: "queued", }` |
| [431](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L431) | `QualtrackChat.addAttachments` | `setAttachments callback` | `(previous) => [...previous, ...queued]` |
| [437](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L437) | `QualtrackChat.addAttachments` | `setAttachments callback` | `(previous) => previous.map((entry) => entry.key === item.key ? { ...entry, status: "processing" } : entry )` |
| [437](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L437) | `QualtrackChat.addAttachments` | `previous.map callback` | `(entry) => entry.key === item.key ? { ...entry, status: "processing" } : entry` |
| [451](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L451) | `QualtrackChat.addAttachments` | `setAttachments callback` | `(previous) => [...previous, { ...item, ...result }]` |
| [457](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L457) | `QualtrackChat.addAttachments` | `setAttachments callback` | `(previous) => { if (previous.some((entry) => entry.id === result.id)) { return previous.filter((entry) => entry.key !== item.key); } return previous.map((entry) ...` |
| [458](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L458) | `QualtrackChat.addAttachments` | `previous.some callback` | `(entry) => entry.id === result.id` |
| [459](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L459) | `QualtrackChat.addAttachments` | `previous.filter callback` | `(entry) => entry.key !== item.key` |
| [461](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L461) | `QualtrackChat.addAttachments` | `previous.map callback` | `(entry) => entry.key === item.key ? { ...entry, ...result } : entry` |
| [467](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L467) | `QualtrackChat.addAttachments` | `setAttachments callback` | `(previous) => previous.map((entry) => entry.key === item.key ? { ...entry, status: "failed", error: err.message } : entry )` |
| [467](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L467) | `QualtrackChat.addAttachments` | `previous.map callback` | `(entry) => entry.key === item.key ? { ...entry, status: "failed", error: err.message } : entry` |
| [484](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L484) | `QualtrackChat.removeAttachment` | `setAttachments callback` | `(previous) => previous.filter((entry) => entry.key !== item.key)` |
| [484](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L484) | `QualtrackChat.removeAttachment` | `previous.filter callback` | `(entry) => entry.key !== item.key` |
| [488](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L488) | `QualtrackChat.removeAttachment` | `setAttachments callback` | `(previous) => previous.map((entry) => entry.key === item.key ? { ...entry, status: "removing" } : entry )` |
| [488](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L488) | `QualtrackChat.removeAttachment` | `previous.map callback` | `(entry) => entry.key === item.key ? { ...entry, status: "removing" } : entry` |
| [493](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L493) | `QualtrackChat.removeAttachment` | `setAttachments callback` | `(previous) => previous.filter((entry) => entry.key !== item.key)` |
| [493](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L493) | `QualtrackChat.removeAttachment` | `previous.filter callback` | `(entry) => entry.key !== item.key` |
| [495](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L495) | `QualtrackChat.removeAttachment` | `setAttachments callback` | `(previous) => previous.map((entry) => entry.key === item.key ? { ...entry, status: "ready", error: err.message } : entry )` |
| [495](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L495) | `QualtrackChat.removeAttachment` | `previous.map callback` | `(entry) => entry.key === item.key ? { ...entry, status: "ready", error: err.message } : entry` |
| [512](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L512) | `QualtrackChat.submit` | `visibleTurns.filter callback` | `(turn) => !turn.attachmentKey \|\| turn.attachmentKey === attachmentKey` |
| [513](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L513) | `QualtrackChat.submit` | `visibleTurns.filter((turn) => !turn.attachmentKey \|\| turn.at... callback` | `(turn) => [ { role: "user", content: turn.question }, { role: "assistant", content: (?Applied filters: ${JSON.stringify(turn.result.filters)}\n${turn.result....` |
| [522](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L522) | `QualtrackChat.submit` | `setTurns callback` | `(previous) => [...previous, { scope, question: submittedQuestion, result, attachmentKey }]` |
| [541](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L541) | `QualtrackChat` | `onKeyDown handler` | `(event) => { if (event.key !== "Escape" \|\| event.defaultPrevented) return; if (fullscreen) { event.preventDefault(); setFullscreen(false); fullscreenButton....` |
| [552](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L552) | `QualtrackChat` | `onClick handler` | `() => setFullscreen((value) => !value)` |
| [552](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L552) | `QualtrackChat` | `setFullscreen callback` | `(value) => !value` |
| [567](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L567) | `QualtrackChat` | `(filters.shop ? ["How many open issues does this shop have?", ... callback` | `(example) => <button key={example} type="button" onClick={() => setQuestion(example)}>{example}</button>` |
| [568](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L568) | `QualtrackChat` | `onClick handler` | `() => setQuestion(example)` |
| [573](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L573) | `QualtrackChat` | `visibleTurns.map callback` | `(turn, index) => <article key={index} className="insights-chat-turn"> <h3 className="insights-chat-question">{turn.question}</h3> <Answer result={turn.result} quest...` |
| [586](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L586) | `QualtrackChat` | `attachments.map callback` | `(item) => <li key={item.key}> <div> <strong>{item.filename}</strong> <span>{{ queued: "Queued", processing: "Processing", ready: "Ready", failed: "Processing...` |
| [595](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L595) | `QualtrackChat` | `item.warnings?.map callback` | `(warning) => <p key={warning}>{warning}</p>` |
| [599](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L599) | `QualtrackChat` | `onClick handler` | `() => removeAttachment(item)` |
| [607](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L607) | `QualtrackChat` | `onClick handler` | `() => attachmentInput.current?.click()` |
| [612](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L612) | `QualtrackChat` | `onChange handler` | `(event) => setQuestion(event.target.value)` |
| [621](frontend/src/features/qualtrack/chat/QualtrackChat.jsx#L621) | `QualtrackChat` | `onClose handler` | `() => setSelectedIssue(null)` |

#### `frontend/src/features/qualtrack/chat/chatExport.js`

[chatExport.js](frontend/src/features/qualtrack/chat/chatExport.js) ? 108 lines.

**Internal imports** None.

**Imported by** [frontend/src/features/qualtrack/chat/QualtrackChat.jsx](frontend/src/features/qualtrack/chat/QualtrackChat.jsx), [frontend/tests/chatExport.test.js](frontend/tests/chatExport.test.js)

**Package imports** `xlsx`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [4](frontend/src/features/qualtrack/chat/chatExport.js#L4) | `chatComplaintRows(complaints)` | `complaints.map` |
| [20](frontend/src/features/qualtrack/chat/chatExport.js#L20) | `async buildChatComplaintWorkbook(result)` | `import`, `chatComplaintRows`, `XLSX.utils.aoa_to_sheet`, `[10, 22, 18, 24, 22, 14].map`, `XLSX.utils.book_new`, `XLSX.utils.book_append_sheet` |
| [34](frontend/src/features/qualtrack/chat/chatExport.js#L34) | `async exportChatComplaints(result)` | `import`, `buildChatComplaintWorkbook`, `XLSX.writeFile`, `new Date().toISOString().slice`, `new Date().toISOString`, `Date` |
| [40](frontend/src/features/qualtrack/chat/chatExport.js#L40) | `async buildChatWorkbook(question, result)` | `import`, `XLSX.utils.book_new`, `addSheet`, `Object.entries(result.filters).map`, `Object.entries`, `(result.observations \|\| []).map`, `(result.actions \|\| []).map`, `Boolean`, `analysis.issues.map`, `[["Model", analysis.models], ["Aggregate", analysis.aggregates], ["Month", an...`, `[["Model", analysis.issues_by_model], ["Month", analysis.issues_by_month]] .f...`, `Set` (+2 others) |
| [44](frontend/src/features/qualtrack/chat/chatExport.js#L44) | `buildChatWorkbook.addSheet(name, rows, widths)` | `XLSX.utils.aoa_to_sheet`, `widths.map`, `XLSX.utils.book_append_sheet` |
| [92](frontend/src/features/qualtrack/chat/chatExport.js#L92) | `buildChatWorkbook.addComplaints(name, complaints)` | `addSheet`, `rawHeaders.map`, `complaints.map` |
| [104](frontend/src/features/qualtrack/chat/chatExport.js#L104) | `async exportChatAnswer(question, result)` | `import`, `buildChatWorkbook`, `XLSX.writeFile`, `new Date().toISOString().slice`, `new Date().toISOString`, `Date` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [5](frontend/src/features/qualtrack/chat/chatExport.js#L5) | `chatComplaintRows` | `complaints.map callback` | `(complaint, index) => { const fields = Object.fromEntries(Object.entries(complaint.fields \|\| {}).map(([header, value]) => [ header.toLowerCase().replace(/\u200b/g, "")...` |
| [6](frontend/src/features/qualtrack/chat/chatExport.js#L6) | `chatComplaintRows` | `Object.entries(complaint.fields \|\| {}).map callback` | `([header, value]) => [ header.toLowerCase().replace(/\u200b/g, "").replace(/[^a-z0-9]+/g, " ").trim(), value, ]` |
| [27](frontend/src/features/qualtrack/chat/chatExport.js#L27) | `buildChatComplaintWorkbook` | `[10, 22, 18, 24, 22, 14].map callback` | `(wch) => { wch }` |
| [46](frontend/src/features/qualtrack/chat/chatExport.js#L46) | `buildChatWorkbook.addSheet` | `widths.map callback` | `(wch) => { wch }` |
| [57](frontend/src/features/qualtrack/chat/chatExport.js#L57) | `buildChatWorkbook` | `Object.entries(result.filters).map callback` | `([key, value]) => [key, Array.isArray(value) ? value.join(", ") : value]` |
| [64](frontend/src/features/qualtrack/chat/chatExport.js#L64) | `buildChatWorkbook` | `(result.observations \|\| []).map callback` | `(value) => ["Observation", value]` |
| [65](frontend/src/features/qualtrack/chat/chatExport.js#L65) | `buildChatWorkbook` | `(result.actions \|\| []).map callback` | `(value) => ["Recorded action example", value]` |
| [72](frontend/src/features/qualtrack/chat/chatExport.js#L72) | `buildChatWorkbook` | `analysis.issues.map callback` | `(item) => [item.label, item.count, ...(comparison ? [item.previous_count, item.change_percent ?? ""] : [])]` |
| [78](frontend/src/features/qualtrack/chat/chatExport.js#L78) | `buildChatWorkbook` | `[["Model", analysis.models], ["Aggregate", analysis.aggregates... callback` | `([dimension, items]) => items.map((item) => [dimension, item.label, item.count])` |
| [78](frontend/src/features/qualtrack/chat/chatExport.js#L78) | `buildChatWorkbook` | `items.map callback` | `(item) => [dimension, item.label, item.count]` |
| [84](frontend/src/features/qualtrack/chat/chatExport.js#L84) | `buildChatWorkbook` | `[["Model", analysis.issues_by_model], ["Month", analysis.issue... callback` | `([dimension, items]) => items.map((item) => [dimension, item.dimension, item.label, item.count])` |
| [84](frontend/src/features/qualtrack/chat/chatExport.js#L84) | `buildChatWorkbook` | `items.map callback` | `(item) => [dimension, item.dimension, item.label, item.count]` |
| [88](frontend/src/features/qualtrack/chat/chatExport.js#L88) | `buildChatWorkbook` | `allRows.flatMap callback` | `(row) => Object.keys(row.fields \|\| {})` |
| [93](frontend/src/features/qualtrack/chat/chatExport.js#L93) | `buildChatWorkbook.addComplaints` | `rawHeaders.map callback` | `(header) => ?Tracker - ${header}?` |
| [94](frontend/src/features/qualtrack/chat/chatExport.js#L94) | `buildChatWorkbook.addComplaints` | `complaints.map callback` | `(row) => [row.id, row.external_id, row.model, row.car_line, row.date, row.vin, row.mileage_km, row.vehicle_age_days, row.aggregate, row.issue_category, row....` |
| [96](frontend/src/features/qualtrack/chat/chatExport.js#L96) | `buildChatWorkbook.addComplaints` | `Object.entries(row.actions).map callback` | `([key, value]) => ?${key}: ${value}?` |
| [97](frontend/src/features/qualtrack/chat/chatExport.js#L97) | `buildChatWorkbook.addComplaints` | `rawHeaders.map callback` | `(header) => row.fields?.[header] ?? ""` |
| [98](frontend/src/features/qualtrack/chat/chatExport.js#L98) | `buildChatWorkbook.addComplaints` | `rawHeaders.map callback` | `() => 25` |

#### `frontend/src/features/qualtrack/components/IssuePreview.jsx`

[IssuePreview.jsx](frontend/src/features/qualtrack/components/IssuePreview.jsx) ? 15 lines.

**Internal imports** None.

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [3](frontend/src/features/qualtrack/components/IssuePreview.jsx#L3) | `IssuePreview({ text })` | `useState`, `text.includes` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [11](frontend/src/features/qualtrack/components/IssuePreview.jsx#L11) | `IssuePreview` | `onClick handler` | `() => setExpanded((value) => !value)` |
| [11](frontend/src/features/qualtrack/components/IssuePreview.jsx#L11) | `IssuePreview` | `setExpanded callback` | `(value) => !value` |

#### `frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx`

[IssueVehiclePosition.jsx](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx) ? 114 lines.

**Internal imports** [frontend/src/features/inspections/InspectionPosition.jsx](frontend/src/features/inspections/InspectionPosition.jsx), [frontend/src/features/inspections/Inspection.css](frontend/src/features/inspections/Inspection.css), [frontend/src/features/qualtrack/api.js](frontend/src/features/qualtrack/api.js)

**Imported by** [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [6](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L6) | `IssueVehiclePosition({ complaintId, vehicleName })` | `useState`, `useEffect`, `vehicles?.find`, `Boolean`, `Object.keys` |
| [17](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L17) | `async IssueVehiclePosition.load()` | `Promise.all`, `fetch("/api/inspections/vehicles", { signal: controller.signal }).then`, `fetch`, `qualtrackRequest`, `setVehicles`, `setSaved`, `setDraft`, `setError` |
| [38](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L38) | `IssueVehiclePosition.change(model, position, preview)` | `setDraft`, `setNotice`, `setError` |
| [51](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L51) | `async IssueVehiclePosition.save()` | `setBusy`, `setError`, `setNotice`, `qualtrackRequest`, `setSaved`, `setDraft` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [15](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L15) | `IssueVehiclePosition` | `useEffect callback` | `() => { const controller = new AbortController(); async function load() { try { const [catalog, result] = await Promise.all([ fetch("/api/inspections/veh...` |
| [20](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L20) | `IssueVehiclePosition.load` | `fetch("/api/inspections/vehicles", { signal: controller.signal... callback` | `(response) => { if (!response.ok) throw new Error("Vehicle models could not be loaded."); return response.json(); }` |
| [35](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L35) | `IssueVehiclePosition` | `returned cleanup/callback` | `() => controller.abort()` |
| [76](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L76) | `IssueVehiclePosition` | `vehicles?.find callback` | `(vehicle) => vehicle.id === draft?.vehicle_model` |
| [103](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx#L103) | `IssueVehiclePosition` | `onClick handler` | `() => { setDraft(saved); setError(""); }` |

#### `frontend/src/features/qualtrack/components/QualtrackFilters.jsx`

[QualtrackFilters.jsx](frontend/src/features/qualtrack/components/QualtrackFilters.jsx) ? 93 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js)

**Imported by** [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [12](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L12) | `FilterSelect({ name, label, all, options, draft, update })` | `Object.entries(options).map`, `Object.entries` |
| [23](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L23) | `QualtrackFilters({ config, showShop, views, applied, onApply, onRefresh, exportHref })` | `useState`, `useId`, `Object.keys`, `textFields.map`, `formatDate`, `Object.values(draft).some`, `Object.values` |
| [31](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L31) | `QualtrackFilters.update(name, value)` | `setDraft` |
| [35](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L35) | `QualtrackFilters.apply(event)` | `event.preventDefault`, `onApply`, `Object.fromEntries`, `Object.entries(draft).map(([key, value]) => [key, value.trim()]) .filter`, `Object.entries(draft).map`, `Object.entries` |
| [42](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L42) | `QualtrackFilters.clear()` | `setDraft`, `onApply` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [15](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L15) | `FilterSelect` | `onChange handler` | `(event) => update(name, event.target.value)` |
| [17](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L17) | `FilterSelect` | `Object.entries(options).map callback` | `([key, value]) => <option key={key} value={key}>{value}</option>` |
| [32](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L32) | `QualtrackFilters.update` | `setDraft callback` | `(previous) => { ...previous, [name]: value }` |
| [38](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L38) | `QualtrackFilters.apply` | `Object.entries(draft).map callback` | `([key, value]) => [key, value.trim()]` |
| [39](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L39) | `QualtrackFilters.apply` | `Object.entries(draft).map(([key, value]) => [key, value.trim()... callback` | `([, value]) => value` |
| [52](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L52) | `QualtrackFilters` | `onClick handler` | `() => setOpen(!open)` |
| [69](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L69) | `QualtrackFilters` | `textFields.map callback` | `([key, label, placeholder]) => <label key={key}>{label} <input type="search" value={draft[key] \|\| ""} placeholder={placeholder} maxLength={255} onChange={(event) => update(key,...` |
| [72](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L72) | `QualtrackFilters` | `onChange handler` | `(event) => update(key, event.target.value)` |
| [76](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L76) | `QualtrackFilters` | `onChange handler` | `(event) => update("date_from", event.target.value)` |
| [80](frontend/src/features/qualtrack/components/QualtrackFilters.jsx#L80) | `QualtrackFilters` | `onChange handler` | `(event) => update("date_to", event.target.value)` |

#### `frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx`

[QualtrackIssueCard.jsx](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx) ? 75 lines.

**Internal imports** None.

**Imported by** [frontend/src/features/qualtrack/chat/QualtrackChat.jsx](frontend/src/features/qualtrack/chat/QualtrackChat.jsx), [frontend/src/features/qualtrack/components/VehicleHistory.jsx](frontend/src/features/qualtrack/components/VehicleHistory.jsx), [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [3](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx#L3) | `IssueDialog({ title, issueId, referenceType, priority, badge, status, onClose, children })` | `useRef`, `useId`, `useEffect`, `status?.toLowerCase` |
| [11](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx#L11) | `IssueDialog.close()` | `dialog.current.close`, `onClose` |
| [43](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx#L43) | `IssueCard({ title, issueId, referenceType, shop, priority, priorityLabel, administrativeReason, status, text, vehicleHistory, children, })` | `useState`, `useId` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [7](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx#L7) | `IssueDialog` | `useEffect callback` | `() => { if (!dialog.current.open) dialog.current.showModal(); }` |
| [21](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx#L21) | `IssueDialog` | `onCancel handler` | `(event) => { if (event.target !== dialog.current) return; event.preventDefault(); close(); }` |
| [65](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx#L65) | `IssueCard` | `onClick handler` | `() => setOpen(true)` |
| [70](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx#L70) | `IssueCard` | `onClose handler` | `() => setOpen(false)` |

#### `frontend/src/features/qualtrack/components/ShopWork.jsx`

[ShopWork.jsx](frontend/src/features/qualtrack/components/ShopWork.jsx) ? 188 lines.

**Internal imports** [frontend/src/features/qualtrack/api.js](frontend/src/features/qualtrack/api.js), [frontend/src/features/qualtrack/components/ShopWorkHistory.jsx](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx), [frontend/src/features/qualtrack/components/ShopWork.css](frontend/src/features/qualtrack/components/ShopWork.css)

**Imported by** [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [8](frontend/src/features/qualtrack/components/ShopWork.jsx#L8) | `Editor({ task, config, editable })` | `useState`, `useRef`, `Set`, `useEffect`, `draft?.work_history.flatMap`, `draft?.photos.filter`, `uploads.filter`, `Object.fromEntries`, `Object.entries(edits).filter`, `Object.entries`, `previousPhotos.some`, `Object.keys` (+3 others) |
| [22](frontend/src/features/qualtrack/components/ShopWork.jsx#L22) | `Editor.load(data)` | `setDraft`, `setEdits`, `setSelected`, `data.work_history.flatMap((work) => work.photos).filter((photo) => photo.incl...`, `data.work_history.flatMap((work) => work.photos).filter`, `data.work_history.flatMap` |
| [29](frontend/src/features/qualtrack/components/ShopWork.jsx#L29) | `Editor.clearUploads()` | `URL.revokeObjectURL`, `urls.current.clear`, `setUploads` |
| [57](frontend/src/features/qualtrack/components/ShopWork.jsx#L57) | `Editor.changed()` | `setNotice` |
| [62](frontend/src/features/qualtrack/components/ShopWork.jsx#L62) | `Editor.addFiles(event)` | `Array.from`, `files.some`, `setError`, `Math.max`, `files.map`, `setUploads`, `changed` |
| [81](frontend/src/features/qualtrack/components/ShopWork.jsx#L81) | `Editor.updatePhoto(url, patch)` | `setUploads`, `changed` |
| [86](frontend/src/features/qualtrack/components/ShopWork.jsx#L86) | `Editor.removePhoto(url)` | `URL.revokeObjectURL`, `urls.current.delete`, `setUploads`, `changed` |
| [93](frontend/src/features/qualtrack/components/ShopWork.jsx#L93) | `async Editor.save(event)` | `event.preventDefault`, `setBusy`, `setError`, `setNotice`, `crypto.randomUUID`, `FormData`, `body.append`, `JSON.stringify`, `uploads.map`, `uploads.forEach`, `qualtrackRequest`, `clearUploads` (+1 others) |
| [117](frontend/src/features/qualtrack/components/ShopWork.jsx#L117) | `Editor.reload()` | `window.confirm`, `clearUploads`, `setDraft`, `setError`, `setNotice`, `setRevision` |
| [176](frontend/src/features/qualtrack/components/ShopWork.jsx#L176) | `ShopWork({ task, config, editable })` | `useState` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [25](frontend/src/features/qualtrack/components/ShopWork.jsx#L25) | `Editor.load` | `data.work_history.flatMap callback` | `(work) => work.photos` |
| [25](frontend/src/features/qualtrack/components/ShopWork.jsx#L25) | `Editor.load` | `data.work_history.flatMap((work) => work.photos).filter callback` | `(photo) => photo.included` |
| [25](frontend/src/features/qualtrack/components/ShopWork.jsx#L25) | `Editor.load` | `data.work_history.flatMap((work) => work.photos).filter((photo... callback` | `(photo) => photo.id` |
| [35](frontend/src/features/qualtrack/components/ShopWork.jsx#L35) | `Editor` | `useEffect callback` | `() => { const controller = new AbortController(); qualtrackRequest(path, { signal: controller.signal }) .then((data) => { if (!controller.signal.aborted)...` |
| [38](frontend/src/features/qualtrack/components/ShopWork.jsx#L38) | `Editor` | `qualtrackRequest(path, { signal: controller.signal }) .then callback` | `(data) => { if (!controller.signal.aborted) load(data); }` |
| [39](frontend/src/features/qualtrack/components/ShopWork.jsx#L39) | `Editor` | `qualtrackRequest(path, { signal: controller.signal }) .then((d... callback` | `(err) => { if (!controller.signal.aborted) setError(err.message); }` |
| [40](frontend/src/features/qualtrack/components/ShopWork.jsx#L40) | `Editor` | `returned cleanup/callback` | `() => controller.abort()` |
| [43](frontend/src/features/qualtrack/components/ShopWork.jsx#L43) | `Editor` | `useEffect callback` | `() => { const active = urls.current; return () => { for (const url of active) URL.revokeObjectURL(url); active.clear(); }; }` |
| [45](frontend/src/features/qualtrack/components/ShopWork.jsx#L45) | `Editor` | `returned cleanup/callback` | `() => { for (const url of active) URL.revokeObjectURL(url); active.clear(); }` |
| [48](frontend/src/features/qualtrack/components/ShopWork.jsx#L48) | `Editor` | `draft?.work_history.flatMap callback` | `(record) => record.photos` |
| [49](frontend/src/features/qualtrack/components/ShopWork.jsx#L49) | `Editor` | `draft?.photos.filter callback` | `(photo) => photo.category === "plant_action" && photo.work_id == null` |
| [50](frontend/src/features/qualtrack/components/ShopWork.jsx#L50) | `Editor` | `uploads.filter callback` | `(photo) => photo.included` |
| [52](frontend/src/features/qualtrack/components/ShopWork.jsx#L52) | `Editor` | `Object.entries(edits).filter callback` | `([key, value]) => value !== draft?.values[key]` |
| [53](frontend/src/features/qualtrack/components/ShopWork.jsx#L53) | `Editor` | `previousPhotos.some callback` | `(photo) => selected.includes(photo.id) !== photo.included` |
| [66](frontend/src/features/qualtrack/components/ShopWork.jsx#L66) | `Editor.addFiles` | `files.some callback` | `(file) => file.size > 10 * 1024 * 1024` |
| [71](frontend/src/features/qualtrack/components/ShopWork.jsx#L71) | `Editor.addFiles` | `files.map callback` | `(file) => { const url = URL.createObjectURL(file); urls.current.add(url); return { file, url, caption: "", stage: "other", included: remaining-- > 0 }; }` |
| [76](frontend/src/features/qualtrack/components/ShopWork.jsx#L76) | `Editor.addFiles` | `setUploads callback` | `(previous) => [...previous, ...next]` |
| [82](frontend/src/features/qualtrack/components/ShopWork.jsx#L82) | `Editor.updatePhoto` | `setUploads callback` | `(previous) => previous.map((photo) => photo.url === url ? { ...photo, ...patch } : photo)` |
| [82](frontend/src/features/qualtrack/components/ShopWork.jsx#L82) | `Editor.updatePhoto` | `previous.map callback` | `(photo) => photo.url === url ? { ...photo, ...patch } : photo` |
| [89](frontend/src/features/qualtrack/components/ShopWork.jsx#L89) | `Editor.removePhoto` | `setUploads callback` | `(previous) => previous.filter((photo) => photo.url !== url)` |
| [89](frontend/src/features/qualtrack/components/ShopWork.jsx#L89) | `Editor.removePhoto` | `previous.filter callback` | `(photo) => photo.url !== url` |
| [104](frontend/src/features/qualtrack/components/ShopWork.jsx#L104) | `Editor.save` | `uploads.map callback` | `({ caption, stage, included }) => { caption, stage, included }` |
| [105](frontend/src/features/qualtrack/components/ShopWork.jsx#L105) | `Editor.save` | `uploads.forEach callback` | `(photo) => body.append("files", photo.file)` |
| [123](frontend/src/features/qualtrack/components/ShopWork.jsx#L123) | `Editor.reload` | `setRevision callback` | `(value) => value + 1` |
| [136](frontend/src/features/qualtrack/components/ShopWork.jsx#L136) | `Editor` | `onChange handler` | `(e) => { setAuthor(e.target.value); changed(); }` |
| [137](frontend/src/features/qualtrack/components/ShopWork.jsx#L137) | `Editor` | `draft.work_fields.map callback` | `(field) => <label className={field.multiline ? "shop-work-long" : undefined} key={field.key}>{field.key === "background" ? "Investigation findings / backgroun...` |
| [139](frontend/src/features/qualtrack/components/ShopWork.jsx#L139) | `Editor` | `onChange handler` | `(e) => { setEdits((previous) => ({ ...previous, [field.key]: e.target.value })); changed(); }` |
| [139](frontend/src/features/qualtrack/components/ShopWork.jsx#L139) | `Editor` | `setEdits callback` | `(previous) => { ...previous, [field.key]: e.target.value }` |
| [140](frontend/src/features/qualtrack/components/ShopWork.jsx#L140) | `Editor` | `onChange handler` | `(e) => { setEdits((previous) => ({ ...previous, [field.key]: e.target.value })); changed(); }` |
| [140](frontend/src/features/qualtrack/components/ShopWork.jsx#L140) | `Editor` | `setEdits callback` | `(previous) => { ...previous, [field.key]: e.target.value }` |
| [148](frontend/src/features/qualtrack/components/ShopWork.jsx#L148) | `Editor` | `uploads.map callback` | `(photo) => <figure key={photo.url} className="shop-work-photo-edit"> <img src={photo.url} alt={photo.file.name} /><figcaption>{photo.file.name}</figcaption> <...` |
| [151](frontend/src/features/qualtrack/components/ShopWork.jsx#L151) | `Editor` | `onChange handler` | `(e) => updatePhoto(photo.url, { stage: e.target.value })` |
| [152](frontend/src/features/qualtrack/components/ShopWork.jsx#L152) | `Editor` | `onChange handler` | `(e) => updatePhoto(photo.url, { caption: e.target.value })` |
| [153](frontend/src/features/qualtrack/components/ShopWork.jsx#L153) | `Editor` | `onChange handler` | `(e) => updatePhoto(photo.url, { included: e.target.checked })` |
| [154](frontend/src/features/qualtrack/components/ShopWork.jsx#L154) | `Editor` | `onClick handler` | `() => removePhoto(photo.url)` |
| [158](frontend/src/features/qualtrack/components/ShopWork.jsx#L158) | `Editor` | `previousPhotos.map callback` | `(photo) => <figure key={photo.id} className="shop-work-photo-edit"><img src={photoURL(task.complaint_id, photo.id)} alt={photo.caption \|\| photo.filename} lo...` |
| [161](frontend/src/features/qualtrack/components/ShopWork.jsx#L161) | `Editor` | `onChange handler` | `(e) => { setSelected((previous) => e.target.checked ? [...previous, photo.id] : previous.filter((id) => id !== photo.id)); changed(); }` |
| [162](frontend/src/features/qualtrack/components/ShopWork.jsx#L162) | `Editor` | `setSelected callback` | `(previous) => e.target.checked ? [...previous, photo.id] : previous.filter((id) => id !== photo.id)` |
| [162](frontend/src/features/qualtrack/components/ShopWork.jsx#L162) | `Editor` | `previous.filter callback` | `(id) => id !== photo.id` |
| [183](frontend/src/features/qualtrack/components/ShopWork.jsx#L183) | `ShopWork` | `onClick handler` | `() => { setStarted(true); setOpened((value) => !value); }` |
| [183](frontend/src/features/qualtrack/components/ShopWork.jsx#L183) | `ShopWork` | `setOpened callback` | `(value) => !value` |

#### `frontend/src/features/qualtrack/components/ShopWorkHistory.jsx`

[ShopWorkHistory.jsx](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx) ? 40 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/components/ShopWork.css](frontend/src/features/qualtrack/components/ShopWork.css)

**Imported by** [frontend/src/features/qualtrack/components/ShopWork.jsx](frontend/src/features/qualtrack/components/ShopWork.jsx), [frontend/src/features/qualtrack/components/VehicleHistory.jsx](frontend/src/features/qualtrack/components/VehicleHistory.jsx), [frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx)

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [4](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx#L4) | `photoURL(complaintId, photoId)` | No direct calls. |
| [8](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx#L8) | `stageLabel(stage)` | No direct calls. |
| [12](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx#L12) | `ShopWorkHistory({ complaintId, records, config })` | `records.map` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [17](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx#L17) | `ShopWorkHistory` | `records.map callback` | `(record) => <li key={record.id}> <header><strong>{shops[record.shop] \|\| record.shop.replaceAll("_", " ")}</strong> <span>{formatDateTime(record.created_at)}{...` |
| [22](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx#L22) | `ShopWorkHistory` | `record.changes.map callback` | `(change) => <div key={change.key}><dt>{change.label}</dt><dd>{change.value \|\| "Cleared"}</dd> {change.previous && change.previous !== change.value && <dd><de...` |
| [28](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx#L28) | `ShopWorkHistory` | `record.photos.map callback` | `(photo) => <figure key={photo.id}> <a href={photoURL(complaintId, photo.id)} target="_blank" rel="noreferrer"><img src={photoURL(complaintId, photo.id)} alt={...` |

#### `frontend/src/features/qualtrack/components/VehicleHistory.jsx`

[VehicleHistory.jsx](frontend/src/features/qualtrack/components/VehicleHistory.jsx) ? 74 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx), [frontend/src/features/qualtrack/hooks/useQualtrackData.js](frontend/src/features/qualtrack/hooks/useQualtrackData.js), [frontend/src/features/qualtrack/navigation.js](frontend/src/features/qualtrack/navigation.js), [frontend/src/features/qualtrack/components/ShopWorkHistory.jsx](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx), [frontend/src/features/qualtrack/components/VehicleHistory.css](frontend/src/features/qualtrack/components/VehicleHistory.css)

**Imported by** [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [11](frontend/src/features/qualtrack/components/VehicleHistory.jsx#L11) | `Timeline({ complaintId, config })` | `useQualtrackData`, `formatDate`, `pending_review.map`, `complaints.map` |
| [60](frontend/src/features/qualtrack/components/VehicleHistory.jsx#L60) | `VehicleHistory({ complaintId, vin, summary, config })` | `useState`, `Math.max` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [29](frontend/src/features/qualtrack/components/VehicleHistory.jsx#L29) | `Timeline` | `pending_review.map callback` | `(row) => <li key={row.id}><strong>{formatDate(row.date) \|\| "Unknown date"}</strong> · {row.file} / {row.sheet}, row {row.row}<p className="vehicle-timelin...` |
| [32](frontend/src/features/qualtrack/components/VehicleHistory.jsx#L32) | `Timeline` | `complaints.map callback` | `(item) => <li key={item.id} className={item.id === complaintId ? "vehicle-timeline-current" : undefined}> <div className="vehicle-timeline-heading"> <strong>...` |
| [44](frontend/src/features/qualtrack/components/VehicleHistory.jsx#L44) | `Timeline` | `item.actions.map callback` | `(action) => <div key={action.label}><dt>{action.label}{action.date ? ? · ${formatDate(action.date)}? : " · Date not recorded"}</dt><dd>{action.text \|\| ""}</d...` |
| [47](frontend/src/features/qualtrack/components/VehicleHistory.jsx#L47) | `Timeline` | `item.events.map callback` | `(event) => <li key={event.id}>{formatDateTime(event.date)} · {event.from_shop && event.from_shop !== event.to_shop ? ?${shops[event.from_shop] \|\| event.from...` |
| [68](frontend/src/features/qualtrack/components/VehicleHistory.jsx#L68) | `VehicleHistory` | `onClick handler` | `() => setOpen(true)` |
| [69](frontend/src/features/qualtrack/components/VehicleHistory.jsx#L69) | `VehicleHistory` | `onClose handler` | `() => setOpen(false)` |

#### `frontend/src/features/qualtrack/dates.js`

[dates.js](frontend/src/features/qualtrack/dates.js) ? 36 lines.

**Internal imports** None.

**Imported by** [frontend/src/features/qualtrack/chat/QualtrackChat.jsx](frontend/src/features/qualtrack/chat/QualtrackChat.jsx), [frontend/src/features/qualtrack/components/QualtrackFilters.jsx](frontend/src/features/qualtrack/components/QualtrackFilters.jsx), [frontend/src/features/qualtrack/components/ShopWorkHistory.jsx](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx), [frontend/src/features/qualtrack/components/VehicleHistory.jsx](frontend/src/features/qualtrack/components/VehicleHistory.jsx), [frontend/src/features/qualtrack/insights/QualtrackInsights.jsx](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx), [frontend/src/features/qualtrack/intake/ManualIssueForm.jsx](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx), [frontend/src/features/qualtrack/intake/QualityImportRecords.jsx](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx), [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [3](frontend/src/features/qualtrack/dates.js#L3) | `dateLabel(year, month, day, fallback)` | `Date`, `date.setUTCFullYear`, `date.getUTCFullYear`, `date.getUTCMonth`, `date.getUTCDate`, `[String(day).padStart(2, "0"), months[month - 1], String(year).padStart(4, "0...`, `String(day).padStart`, `String`, `String(year).padStart` |
| [12](frontend/src/features/qualtrack/dates.js#L12) | `formatDate(value)` | `value.trim`, `text.match`, `dateLabel`, `/^\d+$/.test`, `months.indexOf`, `dmy[2].slice(0, 3).toUpperCase`, `dmy[2].slice` |
| [26](frontend/src/features/qualtrack/dates.js#L26) | `formatDateTime(value)` | `Date`, `Number.isNaN`, `date.getTime`, `formatDate`, `dateLabel`, `date.getFullYear`, `date.getMonth`, `date.getDate`, `date.toLocaleTimeString` |
| [34](frontend/src/features/qualtrack/dates.js#L34) | `formatDateField(label, value)` | `/\bdate\b\|^dos$/i.test`, `formatDate` |

#### `frontend/src/features/qualtrack/hooks/useQualtrackData.js`

[useQualtrackData.js](frontend/src/features/qualtrack/hooks/useQualtrackData.js) ? 15 lines.

**Internal imports** [frontend/src/features/qualtrack/api.js](frontend/src/features/qualtrack/api.js)

**Imported by** [frontend/src/features/qualtrack/components/VehicleHistory.jsx](frontend/src/features/qualtrack/components/VehicleHistory.jsx), [frontend/src/features/qualtrack/insights/QualtrackInsights.jsx](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx), [frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [4](frontend/src/features/qualtrack/hooks/useQualtrackData.js#L4) | `useQualtrackData(path)` | `useState`, `useEffect` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [6](frontend/src/features/qualtrack/hooks/useQualtrackData.js#L6) | `useQualtrackData` | `useEffect callback` | `() => { if (!path) return; const controller = new AbortController(); qualtrackRequest(path, { signal: controller.signal }) .then((data) => { if (!control...` |
| [10](frontend/src/features/qualtrack/hooks/useQualtrackData.js#L10) | `useQualtrackData` | `qualtrackRequest(path, { signal: controller.signal }) .then callback` | `(data) => { if (!controller.signal.aborted) setResult({ path, data }); }` |
| [11](frontend/src/features/qualtrack/hooks/useQualtrackData.js#L11) | `useQualtrackData` | `qualtrackRequest(path, { signal: controller.signal }) .then((d... callback` | `(error) => { if (!controller.signal.aborted) setResult({ path, error: error.message }); }` |
| [12](frontend/src/features/qualtrack/hooks/useQualtrackData.js#L12) | `useQualtrackData` | `returned cleanup/callback` | `() => controller.abort()` |

#### `frontend/src/features/qualtrack/insights/AdvancedCharts.jsx`

[AdvancedCharts.jsx](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx) ? 219 lines.

**Internal imports** [frontend/src/features/qualtrack/insights/EscalationCharts.jsx](frontend/src/features/qualtrack/insights/EscalationCharts.jsx), [frontend/src/features/qualtrack/insights/InsightDisclosure.jsx](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx)

**Imported by** [frontend/src/features/qualtrack/insights/QualtrackInsights.jsx](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [18](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L18) | `selection(metric, bucket, period, label)` | No direct calls. |
| [22](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L22) | `trendSeries(metric, rows, key, name, color, type = "bar", stack)` | `rows.map` |
| [25](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L25) | `trendSeries.drilldown(index)` | `selection`, `monthLabel` |
| [29](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L29) | `RaybgTable({ rows, vehicle, onSelect })` | `raybg.filter`, `Object.fromEntries`, `rows.map`, `statuses.map`, `rows.reduce`, `knownTotal`, `categoryLabel`, `tableRows.map`, `number.format`, `countLink` |
| [33](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L33) | `RaybgTable.knownTotal(row)` | `statuses.reduce` |
| [44](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L44) | `RaybgTable.countLink(count, bucket, software, label)` | `number.format` |
| [89](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L89) | `FailureWaterfall({ report, onSelect })` | `periods.map`, `number.format` |
| [95](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L95) | `FailureWaterfall.formatter({ value })` | `String` |
| [96](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L96) | `FailureWaterfall.drilldown(index)` | `selection` |
| [115](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L115) | `FailureModeList({ rows, onSelect })` | `useState`, `rows.slice`, `visible.map` |
| [147](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L147) | `AdvancedCharts({ report, vehicle, onSelect })` | `asd.filter`, `new_known_trend.map`, `mce.some`, `warranty.some`, `number.format`, `trendSeries`, `asdRows.map`, `mce.map`, `warranty.map` |
| [182](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L182) | `AdvancedCharts.drilldown(index)` | `selection` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [16](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L16) | `<module>` | `raybg.map callback` | `([code, label]) => [code, label]` |
| [23](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L23) | `trendSeries` | `rows.map callback` | `(row) => row[key]` |
| [30](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L30) | `RaybgTable` | `raybg.filter callback` | `([key]) => key !== "unknown"` |
| [31](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L31) | `RaybgTable` | `rows.map callback` | `(row) => [row.software, row]` |
| [32](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L32) | `RaybgTable` | `statuses.map callback` | `([key]) => [key, rows.reduce((sum, row) => sum + row[key], 0)]` |
| [32](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L32) | `RaybgTable` | `rows.reduce callback` | `(sum, row) => sum + row[key]` |
| [33](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L33) | `RaybgTable.knownTotal` | `statuses.reduce callback` | `(sum, [key]) => sum + (row?.[key] \|\| 0)` |
| [35](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L35) | `RaybgTable` | `rows.reduce callback` | `(sum, row) => sum + row.unknown` |
| [46](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L46) | `RaybgTable.countLink` | `onClick handler` | `() => { const selected = selection("raybg", bucket, software, label); onSelect(selected.label, selected.filter); }` |
| [56](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L56) | `RaybgTable` | `statuses.map callback` | `([key]) => <col key={key} className="raybg-status-column" />` |
| [61](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L61) | `RaybgTable` | `statuses.map callback` | `([key, label, color]) => <th scope="col" key={key} title={label} className={?raybg-header-${key}?} style={{ backgroundColor: color }}>{key.toUpperCase()}</th>` |
| [66](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L66) | `RaybgTable` | `tableRows.map callback` | `({ key, label, values }) => <tr key={key} className={key === "all" ? "raybg-total-row" : undefined}> <th scope="row">{label}</th> {statuses.map(([status, name]) => <td key={st...` |
| [69](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L69) | `RaybgTable` | `statuses.map callback` | `([status, name]) => <td key={status}>{countLink(values?.[status] \|\| 0, status, key, ?${label} · ${name}?)}</td>` |
| [91](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L91) | `FailureWaterfall` | `periods.map callback` | `(period) => period.year ? fyLabel(period.year) : monthLabel(period.month).replace(" ", "-")` |
| [94](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L94) | `FailureWaterfall` | `periods.map callback` | `(period) => period.count` |
| [106](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L106) | `FailureWaterfall` | `periods.map callback` | `(period) => period.offset` |
| [109](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L109) | `FailureWaterfall` | `periods.map callback` | `(period) => period.count == null ? null : period.cumulative` |
| [126](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L126) | `FailureModeList` | `visible.map callback` | `(row) => <tr key={row.id}> <th scope="row">{row.label}</th><td>{categoryLabel(row.vehicle)}</td><td>{categoryLabel(row.aggregate)}</td> <td>{asdLabels[row.a...` |
| [130](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L130) | `FailureModeList` | `onClick handler` | `() => { const selected = selection("mode", row.id, "", ?${categoryLabel(row.vehicle)} · ${row.label}?); onSelect(selected.label, selected.filter); }` |
| [139](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L139) | `FailureModeList` | `onClick handler` | `() => setPage(page - 1)` |
| [141](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L141) | `FailureModeList` | `onClick handler` | `() => setPage(page + 1)` |
| [149](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L149) | `AdvancedCharts` | `asd.filter callback` | `(row) => row.count > 0` |
| [150](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L150) | `AdvancedCharts` | `new_known_trend.map callback` | `({ month }) => monthLabel(month)` |
| [152](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L152) | `AdvancedCharts` | `mce.some callback` | `(row) => row["pre-mce"] \|\| row.mce` |
| [153](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L153) | `AdvancedCharts` | `warranty.some callback` | `(row) => row.out \|\| row.within` |
| [180](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L180) | `AdvancedCharts` | `asdRows.map callback` | `({ key }) => asdLabels[key]` |
| [181](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L181) | `AdvancedCharts` | `asdRows.map callback` | `({ count }) => count` |
| [195](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L195) | `AdvancedCharts` | `mce.map callback` | `({ month }) => monthLabel(month)` |
| [206](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx#L206) | `AdvancedCharts` | `warranty.map callback` | `({ month }) => monthLabel(month)` |

#### `frontend/src/features/qualtrack/insights/EscalationCharts.jsx`

[EscalationCharts.jsx](frontend/src/features/qualtrack/insights/EscalationCharts.jsx) ? 229 lines.

**Internal imports** [frontend/src/features/qualtrack/insights/InsightDisclosure.jsx](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx)

**Imported by** [frontend/src/features/qualtrack/insights/AdvancedCharts.jsx](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx), [frontend/src/features/qualtrack/insights/QualtrackInsights.jsx](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx)

**Package imports** `react`, `echarts/core`, `echarts/charts`, `echarts/components`, `echarts/features`, `echarts/renderers`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [16](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L16) | `barLabels(item, series, chart)` | `Boolean` |
| [24](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L24) | `barLabels.formatter({ value })` | `counts.format` |
| [51](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L51) | `categoryLabel(key)` | `key.replace` |
| [55](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L55) | `fyLabel(year)` | `String(year).slice`, `String` |
| [59](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L59) | `monthLabel(month)` | `dates.format`, `Date` |
| [63](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L63) | `batchLabel(batch)` | `monthLabel` |
| [67](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L67) | `Chart({ title, subtitle, categories, series, onSelect, wide = false, zoom = false, pie = false, tableHeading = "Period", emptyMessage = "No recorded data for this view.", showTitle = true, compact = false, waterfall = false, tableSeries = series })` | `useRef`, `Boolean`, `series.some`, `useEffect`, `tableSeries.map`, `categories.map` |
| [97](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L97) | `Chart.formatter(params)` | `params.find` |
| [103](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L103) | `Chart.formatter(label)` | `label.replace` |
| [119](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L119) | `Chart.click({ seriesIndex, dataIndex })` | `series[seriesIndex]?.drilldown`, `onSelect` |
| [154](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L154) | `averageSeries(averages, months)` | `averages.filter(({ average }) => average !== null).map`, `averages.filter` |
| [161](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L161) | `monthlySeries(name, counts, months, filter = {}, type = "bar")` | No direct calls. |
| [164](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L164) | `monthlySeries.drilldown(index)` | `monthLabel` |
| [168](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L168) | `quarterRange(year, quarter, cutoff)` | `new Date(Date.UTC(year - 1, 3 + (quarter - 1) * 3, 1)).toISOString().slice`, `new Date(Date.UTC(year - 1, 3 + (quarter - 1) * 3, 1)).toISOString`, `Date`, `Date.UTC`, `new Date(Date.UTC(year - 1, 3 + quarter * 3, 0)).toISOString().slice`, `new Date(Date.UTC(year - 1, 3 + quarter * 3, 0)).toISOString` |
| [174](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L174) | `EscalationOverview({ report, onSelect })` | `report.months.slice`, `months.map`, `monthlySeries`, `report.monthly_counts.slice` |
| [185](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L185) | `EscalationCharts({ report, filters, onSelect })` | `months.map`, `report.averages.some`, `monthlySeries`, `averageSeries`, `report.vehicle_trends.map`, `report.fiscal_comparison.map`, `report.production_batches.map`, `report.aggregate_trends.map` |
| [207](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L207) | `EscalationCharts.drilldown(index)` | `fyLabel`, `quarterRange` |
| [214](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L214) | `EscalationCharts.drilldown(index)` | `batchLabel` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [27](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L27) | `barLabels` | `ConditionalExpression callback` | `({ rect }) => { // Resolve the original category even when data zoom filters earlier months. const dataIndex = chart.convertFromPixel({ xAxisIndex: 0 }, rect.x +...` |
| [33](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L33) | `barLabels` | `series.filter callback` | `(entry) => entry.stack === item.stack && selected[entry.name] !== false && entry.data[dataIndex] > 0` |
| [35](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L35) | `barLabels` | `stack.slice(0, stack.indexOf(item)).reduce callback` | `(sum, entry) => sum + entry.data[dataIndex]` |
| [52](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L52) | `categoryLabel` | `key.replace callback` | `(letter) => letter.toUpperCase()` |
| [72](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L72) | `Chart` | `series.some callback` | `(item) => item.data.some((value) => value != null)` |
| [72](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L72) | `Chart` | `item.data.some callback` | `(value) => value != null` |
| [75](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L75) | `Chart` | `useEffect callback` | `() => { if (!hasData) return; const chart = echarts.init(container.current, null, { renderer: "canvas" }); instance.current = chart; const observer = new...` |
| [79](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L79) | `Chart` | `ResizeObserver callback` | `() => chart.resize()` |
| [81](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L81) | `Chart` | `returned cleanup/callback` | `() => { observer.disconnect(); chart.dispose(); instance.current = null; }` |
| [88](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L88) | `Chart` | `useEffect callback` | `() => { const chart = instance.current; if (!chart) return; chart.setOption({ aria: { enabled: true }, color: palette, animation: false, legend: { show: ...` |
| [98](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L98) | `Chart.formatter` | `params.find callback` | `(item) => item.seriesIndex === 1` |
| [108](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L108) | `Chart` | `series.map callback` | `(entry) => { const { drilldown, ...item } = entry; return { cursor: drilldown ? "pointer" : "default", emphasis: { focus: "series" }, ...item, ...barLabels(en...` |
| [114](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L114) | `Chart` | `item.data.map callback` | `(value, index) => { name: categories[index], value }` |
| [124](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L124) | `Chart` | `returned cleanup/callback` | `() => chart.off("click", click)` |
| [138](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L138) | `Chart` | `tableSeries.map callback` | `(item) => <th key={item.name}>{item.name}</th>` |
| [139](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L139) | `Chart` | `categories.map callback` | `(category, index) => <tr key={category}><th scope="row">{category}</th>{tableSeries.map((item) => { const value = item.data[index]; const selection = value != null && i...` |
| [140](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L140) | `Chart` | `tableSeries.map callback` | `(item) => { const value = item.data[index]; const selection = value != null && item.drilldown?.(index); return <td key={item.name}>{selection ? <button type=...` |
| [143](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L143) | `Chart` | `onClick handler` | `() => onSelect(selection.label, selection.filter)` |
| [155](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L155) | `averageSeries` | `averages.filter callback` | `({ average }) => average !== null` |
| [155](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L155) | `averageSeries` | `averages.filter(({ average }) => average !== null).map callback` | `({ year, average, months: covered }, index) => { name: ?${fyLabel(year)} avg (${covered} mo.)?, type: "line", data: months.map(() => average), symbol: months.length === 1 ? "circle" : "none", li...` |
| [156](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L156) | `averageSeries` | `months.map callback` | `() => average` |
| [188](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L188) | `EscalationCharts` | `report.averages.some callback` | `({ average }) => average !== null` |
| [201](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L201) | `EscalationCharts` | `report.vehicle_trends.map callback` | `({ key, counts }) => monthlySeries(categoryLabel(key), counts, months, { vehicle: key }, "line")` |
| [205](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L205) | `EscalationCharts` | `report.fiscal_comparison.map callback` | `({ year, quarters }) => { name: ?${fyLabel(year)} (${quarters.reduce((sum, quarter) => sum + quarter.months, 0)} mo.)?, type: "bar", barMaxWidth: 36, data: quarters.map(({...` |
| [205](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L205) | `EscalationCharts` | `quarters.reduce callback` | `(sum, quarter) => sum + quarter.months` |
| [206](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L206) | `EscalationCharts` | `quarters.map callback` | `({ count }) => count` |
| [212](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L212) | `EscalationCharts` | `report.production_batches.map callback` | `({ batch }) => batchLabel(batch)` |
| [213](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L213) | `EscalationCharts` | `report.production_batches.map callback` | `({ count }) => count` |
| [219](frontend/src/features/qualtrack/insights/EscalationCharts.jsx#L219) | `EscalationCharts` | `report.aggregate_trends.map callback` | `({ key, counts, averages }) => <InsightDisclosure key={key} sectionId={?aggregate-${key}?} title={categoryLabel(key)} nested> <Chart title={categoryLabel(key)} showTitle={false} ...` |

#### `frontend/src/features/qualtrack/insights/InsightDisclosure.jsx`

[InsightDisclosure.jsx](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx) ? 155 lines.

**Internal imports** None.

**Imported by** [frontend/src/features/qualtrack/insights/AdvancedCharts.jsx](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx), [frontend/src/features/qualtrack/insights/EscalationCharts.jsx](frontend/src/features/qualtrack/insights/EscalationCharts.jsx), [frontend/src/features/qualtrack/insights/QualtrackInsights.jsx](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [5](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L5) | `insightAnchorId(sectionId)` | `encodeURIComponent` |
| [9](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L9) | `anchorHref(sectionId)` | `encodeURIComponent`, `insightAnchorId` |
| [13](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L13) | `findIndexEntry(entries, hash, ancestors = [])` | `anchorHref`, `findIndexEntry` |
| [23](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L23) | `IndexLinks({ entries, active, onNavigate, branches, setBranches, ancestors = [] })` | `entries.map` |
| [58](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L58) | `InsightIndex({ entries, active, onNavigate })` | `useState`, `useId` |
| [79](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L79) | `InsightSections({ children, index })` | `useState`, `useRef`, `useCallback`, `useEffect` |
| [85](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L85) | `InsightSections.navigateTo(entry, path)` | `setExpanded`, `setActive`, `setDestination`, `anchorHref`, `window.history.replaceState` |
| [100](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L100) | `InsightSections.followHash()` | `findIndexEntry`, `navigateTo` |
| [133](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L133) | `InsightDisclosure({ sectionId, title, description, defaultOpen = false, nested = false, children })` | `useContext`, `useId`, `insightAnchorId` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [26](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L26) | `IndexLinks` | `entries.map callback` | `(entry) => { const path = entry.disclosure === false ? ancestors : [...ancestors, entry.id]; const hasChildren = !!entry.children?.length; const listId = ?ind...` |
| [36](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L36) | `IndexLinks` | `onClick handler` | `(event) => { if (event.button !== 0 \|\| event.ctrlKey \|\| event.metaKey \|\| event.shiftKey \|\| event.altKey) return; event.preventDefault(); if (hasChildr...` |
| [39](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L39) | `IndexLinks` | `setBranches callback` | `(current) => { ...current, [entry.id]: true }` |
| [44](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L44) | `IndexLinks` | `onClick handler` | `() => setBranches((current) => ({ ...current, [entry.id]: !open }))` |
| [44](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L44) | `IndexLinks` | `setBranches callback` | `(current) => { ...current, [entry.id]: !open }` |
| [66](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L66) | `InsightIndex` | `onClick handler` | `() => setMobileOpen((value) => !value)` |
| [66](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L66) | `InsightIndex` | `setMobileOpen callback` | `(value) => !value` |
| [70](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L70) | `InsightIndex` | `onNavigate handler` | `(entry, path) => { setMobileOpen(false); onNavigate(entry, path); }` |
| [86](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L86) | `InsightSections.navigateTo` | `setExpanded callback` | `(current) => { const next = { ...current }; for (const id of path) next[id] = true; return next; }` |
| [99](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L99) | `InsightSections` | `useEffect callback` | `() => { function followHash() { const hash = window.location.hash; if (!hash) { handledHash.current = null; return; } if (handledHash.current === hash) r...` |
| [112](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L112) | `InsightSections` | `returned cleanup/callback` | `() => window.removeEventListener("hashchange", followHash)` |
| [115](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L115) | `InsightSections` | `useEffect callback` | `() => { if (!destination) return; const target = document.getElementById(insightAnchorId(destination.id)); if (!target) return; target.focus({ preventScr...` |
| [145](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L145) | `InsightDisclosure` | `onClick handler` | `() => setExpanded((current) => ({ ...current, [sectionId]: !(current[sectionId] ?? defaultOpen) }))` |
| [145](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx#L145) | `InsightDisclosure` | `setExpanded callback` | `(current) => { ...current, [sectionId]: !(current[sectionId] ?? defaultOpen) }` |

#### `frontend/src/features/qualtrack/insights/QualtrackInsights.jsx`

[QualtrackInsights.jsx](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx) ? 285 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/hooks/useQualtrackData.js](frontend/src/features/qualtrack/hooks/useQualtrackData.js), [frontend/src/features/qualtrack/insights/EscalationCharts.jsx](frontend/src/features/qualtrack/insights/EscalationCharts.jsx), [frontend/src/features/qualtrack/insights/AdvancedCharts.jsx](frontend/src/features/qualtrack/insights/AdvancedCharts.jsx), [frontend/src/features/qualtrack/insights/InsightDisclosure.jsx](frontend/src/features/qualtrack/insights/InsightDisclosure.jsx), [frontend/src/features/qualtrack/insights/QualtrackInsights.css](frontend/src/features/qualtrack/insights/QualtrackInsights.css)

**Imported by** [frontend/src/features/qualtrack/Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [12](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L12) | `reportIndex(data, report)` | `entries.push`, `report.aggregate_trends.map` |
| [51](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L51) | `Choices({ options })` | `Object.entries(options).map`, `Object.entries` |
| [55](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L55) | `BarChart({ title, rows, onSelect, color = "green", showTitle = true })` | `Math.max`, `rows.map` |
| [78](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L78) | `ShopChart({ rows, shops, priorities, onSelect, showTitle = true })` | `Object.entries(shops).map(([shop, label]) => { const segments = Object.entrie...`, `Object.entries(shops).map`, `Object.entries`, `Math.max`, `groups.map`, `Object.entries(priorities).map` |
| [128](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L128) | `Drilldown({ config, filters, selection, anchor, onClose })` | `useState`, `URLSearchParams`, `useQualtrackData`, `integer.format`, `page.items.map` |
| [160](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L160) | `QualtrackInsights({ config, filters, setFilters })` | `useState`, `useRef`, `new URLSearchParams(filters).toString`, `URLSearchParams`, `useQualtrackData`, `options?.financial_years.find`, `useEffect`, `useCallback`, `reportIndex`, `insightAnchorId`, `options?.financial_years.map`, `formatDate` (+8 others) |
| [182](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L182) | `QualtrackInsights.change(event)` | `setFilters`, `setSelection` |
| [193](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L193) | `QualtrackInsights.select(label, filter)` | `setSelection` |
| [197](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L197) | `QualtrackInsights.changeYear(event)` | `Number`, `setFilters`, `setSelection` |
| [212](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L212) | `QualtrackInsights.reset()` | `setFilters`, `setSelection` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [27](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L27) | `reportIndex` | `report.aggregate_trends.map callback` | `({ key }) => { id: ?aggregate-${key}?, label: categoryLabel(key), }` |
| [52](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L52) | `Choices` | `Object.entries(options).map callback` | `([value, label]) => <option key={value} value={value}>{label}</option>` |
| [56](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L56) | `BarChart` | `rows.map callback` | `(row) => row.count` |
| [62](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L62) | `BarChart` | `rows.map callback` | `(row) => <li key={row.key}> <button type="button" className="insights-bar-row" onClick={() => onSelect(row.label, row.filter)}> <span>{row.label}</span> <sp...` |
| [64](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L64) | `BarChart` | `onClick handler` | `() => onSelect(row.label, row.filter)` |
| [79](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L79) | `ShopChart` | `Object.entries(shops).map callback` | `([shop, label]) => { const segments = Object.entries(priorities).map(([priority, name]) => ({ priority, name, count: rows.find((row) => row.shop === shop && row.prior...` |
| [80](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L80) | `ShopChart` | `Object.entries(priorities).map callback` | `([priority, name]) => { priority, name, count: rows.find((row) => row.shop === shop && row.priority === priority)?.count \|\| 0, }` |
| [81](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L81) | `ShopChart` | `rows.find callback` | `(row) => row.shop === shop && row.priority === priority` |
| [82](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L82) | `ShopChart` | `Object.entries(priorities).map(([priority, name]) => ({ priori... callback` | `(segment) => segment.count` |
| [83](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L83) | `ShopChart` | `segments.reduce callback` | `(sum, segment) => sum + segment.count` |
| [84](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L84) | `ShopChart` | `Object.entries(shops).map(([shop, label]) => { const segments ... callback` | `(group) => group.total` |
| [85](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L85) | `ShopChart` | `groups.map callback` | `(group) => group.total` |
| [90](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L90) | `ShopChart` | `Object.entries(priorities).map callback` | `([priority, name]) => <li key={priority}><span className={"insights-dot " + priority} aria-hidden="true" />{name}</li>` |
| [96](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L96) | `ShopChart` | `groups.map callback` | `({ shop, label, segments, total }) => <li className="insights-bar-row" key={shop}> <span>{label}</span> <div className="insights-shop-bar"> <div className="insights-stack"> {segments.ma...` |
| [101](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L101) | `ShopChart` | `segments.map callback` | `({ priority, name, count }) => <button type="button" className={"insights-segment " + priority} key={priority} style={{ width: count / max * 100 + "%" }} title={label + " · " + n...` |
| [106](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L106) | `ShopChart` | `onClick handler` | `() => onSelect(label + " · " + name, { shop, priority })` |
| [112](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L112) | `ShopChart` | `segments.map callback` | `({ priority, name, count }) => <button type="button" key={priority} aria-label={label + ", " + name + ", " + count + " complaints"} onClick={() => onSelect(label + " · " + name, ...` |
| [114](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L114) | `ShopChart` | `onClick handler` | `() => onSelect(label + " · " + name, { shop, priority })` |
| [144](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L144) | `Drilldown` | `page.items.map callback` | `(item) => <ComplaintCard key={item.id} item={item} config={config} showShop={!(selection.filter.shop \|\| filters.shop)} />` |
| [151](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L151) | `Drilldown` | `onClick handler` | `() => setOffset(offset - page.limit)` |
| [153](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L153) | `Drilldown` | `onClick handler` | `() => setOffset(offset + page.limit)` |
| [172](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L172) | `QualtrackInsights` | `options?.financial_years.find callback` | `(year) => filters.date_from === ?${year - 1}-04-01? && filters.date_to === ?${year}-03-31?` |
| [177](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L177) | `QualtrackInsights` | `useEffect callback` | `() => { if (!selection) return; anchor.current?.focus(); }` |
| [184](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L184) | `QualtrackInsights.change` | `setFilters callback` | `(previous) => { const next = { ...previous }; if (value) next[name] = value; else delete next[name]; return next; }` |
| [199](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L199) | `QualtrackInsights.changeYear` | `setFilters callback` | `(previous) => { const next = { ...previous }; delete next.date_from; delete next.date_to; if (year) { next.date_from = ?${year - 1}-04-01?; next.date_to = ?${yea...` |
| [223](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L223) | `QualtrackInsights` | `options?.financial_years.map callback` | `(year) => <option key={year} value={year}>{fyLabel(year)}</option>` |
| [228](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L228) | `QualtrackInsights` | `options?.vehicles.map callback` | `(value) => <option key={value} value={value}>{categoryLabel(value)}</option>` |
| [231](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L231) | `QualtrackInsights` | `options?.aggregate_groups.map callback` | `(value) => <option key={value} value={value}>{categoryLabel(value)}</option>` |
| [234](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L234) | `QualtrackInsights` | `options?.batch_options.map callback` | `(value) => <option key={value} value={value}>{batchLabel(value)}</option>` |
| [247](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L247) | `QualtrackInsights` | `onClick handler` | `() => select("Total complaints", {})` |
| [250](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L250) | `QualtrackInsights` | `Object.entries(statuses).map callback` | `([status, label]) => <button type="button" key={status} disabled={!data.workload[status]} onClick={() => select(label, { status })}> <span>{label}</span><strong>{intege...` |
| [251](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L251) | `QualtrackInsights` | `onClick handler` | `() => select(label, { status })` |
| [260](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L260) | `QualtrackInsights` | `onClick handler` | `() => select("Complaints with missing escalation dates", { month: "unknown" })` |
| [265](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L265) | `QualtrackInsights` | `data.aggregates.map callback` | `({ aggregate, count }) => { key: aggregate, count, label: aggregate \|\| "Unknown", filter: { aggregate }, }` |
| [280](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx#L280) | `QualtrackInsights` | `onClose handler` | `() => setSelection(null)` |

#### `frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx`

[QualtrackInsightsPreview.jsx](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx) ? 71 lines.

**Internal imports** [frontend/src/features/qualtrack/hooks/useQualtrackData.js](frontend/src/features/qualtrack/hooks/useQualtrackData.js)

**Imported by** [frontend/src/features/qualtrack/Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx)

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [8](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx#L8) | `recentMonths(rows, today)` | `rows.filter`, `Map`, `dated.map`, `Date`, `Date.UTC`, `today.getFullYear`, `today.getMonth`, `date.toISOString().slice`, `date.toISOString`, `months.push`, `counts.get` |
| [23](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx#L23) | `monthComparison(latest, previous)` | `longMonth.format`, `countLabel.format`, `Math.abs` |
| [30](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx#L30) | `QualtrackInsightsPreview({ enabled })` | `useQualtrackData`, `recentMonths`, `Date`, `months.at`, `Math.max`, `months.map`, `countLabel.format`, `longMonth.format`, `monthComparison` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [9](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx#L9) | `recentMonths` | `rows.filter callback` | `({ month }) => month !== "unknown"` |
| [12](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx#L12) | `recentMonths` | `dated.map callback` | `({ month, count }) => [month, count]` |
| [35](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx#L35) | `QualtrackInsightsPreview` | `months.map callback` | `({ count }) => count` |
| [50](frontend/src/features/qualtrack/insights/QualtrackInsightsPreview.jsx#L50) | `QualtrackInsightsPreview` | `months.map callback` | `({ key, date, count }) => <li key={key} className={key === latest.key ? "qualtrack-preview-latest" : undefined}> <span className="qualtrack-preview-column" aria-hidden="true...` |

#### `frontend/src/features/qualtrack/intake/ManualIssueForm.jsx`

[ManualIssueForm.jsx](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx) ? 103 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/api.js](frontend/src/features/qualtrack/api.js)

**Imported by** [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [5](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx#L5) | `today()` | `Date`, `new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice`, `new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString`, `date.getTime`, `date.getTimezoneOffset` |
| [10](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx#L10) | `ManualIssueForm({ config, onCreated, onCancel })` | `useState`, `useRef`, `(config.shops[shop] \|\| "").split(" / ").filter`, `(config.shops[shop] \|\| "").split`, `Object.entries(config.shops).map`, `Object.entries`, `modelOptions.map`, `Object.entries(config.priorities).map`, `formatDate` |
| [19](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx#L19) | `async ManualIssueForm.submit(event)` | `event.preventDefault`, `FormData`, `setError`, `setBusy`, `crypto.randomUUID`, `form.get`, `form.get("model").trim`, `form.get("complaint").trim`, `form.get("aggregate").trim`, `Number`, `qualtrackRequest`, `onCreated` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [56](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx#L56) | `ManualIssueForm` | `onChange handler` | `(event) => setShop(event.target.value)` |
| [58](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx#L58) | `ManualIssueForm` | `Object.entries(config.shops).map callback` | `([key, label]) => <option key={key} value={key}>{label}</option>` |
| [64](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx#L64) | `ManualIssueForm` | `modelOptions.map callback` | `(model) => <option key={model} value={model} />` |
| [73](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx#L73) | `ManualIssueForm` | `Object.entries(config.priorities).map callback` | `([key, label]) => <option key={key} value={key}>{label}</option>` |
| [77](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx#L77) | `ManualIssueForm` | `onChange handler` | `(event) => setDate(event.target.value)` |

#### `frontend/src/features/qualtrack/intake/QualityImportRecords.jsx`

[QualityImportRecords.jsx](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx) ? 113 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

**Imported by** [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [7](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L7) | `Fields({ fields })` | `Object.entries(fields).map`, `Object.entries` |
| [13](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L13) | `ReviewItem({ item, onResolved })` | `useState`, `item.candidates.find`, `item.candidates.map` |
| [19](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L19) | `async ReviewItem.submit(event)` | `event.preventDefault`, `setBusy`, `setError`, `qualtrackRequest`, `onResolved` |
| [61](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L61) | `QualityImportRecords({ revision, onResolved })` | `useState`, `useEffect`, `current.runs.map`, `current?.review?.items.map` |
| [81](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L81) | `QualityImportRecords.resolved(message)` | `setOffset`, `onResolved` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [8](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L8) | `Fields` | `Object.entries(fields).map callback` | `([key, value]) => <div key={key}><dt>{key}</dt><dd>{formatDateField(key, value)}</dd></div>` |
| [17](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L17) | `ReviewItem` | `item.candidates.find callback` | `(entry) => String(entry.id) === choice` |
| [45](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L45) | `ReviewItem` | `onChange handler` | `(event) => setChoice(event.target.value)` |
| [47](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L47) | `ReviewItem` | `item.candidates.map callback` | `(entry) => <option key={entry.id} value={entry.id}>Update complaint #{entry.id} · {entry.car_line} · {formatDate(entry.escalation_date)}</option>` |
| [67](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L67) | `QualityImportRecords` | `useEffect callback` | `() => { const controller = new AbortController(); const options = { signal: controller.signal }; Promise.all([ qualtrackRequest("/complaints/imports", op...` |
| [73](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L73) | `QualityImportRecords` | `Promise.all([ qualtrackRequest("/complaints/imports", options)... callback` | `([runs, review]) => { if (!controller.signal.aborted) setRecords({ key, runs, review }); }` |
| [75](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L75) | `QualityImportRecords` | `Promise.all([ qualtrackRequest("/complaints/imports", options)... callback` | `(error) => { if (!controller.signal.aborted) setRecords({ key, error: error.message }); }` |
| [78](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L78) | `QualityImportRecords` | `returned cleanup/callback` | `() => controller.abort()` |
| [92](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L92) | `QualityImportRecords` | `current.runs.map callback` | `(run) => <li key={run.id}> <a href={workbookUrl + run.workbook_id}>{run.filename}</a>{" · " + run.status} {run.error && " · " + run.error} {run.counts && ("...` |
| [101](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L101) | `QualityImportRecords` | `current?.review?.items.map callback` | `(item) => <ReviewItem key={item.id} item={item} onResolved={resolved} />` |
| [104](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L104) | `QualityImportRecords` | `onClick handler` | `() => setOffset(Math.max(0, offset - current.review.limit))` |
| [108](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx#L108) | `QualityImportRecords` | `onClick handler` | `() => setOffset(offset + current.review.limit)` |

#### `frontend/src/features/qualtrack/intake/QualityIntake.jsx`

[QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx) ? 213 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx), [frontend/src/features/qualtrack/intake/QualityImportRecords.jsx](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx), [frontend/src/features/qualtrack/components/QualtrackFilters.jsx](frontend/src/features/qualtrack/components/QualtrackFilters.jsx), [frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx), [frontend/src/features/qualtrack/components/VehicleHistory.jsx](frontend/src/features/qualtrack/components/VehicleHistory.jsx), [frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx), [frontend/src/features/qualtrack/intake/ManualIssueForm.jsx](frontend/src/features/qualtrack/intake/ManualIssueForm.jsx), [frontend/src/features/qualtrack/navigation.js](frontend/src/features/qualtrack/navigation.js)

**Imported by** [frontend/src/features/qualtrack/Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx), [frontend/src/features/qualtrack/chat/QualtrackChat.jsx](frontend/src/features/qualtrack/chat/QualtrackChat.jsx), [frontend/src/features/qualtrack/insights/QualtrackInsights.jsx](frontend/src/features/qualtrack/insights/QualtrackInsights.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [18](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L18) | `ComplaintCard({ item, config, showShop = true })` | No direct calls. |
| [37](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L37) | `ComplaintDetails({ item, config, showWorkbook = true, shopScope })` | `formatDate`, `item.mileage_km.toLocaleString`, `fields.filter(([, value]) => value).map`, `fields.filter`, `Object.entries(item.fields).map`, `Object.entries`, `onePagerPath` |
| [88](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L88) | `QualityIntake({ config, children })` | `useState`, `new URLSearchParams({ ...filters, offset }).toString`, `URLSearchParams`, `new URLSearchParams(filters).toString`, `visibleIssues.find`, `visibleIssues.filter`, `useEffect`, `issues.map` |
| [116](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L116) | `QualityIntake.togglePanel(next)` | `setPanel` |
| [120](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L120) | `QualityIntake.issueCreated(issue)` | `setPanel`, `setCreatedIssue`, `setNotice`, `setOffset`, `setRevision` |
| [128](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L128) | `async QualityIntake.upload(event)` | `event.preventDefault`, `setUploading`, `setNotice`, `setUploadError`, `FormData`, `body.append`, `qualtrackRequest`, `setFile`, `form.reset`, `setOffset`, `setRevision` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [55](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L55) | `ComplaintDetails` | `fields.filter callback` | `([, value]) => value` |
| [55](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L55) | `ComplaintDetails` | `fields.filter(([, value]) => value).map callback` | `([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>` |
| [76](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L76) | `ComplaintDetails` | `Object.entries(item.fields).map callback` | `([label, value]) => <div key={label}><dt>{label}</dt><dd>{formatDateField(label, value)}</dd></div>` |
| [105](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L105) | `QualityIntake` | `visibleIssues.find callback` | `(item) => item.id === createdIssue.id` |
| [105](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L105) | `QualityIntake` | `visibleIssues.filter callback` | `(item) => item.id !== createdIssue.id` |
| [108](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L108) | `QualityIntake` | `useEffect callback` | `() => { const controller = new AbortController(); qualtrackRequest("/complaints?" + query, { signal: controller.signal }) .then((data) => { if (!controll...` |
| [111](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L111) | `QualityIntake` | `qualtrackRequest("/complaints?" + query, { signal: controller.... callback` | `(data) => { if (!controller.signal.aborted) setResult({ key: requestKey, data }); }` |
| [112](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L112) | `QualityIntake` | `qualtrackRequest("/complaints?" + query, { signal: controller.... callback` | `(err) => { if (!controller.signal.aborted) setResult({ key: requestKey, error: err.message }); }` |
| [113](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L113) | `QualityIntake` | `returned cleanup/callback` | `() => controller.abort()` |
| [117](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L117) | `QualityIntake.togglePanel` | `setPanel callback` | `(currentPanel) => currentPanel === next ? null : next` |
| [125](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L125) | `QualityIntake.issueCreated` | `setRevision callback` | `(value) => value + 1` |
| [145](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L145) | `QualityIntake.upload` | `setRevision callback` | `(value) => value + 1` |
| [148](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L148) | `QualityIntake.upload` | `setRevision callback` | `(value) => value + 1` |
| [160](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L160) | `QualityIntake` | `onClick handler` | `() => togglePanel("manual")` |
| [162](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L162) | `QualityIntake` | `onClick handler` | `() => togglePanel("upload")` |
| [164](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L164) | `QualityIntake` | `onClick handler` | `() => togglePanel("history")` |
| [168](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L168) | `QualityIntake` | `onCancel handler` | `() => setPanel(null)` |
| [174](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L174) | `QualityIntake` | `onChange handler` | `(event) => setFile(event.target.files[0] \|\| null)` |
| [180](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L180) | `QualityIntake` | `onResolved handler` | `(message) => { setNotice(message); setOffset(0); setRevision((value) => value + 1); }` |
| [183](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L183) | `QualityIntake` | `setRevision callback` | `(value) => value + 1` |
| [190](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L190) | `QualityIntake` | `onApply handler` | `(next) => { setFilters(next); setOffset(0); setCreatedIssue(null); }` |
| [191](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L191) | `QualityIntake` | `onRefresh handler` | `() => { setCreatedIssue(null); setRevision((value) => value + 1); }` |
| [191](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L191) | `QualityIntake` | `setRevision callback` | `(value) => value + 1` |
| [198](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L198) | `QualityIntake` | `issues.map callback` | `(item) => <ComplaintCard key={item.id} item={item} config={config} />` |
| [203](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L203) | `QualityIntake` | `onClick handler` | `() => { setCreatedIssue(null); setOffset(Math.max(0, offset - current.data.limit)); }` |
| [208](frontend/src/features/qualtrack/intake/QualityIntake.jsx#L208) | `QualityIntake` | `onClick handler` | `() => { setCreatedIssue(null); setOffset(offset + current.data.limit); }` |

#### `frontend/src/features/qualtrack/navigation.js`

[navigation.js](frontend/src/features/qualtrack/navigation.js) ? 76 lines.

**Internal imports** None.

**Imported by** [frontend/src/features/qualtrack/Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx), [frontend/src/features/qualtrack/components/VehicleHistory.jsx](frontend/src/features/qualtrack/components/VehicleHistory.jsx), [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [7](frontend/src/features/qualtrack/navigation.js#L7) | `isQualtrackPath(pathname)` | `pathname.startsWith` |
| [11](frontend/src/features/qualtrack/navigation.js#L11) | `onePagerPath(id, shop)` | No direct calls. |
| [15](frontend/src/features/qualtrack/navigation.js#L15) | `readLocation()` | No direct calls. |
| [19](frontend/src/features/qualtrack/navigation.js#L19) | `routeFor(location)` | `URL`, `url.pathname.replace`, `path.match`, `Number`, `path.startsWith`, `path.slice`, `url.searchParams.get` |
| [33](frontend/src/features/qualtrack/navigation.js#L33) | `canLeave()` | `window.dispatchEvent`, `Event` |
| [37](frontend/src/features/qualtrack/navigation.js#L37) | `useQualtrackNavigation()` | `useState`, `useRef`, `useEffect`, `routeFor` |
| [43](frontend/src/features/qualtrack/navigation.js#L43) | `useQualtrackNavigation.pop(event)` | `readLocation`, `canLeave`, `window.history.go`, `setLocation` |
| [58](frontend/src/features/qualtrack/navigation.js#L58) | `useQualtrackNavigation.navigate(event)` | `event.target.closest`, `link.hasAttribute`, `URL`, `isQualtrackPath`, `event.preventDefault`, `canLeave`, `window.history.pushState`, `setLocation`, `window.scrollTo` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [41](frontend/src/features/qualtrack/navigation.js#L41) | `useQualtrackNavigation` | `useEffect callback` | `() => { window.history.replaceState({ ...window.history.state, qualtrackIndex: current.current.index }, ""); function pop(event) { const url = readLocati...` |
| [55](frontend/src/features/qualtrack/navigation.js#L55) | `useQualtrackNavigation` | `returned cleanup/callback` | `() => window.removeEventListener("popstate", pop)` |

#### `frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx`

[QualtrackOnePager.jsx](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx) ? 177 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx), [frontend/src/features/qualtrack/components/ShopWorkHistory.jsx](frontend/src/features/qualtrack/components/ShopWorkHistory.jsx)

**Imported by** [frontend/src/features/qualtrack/Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [6](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L6) | `PhotoPanel({ category, title, draft, path, busy, onUpload, onRemove })` | `draft.photos.filter`, `photos.map` |
| [38](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L38) | `QualtrackOnePager({ id, shop })` | `useState`, `Object.keys(edits).some`, `Object.keys`, `useEffect`, `[draft.model, draft.shop].filter(Boolean).join`, `[draft.model, draft.shop].filter`, `draft.sections.map`, `Object.entries(draft.photo_categories).map`, `Object.entries` |
| [58](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L58) | `QualtrackOnePager.beforeUnload(event)` | `event.preventDefault` |
| [62](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L62) | `QualtrackOnePager.beforeNavigate(event)` | `window.confirm`, `event.preventDefault` |
| [73](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L73) | `async QualtrackOnePager.run(label, operation)` | `setBusy`, `setError`, `setNotice`, `operation` |
| [87](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L87) | `QualtrackOnePager.save(event)` | `event.preventDefault`, `run` |
| [101](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L101) | `QualtrackOnePager.upload(category, file)` | `run` |
| [111](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L111) | `QualtrackOnePager.remove(photoId)` | `run` |
| [148](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L148) | `QualtrackOnePager.onChange(event)` | `setEdits` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [7](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L7) | `PhotoPanel` | `draft.photos.filter callback` | `(photo) => photo.category === category` |
| [16](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L16) | `PhotoPanel` | `onChange handler` | `(event) => { const file = event.target.files[0]; event.target.value = ""; if (file) onUpload(category, file); }` |
| [23](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L23) | `PhotoPanel` | `photos.map callback` | `(photo) => <figure key={photo.id}> <a href={"/api/qualtrack" + path + "/photos/" + photo.id} target="_blank" rel="noreferrer"> <img src={"/api/qualtrack" + pa...` |
| [30](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L30) | `PhotoPanel` | `onClick handler` | `() => onRemove(photo.id)` |
| [45](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L45) | `QualtrackOnePager` | `Object.keys(edits).some callback` | `(key) => draft?.values[key] !== edits[key]` |
| [48](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L48) | `QualtrackOnePager` | `useEffect callback` | `() => { const controller = new AbortController(); qualtrackRequest(path, { signal: controller.signal }) .then((data) => { if (!controller.signal.aborted)...` |
| [51](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L51) | `QualtrackOnePager` | `qualtrackRequest(path, { signal: controller.signal }) .then callback` | `(data) => { if (!controller.signal.aborted) setDraft(data); }` |
| [52](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L52) | `QualtrackOnePager` | `qualtrackRequest(path, { signal: controller.signal }) .then((d... callback` | `(err) => { if (!controller.signal.aborted) setError(err.message); }` |
| [53](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L53) | `QualtrackOnePager` | `returned cleanup/callback` | `() => controller.abort()` |
| [56](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L56) | `QualtrackOnePager` | `useEffect callback` | `() => { if (!dirty && !busy) return; function beforeUnload(event) { event.preventDefault(); event.returnValue = true; } function beforeNavigate(event) { ...` |
| [67](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L67) | `QualtrackOnePager` | `returned cleanup/callback` | `() => { window.removeEventListener("beforeunload", beforeUnload); window.removeEventListener("qualtrack:before-navigate", beforeNavigate); }` |
| [89](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L89) | `QualtrackOnePager.save` | `run callback` | `() => { const overrides = { ...draft.overrides }; for (const [key, value] of Object.entries(edits)) { if (value === draft.defaults[key]) delete overrides...` |
| [102](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L102) | `QualtrackOnePager.upload` | `run callback` | `() => { const body = new FormData(); body.append("file", file); const photo = await qualtrackRequest(path + "/photos/" + category, { method: "POST", body...` |
| [106](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L106) | `QualtrackOnePager.upload` | `setDraft callback` | `(current) => { ...current, photos: [...current.photos, photo] }` |
| [112](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L112) | `QualtrackOnePager.remove` | `run callback` | `() => { const linked = draft.photos.find((photo) => photo.id === photoId)?.work_id != null; await qualtrackRequest(path + "/photos/" + photoId + "?versio...` |
| [113](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L113) | `QualtrackOnePager.remove` | `draft.photos.find callback` | `(photo) => photo.id === photoId` |
| [115](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L115) | `QualtrackOnePager.remove` | `setDraft callback` | `(current) => { ...current, version: current.version + (linked ? 1 : 0), photos: current.photos.filter((photo) => photo.id !== photoId), work_history: current.wo...` |
| [115](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L115) | `QualtrackOnePager.remove` | `current.photos.filter callback` | `(photo) => photo.id !== photoId` |
| [116](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L116) | `QualtrackOnePager.remove` | `current.work_history?.map callback` | `(record) => { ...record, photos: record.photos.map((photo) => photo.id === photoId ? { ...photo, included: false } : photo) }` |
| [116](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L116) | `QualtrackOnePager.remove` | `record.photos.map callback` | `(photo) => photo.id === photoId ? { ...photo, included: false } : photo` |
| [141](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L141) | `QualtrackOnePager` | `draft.sections.map callback` | `(section) => <fieldset className="qualtrack-task one-pager-section" key={section.label} disabled={!!busy}> <legend>{section.label}</legend> <div className="one-...` |
| [145](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L145) | `QualtrackOnePager` | `section.fields.map callback` | `(field) => { const value = edits[field.key] ?? formatDateField(field.label, draft.values[field.key]); const props = { value, maxLength: field.limit, placehold...` |
| [150](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L150) | `QualtrackOnePager.onChange` | `setEdits callback` | `(current) => { ...current, [field.key]: value }` |
| [164](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx#L164) | `QualtrackOnePager` | `Object.entries(draft.photo_categories).map callback` | `([category, label]) => <PhotoPanel key={category} category={category} title={label} draft={draft} path={path} onUpload={upload} onRemove={remove} busy={!!busy} />` |

#### `frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx`

[QualtrackTasks.jsx](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx) ? 168 lines.

**Internal imports** [frontend/src/features/qualtrack/dates.js](frontend/src/features/qualtrack/dates.js), [frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx](frontend/src/features/qualtrack/components/QualtrackIssueCard.jsx), [frontend/src/features/qualtrack/components/VehicleHistory.jsx](frontend/src/features/qualtrack/components/VehicleHistory.jsx), [frontend/src/features/qualtrack/components/ShopWork.jsx](frontend/src/features/qualtrack/components/ShopWork.jsx), [frontend/src/features/qualtrack/components/QualtrackFilters.jsx](frontend/src/features/qualtrack/components/QualtrackFilters.jsx), [frontend/src/features/qualtrack/navigation.js](frontend/src/features/qualtrack/navigation.js), [frontend/src/features/qualtrack/api.js](frontend/src/features/qualtrack/api.js), [frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx](frontend/src/features/qualtrack/components/IssueVehiclePosition.jsx)

**Imported by** [frontend/src/features/qualtrack/Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx), [frontend/src/features/qualtrack/intake/QualityImportRecords.jsx](frontend/src/features/qualtrack/intake/QualityImportRecords.jsx), [frontend/src/features/qualtrack/intake/QualityIntake.jsx](frontend/src/features/qualtrack/intake/QualityIntake.jsx), [frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx](frontend/src/features/qualtrack/onePager/QualtrackOnePager.jsx)

**Package imports** `react`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [14](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L14) | `Options({ values })` | `Object.entries(values).map`, `Object.entries` |
| [18](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L18) | `TaskCard({ task, config, editable, onSaved, assignedOnly })` | `onePagerPath` |
| [38](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L38) | `TaskDetails({ task, config, editable, onSaved, onePagerHref })` | `useState`, `formatDate`, `history.map` |
| [44](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L44) | `async TaskDetails.save(event)` | `event.preventDefault`, `setBusy`, `setError`, `qualtrackRequest`, `onSaved` |
| [61](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L61) | `async TaskDetails.toggleHistory()` | `setHistory`, `setError`, `qualtrackRequest` |
| [125](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L125) | `ShopQueue({ shop, config, assignedOnly = false })` | `useState`, `new URLSearchParams({ ...filters, shop }).toString`, `URLSearchParams`, `useEffect`, `current.tasks.map` |
| [144](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L144) | `ShopQueue.showSaved(id)` | `setMessage`, `setRevision` |

Inline functions and callbacks (short source excerpts; follow the line links for complete bodies).

| Line | Owner | Callback context | Short behavior excerpt |
| --- | --- | --- | --- |
| [15](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L15) | `Options` | `Object.entries(values).map callback` | `([value, label]) => <option key={value} value={value}>{label}</option>` |
| [96](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L96) | `TaskDetails` | `onChange handler` | `(e) => setStatus(e.target.value)` |
| [110](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L110) | `TaskDetails` | `history.map callback` | `(event) => <li key={event.id}> {formatDateTime(event.created_at)} · {" "} {event.from_shop && event.from_shop !== event.to_shop && (config.shop_labels \|\| co...` |
| [136](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L136) | `ShopQueue` | `useEffect callback` | `() => { const controller = new AbortController(); qualtrackRequest("/tasks?" + query, { signal: controller.signal }) .then((tasks) => { if (!controller.s...` |
| [139](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L139) | `ShopQueue` | `qualtrackRequest("/tasks?" + query, { signal: controller.signa... callback` | `(tasks) => { if (!controller.signal.aborted) setResult({ key: resultKey, tasks }); }` |
| [140](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L140) | `ShopQueue` | `qualtrackRequest("/tasks?" + query, { signal: controller.signa... callback` | `(err) => { if (!controller.signal.aborted) setResult({ key: resultKey, error: err.message }); }` |
| [141](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L141) | `ShopQueue` | `returned cleanup/callback` | `() => controller.abort()` |
| [146](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L146) | `ShopQueue.showSaved` | `setRevision callback` | `(value) => value + 1` |
| [152](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L152) | `ShopQueue` | `onRefresh handler` | `() => setRevision((value) => value + 1)` |
| [152](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L152) | `ShopQueue` | `setRevision callback` | `(value) => value + 1` |
| [160](frontend/src/features/qualtrack/tasks/QualtrackTasks.jsx#L160) | `ShopQueue` | `current.tasks.map callback` | `(task) => <TaskCard key={task.id + "/" + task.version} task={task} config={config} editable={view === "assigned"} assignedOnly={assignedOnly} onSaved={showSa...` |

#### `frontend/src/main.jsx`

[main.jsx](frontend/src/main.jsx) ? 12 lines.

**Internal imports** [frontend/src/features/qualtrack/Qualtrack.jsx](frontend/src/features/qualtrack/Qualtrack.jsx), [frontend/src/app/servicePortal.css](frontend/src/app/servicePortal.css), [frontend/src/styles/index.css](frontend/src/styles/index.css)

**Package imports** `react`, `react-dom/client`.

No named function declarations.

#### `frontend/tests/chatExport.test.js`

[chatExport.test.js](frontend/tests/chatExport.test.js) ? 57 lines.

**Internal imports** [frontend/src/features/qualtrack/chat/chatExport.js](frontend/src/features/qualtrack/chat/chatExport.js)

**Package imports** `node:assert/strict`, `node:test`, `xlsx`.

| Line | Named declaration / signature | Direct calls |
| --- | --- | --- |
| [6](frontend/tests/chatExport.test.js#L6) | `readWorkbook(workbook)` | `XLSX.read`, `XLSX.write` |
| [10](frontend/tests/chatExport.test.js#L10) | `async test: complaint download uses the required six columns and matching records()` | `readWorkbook`, `buildChatComplaintWorkbook`, `assert.deepEqual`, `XLSX.utils.sheet_to_json`, `assert.equal`, `chatComplaintRows` |
| [43](frontend/tests/chatExport.test.js#L43) | `async test: detailed analysis still includes the original complaint and analysis sheets()` | `readWorkbook`, `buildChatWorkbook`, `assert.deepEqual`, `XLSX.utils.sheet_to_json`, `assert.equal` |

The frontend inventory covers 29 JavaScript/JSX files, 192 named function, method, test and assigned lazy/useCallback declarations, and 420 inline functions.


### 9.3 Stylesheets, configuration, source documents and asset inventory

This table records the remaining project-owned files (with links and size or line count). Descriptions of their relationships appear in section 7.

| File | Type | Size / source lines |
| --- | --- | --- |
| [README.md](README.md) | md | 13 lines |
| [QUALTRACK_GUIDE.md](QUALTRACK_GUIDE.md) | md | 259 lines |
| [QUALTRACK_EXCEL_UPLOAD.md](QUALTRACK_EXCEL_UPLOAD.md) | md | 46 lines |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | md | 700 lines |
| [DATABASE_EXPLAINED.md](DATABASE_EXPLAINED.md) | md | 919 lines |
| [.gitignore](.gitignore) | configuration | 12 lines |
| [start_qualtrack.bat](start_qualtrack.bat) | bat | 27 lines |
| [launcher.example.cmd](launcher.example.cmd) | cmd | 3 lines |
| [requirements.txt](requirements.txt) | txt | 22 lines |
| [pyrightconfig.json](pyrightconfig.json) | json | 5 lines |
| [backend/alembic.ini](backend/alembic.ini) | ini | 4 lines |
| [backend/migrations/script.py.mako](backend/migrations/script.py.mako) | mako | 28 lines |
| [backend/app/features/qualtrack/one_pager/one_pager_template.pptx](backend/app/features/qualtrack/one_pager/one_pager_template.pptx) | pptx | 77,704 bytes |
| [frontend/index.html](frontend/index.html) | html | 12 lines |
| [frontend/package.json](frontend/package.json) | json | 24 lines |
| [frontend/package-lock.json](frontend/package-lock.json) | json | 2,068 lines |
| [frontend/src/app/servicePortal.css](frontend/src/app/servicePortal.css) | css | 162 lines |
| [frontend/src/features/inspections/Inspection.css](frontend/src/features/inspections/Inspection.css) | css | 637 lines |
| [frontend/src/features/qualtrack/components/ShopWork.css](frontend/src/features/qualtrack/components/ShopWork.css) | css | 36 lines |
| [frontend/src/features/qualtrack/components/VehicleHistory.css](frontend/src/features/qualtrack/components/VehicleHistory.css) | css | 23 lines |
| [frontend/src/features/qualtrack/insights/QualtrackInsights.css](frontend/src/features/qualtrack/insights/QualtrackInsights.css) | css | 703 lines |
| [frontend/src/features/qualtrack/Qualtrack.css](frontend/src/features/qualtrack/Qualtrack.css) | css | 1,715 lines |
| [frontend/src/styles/index.css](frontend/src/styles/index.css) | css | 1,695 lines |
| [car_model/Tara_Harrier/tata_harrier_360_moulded-v2.glb](car_model/Tara_Harrier/tata_harrier_360_moulded-v2.glb) | glb | 2,535,852 bytes |
| [car_model/Tara_Harrier/tata_harrier_360_moulded-v3.glb](car_model/Tara_Harrier/tata_harrier_360_moulded-v3.glb) | glb | 2,885,032 bytes |
| [car_model/Tata_Altroz/tata_altroz_360_moulded-v4.glb](car_model/Tata_Altroz/tata_altroz_360_moulded-v4.glb) | glb | 2,105,784 bytes |
| [car_model/Tata_Altroz/tata_altroz_360_moulded-v5.glb](car_model/Tata_Altroz/tata_altroz_360_moulded-v5.glb) | glb | 2,521,792 bytes |
| [car_model/Tata_Curvv/tata_curvv_with_interior_rhd.glb](car_model/Tata_Curvv/tata_curvv_with_interior_rhd.glb) | glb | 4,244,688 bytes |
| [car_model/Tata_Nexon/tata_nexon_with_interior_rhd.glb](car_model/Tata_Nexon/tata_nexon_with_interior_rhd.glb) | glb | 3,986,516 bytes |
| [car_model/Tata_Punch/tata_punch_360_moulded-v2.glb](car_model/Tata_Punch/tata_punch_360_moulded-v2.glb) | glb | 2,806,828 bytes |
| [car_model/Tata_Punch/tata_punch_360_moulded.glb](car_model/Tata_Punch/tata_punch_360_moulded.glb) | glb | 2,426,972 bytes |
| [car_model/Tata_Safari/tata_safari_360_moulded-v2.glb](car_model/Tata_Safari/tata_safari_360_moulded-v2.glb) | glb | 2,937,372 bytes |
| [car_model/Tata_Safari/tata_safari_360_moulded.glb](car_model/Tata_Safari/tata_safari_360_moulded.glb) | glb | 2,647,124 bytes |
| [car_model/Tata_Sierra/tata_sierra_360_moulded.glb](car_model/Tata_Sierra/tata_sierra_360_moulded.glb) | glb | 2,532,392 bytes |
| [car_model/Tata_Tiago/tata_tiago_360_moulded.glb](car_model/Tata_Tiago/tata_tiago_360_moulded.glb) | glb | 2,311,428 bytes |
| [car_model/Tata_Tiago/tata_tiago_with_interior_rhd-v2.glb](car_model/Tata_Tiago/tata_tiago_with_interior_rhd-v2.glb) | glb | 3,594,584 bytes |
| [car_model/Tata_Tiago/tata_tiago_with_interior_rhd.glb](car_model/Tata_Tiago/tata_tiago_with_interior_rhd.glb) | glb | 3,275,232 bytes |
| [car_model/Tata_Tigor/tata_tigor_with_interior_rhd.glb](car_model/Tata_Tigor/tata_tigor_with_interior_rhd.glb) | glb | 3,687,240 bytes |
| [inspection_images/Tata_Altroz/altroz_back.png](inspection_images/Tata_Altroz/altroz_back.png) | png | 1,502,117 bytes |
| [inspection_images/Tata_Altroz/altroz_front.png](inspection_images/Tata_Altroz/altroz_front.png) | png | 1,556,348 bytes |
| [inspection_images/Tata_Altroz/altroz_left.png](inspection_images/Tata_Altroz/altroz_left.png) | png | 1,776,351 bytes |
| [inspection_images/Tata_Altroz/altroz_right.png](inspection_images/Tata_Altroz/altroz_right.png) | png | 1,743,875 bytes |
| [inspection_images/Tata_Harrier/harrier_back.png](inspection_images/Tata_Harrier/harrier_back.png) | png | 1,629,700 bytes |
| [inspection_images/Tata_Harrier/harrier_front.png](inspection_images/Tata_Harrier/harrier_front.png) | png | 1,706,810 bytes |
| [inspection_images/Tata_Harrier/harrier_left.png](inspection_images/Tata_Harrier/harrier_left.png) | png | 1,738,578 bytes |
| [inspection_images/Tata_Harrier/harrier_left_grey_preview.png](inspection_images/Tata_Harrier/harrier_left_grey_preview.png) | png | 1,738,578 bytes |
| [inspection_images/Tata_Harrier/harrier_right.png](inspection_images/Tata_Harrier/harrier_right.png) | png | 1,745,464 bytes |
| [inspection_images/Tata_Punch/punch_back.png](inspection_images/Tata_Punch/punch_back.png) | png | 1,765,957 bytes |
| [inspection_images/Tata_Punch/punch_front.png](inspection_images/Tata_Punch/punch_front.png) | png | 1,759,409 bytes |
| [inspection_images/Tata_Punch/punch_left.png](inspection_images/Tata_Punch/punch_left.png) | png | 1,842,715 bytes |
| [inspection_images/Tata_Punch/punch_right.png](inspection_images/Tata_Punch/punch_right.png) | png | 1,759,405 bytes |
| [inspection_images/Tata_Safari/safari_back.png](inspection_images/Tata_Safari/safari_back.png) | png | 1,671,596 bytes |
| [inspection_images/Tata_Safari/safari_front.png](inspection_images/Tata_Safari/safari_front.png) | png | 1,711,552 bytes |
| [inspection_images/Tata_Safari/safari_left.png](inspection_images/Tata_Safari/safari_left.png) | png | 1,857,507 bytes |
| [inspection_images/Tata_Safari/safari_left_grey_preview.png](inspection_images/Tata_Safari/safari_left_grey_preview.png) | png | 1,857,507 bytes |
| [inspection_images/Tata_Safari/safari_right.png](inspection_images/Tata_Safari/safari_right.png) | png | 1,693,933 bytes |
| [inspection_images/Tata_Harrier/harrier_grey.glb](inspection_images/Tata_Harrier/harrier_grey.glb) | glb | 646,236 bytes |

### 9.4 Documentation coverage and verification

The Python and JavaScript indexes are derived from parsed source, so declarations include nested functions and class methods as well as module-level functions. Anonymous callbacks and Python lambdas are indexed by owning scope and source line. The CSS and binary/configuration entries complete the project-owned file inventory. No live database records or external project files were opened to produce this document.

The source coverage check found references to all 144 repository-visible files present before this document was added, including 58 Python files, 29 JavaScript/JSX files and seven CSS files. The declaration indexes include 322 Python functions/methods, 68 Python classes, 23 Python lambdas, 192 JavaScript named function/method/test/assigned callback declarations and 420 inline JavaScript callbacks. All relative file links and cited line numbers were checked against the source files in this folder. The application and tests were not executed as part of this documentation-only work.

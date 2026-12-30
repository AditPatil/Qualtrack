# QualTrack database explained

The standalone application uses SQLite and SQLAlchemy. Alembic revisions `0001` and `0002` define the 26 operational tables and seed the six shops. Revision `0002` introduces integer master keys and canonical labels. The database file defaults to `data/qualtrack.db`. Set `QA_DATA_DIR` to select a separate installation or test database.

## Database files and current inventory

This standalone reference describes the normalized database after the December 2026 rebuild. The inventory was verified by reading SQLite metadata and table counts. Counts are a snapshot of the database at the time this document was created.

| File | Purpose |
| --- | --- |
| data/qualtrack.db | Authoritative operational database and Alembic revision. |
| data/qualtrack_vectors.db | Rebuildable complaint embeddings and inferred symptom labels. |
| data/attachments.db | Temporary chat document records and extracted tables, created on demand. |
| data/attachment_vectors.db | Temporary chat document vectors, created on demand. |
| data/backup-before-3nf/qualtrack.db | Archived operational database from before the rebuild. |

| Database | Table | Columns | Rows |
| --- | --- | ---: | ---: |
| qualtrack.db | [administrative_reasons](#administrative_reasons) | 4 | 85 |
| qualtrack.db | [agencies](#agencies) | 3 | 0 |
| qualtrack.db | [aggregates](#aggregates) | 3 | 15 |
| qualtrack.db | [alembic_version](#alembic_version) | 1 | 1 |
| qualtrack.db | [car_lines](#car_lines) | 4 | 10 |
| qualtrack.db | [complaint_classifications](#complaint_classifications) | 8 | 2,156 |
| qualtrack.db | [complaints](#complaints) | 12 | 2,156 |
| qualtrack.db | [dealerships](#dealerships) | 5 | 272 |
| qualtrack.db | [failure_modes](#failure_modes) | 3 | 545 |
| qualtrack.db | [import_runs](#import_runs) | 10 | 6 |
| qualtrack.db | [investigations](#investigations) | 21 | 2,157 |
| qualtrack.db | [one_pagers](#one_pagers) | 4 | 1 |
| qualtrack.db | [photo_selections](#photo_selections) | 3 | 0 |
| qualtrack.db | [photos](#photos) | 11 | 4 |
| qualtrack.db | [plants](#plants) | 3 | 7 |
| qualtrack.db | [review_candidates](#review_candidates) | 2 | 823 |
| qualtrack.db | [shop_models](#shop_models) | 2 | 9 |
| qualtrack.db | [shop_tasks](#shop_tasks) | 7 | 2,156 |
| qualtrack.db | [shop_work](#shop_work) | 8 | 1 |
| qualtrack.db | [shops](#shops) | 4 | 6 |
| qualtrack.db | [source_records](#source_records) | 10 | 2,985 |
| qualtrack.db | [task_agencies](#task_agencies) | 2 | 0 |
| qualtrack.db | [task_events](#task_events) | 7 | 2,156 |
| qualtrack.db | [vehicle_marks](#vehicle_marks) | 5 | 1 |
| qualtrack.db | [vehicle_models](#vehicle_models) | 3 | 9 |
| qualtrack.db | [vehicles](#vehicles) | 7 | 2,005 |
| qualtrack.db | [workbooks](#workbooks) | 5 | 6 |
| qualtrack_vectors.db | [complaint_embeddings](#complaint_embeddings) | 3 | 969 |
| qualtrack_vectors.db | [complaint_issue_categories](#complaint_issue_categories) | 2 | 154 |

The two current database files contain 29 tables and 162 physical columns, including Alembic metadata and the complaint cache.

- attachments.db was absent at inspection. Its code-defined tables are documented in the temporary attachments section.
- attachment_vectors.db was absent at inspection. Its code-defined tables are documented in the temporary attachments section.

## Ownership and relationships

A complaint represents one reported occurrence. Excel intake, manual entry and review all use the same complaint writer. The complaint ID is stable across accepted revisions. Current source fields, the assigned task, the report draft and the defect mark are each optional one-to-one relationships at the database level. The application creates a classification, a tracker investigation and a current source record in the same transaction as every new complaint.

```mermaid
erDiagram
    shops ||--o{ shop_models : routes
    vehicle_models ||--o| shop_models : defaults
    shops o|--o{ car_lines : routes
    vehicle_models o|--o{ vehicles : identifies
    plants o|--o{ vehicles : builds
    vehicles ||--o{ complaints : experiences
    vehicle_models o|--o{ complaints : exception
    car_lines o|--o{ complaints : reported
    dealerships o|--o{ complaints : handles
    aggregates o|--o{ complaints : groups
    administrative_reasons o|--o{ complaints : prioritizes
    complaints ||--o| complaint_classifications : classifies
    failure_modes o|--o{ complaint_classifications : describes
    complaints ||--o{ investigations : findings
    failure_modes o|--o{ investigations : correction
    workbooks ||--o{ import_runs : processes
    import_runs o|--o{ import_runs : reuses
    import_runs o|--o{ source_records : contains
    complaints o|--o{ source_records : accepts
    source_records ||--o{ review_candidates : suggests
    complaints ||--o{ review_candidates : candidate
    complaints ||--o| shop_tasks : assigned
    shops ||--o{ shop_tasks : handles
    shop_tasks ||--o{ task_events : history
    shops o|--o{ task_events : previous
    shops ||--o{ task_events : destination
    shop_tasks ||--o{ task_agencies : delegates
    agencies ||--o{ task_agencies : participates
    shop_tasks ||--o{ shop_work : submits
    shops ||--o{ shop_work : authoring
    complaints ||--o| vehicle_marks : marks
    complaints ||--o| one_pagers : drafts
    complaints ||--o{ photos : owns
    shop_work o|--o{ photos : uploads
    shop_work ||--o{ photo_selections : selects
    photos ||--o{ photo_selections : selected
```

## Design decisions

- **Vehicle identity.** Each known VIN identifies a single vehicle. Intake extracts a standalone 17-character alphanumeric VIN and uppercases it. Each unidentified occurrence gets a separate provisional vehicle with a null VIN. A confirmed revision can supply the missing VIN. A conflicting model goes to review. An accepted exception retains the occurrence's reported model without relabelling other complaints for that VIN. Manufacturing attributes belong to the vehicle. Mileage and age belong to the occurrence.
- **Routing.** A car line is the routing group reported by the tracker and can cover several models. A recognized car line takes precedence over the default model mapping. These defaults are distinct from a task's actual assignment. Manual intake uses the selected shop. Shop codes are punch_altroz, harrier_safari, nexon, curvv, tiago_tigor and sierra.
- **Complaint facts.** Descriptive task content is composed from the complaint when read. An administrative reason owns its priority. The parser checks safety, early failure and repetition in that order. Null priority represents other reasons. Original Excel text remains available for display and downloads.
- **Classification.** The importer maps tracker aliases to typed categories. A subsequent input that omits an analytics heading preserves its previous classification. The dashboard scopes distinct failure modes by vehicle model, aggregate group and normalized label. The tracker classification is used for P2 analytics. Shop corrections are used in the investigation and vehicle history.
- **Investigation.** The composite key identifies one tracker baseline and at most one shop correction per complaint. Imports update the tracker layer only. A non-null shop field wins, including a deliberately blank string. A report override takes precedence on the one-pager. Each work submission stores its historical changes and prior values, including the effective value a technician saw. Original input revisions remain in source records.
- **Evidence.** Work and photo numbers are local to the complaint. Composite foreign keys prevent cross-complaint work uploads and selections. The API allocates these numbers inside a serialized write. A photo's current inclusion is separate from the selection recorded at a previous submission. Removing a work photo from the report keeps its history.
- **Import identity.** A workbook hash identifies file bytes. A run identifies an attempt with a particular parser version. Identical uploads reuse a successful run with that version. A row fingerprint covers sorted, normalized nonblank fields except serial numbers and QualTrack metadata. All previously linked fingerprints participate in duplicate detection. Matching external IDs can update complaints. Ambiguity, competing updates and VIN conflicts go to review. The import summary records the original outcomes. Review changes the applicable source records together.
- **Consistency.** SQLite foreign keys are enabled for each application connection. Intake, review and photo operations acquire the writer lock before comparing mutable state. Changes to a complaint and task commit together. Failed imports retain their archive and error record. Task updates and draft edits check versions. Vehicle marks use SQLAlchemy versioning. Each task transition records an event within the status transaction.
- **Storage boundaries.** Raw inputs, historical import counters and work deltas, report overrides and geometry use JSON. Operational filters and foreign keys use relational columns. Chat builds embedding input from the complaint and effective actions. Content and model signatures invalidate cached embeddings. Session attachments and caches are separate from operational transactions.


## Master data normalization (revision 0002)

All master entities have generated integer primary keys. Vehicle model, administrative reason, car-line and aggregate labels are resolved through their master relationships. The shop API continues to use the existing stable codes. Canonical master labels and normalized keys have unique constraints. Dealership identity uses a pair of normalized dealer and city labels, preserving distinct dealership locations. A car-line default and model default store integer shop references.

The parser and master resolver use deterministic versioned rules from [master_rules_v1.py](backend/app/database/master_rules_v1.py). The resolver canonicalizes master values, applies explicit aliases, collapses redundant whitespace, removes zero-width characters, normalizes Unicode and case for lookup, and standardizes spacing around punctuation. A new label is registered using a unique normalized key. The original workbook and source field strings are preserved for audit and re-import.

| Master table | Before | After |
| --- | ---: | ---: |
| shops | 6 | 6 |
| car_lines | 10 | 10 |
| vehicle_models | 9 | 9 |
| plants | 7 | 7 |
| agencies | 0 | 0 |
| aggregates | 22 | 15 |
| administrative_reasons | 159 | 85 |
| failure_modes | 561 | 545 |
| dealerships | 295 | 272 |

Examples of confirmed mappings are shown below.

| Master | Source variants | Canonical record |
| --- | --- | --- |
| Administrative reason | Early KM Issue, Early KMS Issue, Early KM Failure, Early Kms Complaints | Early KMS Failure |
| Administrative reason | Repeat issues, Repeat complain, Repeated complaint | Repeat Complaint |
| Administrative reason | Relibility Failure, reliability failure | Reliability Failure |
| Aggregate | SW, S/W, SOFTWARE | Software |
| Aggregate | PAINT/RUST, Paint & Rust | Paint & Rust |
| Aggregate | BATTERY, Battery | Battery |
| Model | SAFARI, Safari, Tata Safari | Safari |
| Car line | Punch / Altroz, Altroz Punch | Altroz Punch |
| Plant | TCF-1, TCF 1, tcf1 | TCF1 |
| Failure mode | Battery failure, Battery Failure | Battery Failure |
| Failure mode | AC less Colling | AC less Cooling |
| Dealership | Auto Vikas, Autovikas in the same canonical city | Auto Vikas |
| Dealership city | Banglore, Bangalore, Bengaluru | Bengaluru |
| Dealership city | Gurgaon, Gurugram | Gurugram |

Uncertain mappings retained separately for business review:

| Observed labels | Review decision needed |
| --- | --- |
| CAB, Cabin, Cab/Rust | Confirm whether the latter categories describe distinct body and interior scopes. Only case variants of Cab were merged. |
| TA, Transmission, DCT, Powertrain | Confirm the engineering taxonomy and whether TA refers to a specific assembly. Retained separately. |
| Electrical/Battery, Electrical, Battery | Combined category may be intentional. Retained separately. |
| Earlier km complaint, Early KM Failure & Delay in repair, Low km repeated complaint | Preserve existing priority and compound meaning until the reason taxonomy is confirmed. |
| High cost of warranty, FOC demand and High cost of year, FOC demand | Possible tracker typos. Original categories retained. |
| Reliability Issue, Reliability Concern, Reliability Failure | Different specificity. Retained separately. |
| Delay in arranging Parts, Delay in Part Availability | Possible related processes. Retained separately. |
| Delay in RSA Support, Delay in response from RSA | Related support stages may differ. Retained separately. |
| Sagar Motors and Sagar motor; Jasper Auto and Jasper Industries; Autovikas and Autovikas Sales; Prerna and Prerana Motors | Dealer names may identify different entities or branches. Retained separately pending dealer-code confirmation. |
| Battery Failure, Battery Discharged, Battery Drain/Dead | Different recorded failure descriptions. Retained separately. |
| Vehicle Rust, Roof Rusting, Rust | Scope differences may be important. Retained separately. |
| #N/A and 0.0 administrative reasons | Placeholder labels from the tracker. Retained with no priority pending a decision on missing-reason handling. |

The review list records unresolved existing mappings for a domain owner. New unfamiliar labels retain their cleaned spelling under a unique normalized key. Fuzzy similarity is not used to merge master records.

Revision 0002 rebuilds the SQLite tables in one transaction while foreign keys remain enabled, preserving complaint IDs, work history, photos and raw source records. Confirmed duplicate dealership records use the lowest original ID. Routing and priority conflicts cause the migration to fail, preventing an unsafe consolidation. Because consolidation is lossy at the master-record level, restore [the original backup](data/backup-before-master-ids/qualtrack.db) to recover the exact pre-upgrade master keys and labels.

The complaint register export includes normalized QualTrack metadata alongside the original tracker columns. One-pagers and the chatbot resolve master labels from relationships. Original inputs remain available in source snapshots and workbook archives.

## Migrations

Run the following commands from the project root in the project virtual environment. Application startup runs the same upgrade against a fresh or versioned database. An unversioned pre-refactor installation needs a separate rebuild. Revision 0001 is the original baseline. Revision 0002 upgrades it to integer master keys and consolidates confirmed aliases.

```powershell
venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
venv/Scripts/python.exe -m alembic -c backend/alembic.ini check
venv/Scripts/python.exe -m alembic -c backend/alembic.ini revision --autogenerate -m "Describe the schema change"
```

Review generated revisions before applying them. SQLite batch migrations support future table alterations. The SQLAlchemy table definitions also compile for PostgreSQL. The deployed engine and test database use SQLite.

## Data dictionary

Each column below uses its SQLite declaration. PK identifies primary key membership. Required means SQL NULL is disallowed. SQLAlchemy supplies integer identities, workflow version 1 and photo defaults in application code. Foreign key actions default to NO ACTION. Composite constraints apply to the whole tuple. All application timestamps are UTC.

### Masters

#### shops

One routing queue.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `code` | VARCHAR | Yes | Unique stable shop code exposed by the API. |
| `id` | INTEGER | Yes | Auto-generated integer identifier for the canonical master record. |
| `name` | VARCHAR | Yes | Unique display name. |
| `normalized_name` | VARCHAR | Yes | Unique normalized canonical label used for case, spacing and alias resolution. |

- PK (id)
- Unique (normalized_name)
- Unique (name)
- Unique (code)

#### car_lines

One reported car-line label.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `default_shop_id` | INTEGER | No | Integer reference. Initial routing destination if recognized. |
| `id` | INTEGER | Yes | Auto-generated integer identifier for the canonical master record. |
| `name` | VARCHAR | Yes | Car-line label from the tracker or manual intake. |
| `normalized_name` | VARCHAR | Yes | Unique normalized canonical label used for case, spacing and alias resolution. |

- PK (id)
- Index (default_shop_id)
- Unique (normalized_name)
- Unique (name)
- FK (default_shop_id) ? shops (id)

#### vehicle_models

One model name.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Auto-generated integer identifier for the canonical master record. |
| `name` | VARCHAR | Yes | Canonical vehicle model label. The original model variant stays in the input snapshot. |
| `normalized_name` | VARCHAR | Yes | Unique normalized canonical label used for case, spacing and alias resolution. |

- PK (id)
- Unique (normalized_name)
- Unique (name)

#### shop_models

Default shop per mapped model.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `model_id` | INTEGER | Yes | Integer reference. Model used for fallback routing. |
| `shop_id` | INTEGER | Yes | Integer reference. Default shop code. |

- PK (model_id)
- Index (shop_id)
- FK (shop_id) ? shops (id)
- FK (model_id) ? vehicle_models (id)

#### plants

One manufacturing plant.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Auto-generated integer identifier for the canonical master record. |
| `name` | VARCHAR | Yes | Reported plant code or name. |
| `normalized_name` | VARCHAR | Yes | Unique normalized canonical label used for case, spacing and alias resolution. |

- PK (id)
- Unique (normalized_name)
- Unique (name)

#### dealerships

One dealership at a given location.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Internal dealer ID. |
| `name` | VARCHAR | Yes | Reported dealership name. |
| `city` | VARCHAR | Yes | Reported city or location. Empty for an unspecified location. |
| `normalized_name` | VARCHAR | Yes | Normalized dealer name key. Unique together with normalized_city. |
| `normalized_city` | VARCHAR | Yes | Normalized city key used with normalized_name to identify a dealership. |

- PK (id)
- Unique (normalized_name, normalized_city)
- Unique (name, city)

#### agencies

One agency.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Auto-generated integer identifier for the canonical master record. |
| `name` | VARCHAR | Yes | Agency identifier used in task assignments. |
| `normalized_name` | VARCHAR | Yes | Unique normalized canonical label used for case, spacing and alias resolution. |

- PK (id)
- Unique (normalized_name)
- Unique (name)

#### aggregates

One reported component group.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Auto-generated integer identifier for the canonical master record. |
| `name` | VARCHAR | Yes | Aggregate label. Analytics combines known aliases into reporting groups. |
| `normalized_name` | VARCHAR | Yes | Unique normalized canonical label used for case, spacing and alias resolution. |

- PK (id)
- Unique (normalized_name)
- Unique (name)

#### administrative_reasons

One administrative reason and its priority mapping.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Auto-generated integer identifier for the canonical master record. |
| `description` | VARCHAR | Yes | Canonical administrative reason; original tracker text remains in the source record. |
| `normalized_name` | VARCHAR | Yes | Unique normalized canonical label used for case, spacing and alias resolution. |
| `priority` | VARCHAR | No | Queue classification for this reason. |

- PK (id)
- Unique (normalized_name)
- Unique (description)
- CHECK `priority in ('early_failure', 'repetitive', 'safety')`

#### failure_modes

Shared failure-mode vocabulary.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Auto-generated integer identifier for the canonical master record. |
| `name` | VARCHAR | Yes | Failure-mode label used by classifications and shop corrections. |
| `normalized_name` | VARCHAR | Yes | Unique normalized canonical label used for case, spacing and alias resolution. |

- PK (id)
- Unique (normalized_name)
- Unique (name)

### Vehicles and complaints

#### vehicles

One identified vehicle or one provisional record.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Internal vehicle identity. |
| `vin` | VARCHAR | No | Uppercase VIN or null until identified. |
| `model_id` | INTEGER | No | Integer reference. First established vehicle model. |
| `plant_id` | INTEGER | No | Integer reference. Manufacturing plant. |
| `production_year` | INTEGER | No | Four-digit production year, when known. |
| `production_month` | INTEGER | No | Production month from 1 to 12 when the batch includes one. |
| `sale_date` | DATE | No | Parsed date of sale. |

- PK (id)
- Index (plant_id)
- Index (model_id)
- Unique (vin)
- FK (plant_id) ? plants (id)
- FK (model_id) ? vehicle_models (id)
- CHECK `length(vin) = 17 AND vin = upper(vin)`
- CHECK `production_month between 1 and 12 AND production_year is not null OR production_month is null`
- CHECK `production_year between 1000 and 9999`

#### complaints

One complaint occurrence.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Stable complaint number used by the API. |
| `vehicle_id` | INTEGER | Yes | Vehicle involved in this occurrence. |
| `model_exception_id` | INTEGER | No | Integer reference. Reported model exception retained on this occurrence only. |
| `car_line_id` | INTEGER | No | Integer reference. Reported car-line grouping. |
| `aggregate_id` | INTEGER | No | Integer reference. Affected system or component. |
| `reason_id` | INTEGER | No | Integer reference. Administrative reason for escalation. |
| `dealership_id` | INTEGER | No | Dealership involved in handling the complaint. |
| `complaint` | VARCHAR | Yes | Customer's reported symptom or Voice of Customer (VOC). |
| `escalated_on` | DATE | No | Parsed escalation calendar date for period filtering. |
| `mileage_km` | DOUBLE | No | Odometer reading in kilometres at this occurrence. |
| `vehicle_age_days` | INTEGER | No | Whole days since sale as reported for this occurrence. |
| `external_id` | VARCHAR | No | Optional tracker Complaint ID, Case ID or Escalation ID. Manual entries use Manual- plus a request UUID. Conflicts are reviewed. |

- PK (id)
- Index (vehicle_id)
- Index (reason_id)
- Index (model_exception_id)
- Index (external_id)
- Index (escalated_on)
- Index (dealership_id)
- Index (car_line_id)
- Index (aggregate_id)
- FK (vehicle_id) ? vehicles (id)
- FK (reason_id) ? administrative_reasons (id)
- FK (model_exception_id) ? vehicle_models (id)
- FK (dealership_id) ? dealerships (id)
- FK (car_line_id) ? car_lines (id)
- FK (aggregate_id) ? aggregates (id)
- CHECK `length(trim(complaint)) > 0`
- CHECK `mileage_km >= 0`
- CHECK `vehicle_age_days >= 0`

#### complaint_classifications

Current tracker analytics for one complaint. Null means unknown or unavailable.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `complaint_id` | INTEGER | Yes | Complaint being classified. |
| `failure_mode_id` | INTEGER | No | Integer reference. Recorded failure mode. |
| `new_known` | VARCHAR | No | Whether this failure mode was new or known. |
| `asd` | VARCHAR | No | Assembly, supplier, design or a combination. |
| `raybg` | VARCHAR | No | Action stage, red, amber, yellow, blue or green. |
| `software` | VARCHAR | No | Software or non-software category. |
| `mce` | VARCHAR | No | MCE or pre-MCE period. |
| `warranty` | VARCHAR | No | Within or outside warranty. |

- PK (complaint_id)
- Index (failure_mode_id)
- FK (failure_mode_id) ? failure_modes (id)
- FK (complaint_id) ? complaints (id) ON DELETE CASCADE
- CHECK `asd in ('assembly','supplier','design','a/s','a/d','s/d','a/s/d')`
- CHECK `mce in ('pre-mce','mce')`
- CHECK `new_known in ('new','known')`
- CHECK `raybg in ('r','a','y','b','g')`
- CHECK `software in ('software','non-software')`
- CHECK `warranty in ('out','within')`

### Intake and review

#### workbooks

One archived XLSX per distinct file digest.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Internal archive ID. |
| `sha256` | VARCHAR | Yes | SHA-256 digest of the original bytes. |
| `filename` | VARCHAR | Yes | First uploaded filename. |
| `contents` | BLOB | Yes | Original XLSX bytes loaded on demand. |
| `uploaded_at` | DATETIME | Yes | Time of first archival. |

- PK (id)
- Unique (sha256)

#### import_runs

One attempted upload. The same workbook can have multiple runs.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Attempt ID. |
| `workbook_id` | INTEGER | Yes | Archived workbook used for this attempt. |
| `filename` | VARCHAR | Yes | Name supplied during this upload. |
| `parser_version` | VARCHAR | Yes | Version of the matching and parsing rules. |
| `status` | VARCHAR | Yes | Run lifecycle state. |
| `counts` | JSON | No | Historical summary of imported, updated, assigned, unmapped, duplicates, review and skipped counts. |
| `error` | VARCHAR | No | Diagnostic recorded for a failed run. |
| `reused_run_id` | INTEGER | No | Earlier successful run reused for a duplicate upload. |
| `started_at` | DATETIME | Yes | Time the attempt began. |
| `finished_at` | DATETIME | No | Completion or failure time. |

- PK (id)
- Index (workbook_id, parser_version, status)
- FK (workbook_id) ? workbooks (id)
- FK (reused_run_id) ? import_runs (id)
- CHECK `(status = 'duplicate') = (reused_run_id IS NOT NULL)`
- CHECK `status in ('processing','completed','duplicate','failed')`
- CHECK `reused_run_id <> id`

#### source_records

One tracker row in a run or one manual input snapshot.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Internal source and review ID. |
| `run_id` | INTEGER | No | Import attempt. Null for manual entries. |
| `complaint_id` | INTEGER | No | Linked complaint. Null for skipped and unresolved inputs. |
| `sheet` | VARCHAR | No | Excel worksheet name. |
| `row_number` | INTEGER | No | One-based Excel row number. |
| `fields` | JSON | Yes | Original header to displayed string map, or equivalent manual input. |
| `fingerprint` | VARCHAR | Yes | SHA-256 row content fingerprint for current and historical matching. |
| `outcome` | VARCHAR | Yes | Processing result or review state. |
| `current_revision` | BOOLEAN | No | True only for the current accepted source. Historical, duplicate and pending inputs use SQL NULL. |
| `review_note` | VARCHAR | No | Reason a record was flagged or skipped. |

- PK (id)
- Index (outcome, fingerprint)
- Index (fingerprint)
- Unique (run_id, sheet, row_number)
- Unique (fingerprint, current_revision)
- Unique (complaint_id, current_revision)
- FK (run_id) ? import_runs (id)
- FK (complaint_id) ? complaints (id)
- CHECK `(outcome = 'manual' AND run_id IS NULL AND row_number IS NULL AND sheet IS NULL) OR (outcome <> 'manual' AND run_id IS NOT NULL AND row_number IS NOT NULL AND row_number > 0 AND sheet IS NOT NULL)`
- CHECK `(outcome in ('review','skipped')) = (complaint_id IS NULL)`
- CHECK `outcome in ('imported','updated','duplicates','review','skipped','resolved','manual')`
- CHECK `current_revision IS NULL OR (current_revision AND complaint_id IS NOT NULL)`

#### review_candidates

One possible match for a source record.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `source_id` | INTEGER | Yes | Input under review. |
| `complaint_id` | INTEGER | Yes | Suggested existing complaint. |

- PK (source_id, complaint_id)
- Index (complaint_id)
- FK (source_id) ? source_records (id) ON DELETE CASCADE
- FK (complaint_id) ? complaints (id)

### Workflow and investigation

#### shop_tasks

One task per assigned complaint.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Stable task ID. |
| `complaint_id` | INTEGER | Yes | Unique assigned complaint. |
| `shop_id` | INTEGER | Yes | Integer reference. Current responsible shop. |
| `status` | VARCHAR | Yes | Current task state. |
| `version` | INTEGER | Yes | Concurrency token for status and accepted complaint changes. |
| `created_at` | DATETIME | Yes | Time of first assignment. |
| `updated_at` | DATETIME | Yes | Time of latest status or complaint refresh. |

- PK (id)
- Index (shop_id, status)
- Unique (complaint_id)
- FK (shop_id) ? shops (id)
- FK (complaint_id) ? complaints (id)
- CHECK `status in ('open','in_progress','completed')`
- CHECK `version > 0`

#### task_events

One task creation or transition.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `id` | INTEGER | Yes | Event number used for history ordering. |
| `task_id` | INTEGER | Yes | Task that changed. |
| `from_shop_id` | INTEGER | No | Integer reference. Shop before this event. Null at creation. |
| `to_shop_id` | INTEGER | Yes | Integer reference. Shop after this event. |
| `previous_status` | VARCHAR | No | Status before this event. Null at creation. |
| `status` | VARCHAR | Yes | Status after this event. |
| `created_at` | DATETIME | Yes | When this transition was recorded. |

- PK (id)
- Index (to_shop_id)
- Index (from_shop_id)
- Index (task_id, id)
- FK (to_shop_id) ? shops (id)
- FK (task_id) ? shop_tasks (id)
- FK (from_shop_id) ? shops (id)
- CHECK `previous_status in ('open','in_progress','completed')`
- CHECK `status in ('open','in_progress','completed')`

#### task_agencies

One association per task and agency.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `task_id` | INTEGER | Yes | Assigned task. |
| `agency_id` | INTEGER | Yes | Integer reference. Participating agency. |

- PK (task_id, agency_id)
- Index (agency_id)
- FK (task_id) ? shop_tasks (id) ON DELETE CASCADE
- FK (agency_id) ? agencies (id)

#### investigations

One set of observations per complaint and origin.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `complaint_id` | INTEGER | Yes | Complaint under investigation. |
| `origin` | VARCHAR | Yes | Tracker baseline or shop-authored corrections. |
| `background` | VARCHAR | No | Complaint background. |
| `dealer_observations` | VARCHAR | No | Dealer observations, including split action text. |
| `dealer_action` | VARCHAR | No | Dealer corrective action. |
| `operation_feedback` | VARCHAR | No | Feedback from the operation call. |
| `vehicle_action` | VARCHAR | No | Action taken on the vehicle. |
| `plant_action` | VARCHAR | No | Plant action taken. |
| `planned_action` | VARCHAR | No | Planned follow-up action. |
| `failure_mode_id` | INTEGER | No | Integer reference. Shop correction to the reported failure mode. |
| `failure_mode_cleared` | BOOLEAN | Yes | True when shop work explicitly cleared the effective failure mode. The failure_mode_id must then be NULL. |
| `root_cause` | VARCHAR | No | Identified root cause. |
| `ica` | VARCHAR | No | Interim corrective action. |
| `pca` | VARCHAR | No | Permanent corrective action. |
| `remarks` | VARCHAR | No | Other findings or remarks. |
| `ica_date` | DATE | No | Interim action date. |
| `pca_date` | DATE | No | Permanent action date. |
| `plant_response` | DATE | No | Plant or RRT response date. |
| `vehicle_reported` | DATE | No | Date the vehicle was reported. |
| `delivered` | DATE | No | Car delivery date. |
| `closed` | DATE | No | RRT closure date. |

- PK (complaint_id, origin)
- Index (failure_mode_id)
- FK (failure_mode_id) ? failure_modes (id)
- FK (complaint_id) ? complaints (id) ON DELETE CASCADE
- CHECK `origin in ('tracker','shop')`
- CHECK `NOT failure_mode_cleared OR failure_mode_id IS NULL`
- CHECK `failure_mode_cleared IN (0, 1)`

#### shop_work

One immutable submission in a task's investigation history.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `complaint_id` | INTEGER | Yes | Task owner, also the complaint scope for the work number. |
| `id` | INTEGER | Yes | Work number local to this complaint. |
| `request_id` | VARCHAR | Yes | Client UUID for retry deduplication. |
| `shop_id` | INTEGER | Yes | Integer reference. Responsible shop at submission time. |
| `author` | VARCHAR | Yes | Submitted technician or author label. |
| `changes` | JSON | Yes | Audit object containing only the changed fields and their new values. |
| `previous_values` | JSON | Yes | Audit object of effective values before the changes. |
| `created_at` | DATETIME | Yes | Time of submission. |

- PK (complaint_id, id)
- Index (shop_id)
- Unique (request_id)
- FK (shop_id) ? shops (id)
- FK (complaint_id) ? shop_tasks (complaint_id)

### Reports and evidence

#### one_pagers

One editable report draft per complaint.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `complaint_id` | INTEGER | Yes | Report owner. |
| `overrides` | JSON | Yes | Sparse report field overrides. Missing keys inherit current defaults. |
| `version` | INTEGER | Yes | Optimistic draft and shop-work revision number. |
| `updated_at` | DATETIME | Yes | Last edit to the draft or work selection. |

- PK (complaint_id)
- FK (complaint_id) ? complaints (id)
- CHECK `version > 0`

#### vehicle_marks

One saved defect location per complaint.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `complaint_id` | INTEGER | Yes | Complaint bearing the mark. |
| `vehicle_model` | VARCHAR | No | Rendering asset identifier for the selected vehicle. |
| `defect_position` | JSON | No | 2D image coordinates or 3D surface and camera data. |
| `marked_image_data` | BLOB | No | Rendered PNG preview, loaded on demand. |
| `version` | INTEGER | Yes | SQLAlchemy version counter used to reject stale edits. |

- PK (complaint_id)
- FK (complaint_id) ? complaints (id) ON DELETE CASCADE
- CHECK `version > 0`

#### photos

One photograph attached to a complaint.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `complaint_id` | INTEGER | Yes | Complaint that owns the photo. |
| `id` | INTEGER | Yes | Photo number local to this complaint. |
| `category` | VARCHAR | Yes | Complaint photo or plant-action evidence. |
| `filename` | VARCHAR | Yes | Original basename supplied by the uploader. |
| `width` | INTEGER | Yes | Processed width in pixels. |
| `height` | INTEGER | Yes | Processed height in pixels. |
| `image` | BLOB | Yes | Processed JPEG bytes, loaded on demand. |
| `work_id` | INTEGER | No | Work submission that uploaded this image. Null for direct report uploads. |
| `caption` | VARCHAR | Yes | Caption, initially blank. |
| `stage` | VARCHAR | Yes | Before, after or other. Defaults to other. |
| `included` | BOOLEAN | Yes | Current report visibility. Defaults to true. |

- PK (complaint_id, id)
- FK (complaint_id) ? complaints (id)
- FK (complaint_id, work_id) ? shop_work (complaint_id, id)
- CHECK `category in ('complaint','plant_action')`
- CHECK `stage in ('before','after','other')`
- CHECK `work_id IS NULL OR category = 'plant_action'`
- CHECK `width > 0 AND height > 0`
- CHECK `included IN (0, 1)`

#### photo_selections

One photo selected when a particular work revision was submitted.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `complaint_id` | INTEGER | Yes | Shared complaint scope of the work and photograph. |
| `work_id` | INTEGER | Yes | Submission recording the selection. |
| `photo_id` | INTEGER | Yes | Selected photo at submission time. |

- PK (complaint_id, work_id, photo_id)
- FK (complaint_id, work_id) ? shop_work (complaint_id, id)
- FK (complaint_id, photo_id) ? photos (complaint_id, id)

### Schema metadata

#### alembic_version

Alembic's migration tracking table.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `version_num` | VARCHAR(32) | Yes | Applied revision identifier. |

- PK (version_num)

### Isolated cache in data/qualtrack_vectors.db

#### complaint_embeddings

Rebuildable semantic search vectors. The application manages correspondence across database files.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `complaint_id` | INTEGER | Yes | Complaint number from the operational database. |
| `signature` | TEXT | Yes | Digest of model identity and search text. |
| `embedding` | BLOB | Yes | Normalized little-endian float32 vector bytes. |

- PK (complaint_id)

#### complaint_issue_categories

Rebuildable model-assisted symptom classification.

| Column | SQLite type | Required | Purpose |
| --- | --- | --- | --- |
| `signature` | TEXT | No | Digest of taxonomy version, aggregate and VOC. SQLite permits null in this text primary key, while the application supplies a digest. |
| `label` | TEXT | Yes | Cached symptom label validated against the current taxonomy. |

- PK (signature)

## Input snapshots

The following groups describe the important recognized headers. Other original headings are retained automatically. Header recognition normalizes capitalization, spaces and punctuation.

| Header or alias group | Meaning and use |
| --- | --- |
| Sr. no | Workbook serial number. Excluded from fingerprint calculations. |
| Car line | Vehicle family or routing group. |
| Model | Model or full vehicle variant as supplied in the tracker. |
| Administrative Reason, Administrative Reasons - Categories | Escalation reason used to derive priority. |
| VOC, Voice of Customer, Complaint Description, Escalation Summary-VOC-Complaint Description | Customer-reported symptom or issue. |
| Aggregate | Vehicle component or system grouping. |
| Escalation date | Original escalation date. Parsed into escalated_on where valid. |
| VIN, VIN No., VIN Number | Vehicle identification number. |
| Complaint ID, Case ID, Escalation ID | External tracker complaint identifier. |
| KMS, KM, Mileage KM | Odometer reading in kilometres. |
| Days, No of days from sale | Vehicle age in days when the issue occurred. |
| VOC Failure Mode, Failure Mode, Failure Mode Description, FM | Recorded failure-mode label. Used in failure-mode and recurrence analysis. |
| New Failure Mode or Known, New Known, Failure Mode Type | New or known failure-mode classification. |
| ASD, ASD Classification, Assembly Supplier Design | Assembly, supplier, design or combined classification. |
| RAYBG, RAYBG Status, Action Implementation Status | Action progress in the red, amber, yellow, blue or green classifications. |
| Software Non Software, Software Classification, Software Status | Software or non-software classification. |
| MCE Pre MCE, MCE Status, MCE Classification, MCE | Recorded MCE or pre-MCE classification. |
| Out of Warranty Cases, Out of Warranty, Warranty Status | Whether the vehicle was within or outside warranty. |
| Prod Batch, Prod Year | Production batch and year. |
| Plant | Production plant. |
| DOS | Date of sale. |
| Dealership, Dealership Location | Dealer and location. |
| Dealer Observations, Dealer Observation | Dealer's observations of the issue. |
| Action taken on Veh, Action taken on vehicle, Action taken | Recorded action taken on the vehicle. |
| Plant Action, Plant Actions | Plant corrective action. |
| Root Cause | Recorded cause of the issue. |
| ICA, ICA Date | Interim corrective action and its date. |
| PCA, PCA Date | Permanent corrective action and its date. |
| Plant RRT Response Date | Plant/RRT response date. |
| Vehicle Reported Date | Date the vehicle was reported. |
| Car Delivery Date | Date the vehicle was delivered. |
| RRT Closure Date | Recorded RRT closure date. |

The importer excludes QualTrack export metadata from source fields and fingerprints. The fingerprint also excludes Sr. no and blank values. Dates, mileages and vehicle ages are parsed into typed operational columns where valid, while the original strings are preserved for traceability.

Source — [parser.py](backend/app/features/qualtrack/intake/parser.py), [workbooks.py](backend/app/features/qualtrack/intake/workbooks.py), [advanced_insights.py](backend/app/features/qualtrack/advanced_insights.py), [vehicle_history.py](backend/app/features/qualtrack/vehicle_history.py), [layout.py](backend/app/features/qualtrack/one_pager/layout.py).

## Report override keys

| Report group | Key | Meaning |
| --- | --- | --- |
| Customer details | model | Model or variant. |
| Customer details | customer_name | Customer name. |
| Customer details | vin | Chassis number or VIN. |
| Customer details | production_batch | Production batch/year. |
| Customer details | plant | Production plant. |
| Customer details | sale_date | Date of sale. |
| Customer details | mileage | Odometer reading in kilometres. |
| Customer details | dealer | Dealership. |
| Customer details | dealer_city | Dealership city. |
| Customer details | escalation_date | Tracker escalation date. |
| Customer details | complaint_date | Customer complaint date. |
| Customer details | plant_report_date | Plant report date. |
| Customer details | escalated_to | Escalation recipient. |
| VOC | voc | Voice of Customer. |
| VOC | reason | Administrative Reason. |
| VOC | background | Complaint background. |
| Actions | dealer_observations | Dealer observations. |
| Actions | vehicle_action | Action taken on the vehicle. |
| Actions | plant_action | Plant actions. |
| Actions | planned_action | Planned actions. |
| Actions | root_cause | Root cause. |
| Actions | ica | Interim corrective action. |
| Actions | pca | Permanent corrective action. |
| Plant history | vin_generated | VIN generation date. |
| Plant history | dropping_date | Dropping date. |
| Plant history | rollout_date | Vehicle roll-out date. |
| Plant history | iok_date | IOK date. |
| Remarks | abp_bbp | ABP/BBP report value. |
| Remarks | failure_mode | Failure mode. |
| Remarks | fy26_complaints | Complaints reported in FY26. |
| Remarks | faf | FAF report value. |
| Remarks | vehicle_status | Vehicle status in the report. |
| Remarks | remarks | Other remarks. |

Report fields are stored as strings. The API normally limits descriptive short fields to 350 characters and long narrative fields to 12,000 characters.

The shop-work subset includes background, dealer_observations, failure_mode, root_cause, vehicle_action, plant_action, ica, pca, planned_action and remarks.

## Vehicle mark geometry

A 2D mark has three keys.

| Key | Meaning |
| --- | --- |
| side | Vehicle view, either left, right, front or back. |
| x | Horizontal image coordinate normalized from 0 to 1. |
| y | Vertical image coordinate normalized from 0 to 1. |

A 3D surface mark has the following keys.

| Key | Meaning |
| --- | --- |
| kind | Literal value 3d. |
| version | Selected 3D model asset version, up to 32 characters. |
| point | Three-number vector locating the marked surface point. |
| normal | Three-number surface normal vector. |
| camera.position | Three-number vector locating the camera. |
| camera.target | Three-number vector locating the camera look-at target. |
| door | Optional door identifier, Door_FL, Door_FR, Door_RL or Door_RR. |
| door_positions | Optional object mapping those door identifiers to opening ratios from 0 to 1. |

Each coordinate in the 3D vectors is validated within -1000 to 1000. The rendered PNG preview is saved separately as marked_image_data.

## Implementation

See the [master tables](backend/app/database/models.py), [operational tables](backend/app/features/qualtrack/models.py), [initial revision](backend/migrations/versions/0001_normalized_qualtrack_operational_schema.py), [master migration](backend/migrations/versions/0002_integer_master_keys_and_canonical_names.py), [master resolver](backend/app/database/master_data.py), [input mapping](backend/app/features/qualtrack/intake/records.py), [matching rules](backend/app/features/qualtrack/intake/workbooks.py) and [report fields](backend/app/features/qualtrack/one_pager/layout.py).

Chat attachments use session-owned documents, elements, assets, extracted tables and chunks in `attachments.db`. Their embeddings live in `attachment_vectors.db`. The session store handles their lifecycle independently. [Attachment storage](backend/app/features/qualtrack/chat/attachment_store.py)

## How information moves through the database

### Excel intake and review

1. Archive the source file in workbooks, reusing its SHA-256 identity if the bytes match an existing file.
2. Record an import attempt in import_runs. If an earlier completed attempt used the same workbook and parser version, record a duplicate attempt referencing that run.
3. Parse tracker columns into typed attributes and retain the original header/value map in source_records.
4. Match the row fingerprint against linked historical source records. Where appropriate, match the external complaint ID or propose VIN-related matches for review.
5. Insert or update the complaint, vehicle identity, master references, classification and tracker investigation. Link the accepted source record as the current revision. Historical records retain their original fingerprints.
6. Assign the complaint to a shop when routing rules identify a destination. Create a task and its first event.
7. Commit the business updates together. A failed run retains the archived workbook and diagnostic.

Pending review candidates are stored in review_candidates. A review decision can accept a revision of an existing complaint or create a separate complaint. A conflicting VIN/model observation can be retained through model_exception after review.

Manual intake creates a complaint and current source snapshot without an import run. Its request UUID contributes to the external complaint identifier.

### Shop work, reports and chatbot

- shop_tasks stores the current queue state. task_events records the creation and transition history. Queue descriptions and priority are obtained through complaint relationships.
- investigations stores tracker observations and shop corrections. A populated shop correction takes precedence over the imported baseline, including an explicitly cleared string. shop_work preserves the prior and new values of submitted changes.
- one_pagers stores report-specific overrides. The report combines vehicle and complaint facts, effective investigation fields and those overrides.
- photos stores JPEG evidence. photo_selections preserves the photo choices at each work submission. vehicle_marks stores 2D or 3D geometry and the associated rendered PNG.
- Dashboards use typed complaint dates, mileage and classification columns. Production month and year come from the vehicle.
- Chat searches current complaint facts and effective investigation actions. The embedding generator maintains a separate cache keyed by complaint identity and content signature.

## Normalization and functional dependencies

The operational schema follows 3NF-oriented entity boundaries. These are representative dependencies used in its design.

| Determinant | Dependent attributes |
| --- | --- |
| shops.id (or unique code) | Shop display name |
| administrative_reasons.id | Derived priority |
| vehicle_models.id | Default routing shop through shop_models |
| vehicles.id (or a known unique VIN) | Established model, plant, production period, sale date |
| complaints.id | Associated vehicle, occurrence-level VOC, mileage, age, reason, aggregate and dealership |
| complaint_classifications.complaint_id | Recorded tracker classification values |
| shop_tasks.complaint_id | Task identity and current workflow state |
| investigations.(complaint_id, origin) | Investigation observations or shop corrections |
| photos.(complaint_id, id) | Photo content, metadata and work association |
| source_records.(run_id, sheet, row_number) for Excel input | Individual imported source snapshot |

Vehicle identity and routing defaults are independent of complaint occurrence and actual shop assignment. The source snapshot preserves original input, including unrecognized columns and historical values. Task events and shop-work audit objects preserve historical facts. Workflow status is also maintained as the current task state in the same transaction. JSON fields used for raw snapshots, audit records, report overrides and geometry have document or historical semantics.

One complaint may share a vehicle with several other complaints. One VIN per identified vehicle is enforced by a unique constraint. Each missing VIN uses a provisional vehicle, so unrelated complaints with missing VINs remain individually identifiable. Integer IDs now serve as master foreign keys, with canonical labels and normalized natural keys enforced independently.

## Temporary chatbot attachment databases

The following fixed schemas are defined in attachment_store.py and created when attachments are used. They are independent of the persistent complaint database.

### attachments.db

| Table | Column and SQLite type | Meaning |
| --- | --- | --- |
| documents | id (TEXT, PK) | Document UUID. |
| documents | session (TEXT) | Session that owns the document. |
| documents | filename (TEXT) | Uploaded filename. |
| documents | sha256 (TEXT) | File digest. Unique together with session. |
| documents | original (TEXT) | Original file basename in the document asset directory. |
| documents | metadata (TEXT) | JSON object of extracted document metadata. |
| documents | warnings (TEXT) | JSON array of extraction warnings. |
| document_elements | id (INTEGER, PK) | Extracted element identifier. |
| document_elements | document_id (TEXT, FK) | Parent document. |
| document_elements | kind (TEXT) | Extracted element category. |
| document_elements | source (TEXT) | Origin location within the document. |
| document_elements | text (TEXT) | Extracted text. |
| document_elements | metadata (TEXT) | JSON metadata for the element, including structured data where available. |
| document_assets | id (INTEGER, PK) | Extracted asset identifier. |
| document_assets | document_id (TEXT, FK) | Parent document. |
| document_assets | source (TEXT) | Origin location. |
| document_assets | original (TEXT) | Extracted binary asset basename. |
| document_assets | preview (TEXT) | JPEG preview basename or empty string. |
| document_tables | name (TEXT, PK) | Generated SQLite table name. |
| document_tables | document_id (TEXT, FK) | Parent document. |
| document_tables | source (TEXT) | Table origin. |
| document_tables | header_row (INTEGER) | Header position. |
| document_tables | last_row (INTEGER) | Last extracted source row. |
| document_tables | columns (TEXT) | JSON array describing generated column names, original labels, inferred SQL types, populated counts and distinct counts. |
| document_chunks | id (INTEGER, PK, AUTOINCREMENT) | Text chunk identifier. |
| document_chunks | document_id (TEXT, FK) | Parent document. |
| document_chunks | source (TEXT) | Chunk location. |
| document_chunks | text (TEXT) | Searchable chunk content. |

Non-key columns in these fixed tables are declared NOT NULL. Child document IDs reference documents.id with ON DELETE CASCADE and have indexes. The text primary keys are supplied by the application. The documents table has a unique constraint on (session, sha256).

Each extracted table can also create a dynamic table named doc_<document UUID without hyphens>_<table number>. Its source_row INTEGER PRIMARY KEY preserves original row order. Columns c1, c2 and so on have the inferred INTEGER, REAL or TEXT type and permit NULL. The document_tables.columns metadata maps these generated names to the original headings.

### attachment_vectors.db

| Table | Column and SQLite type | Meaning |
| --- | --- | --- |
| embeddings | chunk_id (INTEGER, PK) | Corresponding document_chunks.id in the attachment database. |
| embeddings | model (TEXT, NOT NULL) | Embedding model identifier. |
| embeddings | embedding (BLOB, NOT NULL) | Stored numerical vector bytes. |

The application deletes related embedding records and dynamically created extraction tables when cleaning up sessions or deleting attachments. The original documents and extracted binary files are located in data/attachments/<document UUID without hyphens>/. There is a limit of eight attachments per session.

Source [attachment_store.py](backend/app/features/qualtrack/chat/attachment_store.py).

## Example read-only SQL queries

The following examples can be run against data/qualtrack.db using SQLite.

### Complaint register with current shop and vehicle

```sql
SELECT c.id, v.vin, m.name AS model,
       c.complaint, c.escalated_on, c.mileage_km,
       r.priority, s.name AS shop, t.status
FROM complaints AS c
JOIN vehicles AS v ON v.id = c.vehicle_id
LEFT JOIN vehicle_models AS m ON m.id = COALESCE(c.model_exception_id, v.model_id)
LEFT JOIN administrative_reasons AS r ON r.id = c.reason_id
LEFT JOIN shop_tasks AS t ON t.complaint_id = c.id
LEFT JOIN shops AS s ON s.id = t.shop_id
ORDER BY c.id DESC;
```

### Repeated complaints by vehicle

```sql
SELECT v.vin, COUNT(*) AS complaint_count
FROM vehicles AS v
JOIN complaints AS c ON c.vehicle_id = v.id
WHERE v.vin IS NOT NULL
GROUP BY v.id, v.vin
HAVING COUNT(*) > 1
ORDER BY complaint_count DESC;
```

### Effective root cause and corrective actions

```sql
SELECT c.id,
       COALESCE(s.root_cause, i.root_cause) AS root_cause,
       COALESCE(s.ica, i.ica) AS ica,
       COALESCE(s.pca, i.pca) AS pca
FROM complaints AS c
LEFT JOIN investigations AS i
  ON i.complaint_id = c.id AND i.origin = 'tracker'
LEFT JOIN investigations AS s
  ON s.complaint_id = c.id AND s.origin = 'shop';
```

### Import provenance for the accepted source

```sql
SELECT c.id, r.filename, s.sheet, s.row_number, s.outcome
FROM complaints AS c
JOIN source_records AS s
  ON s.complaint_id = c.id AND s.current_revision = 1
LEFT JOIN import_runs AS r ON r.id = s.run_id
ORDER BY c.id;
```

### Pending source rows with candidate counts

```sql
SELECT s.id, s.review_note, COUNT(r.complaint_id) AS candidates
FROM source_records AS s
LEFT JOIN review_candidates AS r ON r.source_id = s.id
WHERE s.outcome = 'review'
GROUP BY s.id, s.review_note;
```

## Verification

- qualtrack.db integrity check returned ok. Foreign key violations: 0.
- qualtrack_vectors.db integrity check returned ok. Foreign key violations: 0.
- Verified every column name, declared type and nullability against SQLite for all 29 current tables (162 columns).

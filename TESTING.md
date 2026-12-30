# Qualtrack verification

Run the complete repeatable test suite from the project root on Windows.

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements-test.txt
npm.cmd --prefix frontend ci
.\test_qualtrack.bat
```

The browser tests use installed Microsoft Edge by default. Set `QUALTRACK_TEST_BROWSER=chrome` to use installed Chrome, or install a Playwright browser and select `chromium`. The tests require local loopback socket access. They start their own server on an available port and do not need the normal Qualtrack launcher.

Each run writes a timestamped folder under `test-results/` with `summary.md`, `summary.json`, stage logs, backend line and branch coverage, frontend unit-test coverage, browser bundle execution ranges, browser traces, screenshots on failure, example downloads and load metrics. Browser coverage records V8 function and block execution counts in the built JavaScript bundles. The command returns a nonzero exit code when a required stage fails or is skipped.

The normal suite uses synthetic input and a temporary SQLite database. When the operational database exists, the existing standalone regression test receives an SQLite backup opened from the original database in read-only mode. Other tests use their own databases. All model caches and uploads are routed to temporary directories, and the browser suite uses synthetic records. Build output is also temporary.

## Run modes

| Command | Scope |
| --- | --- |
| `test_qualtrack.bat` | Backend, frontend, coverage, production build, browser workflows and load check |
| `test_qualtrack.bat --quick` | Backend, frontend, coverage and production build |
| `test_qualtrack.bat --no-snapshot` | Full suite using only synthetic and empty test databases |
| `test_qualtrack.bat --live-ai` | Full suite plus real Qwen, BGE-M3 embeddings, PaddleOCR and vision runtime smoke tests |

Use `--live-ai` when the local GPU is available. Start llama.cpp independently using the command in [README.md](README.md). The live tests use `QA_LLM_BASE_URL` (default `http://127.0.0.1:8082/v1`). Close any other model session first if it needs the same GPU. The normal tests use deterministic substitutes at the model boundary. The live tests use the installed model files and configuration, and assert answers against known synthetic fixtures.

## Test coverage

| Area | Automated checks |
| --- | --- |
| Complaint intake | Valid and invalid Excel files, manual issues, duplicate workbooks, revisions, ambiguous matches, source workbook downloads and pagination |
| Shops and investigations | Six shop assignments, status history, concurrent edits, version conflicts, photo limits, save retries and evidence selection |
| Reports | Complaint register, editable one-pagers in Excel and PowerPoint, saved field/evidence persistence, frontend chat exports |
| Database | Fresh initialization, migration idempotence, snapshot regression test, foreign keys and integrity |
| Insights | Counts, shop and date filters, monthly/fiscal comparisons, advanced analysis, drill-down totals |
| Inspection | Vehicle catalog, all advertised image and GLB downloads, persisted defect position |
| Chat and documents | Scope, count calculations, session heartbeat and termination, attachment deduplication and ownership, CSV/XLSX/DOCX/PPTX/PDF extraction |
| Browser | Employee intake-to-report workflow, filters, shop work, saved status and history, Insights drill-down, scoped chat, 3D vehicle rendering, photo-view defect marking, desktop and narrow-screen navigation |
| Load | 600+ complaints; 60 concurrent read requests across four API routes; reported throughput and latency |

## Manual acceptance checks

Use the following checks when preparing a release. Automated tests provide a repeatable regression baseline, and these checks cover visual quality, domain relevance and long-running behavior.

- Inspect each vehicle's 3D view from several angles, place and move a defect marker, then reopen the record.
- Review representative one-pager exports in Excel and PowerPoint, including long field values, all four photo slots, print layout and slide readability.
- Check the dashboard's charts, legends, keyboard navigation, zoom and filter drill-downs with production-sized representative data.
- Review live AI answers on a validated set of real questions, including ambiguous terms, follow-up requests, conflicting scopes and document/image questions. Compare counts and cited records with the database.
- Exercise the application for an extended period and observe model memory, repeated startup/shutdown, response times and recovery after a model or network failure.
- Test the actual deployment machine and intended user browsers, screen sizes, permissions, LAN/TLS configuration and operational backup/restore procedures.

The load check reports observations from the current machine. Establish release performance targets from the expected number of simultaneous users and dataset sizes before treating latency as a release gate.

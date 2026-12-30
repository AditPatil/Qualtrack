# Qualtrack modularization plan

## 1. Objective

Run Qualtrack as three independently started, observable components on Windows. Each component has its own launcher, configuration, console, log file, port and documented responsibilities. A developer can restart any one component and identify where a request or failure occurred.

## 2. Current architecture

| Component | Current location and entry point | Current behavior |
| --- | --- | --- |
| Frontend | `frontend/`, `npm run dev`, `vite.config.js` | React/Vite on port 5174. Proxies `/api` and `/ws` to port 8001. |
| Backend | `backend/`, `main.py`, `app/main.py` | FastAPI/Uvicorn on port 8001. Owns application data, migrations, business logic, chat sessions, document processing and Python AI workers. |
| llama.cpp | `runtime/llama-server/llama-server.exe` | Launched by `backend/app/runtime/model_runtime.py` on dynamically selected ports. The backend supervises, switches and terminates inference processes. |
| Model weights | `models/Llama/`, `models/bge-m3/`, `models/paddleocr/` | GGUF language and vision models, CPU embeddings and CPU OCR. |
| Persistent data | `data/` | SQLite operational database, vector index and attachment storage. |

`start_qualtrack.bat` currently starts the backend and frontend. Opening Ask QualTrack or using attachment vision can trigger the backend to start llama-server. The dynamically generated port and shared process lifetime make the inference server harder to inspect independently.

## 3. Target architecture

```text
Browser
  |
  v
Frontend (React/Vite)                :5174
  | HTTP /api, WebSocket /ws
  v
Backend (FastAPI/Uvicorn)            :8001
  |-- SQLite, attachments, vehicle assets
  |-- BGE-M3 embeddings and PaddleOCR workers
  |
  | HTTP /v1/chat/completions, /v1/models
  v
llama.cpp (llama-server.exe)          :8082
  |-- qualtrack-qwen (text model)
  |-- vlm2 / configured vision aliases
  v
GGUF weights and vision projector
```

Keep the existing folders and public application ports. Assign port 8082 as the proposed fixed local inference endpoint. Use the installed llama.cpp router/preset mode if validation confirms that it can switch the text and vision models safely with a single GPU-resident model. Confirm the supported flags and routes against the installed executable before changing the backend.

| Component | Owns | Depends on |
| --- | --- | --- |
| Frontend | React pages, UI state, presentation and API client | Backend HTTP API |
| Backend | API, database, migrations, complaint workflows, exports, chat sessions, retrieval, OCR, local Python workers and inference requests | SQLite, local assets and llama.cpp for generation |
| llama.cpp | Model loading, inference, GPU memory used by GGUF models and model routing | GGUF files, compatible projector and local runtime DLLs |

The backend should serve database-backed features while llama.cpp is offline. The frontend should show a clear connection error when the backend is offline. llama.cpp should remain running across backend or frontend restarts, and its standalone API should work with both components stopped.

## 4. Proposed repository layout

```text
Qualtrack/
  frontend/                       React application
    src/
    package.json
    vite.config.js
  backend/                        FastAPI application
    main.py
    app/
    migrations/
    tests/
    requirements.txt              Proposed move of root dependencies
  runtime/
    llama-server/                 Installed executable and DLLs
  models/
    Llama/                        GGUF weights and local projector
    bge-m3/                       Backend embeddings
    paddleocr/                    Backend OCR
  config/
    services.example.cmd          Tracked port and path defaults
    services.local.cmd            Ignored machine-specific overrides
    llama-models.example.ini      Tracked text/vision model preset template
  data/                           Existing persistent application data
  logs/
    frontend/                     Timestamped Vite logs
    backend/                      Timestamped API and worker logs
    llama/                        Timestamped inference logs
  start_frontend.bat
  start_backend.bat
  start_llama.bat
  status_qualtrack.bat
  start_qualtrack.bat              Optional convenience launcher
  test_qualtrack.bat
  README.md
  QUALTRACK_MODULARIZATION_PLAN.md
```

All additions in this diagram are proposed. Keep `venv/`, `car_model/`, `inspection_images/` and existing data paths in place during the service split. Moving Python requirements into `backend/` is a later cleanup, with existing install/test references updated at the same time.

Runtime binaries, model weights, data, logs and machine-specific settings stay outside Git. Track configuration templates, launchers, documentation and application code. The existing ignored `runtime/` folder requires tracked launchers/preset templates to live outside it.

## 5. Startup and configuration

Each launcher resolves the project root from its own location, loads shared defaults and local overrides, validates its required files and starts its own process in the foreground. Give each console a component-specific title and print the selected port, PID (once available), effective paths and log location. A port conflict should produce a useful message identifying the listening process, with no automatic port changes or process termination.

| Launcher | Command or responsibility | Address |
| --- | --- | --- |
| `start_llama.bat` | Run `llama-server.exe` with the validated multi-model preset and one loaded model at a time | `http://127.0.0.1:8082` |
| `start_backend.bat` | Run `venv\Scripts\python.exe -m uvicorn main:app` from `backend/` | `http://127.0.0.1:8001` for local use |
| `start_frontend.bat` | Run `npm run dev` from `frontend/` | `http://127.0.0.1:5174` |
| `status_qualtrack.bat` | Report independent process/endpoint status, ports, PIDs and log locations | All three |

Normal manual workflow:

```bat
start_llama.bat
start_backend.bat
start_frontend.bat
```

Run these commands in three separate terminals. Stop each process with Ctrl+C in its respective terminal. The backend and frontend can also be started with llama.cpp offline. Retain `start_qualtrack.bat` as a wrapper that calls the three independent launchers, with readiness checks and no duplicated configuration.

Proposed shared defaults:

| Setting | Default |
| --- | --- |
| `QA_FRONTEND_PORT` | `5174` |
| `QA_BACKEND_PORT` | `8001` |
| `QA_LLAMA_PORT` | `8082` |
| `QA_LLAMA_BASE_URL` | `http://127.0.0.1:8082/v1`, derived from the configured llama port for local use |
| `QA_QUALTRACK_MODEL_ALIAS` | `qualtrack-qwen` |
| `QA_LLM_MODEL` | `vlm2` |
| `LLM_DIR` | Project-relative `runtime/llama-server` |
| `MODEL_PRESET` | Generated local preset from tracked template and validated model paths |
| `QA_DATA_DIR` | Existing `data/` |
| `QA_MODELS_DIR` | Existing `models/` |

Unify the existing `QA_LLM_BASE_URL`, `QA_VISION_EXTERNAL_LLM` and model path settings during migration. Preserve user-configured data, embedding, model and TLS settings. Support the existing LAN configuration explicitly if enabled, with llama.cpp bound to loopback. Propagate port overrides into Vite's HTTP and WebSocket proxy targets.

## 6. Implementation phases

### Phase 0 — Record the working baseline

- Record the current Git revision and working-tree changes. The repository already contains substantial uncommitted work, including database migrations and application features.
- Back up the operational database using SQLite-safe backup procedures, and record model filenames, file hashes, runtime build/version, current command lines and model parameters.
- Record current basic and live-AI test results, including any pre-existing failures. Use isolated test data.

### Phase 1 — Independent inference server

- Add the standalone llama launcher and tracked preset template outside ignored runtime/model folders.
- Preserve existing text model parameters and alias `qualtrack-qwen` from `backend/app/runtime/model_runtime.py`.
- Resolve the vision configuration explicitly. The current `models/Llama/vision.ini` maps `vlm2` to the text Qwen3.5-9B GGUF and has its multimodal projector commented out. A Qwen3-VL 2B GGUF and matching projector are present locally. Validate an actual image inference using that pairing before accepting the new preset.
- Validate the installed executable's router, health and model-list behavior with text-to-vision-to-text switching. Verify GPU capacity, model eviction, context limits and concurrency. If the installed build cannot serve both capabilities through one process, resolve compatibility with a supported build or agree on an alternative before proceeding.
- Verify the server directly with HTTP requests while the frontend and backend are stopped.

### Phase 2 — Backend integration

- Update `backend/app/runtime/model_runtime.py` to connect to the configured external inference URL for both chat and vision. Remove its responsibility for spawning and terminating llama-server and allocating its dynamic ports and temporary presets.
- Keep the Python worker lifecycle, session leases, attachment cleanup, inference operation serialization and error handling. Scope process-job cleanup to backend-owned workers.
- Update `backend/app/features/qualtrack/chat/worker.py` and `backend/app/shared/vision/` to use the configured endpoint and aliases. Validate requested models through the server's catalog.
- Keep `backend/app/main.py` liveness independent from model availability. Expose inference connectivity, model readiness and worker status separately, with bounded health timeouts and HTTP 503 for unavailable AI operations. Reconnect when llama.cpp returns.
- Ensure application data, database migrations, complaint APIs and exports work without llama.cpp. Preserve existing public API response contracts where the frontend and tests depend on them.
- Add `start_backend.bat` and remove inference executable prerequisites from its startup path.

### Phase 3 — Frontend separation

- Add `start_frontend.bat`. Make the Vite backend proxy target configurable in `frontend/vite.config.js` and preserve current relative API requests in `frontend/src/features/qualtrack/api.js`.
- Display distinct backend-offline, inference-offline, model-loading and model-ready states in the existing chat UI. Keep unrelated pages usable when inference is offline.
- Confirm frontend restart does not affect backend or inference processes. Confirm backend recovery is visible without restarting Vite.

### Phase 4 — Traceability and operations

- Add separate console and timestamped log files for each service, with bounded retention. Include startup configuration, process ID, port, service version and model aliases where applicable.
- Generate or accept a request ID at the API boundary, return it in the response headers and propagate it into backend worker operations and outbound inference requests. Record operation, model alias, duration, result and error category. If llama.cpp does not expose the request ID in native logs, correlate using backend inference timing and the llama log timestamps.
- Keep raw complaint content, chat prompts, VINs, document bodies, credentials and base64 images out of standard logs. Review llama.cpp verbosity accordingly.
- Provide status checks that distinguish listening process, HTTP health, selected model availability and model loading. Report frontend liveness directly instead of relying on its proxied backend health endpoint.
- Update the optional combined launcher, README, `QUALTRACK_CODE_REFERENCE.md` and `TESTING.md` with startup/shutdown steps, troubleshooting, configuration and log locations.

### Phase 5 — Regression verification and handover

- Update existing runtime and live-AI tests to use the externally started llama endpoint. Add targeted process-independence, failure/recovery and model-switching tests.
- Run `test_qualtrack.bat`, frontend build and the live-AI checks with the independent server and isolated test data.
- Verify the acceptance checks below. Record implementation commits, test outputs, configuration and known limitations in the handover documentation.

## 7. Traceability reference

| What to investigate | First place to look |
| --- | --- |
| Screen layout, UI interaction, browser errors | Browser DevTools, `frontend/src/features/qualtrack/`, `logs/frontend/` |
| Incorrect API response, upload or export | Backend API docs (`:8001/docs`), `backend/app/features/qualtrack/`, `logs/backend/` |
| Database record or migration | `data/qualtrack.db`, `backend/app/database/`, `backend/migrations/` |
| Chat retrieval and contextual data | `backend/app/features/qualtrack/chat/`, backend worker logs, vector index |
| OCR and document/image preparation | `backend/app/shared/vision/`, `backend/app/features/qualtrack/chat/`, backend worker logs |
| Model loading, inference failure, GGUF GPU memory | `runtime/llama-server/`, model preset, `logs/llama/`, inference API on `:8082` |
| Wrong service, path or port | `status_qualtrack.bat`, `config/` and startup logs |

Health checks after migration:

```text
Frontend:  GET http://127.0.0.1:5174/
Backend:   GET http://127.0.0.1:8001/api/health
AI status: GET http://127.0.0.1:8001/api/model-runtime
llama.cpp: GET http://127.0.0.1:8082/health (verify installed build)
Models:    GET http://127.0.0.1:8082/v1/models
```

## 8. Acceptance criteria

| Scenario | Expected result |
| --- | --- |
| Start each launcher separately | Three identifiable services, expected ports, independent consoles and logs. |
| Run llama.cpp alone | Direct text and image requests work through the configured aliases. |
| Run backend with llama.cpp offline | API health, complaint tracking, imports, insights, tasks and exports work. AI requests report inference unavailability. |
| Run frontend with backend offline | UI starts and reports backend connection failure. |
| Stop or restart frontend | Backend and llama PIDs remain unchanged. |
| Stop or restart backend | llama PID remains unchanged and models can be called directly. New backend connections recover. |
| Stop or restart llama.cpp | Backend stays alive, reports AI unavailability and recovers on the next request or status check once ready. |
| Switch between chat and vision | Correct model alias, successful text/image results and bounded GPU memory consumption. |
| Submit simultaneous AI requests | Requests are serialized or queued safely, with no model eviction during an active request. |
| Port collision | A clear component-specific error identifies the conflict. |
| Trace a chat request | Its frontend request ID can be followed into backend/worker logs and correlated with llama inference logs. |
| Run regression suite | Existing application behavior and data integrity checks pass, with any baseline failures explicitly documented. |

## 9. Change and rollback strategy

Implement each phase as a reviewable change, with a verification checkpoint before moving on. Preserve all current working-tree changes. Capture the existing launcher/runtime implementation and configuration so it can be restored if the independent inference mode fails verification. The modularization requires no application database schema change. Preserve the current database and model assets throughout the migration.

Begin implementation with baseline capture and the independent inference launcher. Confirm direct text and vision inference before changing the backend lifecycle.

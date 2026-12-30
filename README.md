# Qualtrack

Independent complaint tracking application. Start the three components in separate PowerShell terminals from the project root.

**llama.cpp**

```powershell
.\runtime\llama-server\llama-server.exe --models-preset "D:\INprog\Qualtrack\models\Llama\vision.ini" --models-max 1 --host 0.0.0.0 --port 8082
```

**Backend**

```powershell
cd backend
$env:QA_LLM_BASE_URL = "http://127.0.0.1:8082/v1"
$env:QA_QUALTRACK_MODEL_ALIAS = "qualtrack-qwen"
$env:QA_LLM_MODEL = "vlm2"
..\venv\Scripts\python.exe -m uvicorn main:app --reload --host 0.0.0.0 --port 8001
```

**Frontend**

```powershell
cd frontend
npm run dev
```

The Vite server listens on all interfaces on port 5174. Open `http://<server-LAN-IP>:5174/` from another device on the local network. Backend API docs are available on port 8001 and llama.cpp on port 8082. On the hosting machine use `localhost`. Allow inbound access to the relevant ports on the trusted local network in Windows Firewall when needed.

The current inference defaults are in `backend/app/core/llm.py` and point to RUDRA at `https://172.23.45.254:4244/v1`. To use the local llama.cpp instance, set the three overrides shown in the backend command above. Vite proxies browser API requests to the backend on the same host. Each server can be stopped independently with Ctrl+C. The complaint-tracking API works even when llama.cpp is offline.

For RUDRA, start the backend with `QA_LLM_BASE_URL`, `QA_QUALTRACK_MODEL_ALIAS` and `QA_LLM_MODEL` set to the remote API URL and `RUDRA`. For temporary testing with synthetic data, set `$env:QA_LLM_TLS_VERIFY = "0"` before starting Uvicorn. This disables certificate verification for LLM requests only. The default is `1` (verification enabled). A trusted corporate CA bundle can be supplied through `REQUESTS_CA_BUNDLE` with a hostname matching the certificate.

The text model is `qualtrack-qwen` and the attachment vision model is `vlm2`, both configured in `models/Llama/vision.ini`. `--models-max 1` limits the router to one loaded model at a time. The backend starts only its Python workers. `start_qualtrack.bat` remains available as a convenience launcher for all three components.

The Python environment and Node dependencies were copied from the verified local installation into independent directories. For a fresh machine create a Python 3.12 virtual environment, install a compatible PyTorch build and requirements.txt, then npm ci in frontend. Provide the local Qwen GGUF, BGE-M3, PaddleOCR weights, attachment vision preset and llama-server. launcher.local.cmd can override the defaults in start_qualtrack.bat.

The operational SQLite database lives in `data/qualtrack.db`. Alembic applies pending migrations on startup. For a new installation, start with an empty data directory and import the Excel trackers. See [the schema reference](DATABASE_SCHEMA.md) for table definitions, source identity and migration commands. Embedding caches and session-owned attachments use separate files.

Qualtrack has its own model runtime and API. Do not run GPU inference in both projects simultaneously unless the GPU capacity is sufficient. The future Qualtron gateway can link to the independent frontend and API.

## Development verification

Run `test_qualtrack.bat` from the project root for the automated backend, frontend, coverage, browser and load checks. Add `--live-ai` to exercise the installed AI models. See [TESTING.md](TESTING.md) for setup, report locations and test modes.

From the backend folder, run ..\\venv\\Scripts\\python.exe -m unittest discover -s tests -v. From frontend, run npm run build. Local models and llama-server are in models/ and runtime/; if the project is relocated, update the model/mmproj paths in models/Llama/vision.ini. Start the independent llama.cpp server before running live AI tests.

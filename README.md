# Qualtrack

Independent complaint tracking application. Run start_qualtrack.bat from this folder. Development frontend: http://localhost:5174/; API: http://localhost:8001/docs.

The Python environment and Node dependencies were copied from the verified local installation into independent directories. For a fresh machine create a Python 3.12 virtual environment, install a compatible PyTorch build and requirements.txt, then npm ci in frontend. Provide the local Qwen GGUF, BGE-M3, PaddleOCR weights, attachment vision preset and llama-server. launcher.local.cmd can override the defaults in start_qualtrack.bat.

Persistent data lives in data/qualtrack.db. The extracted database contains Qualtrack records and referenced legacy inspections. Session-owned chat attachments are created afresh; old ephemeral chat sessions are not transferable. The original Quality Assistant database remains intact.

Qualtrack has its own model runtime and API. Do not run GPU inference in both projects simultaneously unless the GPU capacity is sufficient. The future Qualtron gateway can link to the independent frontend and API.

## Development verification

From the backend folder, run ..\\venv\\Scripts\\python.exe -m unittest discover -s tests -v. From frontend, run npm run build. The launcher uses backend port 8001 and frontend port 5174. Local models and llama-server are in models/ and runtime/; if the project is relocated, update the model/mmproj paths in models/Llama/vision.ini or set MODEL_PRESET in launcher.local.cmd.

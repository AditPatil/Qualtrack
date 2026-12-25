from pathlib import Path
import os

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = Path(os.getenv("QA_DATA_DIR", str(PROJECT_ROOT / "data"))).resolve()
MODELS_DIR = Path(os.getenv("QA_MODELS_DIR", str(PROJECT_ROOT / "models"))).resolve()
APP_DATA_DIR = DATA_DIR
APP_DB_PATH = DATA_DIR / "qualtrack.db"
QUALTRACK_INDEX_PATH = DATA_DIR / "qualtrack_vectors.db"
VEHICLE_MODELS_DIR = PROJECT_ROOT / "car_model"
INSPECTION_IMAGES_DIR = PROJECT_ROOT / "inspection_images"
DATA_DIR.mkdir(parents=True, exist_ok=True)

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    demo_dir: Path = ROOT / "public" / "demo"
    ocr_engine: str = "paddle"
    gemini_key: str = ""
    gemini_model: str = ""
    enable_live_ai: bool = False

    @classmethod
    def from_env(cls):
        load_dotenv(ROOT / ".env")
        engine = os.getenv("INSPECTFLOW_OCR_ENGINE", "paddle").lower()
        if engine not in {"paddle", "tesseract"}:
            raise ValueError("INSPECTFLOW_OCR_ENGINE must be paddle or tesseract")
        return cls(
            Path(os.getenv("INSPECTFLOW_DATA_DIR", str(ROOT / "workspace-data"))).resolve(),
            Path(os.getenv("INSPECTFLOW_DEMO_DIR", str(ROOT / "public" / "demo"))).resolve(),
            engine, os.getenv("GEMINI_API_KEY", ""), os.getenv("GEMINI_MODEL", ""),
            os.getenv("ENABLE_LIVE_AI", "false").lower() == "true",
        )

    @property
    def live_ai(self):
        return self.enable_live_ai and bool(self.gemini_key and self.gemini_model)


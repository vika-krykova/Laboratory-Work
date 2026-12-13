from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent


def load(path=None):
    path = Path(path) if path else ROOT / "configs" / "pipeline.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)

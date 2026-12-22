"""Rebuild the single nginx stylesheet from ordered source layers."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "static/css/home.css"


def build_home_css():
    layers = sorted((ROOT / "assets/home").glob("*.css"))
    if not layers:
        raise FileNotFoundError("Missing home CSS layers")
    return b"\n".join(layer.read_bytes() for layer in layers)


if __name__ == "__main__":
    OUTPUT.write_bytes(build_home_css())

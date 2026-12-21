"""Product-owned conversational Agent and Skill bundle."""

from pathlib import Path


def experience_root() -> Path:
    """Locate bundled assets in a wheel or product-owned sources in a checkout."""
    package = Path(__file__).resolve().parent
    assets = package / "assets"
    return assets if assets.is_dir() else package.parents[2] / "experience"

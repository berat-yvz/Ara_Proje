"""YTÜ Öğrenci İşleri RAG Chatbot uygulama paketi."""

from pathlib import Path
import sys

__version__ = "0.1.0"

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"


def ensure_scripts_path() -> Path:
    """`scripts/` dizinini `sys.path`'e idempotent olarak ekler.

    `scripts/retrieval.py` (`import embed`) ve `scripts/generate.py` (`import prompt as P`)
    modüllerinin proje kökünden çalıştırıldığında hatasız import edilmesini sağlar.
    """
    scripts_str = str(SCRIPTS_DIR)
    if scripts_str not in sys.path:
        sys.path.insert(0, scripts_str)
    return SCRIPTS_DIR

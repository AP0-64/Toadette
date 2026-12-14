"""Point d'entrée : lance le bot (python -m bot) avec le Python du venv s'il existe."""
import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent


def main() -> None:
    """Remplace ce processus par le bot : Ctrl+C lui arrive directement, il s'arrête proprement."""
    venv_python = PROJECT_DIR / ".venv" / "bin" / "python"
    python = str(venv_python) if venv_python.exists() else sys.executable
    os.chdir(PROJECT_DIR)
    os.execv(python, [python, "-m", "bot"])


if __name__ == "__main__":
    main()

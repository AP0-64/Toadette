"""Tests de Toadette : python -m unittest"""
import os
import tempfile

# Avant tout import de bot : jamais la vraie base
os.environ["TOADETTE_DB"] = os.path.join(tempfile.mkdtemp(prefix="toadette-tests-"), "test.db")
os.environ.pop("TOADETTE_STATUS_MESSAGES", None)

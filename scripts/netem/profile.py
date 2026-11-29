"""Compatibilidade da CLI 05.1. O schema é compartilhado com o portal."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from portal.lab.netem_profile import IPS, LINKS, Profile, read_profile, validate_profile

__all__ = ["IPS", "LINKS", "Profile", "read_profile", "validate_profile"]

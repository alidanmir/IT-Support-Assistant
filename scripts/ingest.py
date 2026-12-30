#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
"""Ingest policies, synthetic corpus and data/knowledge/*.md|*.pdf|*.txt."""
from src.retrieval import ingest_documents

if __name__ == "__main__":
    print(ingest_documents())

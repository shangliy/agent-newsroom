"""Preference memory: one plain JSON file that the user can read, edit or delete.

Nothing is inferred or saved automatically. Entries exist only because the user added them.
"""
import json
import os
from pathlib import Path

DEFAULT = Path(os.environ.get("PIA_MEMORY", "data/memory.json"))


class Memory:
    def __init__(self, path=DEFAULT):
        self.path = Path(path)
        self.preferences = []
        if self.path.exists():
            self.preferences = self.validate(json.loads(self.path.read_text(encoding="utf8"))["preferences"])

    @staticmethod
    def validate(items):
        out = []
        for item in items:
            text, weight = str(item["text"]).strip(), float(item.get("weight", 1.0))
            if not text or len(text) > 300:
                raise ValueError("preference text must be 1-300 characters")
            if not -1 <= weight <= 1:
                raise ValueError("weight must be between -1 (avoid) and 1 (prefer)")
            out.append({"text": text, "weight": weight})
        return out

    def replace(self, items):
        self.preferences = self.validate(items)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"preferences": self.preferences}, indent=2, ensure_ascii=False), encoding="utf8")
        tmp.replace(self.path)

    def add(self, text, weight=1.0):
        kept = [p for p in self.preferences if p["text"].lower() != text.strip().lower()]
        self.replace(kept + [{"text": text, "weight": weight}])

    def remove(self, index):
        items = list(self.preferences)
        if not 0 <= index < len(items):
            raise IndexError("no preference with that number")
        gone = items.pop(index)
        self.replace(items)
        return gone

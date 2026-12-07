"""Merge scripts/ur_translations.py into locale/ur/LC_MESSAGES/django.po (only fills empty entries)."""
import pathlib
import sys

import polib

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from ur_translations import UR  # noqa: E402

path = pathlib.Path(__file__).resolve().parent.parent / "locale/ur/LC_MESSAGES/django.po"
po = polib.pofile(str(path))
filled = 0
for entry in po:
    if entry.msgid in UR and (not entry.msgstr or "fuzzy" in entry.flags):
        entry.msgstr = UR[entry.msgid]
        if "fuzzy" in entry.flags:
            entry.flags.remove("fuzzy")
        filled += 1
po.metadata["Language"] = "ur"
po.save()
total = len([e for e in po if not e.obsolete])
done = len(po.translated_entries())
print(f"filled {filled}; translated {done}/{total} ({100 * done // total}%)")

"""`categories.json`: the store's shelf order, published beside the index for
Lumi's Discover — `CATEGORIES`' own order, and every entry's category on it.

  python3 -m unittest discover -s scripts -p 'test_*.py'
"""

import json
import sys
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish  # noqa: E402


class CategoriesTest(unittest.TestCase):
    def test_the_file_is_the_list_in_its_order(self):
        self.assertEqual(json.loads(publish.categories_json()), publish.CATEGORIES)

    def test_the_list_names_each_shelf_once(self):
        self.assertEqual(len(set(publish.CATEGORIES)), len(publish.CATEGORIES))

    def test_every_listed_extension_is_on_a_named_shelf(self):
        root = Path(__file__).resolve().parent.parent
        registry = tomllib.loads((root / "extensions.toml").read_text())
        for entry in registry.get("extension", []):
            self.assertIn(entry.get("category"), publish.CATEGORIES, entry.get("id"))


if __name__ == "__main__":
    unittest.main()

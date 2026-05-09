import pathlib
import unittest


class CondaRecipeTest(unittest.TestCase):
    def test_recipe_tracks_real_package_and_manual_blockers(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        recipe = root / "conda-forge/staged-recipes/recipes/aistemsplitter/meta.yaml"
        notes = root / "conda-forge/staged-recipes/recipes/aistemsplitter/README.md"

        text = recipe.read_text()
        self.assertIn("name = \"aistemsplitter\"", text)
        self.assertIn("github.com/aistemsplitter/aistemsplitter-python", text)
        self.assertIn("https://aistemsplitter.org/developers/api", text)
        self.assertIn("<sha256-after-v0.1.0-tag>", text)

        notes_text = notes.read_text()
        self.assertIn("Tag `v0.1.0`", notes_text)
        self.assertIn("SHA-256", notes_text)

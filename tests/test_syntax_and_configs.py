"""Repository syntax, manifest, and configuration validation tests.

Runs with the Python standard library only (`python -m unittest discover -s tests -v`).
"""

from __future__ import annotations

import ast
import configparser
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
MAIN_VERSION_RE = re.compile(r'version\s*=\s*["\']([^"\']+)["\']')


class TestSyntaxAndConfigs(unittest.TestCase):
    def test_all_python_files_parse_cleanly(self) -> None:
        py_files = [ROOT / "main.py"]
        for folder in ("api", "alembic", "tests"):
            target = ROOT / folder
            if target.exists():
                py_files.extend(sorted(target.rglob("*.py")))

        self.assertGreater(len(py_files), 5, "Expected Python source files to validate")
        for py_file in py_files:
            with self.subTest(file=str(py_file.relative_to(ROOT))):
                source = py_file.read_text(encoding="utf-8")
                ast.parse(source, filename=str(py_file))

    def test_package_json_and_main_version_match(self) -> None:
        pkg_path = ROOT / "web" / "package.json"
        self.assertTrue(pkg_path.is_file(), "web/package.json must exist")

        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        self.assertEqual(pkg.get("name"), "pyunit")
        pkg_version = pkg.get("version", "")
        self.assertRegex(pkg_version, SEMVER_RE, "web/package.json version must be valid SemVer")

        scripts = pkg.get("scripts", {})
        for required_script in ("build", "build:prod"):
            self.assertIn(required_script, scripts, f"Missing npm script: {required_script}")

        main_source = (ROOT / "main.py").read_text(encoding="utf-8")
        match = MAIN_VERSION_RE.search(main_source)
        self.assertIsNotNone(match, "main.py must declare FastAPI app version")
        self.assertEqual(
            match.group(1),
            pkg_version,
            f"Version mismatch: main.py ({match.group(1)}) != web/package.json ({pkg_version})",
        )

    def test_alembic_ini_valid(self) -> None:
        alembic_ini = ROOT / "alembic.ini"
        self.assertTrue(alembic_ini.is_file(), "alembic.ini must exist")

        parser = configparser.ConfigParser()
        parser.read(alembic_ini, encoding="utf-8")
        self.assertIn("alembic", parser)
        self.assertEqual(parser["alembic"].get("script_location"), "alembic")

    def test_requirements_txt_has_no_duplicates(self) -> None:
        req_path = ROOT / "requirements.txt"
        self.assertTrue(req_path.is_file(), "requirements.txt must exist")

        seen: set[str] = set()
        for raw_line in req_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            pkg_name = re.split(r"[=<>!~;\[]", line, maxsplit=1)[0].strip().lower()
            self.assertTrue(pkg_name, f"Malformed requirement line: {raw_line!r}")
            self.assertNotIn(pkg_name, seen, f"Duplicate package in requirements.txt: {pkg_name}")
            seen.add(pkg_name)

        for core_pkg in ("fastapi", "uvicorn", "sqlalchemy", "pydantic"):
            self.assertIn(core_pkg, seen, f"Missing core dependency: {core_pkg}")

    def test_core_deployment_files_exist(self) -> None:
        for rel in (
            "Dockerfile",
            "docker-compose.yml",
            "entrypoint.sh",
            "run.sh",
            "README.md",
            ".gitignore",
        ):
            path = ROOT / rel
            self.assertTrue(path.is_file(), f"Missing required file: {rel}")
            self.assertGreater(path.stat().st_size, 0, f"File should not be empty: {rel}")

        macros_dir = ROOT / "config_and_macros"
        self.assertTrue(macros_dir.is_dir(), "config_and_macros directory must exist")
        self.assertGreater(len(list(macros_dir.iterdir())), 0, "config_and_macros must not be empty")


if __name__ == "__main__":
    unittest.main()

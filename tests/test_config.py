import unittest

from app.config import Settings


class SettingsTests(unittest.TestCase):
    def test_postgres_urls_use_installed_psycopg3_driver(self) -> None:
        for url in (
            "postgres://user:pass@db.example/placement",
            "postgresql://user:pass@db.example/placement",
        ):
            with self.subTest(url=url.split("://", maxsplit=1)[0]):
                settings = Settings(database_url=url)
                self.assertEqual(
                    settings.database_url,
                    "postgresql+psycopg://user:pass@db.example/placement",
                )

    def test_explicit_driver_and_sqlite_urls_are_unchanged(self) -> None:
        for url in (
            "postgresql+psycopg://user:pass@db.example/placement",
            "sqlite:///./placement.db",
        ):
            with self.subTest(url=url.split(":", maxsplit=1)[0]):
                settings = Settings(database_url=url)
                self.assertEqual(settings.database_url, url)

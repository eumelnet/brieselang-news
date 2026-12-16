from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TestCase

from .models import Business


class BusinessTests(TestCase):
    def test_filter_uses_category_and_search_accepts_spelling_variants(self):
        Business.objects.create(category="Friseur", name="Annas Salon", address="Teststraße 3")
        Business.objects.create(category="Arzt", name="Praxis Test")
        response = self.client.get("/gewerbe/", {"buchstabe": "A"})
        self.assertContains(response, "Praxis Test")
        self.assertNotContains(response, "Annas Salon")
        response = self.client.get("/gewerbe/", {"q": "FRISÖR teststrasse"})
        self.assertContains(response, "Annas Salon")
        self.assertNotContains(response, "Praxis Test")

    @patch("news.management.commands.collect_businesses.fetch")
    def test_refresh_preserves_editorial_choices_and_rejects_loss(self, fetch):
        manual = Business.objects.create(category="Schneiderei", name="Atelier")
        fetch.return_value = [
            {"type": "node", "id": i, "tags": {"name": f"Salon {i}", "shop": "hairdresser"}}
            for i in range(2)
        ]
        call_command("collect_businesses")
        Business.objects.filter(osm_id="node/0").update(published=False)
        fetch.return_value[0]["tags"]["name"] = "Neuer Salon"
        call_command("collect_businesses")
        self.assertNotContains(self.client.get("/gewerbe/"), "Neuer Salon")
        fetch.return_value.pop()
        with self.assertRaises(CommandError):
            call_command("collect_businesses")
        self.assertEqual(Business.objects.get(osm_id="node/0").name, "Neuer Salon")
        self.assertEqual(Business.objects.filter(osm_id__isnull=False).count(), 2)
        manual.refresh_from_db()

import time

import httpx
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from news.models import Business


QUERY = '''[out:json][timeout:15];area[name=Brieselang][admin_level=8]->.a;nwr(area.a)[name][~"^(shop|craft|office|healthcare|amenity|tourism|industrial|leisure)$"~"."];out tags;'''
# Bei der Ersterfassung unklare bzw. doppelte Einträge; in der Redaktion freischaltbar.
REVIEW = {"node/629761011", "node/6813857836", "way/36002213", "way/338371090"}

BRANCHES = {
    "bakery": "Bäckerei", "bank": "Bank", "beauty": "Kosmetik", "beverages": "Getränkemarkt",
    "bicycle": "Fahrradgeschäft", "bicycle_rental": "Fahrradverleih", "butcher": "Fleischerei",
    "cafe": "Café", "camp_site": "Campingplatz", "car": "Autohandel", "car_repair": "Autowerkstatt",
    "carpenter": "Tischlerei", "chemist": "Drogerie", "clothes": "Bekleidung",
    "consulting": "Beratung", "dentist": "Zahnarzt", "doctor": "Arzt", "doctors": "Arzt",
    "driving_school": "Fahrschule", "electrician": "Elektriker", "estate_agent": "Immobilien",
    "fast_food": "Imbiss", "fitness_centre": "Fitnessstudio", "florist": "Blumenladen",
    "fuel": "Tankstelle", "funeral_directors": "Bestattung", "guest_house": "Pension",
    "hairdresser": "Friseur", "hardware": "Baubedarf", "horse_riding": "Reiterhof",
    "hostel": "Herberge", "hotel": "Hotel", "ice_cream": "Eisdiele", "insurance": "Versicherung",
    "jewelry": "Juwelier", "lawyer": "Rechtsanwalt", "music_school": "Musikschule",
    "optician": "Optiker", "pharmacy": "Apotheke", "physiotherapist": "Physiotherapie",
    "plumber": "Sanitärinstallation", "pub": "Gaststätte", "rental": "Vermietung",
    "restaurant": "Restaurant", "roofer": "Dachdecker", "supermarket": "Supermarkt",
    "tailor": "Schneiderei", "tax_advisor": "Steuerberatung", "toys": "Spielwaren",
    "veterinary": "Tierarzt", "web_design": "Webdesign",
}


def fetch():
    for delay in (0, 5, 15, 45):
        time.sleep(delay)
        try:
            response = httpx.get(
                "https://overpass-api.de/api/interpreter", params={"data": QUERY}, timeout=45,
                headers={"User-Agent": "BrieselangNews/1.0 (https://github.com/eumelnet/brieselang-news)"},
            )
            response.raise_for_status()
            data = response.json()
            if data.get("elements") and not data.get("remark"):
                return data["elements"]
            error = data.get("remark") or "Leere Antwort"
        except (httpx.HTTPError, ValueError) as exc:
            error = str(exc)
    raise CommandError(f"Overpass: {error}")


def category(tags):
    for key in ("healthcare", "craft", "shop", "office", "amenity", "tourism", "leisure", "industrial"):
        value = tags.get(key)
        if value in BRANCHES:
            return BRANCHES[value]
    for key, label in [("craft", "Handwerk"), ("shop", "Einzelhandel"), ("office", "Dienstleistungen")]:
        if tags.get(key) not in (None, "no", "vacant", "outpost", "government", "forestry", "association"):
            return label


class Command(BaseCommand):
    help = "Gewerbe im Gemeindegebiet Brieselang aus OpenStreetMap aktualisieren"

    def handle(self, **options):
        elements = fetch()
        now = timezone.now()
        rows = []
        for element in elements:
            tags = element["tags"]
            branch = category(tags)
            if not branch or not tags["name"].strip():
                continue
            street = tags.get("addr:street") or tags.get("addr:place", "")
            address = f'{street} {tags.get("addr:housenumber", "")}'.strip() if street else ""
            osm_id = f'{element["type"]}/{element["id"]}'
            rows.append(Business(
                osm_id=osm_id, last_seen=now, published=osm_id not in REVIEW,
                category=branch, name=tags["name"].strip(), address=address,
            ))
        with transaction.atomic():
            imported = Business.objects.filter(osm_id__isnull=False)
            if not rows or len(rows) < imported.count() * 0.8:
                raise CommandError("Unvollständiger Import – bisherigen Stand beibehalten.")
            Business.objects.bulk_create(rows, update_conflicts=True, unique_fields=["osm_id"],
                                         update_fields=["name", "address", "category", "last_seen"])
            removed, _ = imported.exclude(last_seen=now).delete()
        self.stdout.write(f"{len(rows)} OSM-Einträge abgeglichen, {removed} entfernt.")

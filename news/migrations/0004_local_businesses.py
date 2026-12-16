from django.db import migrations


# Redaktionelle Startliste, recherchiert über Google Maps am 16.12.2026.
ENTRIES = [
    ("Abschleppdienst", "Abschlepp- und Bergungsdienst Schüler", "Gewerbering 21a"),
    ("Arzt", "MVZ ASTADO Brieselang Hausarztpraxis", "Am Markt 4"),
    ("Arzt", "Praxisgemeinschaft Zielke & Gross", "Am Markt 12"),
    ("Arzt", "Hausarztpraxis Ising", "Karl-Marx-Straße 42"),
    ("Autowerkstatt", "MB Fahrzeugtechnik", "Forstweg 1"),
    ("Autowerkstatt", "Zündstoff Fahrzeugtechnik", "Gewerbering 20"),
    ("Autowerkstatt", "Auto-Service Brieselang GmbH", "Hans-Klakow-Straße 1"),
    ("Autohandel", "Falken-Automobile", "Gewerbering 33C"),
    ("Autohandel", "P&P Automobile GmbH", "Gewerbering 14C"),
    ("Backkurse", "Brotbotschaft", "Lange Straße 34b"),
    ("Bäckerei", "Brieselanger Backshop & Kiosk", "Forstweg 1"),
    ("Bodenleger", "HENNIG Dienstleistungen", "Am Winkel 15"),
    ("Café", "Naschkatze", "Am Markt 2"),
    ("Dachdecker", "Dissmann Bedachungen", "Fichtestraße 92a"),
    ("Elektriker", "Elektro-Home", "Lerchenweg 5"),
    ("Elektriker", "Elektrotechnik Langusch", "Simmelweg 63"),
    ("Elektriker", "Daniel Zarske – Elektromeister", "Nauener Straße 1"),
    ("Elektronik", "MEBATRON Elektronik GmbH", "Forstweg 1"),
    ("Elektronik", "S.P.L. Elektronik", "Forstweg 1"),
    ("Entrümpelung", "Sparschwein-Entrümpelung", "Karl-Marx-Straße 9"),
    ("Friseur", "HairArtist Ingrid Hoffmann", "Lange Straße 30"),
    ("Friseur", "nh coiffeur", "Forstweg 38"),
    ("Friseur", "Locke und Glatze", "Thälmannstraße 2"),
    ("Friseur", "Coiffeur & Schönheitspflege Falkensee GmbH", "Am Markt 9"),
    ("Gartenbau", "HGS-Preuss", "Lange Straße 92"),
    ("Gärtnerei", "Ricky’s Plant & Wood Art", "Bahnstraße 35B"),
    ("Heizung und Klima", "Mike Selaskowski Gebäudetechnik", "Thälmannstraße 22"),
    ("Imbiss", "Erkans Grillstation und Eiscafé Brieselang", "Karl-Marx-Straße 136"),
    ("Kfz-Zulassungsdienst", "BRIESE-lang", "Thomas-Müntzer-Straße 14"),
    ("Konditorei", "Torten Gaby", "Paul-Mewes-Damm 3"),
    ("Kosmetik", "Sinailtics Wellnesscosmetic", "Am Markt 7"),
    ("Kosmetik", "my time – Kosmetik und Fußpflege", "Forstweg 5"),
    ("Kosmetik", "Raum für Haut", "Forstweg 38"),
    ("Kosmetik", "LIBRA VITALIS Kosmetikstudio", "Pestalozzistraße 27"),
    ("Kosmetik", "Infinity Beauty by Julia Impramoglou", "Lange Straße 34B"),
    ("Kosmetik", "Naturkosmetik Brieselang", "Jochen-Friedrich-Steege-Siedlung 16"),
    ("Physiotherapie", "Physiotherapiepraxis EigenKraft", "Forstweg 5"),
    ("Physiotherapie", "Physiotherapie Inka Reisack", "Paul-Mewes-Damm 39"),
    ("Physiotherapie", "PhysioBalance Stephanie Jait", "Thälmannstraße 3"),
    ("Physiotherapie", "Privatpraxis Naruhn Villwock", "Karl-Marx-Straße 133"),
    ("Physiotherapie", "Physio Balance Havelland", "Waldstraße 46A"),
    ("Podologie", "Podologie Möbius", "Am Schlangenhorst 41"),
    ("Sanitärinstallation", "G & T Ramp GmbH", "Heideweg 15"),
    ("Schneiderei", "Bozena Wengel – Änderungsschneiderei", "Wustermarker Allee 37"),
    ("Schneiderei", "Verflixt & Zugenäht – Schneiderei und Stickerei", "Lindenstraße 7"),
    ("Zahnarzt", "Dres. Dagmar und Andreas Vödisch", "Thälmannstraße 2"),
    ("Zahnarzt", "forst42 – Zentrum für gute Zahnmedizin", "Forstweg 42"),
]


def seed(apps, schema_editor):
    Business = apps.get_model("news", "Business")
    Business.objects.bulk_create([
        Business(category=category, name=name, address=address)
        for category, name, address in ENTRIES
    ])


def unseed(apps, schema_editor):
    Business = apps.get_model("news", "Business")
    for category, name, address in ENTRIES:
        Business.objects.filter(category=category, name=name, address=address, osm_id=None).delete()


class Migration(migrations.Migration):
    dependencies = [("news", "0003_business")]
    operations = [migrations.RunPython(seed, unseed)]

from unittest.mock import patch

import httpx
from django.test import TestCase

from .collect import check_request, collect, parse
from .models import Source, Story


class SourceTests(TestCase):
    def setUp(self):
        self.source = Source.objects.create(name="Bus", url="https://www.havelbus.de/feed/", parser="rss", category="verkehr")

    def feed(self, description, link="https://www.havelbus.de/linie"):
        return f'''<rss><channel><item><title>Umleitung</title><guid>7</guid>
        <pubDate>Tue, 15 Dec 2026 23:30:00 GMT</pubDate><link>{link}</link>
        <description><![CDATA[<p>{description}</p>]]></description></item></channel></rss>'''

    def test_rss_local_date_filter_and_blocklist(self):
        entry, = parse(self.source, self.feed("Zeestow"))
        self.assertEqual(entry["date_label"], "16.12.2026")
        self.assertEqual(entry["evidence"], "Zeestow")
        self.assertFalse(list(parse(self.source, self.feed("Nauen"))))
        self.assertFalse(list(parse(self.source, self.feed('Bredow <a href="https://www.maz-online.de/">Quelle</a>'))))
        self.assertFalse(list(parse(self.source, self.feed("Brieselang", "https://brieselang.info/aktuelles.htm"))))
        self.source.url = "https://unserhavelland.de/feed/"
        self.assertFalse(list(parse(self.source, self.feed("Brieselang", "https://unserhavelland.de/7"))))

    def test_redirect_rejected_before_second_request(self):
        seen = []

        def redirect(request):
            seen.append(request.url.host)
            return httpx.Response(302, headers={"Location": "https://www.maz-online.de/"})

        with httpx.Client(transport=httpx.MockTransport(redirect), follow_redirects=True,
                          event_hooks={"request": [check_request]}) as client:
            with self.assertRaises(ValueError):
                client.get(self.source.url)
        self.assertEqual(seen, ["www.havelbus.de"])

    def test_valid_zero_matches_and_due_schedule(self):
        with patch("news.collect.SEEDS", []), patch("news.collect.httpx.Client") as client:
            get = client.return_value.__enter__.return_value.get
            get.side_effect = [httpx.Response(404), httpx.Response(200, text=self.feed("Nauen"),
                               request=httpx.Request("GET", self.source.url))]
            self.assertEqual(collect(), 0)
            self.assertEqual(collect(due_only=True), 0)
            self.assertEqual(get.call_count, 2)
            self.assertFalse(Story.objects.exists())
            self.source.refresh_from_db()
            self.assertIsNotNone(self.source.last_success)

    def test_county_and_bulletins(self):
        self.source.parser = "county"
        html = '''<div class="news-list-view"><div class="article"><time datetime="2026-12-10"></time>
        <h3><a href="/meldung">Baustelle</a></h3><p itemprop="description">Bredow</p></div></div>'''
        entry, = parse(self.source, html)
        self.assertEqual(entry["date_label"], "10.12.2026")
        self.assertFalse(list(parse(self.source, html.replace("Bredow", "Nauen"))))
        self.source.parser = "bulletins"
        self.assertFalse(list(parse(self.source, '<div id="content_frame">Hier folgen demnächst Meldungen</div>')))
        entries = list(parse(self.source, '''<div id="content_frame"><p>Team</p><p>Veröffentlicht am 01.12.2026</p>
        <p>Text</p><p>Einsatz</p><p>Veröffentlicht am: <b>02.12.2026</b></p><p>Bericht</p></div>'''))
        self.assertEqual([e["title"] for e in entries], ["Team", "Einsatz"])

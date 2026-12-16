"""Deterministic source adapters. No invented dates, no generated factual claims."""
import hashlib
import logging
import re
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from django.db import transaction
from django.utils import timezone
from .models import Source, Story, Revision

log = logging.getLogger(__name__)
USER_AGENT = "BrieselangNewsPilot/0.1 (+https://brieselang-news.e.mcsps.de/quellen/)"
SEEDS = [
    ("Gemeinde · Aktuelle Meldungen", "https://www.gemeindebrieselang.de/Aktuelles/Aktuelle-Meldungen.htm", "municipal", "dorfleben"),
    ("Gemeinde · Veranstaltungen", "https://www.gemeindebrieselang.de/Aktuelles/Veranstaltungen.htm", "events", "veranstaltungen"),
    ("Gemeinde · Straßensperrungen", "https://www.gemeindebrieselang.de/Aktuelles/Strassensperrungen.htm", "closures", "verkehr"),
    ("Neueroeffnung.info · Café Naschkatze", "https://www.neueroeffnung.info/brieselang/cafe-naschkatze_1", "opening", "neueroeffnungen"),
    ("Unser Havelland", "https://unserhavelland.de/search/Brieselang/feed/rss2/", "rss", "dorfleben"),
    ("Polizei Brandenburg", "https://polizei.brandenburg.de/pressemeldungen/rss", "rss", "blaulicht"),
    ("Reportnet24", "https://www.reportnet24.de/?format=feed&type=rss", "rss", "dorfleben"),
    ("SV Grün-Weiss Brieselang", "https://www.sv-gruen-weiss-brieselang.de/blog-feed.xml", "rss", "sport"),
    ("Havelbus", "https://www.havelbus.de/feed/", "rss", "verkehr"),
    ("Presseportal · Brieselang", "https://www.presseportal.de/rss/polizei/r/Brieselang.rss2", "rss", "blaulicht"),
    ("Landkreis Havelland", "https://www.havelland.de/landkreis-verwaltung/presse/pressemitteilungen", "county", "landkreis"),
    ("Gemeinde · Feuerwehr", "https://www.gemeindebrieselang.de/Aktuelles/Feuerwehr-Aktuell.htm", "bulletins", "blaulicht"),
    ("Gemeinde · Revierpolizei", "https://www.gemeindebrieselang.de/Aktuelles/Revierpolizei-und-Polizeimeldungen.htm", "bulletins", "blaulicht"),
]
ALLOWED_HOSTS = {urlsplit(seed[1]).hostname for seed in SEEDS}
BLOCKED = re.compile(r"(?<![\w-])(?:brieselang\.info|maz-online\.de)\b", re.I)
LOCAL = re.compile(r"\b(?:Brieselang(?:s|er\w*)?|Bredow(?:er\w*)?|Zeestow(?:er\w*)?|Nymphensee\w*|14656)\b", re.I)


def allowed(url):
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.hostname in ALLOWED_HOSTS and not parts.username
            and parts.port in (None, 443) and not BLOCKED.search(url))


def check_request(request):
    # httpx runs request hooks before every hop, including robots.txt redirects.
    if not allowed(str(request.url)):
        raise ValueError("Nicht freigegebene Quelladresse")


def clean(text):
    return re.sub(r"\s+", " ", text).strip()


def text(node):
    return clean(node.get_text(" ", strip=True)) if node else ""


def numeric_date(value):
    match = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", value)
    if match:
        try:
            return datetime.strptime(match[1], "%d.%m.%Y").date()
        except ValueError:
            pass
    return None


def item(key, title, url, evidence, date_label="", source_date=None):
    return dict(external_id=key, title=title[:500], url=url, evidence=clean(evidence), date_label=date_label[:200], source_date=source_date)


def rss_items(source, xml):
    channel = ElementTree.fromstring(xml).find("channel")
    if channel is None:
        raise ValueError("RSS-Kanal fehlt")
    host = urlsplit(source.url).hostname
    for entry in channel.findall("item"):
        title = clean(entry.findtext("title") or "")
        url = (entry.findtext("link") or "").strip()
        if not title or not url:
            continue
        description = entry.findtext("description") or ""
        if BLOCKED.search(" ".join(entry.itertext())):
            continue
        evidence = text(BeautifulSoup(description, "html.parser"))
        # The search feed also includes passing mentions in unrelated local ads.
        context = title if host == "unserhavelland.de" else f"{title} {evidence}"
        if host != "www.sv-gruen-weiss-brieselang.de" and not LOCAL.search(context):
            continue
        label = clean(entry.findtext("pubDate") or "")
        day = None
        if label:
            try:
                published = parsedate_to_datetime(label)
                day = timezone.localdate(published) if published.tzinfo else published.date()
                label = day.strftime("%d.%m.%Y")
            except (ValueError, OverflowError):
                pass
        key = hashlib.sha256((entry.findtext("guid") or url).strip().encode()).hexdigest()
        yield item(key, title, url, evidence[:1500], label, day)


def parse(source, html):
    for data in parse_raw(source, html):
        if (allowed(data["url"]) and urlsplit(data["url"]).hostname == urlsplit(source.url).hostname
                and not BLOCKED.search(data["title"] + " " + data["evidence"])):
            yield data


def parse_raw(source, html):
    if source.parser == "rss":
        yield from rss_items(source, html)
        return
    soup = BeautifulSoup(html, "html.parser")
    if source.parser == "county":
        links = soup.select(".news-list-view .article h3 a[href]")
        if not links:
            raise ValueError("Keine Pressemitteilungen erkannt")
        for link in links:
            node = link.find_parent(class_="article")
            title = text(link)
            teaser = text(node.select_one('[itemprop="description"]'))
            if not LOCAL.search(f"{title} {teaser}"):
                continue
            url = urljoin(source.url, link["href"])
            day = date.fromisoformat(node.select_one("time")["datetime"][:10])
            yield item(hashlib.sha256(url.encode()).hexdigest(), title, url, teaser, day.strftime("%d.%m.%Y"), day)
    elif source.parser == "municipal":
        for node in soup.select("#content_frame .ac_teaser_item"):
            link = node.select_one("a.ac_teaser_link")
            title = text(node.select_one(".ac_teaser_title"))
            if not link or not title:
                continue
            url = urljoin(source.url, link["href"]).rstrip("?")
            label = text(node.select_one(".ac_teaser_date"))
            yield item(urlsplit(url).path, title, url, text(node.select_one(".ac_teaser_text")), label, numeric_date(label))
    elif source.parser == "events":
        for node in soup.select("#dwa_event_list_wrapper .event_wrapper"):
            link = node.select_one(".event_teaser_title_link")
            if not link:
                continue
            url = urljoin(source.url, link["href"]).rstrip("?")
            evidence = " ".join(filter(None, [text(node.select_one(".event_subtitle")), text(node.select_one(".event_teaser")), text(node.select_one(".event_place"))]))
            label = text(node.select_one(".event_date"))
            # The listing omits the year. Preserve its wording instead of guessing.
            yield item(urlsplit(url).path, text(link), url, evidence or text(link), label)
    elif source.parser in ("closures", "bulletins"):
        frame = soup.select_one("#content_frame")
        if not frame:
            raise ValueError("Inhaltsbereich fehlt")
        lines = [clean(x) for x in frame.get_text("\n", strip=True).splitlines() if clean(x)]
        dates = [i for i, line in enumerate(lines) if line.startswith("Veröffentlicht am")]
        if source.parser == "bulletins" and not dates and not text(frame).startswith("Hier folgen demnächst Meldungen"):
            raise ValueError("Keine Veröffentlichungsdaten erkannt")
        for n, pos in enumerate(dates):
            if pos == 0:
                continue
            end = dates[n + 1] - 1 if n + 1 < len(dates) else len(lines)
            title = lines[pos - 1]
            body_start = pos + 1
            date_text = lines[pos]
            if not numeric_date(date_text) and body_start < end:
                date_text += " " + lines[body_start]
                body_start += 1
            evidence = " ".join(x for x in lines[body_start:end] if not re.fullmatch(r"[-–—]+", x))
            # Publication date is stable even if the headline/end date changes.
            day = numeric_date(date_text)
            if day is None:
                raise ValueError("Publikationsdatum fehlt")
            ordinal = sum(numeric_date(" ".join(lines[p:p + 2])) == day for p in dates[:n])
            key = f"closure:{day}:{ordinal}" if source.parser == "closures" else f"bulletin:{day}:{ordinal}"
            yield item(key, title, source.url, evidence, date_text, day)
    elif source.parser == "opening":
        main = soup.select_one("main") or soup
        heading = main.find("h1")
        if not heading or "Naschkatze" not in text(heading):
            return
        lines = main.get_text("\n", strip=True).splitlines()
        start = next((i for i, x in enumerate(lines) if "Neueröffnung von Cafe Naschkatze" in x), None)
        end = next((i for i, x in enumerate(lines) if start is not None and i > start and "Öffnungszeiten" in x), None)
        if start is None or end is None:
            return
        evidence = clean(" ".join(lines[start + 1:end]))
        yield item("cafe-naschkatze", "Café Naschkatze: Neueröffnung in Brieselang", source.url, evidence, "Eröffnungstermine siehe Quelle")


def save_item(source, data):
    fingerprint = hashlib.sha256((data["title"] + data["evidence"] + data["date_label"]).encode()).hexdigest()
    now = timezone.now()
    with transaction.atomic():
        story, created = Story.objects.get_or_create(source=source, external_id=data["external_id"], defaults={**data, "category": source.category, "fingerprint": fingerprint, "summary": ""})
        changed = story.fingerprint != fingerprint
        story.url = data["url"]
        if changed:
            for key, value in data.items():
                setattr(story, key, value)
            story.fingerprint = fingerprint
            story.revision_count += 1
            story.updated_at = now
        story.last_seen = now
        story.save()
        if changed or created:
            Revision.objects.create(story=story, title=story.title, evidence=story.evidence, fingerprint=fingerprint)
    return created, changed


def collect(due_only=False):
    for name, url, parser, category in SEEDS:
        Source.objects.get_or_create(url=url, defaults=dict(name=name, parser=parser, category=category))
    failures = 0
    with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT},
                      event_hooks={"request": [check_request]}) as client:
        robots = {}
        for source in Source.objects.filter(enabled=True):
            if due_only and source.last_success and timezone.now() - source.last_success < timedelta(minutes=source.interval_minutes - 2):
                continue
            source.last_attempt = timezone.now()
            try:
                parts = urlsplit(source.url)
                if not allowed(source.url):
                    raise ValueError("Quelle benötigt einen freigegebenen HTTPS-Host und passenden Adapter")
                origin = f"{parts.scheme}://{parts.netloc}"
                if origin not in robots:
                    response = client.get(origin + "/robots.txt")
                    if response.status_code not in (404, 410):
                        response.raise_for_status()
                    policy = RobotFileParser()
                    policy.parse(response.text.splitlines() if response.is_success else [])
                    robots[origin] = policy
                if not robots[origin].can_fetch(USER_AGENT, source.url):
                    raise ValueError("Abruf durch robots.txt ausgeschlossen")
                response = client.get(source.url)
                response.raise_for_status()
                items = list(parse(source, response.text))
                if not items and source.parser not in ("rss", "county", "bulletins"):
                    raise ValueError("Keine Meldungen erkannt; Quellformat prüfen")
                counts = []
                for data in items:
                    if data["source_date"] and Story.objects.exclude(source=source).filter(
                        title__iexact=data["title"], source_date=data["source_date"], published=True,
                    ).exists():
                        continue
                    counts.append(save_item(source, data))
                source.last_success = timezone.now()
                source.last_error = ""
                source.item_count = len(items)
                log.info("%s: %d Meldungen, %d neu, %d geändert", source.name, len(items), sum(c for c, _ in counts), sum(c for _, c in counts))
            except Exception as exc:
                source.last_error = str(exc)[:1000]
                failures += 1
                log.exception("Quellabruf fehlgeschlagen: %s", source.name)
            source.save()
    return failures

from datetime import timedelta
from string import ascii_uppercase
from unicodedata import normalize
from django import forms
from django.conf import settings
from django.contrib.syndication.views import Feed
from django.db import connection
from django.db.models import F, Q
from django.db.models.functions import Coalesce, TruncDate
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from .models import Business, Source, Story, Tip


def search_key(text):
    text = text.casefold().replace("frisör", "friseur").replace("ärzte", "arzt")
    return "".join(c for c in normalize("NFKD", text) if c not in "\u0308\u0301\u0300")


def businesses(request):
    query = request.GET.get("q", "")[:100].strip()
    terms = search_key(query).split()
    letter = request.GET.get("buchstabe", "").upper()
    if len(letter) != 1 or letter not in ascii_uppercase:
        letter = ""
    entries = []
    available = set()
    updated = None
    for item in Business.objects.filter(published=True):
        if item.last_seen and (not updated or item.last_seen > updated):
            updated = item.last_seen
        text = search_key(f"{item.category} {item.name} {item.address}")
        if not all(term in text for term in terms):
            continue
        initial = search_key(item.category)[:1].upper()
        available.add(initial)
        if not letter or initial == letter:
            entries.append(item)
    entries.sort(key=lambda item: (search_key(item.category), item.category, search_key(item.name)))
    return render(request, "news/businesses.html", {
        "entries": entries, "alphabet": ascii_uppercase, "available": available,
        "letter": letter, "query": query, "updated": updated,
    })


def published_stories():
    # Undated events should not displace all dated news on PostgreSQL (NULLS FIRST).
    return Story.objects.filter(published=True).select_related("source").order_by(
        Coalesce(F("source_date"), TruncDate("updated_at")).desc(), "-updated_at"
    )


def index(request):
    stories = published_stories()
    category = request.GET.get("kategorie", "")
    query = request.GET.get("q", "")[:100]
    if category:
        stories = stories.filter(category=category)
    if query:
        stories = stories.filter(Q(title__icontains=query) | Q(evidence__icontains=query))
    return render(request, "news/index.html", {"stories": stories[:100], "categories": Story.CATEGORIES, "category": category, "query": query, "total": Story.objects.filter(published=True).count(), "source_count": Source.objects.filter(enabled=True).count()})


def detail(request, pk):
    story = get_object_or_404(Story, pk=pk, published=True)
    return render(request, "news/detail.html", {"story": story})


def sources(request):
    sources = Source.objects.order_by("name")
    now = timezone.now()
    for source in sources:
        source.stale = source.last_success and now - source.last_success > timedelta(minutes=3 * source.interval_minutes)
    return render(request, "news/sources.html", {"sources": sources})


class TipForm(forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Tip
        fields = ["text", "url", "contact"]
        labels = {"text": "Was gibt es Neues?", "url": "Link zur Quelle (optional)", "contact": "E-Mail für Rückfragen (optional)"}
        widgets = {"text": forms.Textarea(attrs={"rows": 6, "placeholder": "Was, wo und wann?"})}


def tip(request):
    form = TipForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        last = request.session.get("last_tip", 0)
        if timezone.now().timestamp() - last < 120:
            form.add_error(None, "Bitte warte zwei Minuten bis zum nächsten Hinweis.")
        else:
            if not form.cleaned_data["website"]:
                form.save()
            request.session["last_tip"] = timezone.now().timestamp()
            return HttpResponseRedirect(reverse("tip") + "?gesendet=1")
    return render(request, "news/tip.html", {"form": form, "sent": request.GET.get("gesendet") == "1"})


def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


class NewsFeed(Feed):
    title = "Brieselang News"
    link = "/"
    description = "Lokale Meldungen mit Quellen aus Brieselang, Bredow und Zeestow"

    def items(self):
        return published_stories()[:40]

    def item_title(self, item):
        return item.title

    def item_description(self, item):
        return "Quelle: " + item.source.name + ". " + item.date_label

    def item_pubdate(self, item):
        return item.updated_at

    def item_link(self, item):
        return settings.SITE_URL + item.get_absolute_url()

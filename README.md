# Dance Agenda NL

Overzicht van house, hard house, trance en techno feesten en festivals in Nederland, met zoeken, filters op genre, stad, datum (vandaag, dit weekend, deze maand) en club of festival, en per feest een detailpagina met tijden, locatie, line-up, timetable, tickets en links.

## Hoe het werkt

- `scripts/build_site.py` bouwt de website in `_site/`: een startpagina plus een eigen pagina per feest, stad, provincie, genre, locatie en artiest (goed voor Google), met agenda-export (.ics) per feest. De stijl en filters staan in `site/assets/`, de feesten in `site/events.json`.
- Elke ochtend (rond 06:00) draait **Agenda bijwerken** (GitHub Actions). Het script `scripts/update.py`:
  1. leest de agenda's van de clubs en organisatoren in `data/sources.json` (via de gestructureerde eventgegevens die die sites zelf publiceren, en alleen waar `robots.txt` het toestaat);
  2. haalt optioneel dance-evenementen op via de officiële Ticketmaster Discovery API;
  3. bepaalt het genre met de trefwoorden en artiesten in `scripts/genres.py` en laat hardstyle, hardcore enzovoort weg;
  4. voegt alles samen met de handmatige lijst `data/manual.json` en schrijft `site/events.json`;
  5. schrijft een verslag met twijfelgevallen naar `data/laatste-run.md`.
- Daarna bouwt en publiceert **Website publiceren** de site op GitHub Pages.

Bewust niet gebruikt: Resident Advisor (verbiedt scrapers in zijn voorwaarden) en agenda-sites zoals Partyflock, DJGuide en Podiuminfo zonder hun toestemming.

## Organisatoren: feest toevoegen

Zet in `data/config.json` bij `formulier_url` de link naar een formulier (bijv. Tally of Google Forms); dan verschijnt **Feest toevoegen** in het menu. Zet bij `contact_email` een adres voor foutmeldingen ("Fout gezien?"). Leeg laten = verborgen.

Wie een GitHub-account heeft, kan ook via het issue-formulier een feest insturen. Het komt binnen als issue met het label `nieuw feest`. Klopt het? Zet het label **goedgekeurd** erop: de workflow *Feest goedkeuren* zet het dan automatisch in `data/manual.json`, werkt de site bij en sluit het issue.

## Zelf bijsturen

- **Genre klopt niet of feest hoort er niet in:** zet het id uit `data/laatste-run.md` in `data/overrides.json` onder `correcties` of `verbergen`.
- **Feest handmatig toevoegen:** voeg het toe aan `data/manual.json`.
- **Club of organisator toevoegen:** voeg een regel toe aan `data/sources.json`.
- **Nu bijwerken:** Actions → Agenda bijwerken → Run workflow.

## Instellen

- Ticketmaster (optioneel): maak een gratis key op developer.ticketmaster.com en zet die als repository secret `TICKETMASTER_API_KEY`.
- GitHub Pages: Settings → Pages → Source: GitHub Actions.

## Lokaal testen

```
python3 -m unittest discover -s tests
python3 scripts/update.py
python3 scripts/build_site.py
cd _site && python3 -m http.server
```

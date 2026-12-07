"""
Dashboard e-ink pour Kindle Paperwhite 4 (paysage 1448 x 1072, gris 8 bits).

- GET  /             -> page d'édition (tâches + courses), à ouvrir sur le téléphone
- GET  /api/data     -> données en JSON
- POST /api/data     -> remplace les données (envoyé par la page d'édition)
- GET  /api/display  -> route compatible TRMNL, pour le plugin TRMNL de KOReader
- GET  /dash.png     -> image toute fraîche, pour kindle-dash (dossier kindle/)
                        ?batterie=54 : niveau de la Kindle, affiché en bas de l'écran
- GET  /kindle.png   -> l'image du dashboard
- GET  /preview      -> la page HTML du dashboard (pour régler le design)
- POST /api/sante    -> poids, pas, distance envoyés par l'appli HC Webhook (Health Connect)
                        clé dans l'en-tête x-api-key ou dans l'URL (?cle=…)

Lancer :   python server.py
Tester :   python server.py --once test.png --mock
"""

import argparse
import json
import os
import re
import sys
from urllib.parse import parse_qs, urlparse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import donnees
import meteo
import sante
from rendu import build_html, render_png

PORT = int(os.environ.get("PORT", "8080"))
TZ = meteo.TZ
REFRESH_SECONDS = int(os.environ.get("REFRESH_SECONDS", "3600"))  # 1 h
NIGHT_START = int(os.environ.get("NIGHT_START", "23"))  # pas de mise à jour la nuit
NIGHT_END = int(os.environ.get("NIGHT_END", "6"))
EDITEUR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "editeur.html")
MOCK = False


def est_la_nuit(moment):
    h = moment.hour
    if NIGHT_START > NIGHT_END:
        return h >= NIGHT_START or h < NIGHT_END
    return NIGHT_START <= h < NIGHT_END


def next_refresh_seconds(now=None):
    """Toutes les REFRESH_SECONDS le jour. Si le prochain rafraîchissement
    tomberait la nuit (NIGHT_START -> NIGHT_END), on attend directement le matin."""
    now = now or datetime.now(ZoneInfo(TZ))
    prochain = now + timedelta(seconds=REFRESH_SECONDS)
    if not est_la_nuit(now) and not est_la_nuit(prochain):
        return REFRESH_SECONDS
    reveil = now.replace(hour=NIGHT_END, minute=0, second=0, microsecond=0)
    if reveil <= now:
        reveil += timedelta(days=1)
    return int((reveil - now).total_seconds())


def aujourdhui():
    return datetime.now(ZoneInfo(TZ)).date()


def page_html():
    now = datetime.now(ZoneInfo(TZ))
    if MOCK:
        return build_html(meteo.mock_forecast(now.date()), donnees.mock(now.date()), now,
                          sante.mock(now.date()), batterie=64)
    try:
        prev = meteo.fetch_forecast()
    except Exception as err:  # la météo en panne ne doit pas cacher les tâches
        print(f"Météo indisponible : {err}", file=sys.stderr)
        prev = None
    try:
        sport = sante.charger(now.date()) if sante.CLE else None
    except Exception as err:  # la santé en panne ne doit rien cacher non plus
        print(f"Santé indisponible : {err}", file=sys.stderr)
        sport = None
    return build_html(prev, donnees.charger(), now, sport, batterie=_cache["batterie"])


def apercu_rrule(texte, debut):
    """Description + 3 prochaines dates d'une RRULE, pour l'aperçu dans l'éditeur."""
    from datetime import date, time
    try:
        debut = date.fromisoformat(debut)
    except ValueError:
        debut = aujourdhui()
    rrule = donnees.normaliser_rrule(texte)
    if not rrule:
        return {"erreur": "Règle vide"}
    try:
        donnees.verifier_rrule(rrule, debut)
    except donnees.DonneesInvalides as err:
        return {"erreur": str(err)}
    regle = donnees.regle({"date": debut.isoformat(), "rrule": rrule})
    depuis = datetime.combine(max(debut, aujourdhui()), time())
    prochaines = []
    for dt in regle.xafter(depuis, count=3, inc=True):
        prochaines.append(dt.date().isoformat())
    return {"rrule": rrule, "description": donnees.decrire_rrule(rrule, debut), "prochaines": prochaines}


STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TYPES = {".png": "image/png", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}
MANIFEST = {
    "id": "/",
    "name": "Dashboard Kindle",
    "short_name": "Dashboard",
    "description": "Tâches et liste de courses affichées sur la Kindle",
    "lang": "fr",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "orientation": "portrait",
    "background_color": "#f5f5f3",
    "theme_color": "#f5f5f3",
    "icons": [
        {"src": "/static/icone-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/static/icone-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/static/icone-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
    "shortcuts": [
        {"name": "Nouvelle tâche", "url": "/?nouvelle", "icons": [{"src": "/static/icone-192.png", "sizes": "192x192"}]},
        {"name": "Courses", "url": "/#courses", "icons": [{"src": "/static/icone-192.png", "sizes": "192x192"}]},
    ],
}


def fichier_statique(nom):
    """Contenu d'un fichier de static/ (sans sous-dossier ni « .. »), ou None."""
    nom = os.path.basename(nom)
    chemin = os.path.join(STATIC, nom)
    if not nom or not os.path.isfile(chemin):
        return None, None
    with open(chemin, "rb") as f:
        return f.read(), TYPES.get(os.path.splitext(nom)[1], "application/octet-stream")


_cache = {"png": None, "batterie": None}  # batterie : % envoyé par la Kindle


def noter_batterie(path):
    """/dash.png?batterie=54 : kindle-dash envoie son niveau de batterie."""
    val = parse_qs(urlparse(path).query).get("batterie", [""])[0]
    if val.isdigit() and 0 <= int(val) <= 100:
        _cache["batterie"] = int(val)


class Handler(BaseHTTPRequestHandler):
    def _send(self, body, ctype, code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj):
        self._send(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        try:
            if self.path.startswith("/api/display"):
                # Le plugin KOReader appelle /api/display puis télécharge "image_url".
                # L'image est fabriquée ICI, pour que /kindle.png réponde tout de suite.
                _cache["png"] = render_png(page_html())
                stamp = datetime.now(ZoneInfo(TZ)).strftime("%Y%m%d%H%M%S")
                host = self.headers.get("Host", f"localhost:{PORT}")
                self._json({
                    "status": 0,
                    "image_url": f"http://{host}/kindle.png?t={stamp}",
                    "filename": f"dashboard-{stamp}.png",
                    "refresh_rate": next_refresh_seconds(),
                })
            elif self.path.startswith("/dash.png"):
                noter_batterie(self.path)
                # kindle-dash (dossier kindle/) : une requête = une image neuve.
                _cache["png"] = render_png(page_html())
                self._send(_cache["png"], "image/png")
            elif self.path.startswith("/kindle.png"):
                if _cache["png"] is None:
                    _cache["png"] = render_png(page_html())
                self._send(_cache["png"], "image/png")
            elif self.path.startswith("/preview"):
                self._send(page_html().encode(), "text/html; charset=utf-8")
            elif self.path.startswith("/api/rrule"):
                q = parse_qs(urlparse(self.path).query)
                self._json(apercu_rrule(q.get("rrule", [""])[0], q.get("date", [""])[0]))
            elif self.path.startswith(("/manifest.webmanifest", "/manifest.json")):
                body = json.dumps(MANIFEST, ensure_ascii=False).encode()
                self._send(body, "application/manifest+json; charset=utf-8")
            elif self.path.split("?")[0] == "/sw.js":
                # servi à la racine pour contrôler toute l'app (scope « / »)
                body, ctype = fichier_statique("sw.js")
                self._send(body, ctype)
            elif self.path.startswith("/static/"):
                body, ctype = fichier_statique(urlparse(self.path).path[len("/static/"):])
                if body is None:
                    return self.send_error(404)
                self._send(body, ctype)
            elif self.path.startswith("/api/data"):
                self._json(donnees.vue_editeur(donnees.charger(), aujourdhui()))
            elif self.path in ("/", "/index.html") or self.path.startswith("/?"):
                with open(EDITEUR, "rb") as f:
                    self._send(f.read(), "text/html; charset=utf-8")
            else:
                self.send_error(404)
        except Exception as err:  # pas d'image cassée : la Kindle garde l'ancienne
            print(f"ERREUR : {err}", file=sys.stderr)
            self.send_error(503, "Erreur dashboard")

    def _sante(self):
        """Poids, pas, distance envoyés par l'appli HC Webhook (Health Connect) du téléphone."""
        # Clé dans l'en-tête x-api-key, ou dans l'URL : /api/sante?cle=…
        recue = self.headers.get("x-api-key") or parse_qs(urlparse(self.path).query).get("cle", [""])[0]
        if not sante.cle_valide(recue):
            # Diagnostic sans dévoiler la clé : en-têtes reçus, longueur, début et fin.
            apercu = f"{len(recue)} car., {recue[:4]}…{recue[-4:]}" if recue else "absente"
            print(f"Santé : clé refusée (clé {apercu}) ; en-têtes : {', '.join(self.headers.keys())}",
                  file=sys.stderr)
            return self._send(b'{"erreur": "cle invalide"}', "application/json", 401)
        n = int(self.headers.get("Content-Length", "0"))
        if n > 20_000_000:
            return self._send(b'{"erreur": "trop gros"}', "application/json", 413)
        try:
            bilan = sante.recevoir(json.loads(self.rfile.read(n) or b"{}"))
        except ValueError as err:  # JSON invalide ou sante.DonneesInvalides
            print(f"Santé : envoi invalide : {err}", file=sys.stderr)
            return self._send(b'{"erreur": "JSON invalide"}', "application/json", 400)
        if bilan.get("test"):
            print("Santé : envoi de test reçu, connexion OK (données factices ignorées)", file=sys.stderr)
        elif bilan:
            print(f"Santé reçue : {bilan}", file=sys.stderr)
        self._json({"ok": True, **bilan})

    def do_POST(self):
        if self.path.split("?")[0] in ("/api/sante", "/api/poids"):
            return self._sante()
        if not self.path.startswith("/api/data"):
            return self.send_error(404)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(n) or b"{}")
            propre = donnees.enregistrer(data, aujourdhui())
            self._json(donnees.vue_editeur(propre, aujourdhui()))
        except Exception as err:
            msg = str(err) if isinstance(err, donnees.DonneesInvalides) else "Données invalides"
            print(f"ERREUR : {err}", file=sys.stderr)
            body = json.dumps({"erreur": msg}, ensure_ascii=False).encode()
            self._send(body, "application/json; charset=utf-8", 400)

    def log_message(self, fmt, *args):
        if self.path.startswith("/api/data"):
            return
        # jamais la clé santé (?cle=…) dans le journal
        args = tuple(re.sub(r"cle=[^ &\"]*", "cle=***", a) if isinstance(a, str) else a for a in args)
        super().log_message(fmt, *args)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", metavar="FICHIER", help="génère une image et quitte")
    ap.add_argument("--mock", action="store_true", help="données factices (météo, listes, santé)")
    args = ap.parse_args()
    MOCK = args.mock

    if args.once:
        with open(args.once, "wb") as f:
            f.write(render_png(page_html()))
        print(f"Image écrite : {args.once}")
        sys.exit(0)

    print(f"Dashboard sur http://0.0.0.0:{PORT}/  (image : /kindle.png)")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

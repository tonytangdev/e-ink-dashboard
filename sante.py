"""Santé : poids, pas et distance, reçus du téléphone (Health Connect -> appli HC Webhook).

Les applis (Feelfit pour la balance, Google Fit / montre pour les pas…) écrivent
dans Health Connect sur le téléphone Android. L'appli HC Webhook
(https://github.com/mcnaveen/health-connect-webhook) envoie ces données au
serveur : POST /api/sante, en-tête « x-api-key: SANTE_CLE ». Extrait :
  {"weight":   [{"kilograms": 72.4, "time": "…", "metadata": {"id": "…"}}],
   "steps":    [{"count": 8421, "start_time": "…", "end_time": "…"}],
   "distance": [{"meters": 5230.5, "start_time": "…", "end_time": "…"}],
   "deleted":  [{"type": "weight", "id": "…"}]}

Pas et distance arrivent par intervalles : un enregistrement brut (avec
metadata.id), ou un cumul par tranche de N minutes / par jour (sans id, renvoyé
en entier quand il change). On range chaque intervalle sous son id, sinon sous
son début : un cumul renvoyé remplace l'ancien au lieu de s'additionner.

Tout est gardé dans sante.json ; l'affichage ne lit que ce fichier.
Réglages (config.env) : SANTE_CLE (obligatoire pour recevoir), POIDS_JOURS.
"""

import hmac
import json
import os
import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

CLE = os.environ.get("SANTE_CLE", "").strip()
JOURS = int(os.environ.get("POIDS_JOURS", "30"))
TZ = ZoneInfo(os.environ.get("METEO_TZ", "Europe/Paris"))
FICHIER = os.environ.get("SANTE_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "sante.json"))
GARDER_ACTIVITE_JOURS = 60  # les intervalles de pas / distance plus vieux sont oubliés

# type Health Connect -> champ de la valeur
ACTIVITE = {"steps": "count", "distance": "meters"}

_verrou = threading.Lock()


class DonneesInvalides(ValueError):
    pass


def cle_valide(recue):
    return bool(CLE) and hmac.compare_digest((recue or "").strip(), CLE)


def _lire():
    try:
        with open(FICHIER, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _ecrire(data):
    tmp = FICHIER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, FICHIER)


def _instant(texte):
    return int(datetime.fromisoformat(texte).timestamp())


def _pesees(records):
    out = {}
    for r in records or []:
        try:
            kg, ts = float(r["kilograms"]), _instant(r["time"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 < kg < 500:
            out[str((r.get("metadata") or {}).get("id") or ts)] = {"kg": round(kg, 2), "ts": ts}
    return out


def _intervalles(records, champ):
    out = {}
    for r in records or []:
        try:
            v, debut, fin = float(r[champ]), _instant(r["start_time"]), _instant(r["end_time"])
        except (KeyError, TypeError, ValueError):
            continue
        if v >= 0:
            rid = (r.get("metadata") or {}).get("id")
            out[f"id:{rid}" if rid else f"t:{debut}"] = {"v": v, "debut": debut, "fin": fin}
    return out


def recevoir(payload):
    """Range un envoi HC Webhook. Renvoie {type: nombre reçu, "supprimees": n}."""
    if not isinstance(payload, dict):
        raise DonneesInvalides("JSON objet attendu")
    if payload.get("test") is True:  # bouton « Test » de l'appli : données factices
        return {"test": True}
    recu = {"weight": _pesees(payload.get("weight"))}
    for typ, champ in ACTIVITE.items():
        recu[typ] = _intervalles(payload.get(typ), champ)
    suppr = [(d.get("type"), str(d.get("id"))) for d in payload.get("deleted") or []
             if isinstance(d, dict) and d.get("type") in ("weight", *ACTIVITE)]
    bilan = {t: len(v) for t, v in recu.items() if v}
    if not bilan and not suppr:
        return {}
    with _verrou:
        data = _lire()
        data.setdefault("weight", {}).update(recu["weight"])
        limite = int((datetime.now() - timedelta(days=GARDER_ACTIVITE_JOURS)).timestamp())
        for typ in ACTIVITE:
            stock = data.setdefault(typ, {})
            stock.update(recu[typ])
            for k in [k for k, x in stock.items() if x["fin"] < limite]:
                del stock[k]
        n = 0
        for typ, rid in suppr:
            stock = data.get(typ, {})
            n += (stock.pop(rid, None) or stock.pop(f"id:{rid}", None)) is not None
        data["recu"] = int(datetime.now().timestamp())
        _ecrire(data)
    return {**bilan, "supprimees": n}


# --- Lecture pour l'affichage ---------------------------------------------------
def _jour(ts):
    return datetime.fromtimestamp(ts, TZ).date()


def charger(today):
    """{"poids": [(date, kg)] ou None, "activite": [(date, pas, km)] ou None}."""
    with _verrou:
        data = _lire()
    pesees = [(m["ts"], m["kg"]) for m in (data.get("weight") or {}).values()]
    return {"poids": serie_poids(pesees, today) if pesees else None,
            "activite": activite(data, today)}


def serie_poids(mesures, today, jours=JOURS):
    """[(date, kg)] sur la période, une pesée par jour (la dernière du jour)."""
    debut = today - timedelta(days=jours)
    par_jour = {}
    for ts, kg in sorted(mesures):
        d = _jour(ts)
        if debut <= d <= today:
            par_jour[d] = kg
    return sorted(par_jour.items())


def activite(data, today, jours=7):
    """[(date, pas, km)] des 7 derniers jours (aujourd'hui inclus), ou None
    si aucune donnée. Un intervalle compte pour le jour où il commence."""
    if not data.get("steps") and not data.get("distance"):
        return None
    jours_liste = [today - timedelta(days=k) for k in range(jours - 1, -1, -1)]
    tot = {typ: {d: 0.0 for d in jours_liste} for typ in ACTIVITE}
    for typ in ACTIVITE:
        for x in (data.get(typ) or {}).values():
            d = _jour(x["debut"])
            if d in tot[typ]:
                tot[typ][d] += x["v"]
    return [(d, int(tot["steps"][d]), tot["distance"][d] / 1000) for d in jours_liste]


def mock(today):
    import random
    rnd = random.Random(4)
    poids = []
    for k in range(JOURS, -1, -1):
        if rnd.random() < 0.75 or k == 0:
            poids.append((today - timedelta(days=k), round(73.2 + 0.05 * k + rnd.uniform(-0.3, 0.3), 1)))
    pas = [9120, 6450, 11870, 4210, 8030, 13400, 5480]
    act = [(today - timedelta(days=6 - i), p, p * 0.00072) for i, p in enumerate(pas)]
    return {"poids": poids, "activite": act}

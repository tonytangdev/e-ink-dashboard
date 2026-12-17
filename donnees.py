"""Tâches et liste de courses, stockées dans un simple fichier JSON.

Format de data.json :
{
  "courses": [{"texte": "Lait", "fait": false}],
  "taches": [
    {"texte": "Appeler le garage", "date": "2026-12-07", "fait": false,
     "echeance": "2026-12-11"},
    {"texte": "Sortir les poubelles", "date": "2026-12-07",
     "rrule": "FREQ=WEEKLY;BYDAY=MO,TH", "faits": ["2026-12-07"]}
  ]
}

- Tâche simple : "date" (vide = aujourd'hui), "fait" et, optionnelle, "echeance"
  (date limite, >= date). Passée sa date, une tâche avec échéance reste dans
  « aujourd'hui » et n'est « en retard » qu'une fois l'échéance dépassée.
- Tâche récurrente : "rrule" (RFC 5545, ex. FREQ=WEEKLY;INTERVAL=2), "date" = DTSTART
  (première occurrence), "faits" = dates des occurrences cochées.
  Une occurrence récurrente manquée (non cochée) reste dans « aujourd'hui »,
  « en retard », jusqu'à ce qu'on la coche ou que la suivante arrive : seule la
  dernière occurrence passée est reportée, sinon une tâche quotidienne s'empilerait.
"""

import json
import os
import threading
from datetime import date, datetime, time, timedelta

from dateutil.rrule import rrulestr

FICHIER = os.environ.get("DATA_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json"))
_verrou = threading.Lock()
GARDER_FAITS_JOURS = 60  # on oublie les occurrences cochées plus anciennes

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]
CODES_JOURS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


class DonneesInvalides(ValueError):
    pass


# --- RRULE -------------------------------------------------------------------
def normaliser_rrule(texte):
    """'RRULE:freq=weekly' -> 'FREQ=WEEKLY'. Vide -> None."""
    texte = (texte or "").strip()
    if texte.upper().startswith("RRULE:"):
        texte = texte[6:]
    texte = texte.strip().strip(";").upper().replace(" ", "")
    return texte or None


def _parts(rrule):
    return dict(p.split("=", 1) for p in rrule.split(";") if "=" in p)


def regle(tache):
    """L'objet dateutil.rrule d'une tâche récurrente."""
    debut = date.fromisoformat(tache["date"])
    return rrulestr(tache["rrule"], dtstart=datetime.combine(debut, time()))


def verifier_rrule(rrule, debut):
    p = _parts(rrule)
    if p.get("FREQ") not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        raise DonneesInvalides(f"RRULE « {rrule} » : FREQ doit être DAILY, WEEKLY, MONTHLY ou YEARLY")
    try:
        rrulestr(rrule, dtstart=datetime.combine(debut, time()))
    except Exception as err:
        raise DonneesInvalides(f"RRULE « {rrule} » invalide : {err}") from None


def _liste(mots):
    return mots[0] if len(mots) == 1 else f"{', '.join(mots[:-1])} et {mots[-1]}"


def _rang(pos):
    return {1: "1er", -1: "dernier", -2: "avant-dernier"}.get(pos, f"{pos}e")


def decrire_rrule(rrule, debut):
    """Description en français, uniquement pour les combinaisons comprises
    entièrement. Sinon on renvoie la RRULE brute : mieux vaut brut que faux."""
    try:
        p = _parts(rrule)
        freq = p.pop("FREQ")
        n = int(p.pop("INTERVAL", "1"))
        fin = ""
        if "COUNT" in p:
            fin += f", {int(p.pop('COUNT'))} fois"
        if "UNTIL" in p:
            u = datetime.strptime(p.pop("UNTIL")[:8], "%Y%m%d")
            fin += f", jusqu’au {u.day} {MOIS[u.month - 1]} {u.year}"
        p.pop("WKST", None)
        byday = [j for j in p.pop("BYDAY", "").split(",") if j]
        bymonthday = [int(x) for x in p.pop("BYMONTHDAY", "").split(",") if x]
        if p:  # BYSETPOS, BYMONTH, BYWEEKNO… : pas décrit
            return rrule

        # BYDAY : ("SA", None) ou ("SA", 2) pour « 2SA »
        jours = []
        for j in byday:
            code, pos = j[-2:], j[:-2]
            if code not in CODES_JOURS:
                return rrule
            jours.append((JOURS[CODES_JOURS.index(code)], int(pos) if pos else None))
        noms = [nom for nom, _ in jours]
        avec_rang = any(pos is not None for _, pos in jours)

        if freq == "DAILY":
            if byday or bymonthday:
                return rrule
            txt = "Tous les jours" if n == 1 else f"Tous les {n} jours"

        elif freq == "WEEKLY":
            if bymonthday or avec_rang:
                return rrule
            base = "Chaque semaine" if n == 1 else f"Toutes les {n} semaines"
            if n == 1 and sorted(byday) == sorted(CODES_JOURS[:5]):
                txt = "Du lundi au vendredi"
            else:
                txt = f"{base}, le {_liste(noms or [JOURS[debut.weekday()]])}"

        elif freq == "MONTHLY":
            base = "Chaque mois" if n == 1 else f"Tous les {n} mois"
            if byday and bymonthday:
                # ex. BYDAY=SA;BYMONTHDAY=8..14 -> le 2e samedi
                if avec_rang:
                    return rrule
                jours_mois = sorted(bymonthday)
                suite = jours_mois == list(range(jours_mois[0], jours_mois[-1] + 1))
                if suite and len(jours_mois) == 7 and jours_mois[0] in (1, 8, 15, 22):
                    rang = _rang(jours_mois[0] // 7 + 1)
                    txt = f"{base}, le {rang} {_liste(noms)}" if len(noms) == 1 else \
                        f"{base}, le {_liste(noms)} entre le {jours_mois[0]} et le {jours_mois[-1]}"
                elif suite and len(jours_mois) > 1:
                    txt = f"{base}, le {_liste(noms)} entre le {jours_mois[0]} et le {jours_mois[-1]}"
                else:
                    txt = f"{base}, le {_liste(noms)} tombant le {_liste([str(x) for x in jours_mois])}"
            elif byday:
                if all(pos is None for _, pos in jours):
                    txt = f"{base}, tous les {_liste([x + 's' for x in noms])}"
                elif all(pos is not None for _, pos in jours):
                    txt = f"{base}, le " + _liste([f"{_rang(pos)} {nom}" for nom, pos in jours])
                else:
                    return rrule
            else:
                jm = bymonthday or [debut.day]
                txt = f"{base}, le " + _liste(["dernier jour" if x == -1 else ("1er" if x == 1 else str(x)) for x in jm])

        elif freq == "YEARLY":
            if byday or bymonthday:
                return rrule
            txt = ("Chaque année" if n == 1 else f"Tous les {n} ans") + f", le {debut.day} {MOIS[debut.month - 1]}"
        else:
            return rrule
        return txt + fin
    except Exception:
        return rrule


# --- Lecture / écriture -------------------------------------------------------
def charger():
    with _verrou:
        if not os.path.exists(FICHIER):
            return {"courses": [], "taches": [], "historique": []}
        with open(FICHIER, encoding="utf-8") as f:
            data = json.load(f)
    courses = data.get("courses", [])
    historique = data.get("historique")
    if historique is None:  # anciens fichiers : on amorce avec la liste actuelle
        historique = _historique([], [], courses, date.today())
    return {"courses": courses, "taches": data.get("taches", []), "historique": historique}


# --- Historique des courses ---------------------------------------------------
MAX_HISTORIQUE = 300


def cle_produit(texte):
    return " ".join(str(texte).lower().split())


def _historique(base, anciennes, nouvelles, today):
    """Produits déjà achetés : {"texte", "fois", "dernier"}.

    « fois » augmente chaque fois qu'un produit passe dans « à acheter »
    (nouvel ajout, ou remis depuis le panier). Les produits ne disparaissent
    de l'historique que si on les en retire explicitement (base sans eux).
    """
    hist = {}
    for h in base:
        texte = str(h.get("texte", "")).strip()
        if texte:
            hist[cle_produit(texte)] = {"texte": texte, "fois": max(1, int(h.get("fois") or 1)),
                                        "dernier": h.get("dernier") or today.isoformat()}
    etat_avant = {cle_produit(c["texte"]): bool(c.get("fait")) for c in anciennes}
    for c in nouvelles:
        k = cle_produit(c["texte"])
        a_acheter = not c.get("fait")
        nouveau_besoin = a_acheter and (k not in etat_avant or etat_avant[k])
        if nouveau_besoin:
            fois = hist[k]["fois"] + 1 if k in hist else 1
            hist[k] = {"texte": c["texte"], "fois": fois, "dernier": today.isoformat()}
        elif k not in hist:
            hist[k] = {"texte": c["texte"], "fois": 1, "dernier": today.isoformat()}
    tri = sorted(hist.values(), key=lambda h: (h["fois"], h["dernier"]), reverse=True)
    return tri[:MAX_HISTORIQUE]


def _nettoyer_tache(t, today):
    texte = str(t.get("texte", "")).strip()
    if not texte:
        return None
    try:
        d = date.fromisoformat(t["date"]) if t.get("date") else None
    except ValueError:
        raise DonneesInvalides(f"Date invalide pour « {texte} »") from None
    rrule = normaliser_rrule(t.get("rrule"))
    if not rrule:
        propre = {"texte": texte, "date": d.isoformat() if d else None, "fait": bool(t.get("fait"))}
        if t.get("echeance"):
            try:
                ech = date.fromisoformat(t["echeance"])
            except (TypeError, ValueError):
                raise DonneesInvalides(f"Échéance invalide pour « {texte} »") from None
            if d and ech < d:
                raise DonneesInvalides(f"L’échéance de « {texte} » est avant sa date")
            propre["echeance"] = ech.isoformat()
        return propre
    d = d or today
    verifier_rrule(rrule, d)
    limite = (today - timedelta(days=GARDER_FAITS_JOURS)).isoformat()
    faits = sorted({str(x) for x in t.get("faits", []) if str(x) >= limite})
    return {"texte": texte, "date": d.isoformat(), "rrule": rrule, "faits": faits}


def enregistrer(data, today=None):
    today = today or date.today()
    avant = charger()
    courses, vus = [], set()
    for c in data.get("courses", []):
        texte = str(c.get("texte", "")).strip()
        if texte and cle_produit(texte) not in vus:  # pas de doublon dans la liste
            vus.add(cle_produit(texte))
            courses.append({"texte": texte, "fait": bool(c.get("fait"))})
    # l'éditeur envoie l'historique seulement quand il le modifie (retrait d'un produit)
    base = data["historique"] if isinstance(data.get("historique"), list) else avant["historique"]
    propre = {
        "courses": courses,
        "taches": [x for x in (_nettoyer_tache(t, today) for t in data.get("taches", [])) if x],
        "historique": _historique(base, avant["courses"], courses, today),
    }
    with _verrou:
        tmp = FICHIER + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(propre, f, ensure_ascii=False, indent=2)
        os.replace(tmp, FICHIER)  # écriture atomique
    return propre


# --- Occurrences --------------------------------------------------------------
def taches_par_jour(data, today, nb_jours=7, garder_faits=False):
    """[(date, [occurrences]), ...] pour aujourd'hui + nb_jours suivants.

    Occurrence : {"i": index dans data["taches"], "texte", "date", "fait",
                  "recurrente", "retard", "echeance"}.
    - Tâche simple passée et non faite -> remonte dans aujourd'hui, "retard"
      (avec échéance : "retard" seulement si l'échéance est dépassée).
    - Tâche récurrente : sa dernière occurrence passée non cochée remonte dans
      aujourd'hui, "retard", sauf s'il y a une occurrence aujourd'hui.
    - Les occurrences faites ne sont gardées que pour aujourd'hui (barrées).
    """
    fin = today + timedelta(days=nb_jours)
    jours = {today + timedelta(days=k): [] for k in range(nb_jours + 1)}

    def ajouter(d, occ):
        if occ["fait"] and d != today and not garder_faits:
            return
        jours[d].append(occ)

    for i, t in enumerate(data["taches"]):
        base = {"i": i, "texte": t["texte"], "recurrente": bool(t.get("rrule")), "retard": False,
                "echeance": t.get("echeance")}
        if t.get("rrule"):
            try:
                dates = regle(t).between(datetime.combine(today, time()),
                                         datetime.combine(fin, time()), inc=True)
            except Exception:
                continue
            faits = set(t.get("faits", []))
            # Dernière occurrence passée non cochée : reportée tant qu'il n'y en a pas
            # une nouvelle aujourd'hui (au-delà de GARDER_FAITS_JOURS, on ne sait plus).
            if not (dates and dates[0].date() == today):
                try:
                    avant = regle(t).before(datetime.combine(today, time()))
                except Exception:
                    avant = None
                if avant and (today - avant.date()).days <= GARDER_FAITS_JOURS \
                        and avant.date().isoformat() not in faits:
                    jours[today].append({**base, "date": avant.date().isoformat(),
                                         "fait": False, "retard": True})
            for dt in dates:
                d = dt.date()
                ajouter(d, {**base, "date": d.isoformat(), "fait": d.isoformat() in faits})
        else:
            d = date.fromisoformat(t["date"]) if t.get("date") else today
            occ = {**base, "date": d.isoformat(), "fait": bool(t.get("fait"))}
            if d < today:
                if not occ["fait"]:
                    retard = not t.get("echeance") or t["echeance"] < today.isoformat()
                    jours[today].append({**occ, "retard": retard})
            elif d <= fin:
                ajouter(d, occ)

    for liste in jours.values():
        liste.sort(key=lambda o: (o["fait"], not o["retard"], o["echeance"] or "9999", o["i"]))
    return list(jours.items())


def echeances_lointaines(data, today, nb_jours=7):
    """Tâches à faire avec échéance, prévues après la fenêtre de taches_par_jour
    (donc absentes de l'agenda), triées par échéance."""
    fin = (today + timedelta(days=nb_jours)).isoformat()
    out = [{"i": i, "texte": t["texte"], "date": t["date"], "echeance": t["echeance"],
            "fait": False, "recurrente": False, "retard": False}
           for i, t in enumerate(data["taches"])
           if not t.get("rrule") and not t.get("fait") and t.get("echeance")
           and t.get("date") and t["date"] > fin]
    return sorted(out, key=lambda o: (o["echeance"], o["i"]))


def recurrentes(data, today):
    """Liste des tâches récurrentes, avec description et prochaine occurrence."""
    out = []
    for i, t in enumerate(data["taches"]):
        if not t.get("rrule"):
            continue
        debut = date.fromisoformat(t["date"])
        try:
            prochaine = regle(t).after(datetime.combine(today, time()), inc=True)
        except Exception:
            prochaine = None
        out.append({"i": i, "texte": t["texte"], "rrule": t["rrule"],
                    "description": decrire_rrule(t["rrule"], debut),
                    "prochaine": prochaine.date().isoformat() if prochaine else None})
    return out


def vue_editeur(data, today, nb_jours=7):
    """Ce dont la page d'édition a besoin, en plus des données brutes."""
    agenda = [{"date": d.isoformat(), "items": items}
              for d, items in taches_par_jour(data, today, nb_jours, garder_faits=True)]
    fin = (today + timedelta(days=nb_jours)).isoformat()
    plus_tard = [{"i": i, "texte": t["texte"], "date": t["date"], "fait": t.get("fait", False),
                  "recurrente": False, "retard": False, "echeance": t.get("echeance")}
                 for i, t in enumerate(data["taches"])
                 if not t.get("rrule") and t.get("date") and t["date"] > fin]
    plus_tard.sort(key=lambda o: o["date"])
    return {**data, "today": today.isoformat(), "agenda": agenda,
            "plus_tard": plus_tard, "recurrentes": recurrentes(data, today)}


def mock(today):
    d = lambda n: (today + timedelta(days=n)).isoformat()
    return {
        "courses": [{"texte": x, "fait": False} for x in (
            "Lait", "Œufs", "Pain complet", "Tomates", "Pâtes", "Café",
            "Lessive", "Pommes", "Fromage râpé", "Papier toilette")],
        "taches": [
            {"texte": "Payer la facture EDF", "date": d(-2), "fait": False},
            {"texte": "Appeler le garage", "date": d(0), "fait": False},
            {"texte": "Déclaration d’impôts", "date": d(-3), "fait": False, "echeance": d(3)},
            {"texte": "Renvoyer le colis", "date": d(-1), "fait": False, "echeance": d(0)},
            {"texte": "Sortir les poubelles", "date": d(-7), "rrule": "FREQ=WEEKLY;BYDAY=MO,TH",
             "faits": [d(0)]},
            {"texte": "Arroser les plantes", "date": d(0), "rrule": "FREQ=DAILY;INTERVAL=3", "faits": []},
            {"texte": "Répondre à Julie", "date": None, "fait": False},
            {"texte": "Dentiste 14h30", "date": d(1), "fait": False},
            {"texte": "Rendre les livres", "date": d(2), "fait": False, "echeance": d(5)},
            {"texte": "Cadeau anniversaire maman", "date": d(4), "fait": False},
            {"texte": "Déjeuner famille", "date": d(6), "fait": False},
            {"texte": "Renouveler le passeport", "date": d(80), "fait": False, "echeance": d(130)},
            {"texte": "Bilan de la mutuelle", "date": d(20), "fait": False, "echeance": d(45)},
        ],
    }

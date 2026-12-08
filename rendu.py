"""Page HTML du dashboard (paysage, 3 colonnes) et conversion en PNG pour la Kindle."""

import html
import io
import os
from datetime import date, datetime, timedelta

from PIL import Image
from playwright.sync_api import sync_playwright

from donnees import echeances_lointaines, taches_par_jour
from meteo import icon, label

# Kindle Paperwhite 4 : 1072 x 1448 en portrait -> 1448 x 1072 en paysage.
WIDTH, HEIGHT = 1448, 1072
# ROTATE=90 (ou 270) : tourne l'image pour une Kindle restée en portrait.
ROTATE = int(os.environ.get("ROTATE", "0"))
CITY = os.environ.get("METEO_CITY", "Paris")
# Colonnes sous le bandeau météo : tâches (reste) | courses | santé (si données)
COL_COURSES, COL_SANTE, MARGE_COL = 300, 310, 36
LARGEUR_SANTE = COL_SANTE - MARGE_COL

JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
JOURS_COURTS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]

MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.",
               "août", "sept.", "oct.", "nov.", "déc."]

e = html.escape
t = lambda v: f"{round(v)}°"


def _bloc_meteo(meteo):
    """Bandeau : aujourd'hui en détail à gauche, les 6 jours suivants en symboles."""
    if meteo is None:
        return '<div class="meteo"><div class="vide">Météo indisponible</div></div>'
    cur, d = meteo["current"], meteo["daily"]
    pluie = d["precipitation_probability_max"][0] or 0
    jours = ""
    for i in range(1, len(d["time"])):
        jour = datetime.fromisoformat(d["time"][i])
        p = d["precipitation_probability_max"][i] or 0
        jours += f"""<div class="mj">
          <div class="mjnom">{JOURS_COURTS[jour.weekday()]}</div>
          {icon(d["weather_code"][i], 56)}
          <div class="mjtemp"><b>{t(d["temperature_2m_max"][i])}</b> {t(d["temperature_2m_min"][i])}</div>
          <div class="mjpluie">{f"{p}%" if p >= 30 else ""}</div></div>"""
    return f"""<div class="meteo">
      <div class="auj">
        {icon(cur["weather_code"], 96)}
        <div class="big">{t(cur["temperature_2m"])}</div>
        <div class="ajinfo"><b>{label(cur["weather_code"])}</b>
          <div>{t(d["temperature_2m_max"][0])} / {t(d["temperature_2m_min"][0])} · pluie {pluie}%</div>
          <div class="ajsmall">Ressenti {t(cur["apparent_temperature"])} · vent {round(cur["wind_speed_10m"])} km/h</div></div>
      </div>
      <div class="semaine">{jours}</div>
    </div>"""


# Petite flèche circulaire pour les tâches récurrentes (SVG : rendu identique partout)
RECUR = ('<svg class="recur" viewBox="0 0 24 24"><path d="M20 12a8 8 0 1 1-2.6-5.9" fill="none" '
         'stroke="#000" stroke-width="3" stroke-linecap="round"/><path d="M21 3v6h-6z" fill="#000"/></svg>')


def _texte(x):
    return e(x["texte"]) + (RECUR if x.get("recurrente") else "")


def _echeance(x, today):
    """Étiquette de date limite ; pleine (noire) quand c'est aujourd'hui ou dépassé."""
    if not x.get("echeance") or x.get("fait"):
        return ""
    d = date.fromisoformat(x["echeance"])
    n = (d - today).days
    if n < 0:
        txt = "échéance dépassée"
    elif n == 0:
        txt = "pour aujourd’hui"
    elif n == 1:
        txt = "pour demain"
    elif n < 7:
        txt = f"pour {JOURS_COURTS[d.weekday()].lower()}. {d.day}"
    else:
        txt = f"pour le {d.day} {MOIS_COURTS[d.month - 1]}"
        if d.year != today.year and n > 200:
            txt += f" {d.year}"
    return f' <em class="ech{" urgent" if n <= 0 else ""}">{txt}</em>'


def _dans(iso, today):
    """« dans 3 sem. », « dans 4 mois »."""
    n = (datetime.fromisoformat(iso).date() - today).days
    if n < 14:
        return f"dans {n} j"
    if n < 60:
        return f"dans {round(n / 7)} sem."
    return f"dans {round(n / 30.4)} mois"


def _bloc_taches(data, today):
    groupes = ""
    for jour, taches in taches_par_jour(data, today):
        if jour == today:
            continue
        if not taches:
            continue
        nom = "Demain" if (jour - today).days == 1 else JOURS_COURTS[jour.weekday()]
        items = "".join(f'<li data-item>{_texte(x)}{_echeance(x, today)}</li>' for x in taches)
        groupes += f"""<div class="grp" data-group>
          <div class="gday">{nom}<small>{jour.day}</small></div><ul>{items}</ul></div>"""

    auj = taches_par_jour(data, today)[0][1]
    if auj:
        items = "".join(
            f'<li data-item class="{"fait" if x.get("fait") else ""}">'
            f'<span class="box">{"✓" if x.get("fait") else ""}</span>'
            f'<span>{_texte(x)}{" <em>en retard</em>" if x.get("retard") and not x.get("echeance") else ""}'
            f'{_echeance(x, today)}</span></li>'
            for x in auj)
        today_html = f'<ul class="today">{items}</ul>'
    else:
        today_html = '<div class="vide">Rien de prévu aujourd’hui</div>'

    # Échéances prévues au-delà de la semaine : sinon invisibles jusqu'à leur date
    loin = echeances_lointaines(data, today)
    loin_html = ""
    if loin:
        items = ""
        for x in loin:
            d = date.fromisoformat(x["echeance"])
            an = f" {d.year}" if d.year != today.year and (d - today).days > 200 else ""
            items += (f'<li data-item><b>{d.day} {MOIS_COURTS[d.month - 1]}{an}</b>'
                      f'<span>{_texte(x)}</span><small>{_dans(x["echeance"], today)}</small></li>')
        loin_html = f"""<div class="echeances"><div class="ech-titre">Échéances à venir</div>
    <div class="fit fit-ech" data-fit><ul class="ech-liste">{items}</ul></div></div>"""

    return f"""
    <h2>Aujourd’hui</h2>
    <div class="fit fit-today" data-fit>{today_html}</div>
    <h2 class="sub">Cette semaine</h2>
    <div class="fit fit-week" data-fit>{groupes or '<div class="vide">Rien de prévu</div>'}</div>{loin_html}"""


def _bloc_courses(data):
    items = [c for c in data["courses"] if not c.get("fait")]
    if not items:
        return '<h2>Courses</h2><div class="vide">Liste vide</div>'
    lis = "".join(f'<li data-item><span class="box"></span>{e(c["texte"])}</li>' for c in items)
    return f'<h2>Courses <small>{len(items)}</small></h2><div class="fit" data-fit><ul class="courses">{lis}</ul></div>'


def _kg(v, signe=False):
    txt = f"{abs(v):.1f}".replace(".", ",")
    if not signe:
        return txt
    return ("−" if v < 0 else "+") + txt if round(v, 1) else "="


def _bloc_poids(serie, today):
    """Dernier poids, variation sur la période et courbe. serie = [(date, kg)]."""
    if not serie:
        return ""
    jours = int(os.environ.get("POIDS_JOURS", "30"))
    d_der, kg_der = serie[-1]
    ecart = (today - d_der).days
    quand = "aujourd’hui" if ecart == 0 else "hier" if ecart == 1 else f"il y a {ecart} j"
    variation = (f'<div class="pvar"><b>{_kg(kg_der - serie[0][1], True)} kg</b> '
                 f'en {(d_der - serie[0][0]).days} j</div>' if len(serie) > 1 else "")

    # Courbe : x = date sur toute la période, y = poids (marge de 0,5 kg)
    l, h, mx, my = LARGEUR_SANTE, 110, 8, 10
    bas, haut = min(k for _, k in serie) - 0.5, max(k for _, k in serie) + 0.5
    debut = today - timedelta(days=jours)
    pt = lambda d, k: (mx + (l - 2 * mx) * (d - debut).days / jours,
                       my + (h - 2 * my) * (haut - k) / (haut - bas))
    pts = [pt(d, k) for d, k in serie]
    ligne = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    points = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#000"/>' for x, y in pts[:-1])
    xd, yd = pts[-1]
    svg = (f'<svg class="pcourbe" width="{l}" height="{h}" viewBox="0 0 {l} {h}">'
           f'<line x1="0" y1="{h - 1}" x2="{l}" y2="{h - 1}" stroke="#000" stroke-width="2"/>'
           f'<polyline points="{ligne}" fill="none" stroke="#000" stroke-width="4" '
           f'stroke-linejoin="round" stroke-linecap="round"/>{points}'
           f'<circle cx="{xd:.1f}" cy="{yd:.1f}" r="9" fill="#000" stroke="#fff" stroke-width="3"/></svg>')
    kgs = [k for _, k in serie]
    if len(serie) < 2:  # une seule pesée : pas de courbe
        svg = legende = ""
    else:
        legende = (f'<div class="plegende"><span>{debut.day} {MOIS_COURTS[debut.month - 1]}</span>'
                   f'<span>{_kg(min(kgs))} – {_kg(max(kgs))} kg</span><span>auj.</span></div>')
    return f"""<div class="poids">
      <h2>Poids <small>{jours} j</small></h2>
      <div class="pnow"><b>{_kg(kg_der)}</b> kg</div>
      {variation}<div class="pquand">Pesée {quand}</div>
      {svg}{legende}
    </div>"""


def _milliers(n):
    return f"{round(n):,}".replace(",", "\u202f")


def _bloc_activite(act, today):
    """Pas et km d'aujourd'hui + barres des pas sur 7 jours. act = [(date, pas, km)]."""
    if not act:  # rien reçu pour l'instant : on le dit plutôt que d'afficher 0
        return """<div class="activite">
      <h2 class="sub">Activité</h2>
      <div class="vide">Aucun pas reçu</div>
      <div class="pquand">depuis Health Connect</div>
    </div>"""
    _, pas_auj, km_auj = act[-1]
    passes = [p for _, p, _ in act[:-1] if p > 0]  # jours complets, avec des données
    moy = sum(passes) / len(passes) if passes else None
    l, h, haut_txt = LARGEUR_SANTE, 100, 24
    pmax = max([p for _, p, _ in act] + [1])
    pas_x = l / len(act)
    barres = ""
    for i, (d, p, _) in enumerate(act):
        bh = (h - haut_txt - 4) * p / pmax
        x, y = i * pas_x + 6, h - haut_txt - bh
        auj = i == len(act) - 1
        barres += (f'<rect x="{x:.1f}" y="{y:.1f}" width="{pas_x - 12:.1f}" height="{bh:.1f}" '
                   + ('fill="#fff" stroke="#000" stroke-width="4"/>' if auj else 'fill="#000"/>')
                   + f'<text x="{x + (pas_x - 12) / 2:.1f}" y="{h - 2}" text-anchor="middle" '
                   f'font-size="20" font-weight="{800 if auj else 500}">{JOURS_COURTS[d.weekday()][0]}</text>')
    if moy:
        ym = h - haut_txt - (h - haut_txt - 4) * moy / pmax
        barres += (f'<line x1="0" y1="{ym:.1f}" x2="{l}" y2="{ym:.1f}" stroke="#000" '
                   'stroke-width="2" stroke-dasharray="8 6"/>')
    return f"""<div class="activite">
      <h2 class="sub">Activité</h2>
      <div class="actpas"><b>{_milliers(pas_auj)}</b> pas</div>
      <div class="actkm">{_kg(km_auj)} km aujourd’hui</div>
      <svg class="actbarres" width="{l}" height="{h}" viewBox="0 0 {l} {h}">{barres}</svg>
      {f'<div class="plegende"><span>- - - moy. {_milliers(moy)} pas/j</span></div>' if moy else ""}
    </div>"""


# Supprime les éléments qui débordent et affiche « + N autres ».
FIT_JS = """
document.querySelectorAll('[data-fit]').forEach(box => {
  const items = [...box.querySelectorAll('[data-item]')];
  let cache = 0;
  const more = document.createElement('div');
  more.className = 'more';
  const deborde = () => box.scrollHeight > box.clientHeight + 1;
  while (deborde() && items.length) {
    const li = items.pop();
    const grp = li.closest('[data-group]');
    li.remove(); cache++;
    if (grp && !grp.querySelector('[data-item]')) grp.remove();
    more.textContent = '+ ' + cache + ' autre' + (cache > 1 ? 's' : '');
    if (!more.isConnected) box.appendChild(more);
  }
});
"""


def _batterie(niveau):
    """Petite pile + pourcentage ; « à recharger » sous 15 %."""
    if niveau is None:
        return ""
    plein = round(34 * niveau / 100)
    pile = (f'<svg class="pile" width="44" height="22" viewBox="0 0 44 22">'
            f'<rect x="1.5" y="1.5" width="38" height="19" fill="#fff" stroke="#000" stroke-width="3"/>'
            f'<rect x="40" y="7" width="4" height="8" fill="#000"/>'
            f'<rect x="4" y="4" width="{plein}" height="14" fill="#000"/></svg>')
    alerte = " <b>à recharger</b>" if niveau < 15 else ""
    return f'<span class="batt">{pile}Kindle {niveau} %{alerte}</span>'


def build_html(meteo, data, now, sante=None, batterie=None):
    today = now.date()
    # sante = None : fonction santé désactivée (pas de SANTE_CLE), pas de colonne
    bloc_sante = (_bloc_poids(sante.get("poids"), today) + _bloc_activite(sante.get("activite"), today)
                  if sante is not None else "")
    colonnes = f"1fr {COL_COURSES}px" + (f" {COL_SANTE}px" if bloc_sante else "")
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
html,body {{ width:{WIDTH}px; height:{HEIGHT}px; background:#fff; color:#000; overflow:hidden;
  font-family:"Inter","DejaVu Sans",sans-serif; -webkit-font-smoothing:none; }}
body {{ padding:40px 52px 32px; display:flex; flex-direction:column; }}
header {{ display:flex; justify-content:space-between; align-items:baseline; padding-bottom:10px; }}
header h1 {{ font-size:54px; font-weight:800; letter-spacing:-1px; }}
header .city {{ font-size:28px; font-weight:500; }}
main {{ flex:1; min-height:0; display:grid; grid-template-columns:{colonnes}; padding-top:24px; }}
main > section {{ min-height:0; display:flex; flex-direction:column; padding:0 {MARGE_COL}px; }}
main > section:first-child {{ padding-left:0; }}
main > section:last-child {{ padding-right:0; }}
main > section + section {{ border-left:3px solid #000; }}
h2 {{ font-size:36px; font-weight:800; margin-bottom:14px; }}
h2 small {{ font-size:26px; font-weight:500; margin-left:8px; }}
h2.sub {{ margin-top:22px; padding-top:18px; border-top:3px solid #000; }}
.vide {{ font-size:28px; font-style:italic; }}
.more {{ font-size:24px; font-weight:600; margin-top:6px; }}
.fit {{ min-height:0; overflow:hidden; }}
.fit-today {{ flex:0 1 auto; max-height:330px; }}
.fit-week, .col-courses .fit {{ flex:1; }}
/* échéances au-delà de la semaine : bas de la colonne, 3 lignes au plus */
.echeances {{ flex:none; border-top:3px solid #000; padding-top:10px; margin-top:8px; }}
.ech-titre {{ font-size:22px; font-weight:800; text-transform:uppercase; letter-spacing:1px; margin-bottom:4px; }}
.fit-ech {{ max-height:116px; }}
.ech-liste li {{ display:grid; grid-template-columns:150px 1fr auto; gap:10px; align-items:baseline;
  font-size:26px; line-height:1.2; padding:2px 0; }}
.ech-liste li b {{ font-weight:800; white-space:nowrap; }}
.ech-liste li span {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.ech-liste small {{ font-size:21px; font-weight:600; white-space:nowrap; }}
ul {{ list-style:none; }}
/* météo : bandeau sous la date */
.meteo {{ display:flex; align-items:center; justify-content:space-between; gap:40px;
  border-top:6px solid #000; border-bottom:3px solid #000; padding:14px 0; }}
.auj {{ display:flex; align-items:center; gap:14px; }}
.big {{ font-size:92px; font-weight:800; letter-spacing:-4px; line-height:1; }}
.ajinfo {{ font-size:24px; font-weight:600; line-height:1.3; margin-left:10px; }}
.ajinfo b {{ display:block; font-size:32px; font-weight:800; }}
.ajinfo .ajsmall {{ font-size:21px; font-weight:500; }}
.semaine {{ display:flex; }}
.mj {{ width:104px; text-align:center; }}
.mj + .mj {{ border-left:2px solid #000; }}
.mj svg {{ display:block; margin:2px auto; }}
.mjnom {{ font-size:22px; font-weight:800; }}
.mjtemp {{ font-size:21px; }}
.mjtemp b {{ font-weight:800; }}
.mjpluie {{ font-size:17px; font-weight:700; height:20px; }}
/* tâches */
.today li {{ display:flex; gap:16px; align-items:flex-start; font-size:34px; font-weight:600;
  line-height:1.2; padding:9px 0; }}
.today li.fait {{ font-weight:400; text-decoration:line-through; }}
.today em {{ font-style:normal; font-size:22px; font-weight:700; border:2px solid #000;
  padding:1px 8px; margin-left:10px; vertical-align:middle; white-space:nowrap; }}
.grp em {{ font-style:normal; font-size:19px; font-weight:700; border:2px solid #000;
  padding:0 6px; margin-left:8px; vertical-align:middle; white-space:nowrap; }}
em.urgent {{ background:#000; color:#fff; }}
.box {{ flex:none; width:32px; height:32px; border:3px solid #000; margin-top:3px;
  display:inline-flex; align-items:center; justify-content:center; font-size:24px; font-weight:800; }}
.grp {{ display:grid; grid-template-columns:150px 1fr; padding:9px 0; border-bottom:2px solid #000; }}
.grp:last-child {{ border-bottom:none; }}
.gday {{ font-size:28px; font-weight:800; line-height:1.25; }}
.gday small {{ font-size:22px; font-weight:500; margin-left:6px; }}
.grp li {{ font-size:28px; line-height:1.25; padding:1px 0; }}
.recur {{ width:.72em; height:.72em; margin-left:.3em; vertical-align:-.02em; }}
/* courses */
.courses li {{ display:flex; gap:14px; align-items:center; font-size:30px; line-height:1.2; padding:7px 0; }}
.courses .box {{ width:26px; height:26px; margin:0; }}
/* santé */
.pnow {{ font-size:26px; font-weight:600; line-height:1; }}
.pnow b {{ font-size:60px; font-weight:800; letter-spacing:-2px; }}
.pvar {{ font-size:22px; margin-top:8px; }}
.pvar b {{ font-size:26px; font-weight:800; }}
.pquand {{ font-size:20px; margin:2px 0 10px; }}
.pcourbe, .actbarres {{ display:block; }}
.plegende {{ display:flex; justify-content:space-between; font-size:19px; margin-top:6px; }}
.actpas {{ font-size:26px; font-weight:700; line-height:1; }}
.actpas b {{ font-size:60px; font-weight:800; letter-spacing:-2px; }}
.col-sante > div:first-child h2.sub {{ margin-top:0; padding-top:0; border-top:none; }}
.actkm {{ font-size:22px; margin:6px 0 12px; }}
footer {{ font-size:20px; margin-top:8px; display:flex; justify-content:space-between; align-items:center; }}
footer span:only-child {{ margin-left:auto; }}
.batt {{ display:flex; align-items:center; gap:10px; }}
.batt b {{ font-weight:800; border:2px solid #000; padding:0 6px; }}
</style></head><body>
<header><h1>{JOURS[now.weekday()]} {now.day} {MOIS[now.month - 1]}</h1>
  <div class="city">{e(CITY)}</div></header>
{_bloc_meteo(meteo)}
<main>
  <section>{_bloc_taches(data, today)}</section>
  <section class="col-courses">{_bloc_courses(data)}</section>
  {f'<section class="col-sante">{bloc_sante}</section>' if bloc_sante else ""}
</main>
<footer>{_batterie(batterie)}<span>Mis à jour à {now:%H:%M}</span></footer>
<script>{FIT_JS}</script>
</body></html>"""


def render_png(page_html):
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.environ.get("CHROME_PATH") or None,
            args=["--font-render-hinting=none"],
        )
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        page.set_content(page_html, wait_until="load")
        shot = page.screenshot(type="png")
        browser.close()
    img = Image.open(io.BytesIO(shot)).convert("L")  # gris 8 bits, obligatoire
    if ROTATE:
        img = img.rotate(ROTATE, expand=True)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()

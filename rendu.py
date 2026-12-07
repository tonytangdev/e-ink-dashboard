"""Page HTML du dashboard (paysage, 3 colonnes) et conversion en PNG pour la Kindle."""

import html
import io
import os
from datetime import datetime

from PIL import Image
from playwright.sync_api import sync_playwright

from donnees import taches_par_jour
from meteo import icon, label

# Kindle Paperwhite 4 : 1072 x 1448 en portrait -> 1448 x 1072 en paysage.
WIDTH, HEIGHT = 1448, 1072
# ROTATE=90 (ou 270) : tourne l'image pour une Kindle restée en portrait.
ROTATE = int(os.environ.get("ROTATE", "0"))
CITY = os.environ.get("METEO_CITY", "Paris")

JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
JOURS_COURTS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]

e = html.escape
t = lambda v: f"{round(v)}°"


def _bloc_meteo(meteo):
    if meteo is None:
        return '<div class="vide">Météo indisponible</div>'
    cur, d = meteo["current"], meteo["daily"]
    rain0 = d["precipitation_probability_max"][0] or 0
    rows = ""
    for i in range(1, len(d["time"])):
        day = datetime.fromisoformat(d["time"][i])
        rain = d["precipitation_probability_max"][i] or 0
        rows += f"""<div class="mrow">
          <div class="mday">{JOURS_COURTS[day.weekday()]}<small>{day.day}</small></div>
          <div>{icon(d["weather_code"][i], 58)}</div>
          <div class="mrain">{f"{rain}%" if rain >= 20 else ""}</div>
          <div class="mtemp"><b>{t(d["temperature_2m_max"][i])}</b><span>{t(d["temperature_2m_min"][i])}</span></div>
        </div>"""
    return f"""
    <div class="now">
      {icon(cur["weather_code"], 132)}
      <div class="big">{t(cur["temperature_2m"])}</div>
    </div>
    <div class="nowinfo"><b>{label(cur["weather_code"])}</b>
      Ressenti {t(cur["apparent_temperature"])} · Vent {round(cur["wind_speed_10m"])} km/h</div>
    <div class="minmax">{t(d["temperature_2m_max"][0])} / {t(d["temperature_2m_min"][0])}
      · Pluie {rain0}%</div>
    <div class="mlist">{rows}</div>"""


# Petite flèche circulaire pour les tâches récurrentes (SVG : rendu identique partout)
RECUR = ('<svg class="recur" viewBox="0 0 24 24"><path d="M20 12a8 8 0 1 1-2.6-5.9" fill="none" '
         'stroke="#000" stroke-width="3" stroke-linecap="round"/><path d="M21 3v6h-6z" fill="#000"/></svg>')


def _texte(x):
    return e(x["texte"]) + (RECUR if x.get("recurrente") else "")


def _bloc_taches(data, today):
    groupes = ""
    for jour, taches in taches_par_jour(data, today):
        if jour == today:
            continue
        if not taches:
            continue
        nom = "Demain" if (jour - today).days == 1 else JOURS_COURTS[jour.weekday()]
        items = "".join(f'<li data-item>{_texte(x)}</li>' for x in taches)
        groupes += f"""<div class="grp" data-group>
          <div class="gday">{nom}<small>{jour.day}</small></div><ul>{items}</ul></div>"""

    auj = taches_par_jour(data, today)[0][1]
    if auj:
        items = "".join(
            f'<li data-item class="{"fait" if x.get("fait") else ""}">'
            f'<span class="box">{"✓" if x.get("fait") else ""}</span>'
            f'<span>{_texte(x)}{" <em>en retard</em>" if x.get("retard") else ""}</span></li>'
            for x in auj)
        today_html = f'<ul class="today">{items}</ul>'
    else:
        today_html = '<div class="vide">Rien de prévu aujourd’hui</div>'

    return f"""
    <h2>Aujourd’hui</h2>
    <div class="fit fit-today" data-fit>{today_html}</div>
    <h2 class="sub">Cette semaine</h2>
    <div class="fit fit-week" data-fit>{groupes or '<div class="vide">Rien de prévu</div>'}</div>"""


def _bloc_courses(data):
    items = [c for c in data["courses"] if not c.get("fait")]
    if not items:
        return '<h2>Courses</h2><div class="vide">Liste vide</div>'
    lis = "".join(f'<li data-item><span class="box"></span>{e(c["texte"])}</li>' for c in items)
    return f'<h2>Courses <small>{len(items)}</small></h2><div class="fit" data-fit><ul class="courses">{lis}</ul></div>'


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


def build_html(meteo, data, now):
    today = now.date()
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
html,body {{ width:{WIDTH}px; height:{HEIGHT}px; background:#fff; color:#000; overflow:hidden;
  font-family:"Inter","DejaVu Sans",sans-serif; -webkit-font-smoothing:none; }}
body {{ padding:44px 52px 36px; display:flex; flex-direction:column; }}
header {{ display:flex; justify-content:space-between; align-items:baseline;
  border-bottom:6px solid #000; padding-bottom:16px; }}
header h1 {{ font-size:54px; font-weight:800; letter-spacing:-1px; }}
header .city {{ font-size:30px; font-weight:500; }}
main {{ flex:1; min-height:0; display:grid; grid-template-columns:380px 1fr 330px; padding-top:26px; }}
main > section {{ min-height:0; display:flex; flex-direction:column; padding:0 36px; }}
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
.fit-week, section:last-child .fit {{ flex:1; }}
ul {{ list-style:none; }}
/* météo */
.now {{ display:flex; align-items:center; gap:14px; margin-top:-8px; }}
.big {{ font-size:128px; font-weight:800; letter-spacing:-5px; line-height:1; }}
.nowinfo {{ font-size:25px; font-weight:500; line-height:1.4; }}
.nowinfo b {{ display:block; font-size:34px; font-weight:800; }}
.minmax {{ font-size:27px; font-weight:600; padding:12px 0; margin:14px 0 4px;
  border-top:3px solid #000; border-bottom:3px solid #000; }}
.mrow {{ display:grid; grid-template-columns:110px 70px 1fr 120px; align-items:center;
  height:84px; border-bottom:2px solid #000; }}
.mrow:last-child {{ border-bottom:none; }}
.mday {{ font-size:32px; font-weight:800; }}
.mday small {{ font-size:22px; font-weight:500; margin-left:6px; }}
.mrain {{ font-size:23px; font-weight:700; text-align:right; padding-right:8px; }}
.mtemp {{ text-align:right; font-size:32px; }}
.mtemp b {{ font-weight:800; }}
.mtemp span {{ font-size:27px; margin-left:10px; }}
/* tâches */
.today li {{ display:flex; gap:16px; align-items:flex-start; font-size:34px; font-weight:600;
  line-height:1.2; padding:9px 0; }}
.today li.fait {{ font-weight:400; text-decoration:line-through; }}
.today em {{ font-style:normal; font-size:22px; font-weight:700; border:2px solid #000;
  padding:1px 8px; margin-left:10px; vertical-align:middle; white-space:nowrap; }}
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
footer {{ font-size:20px; text-align:right; margin-top:10px; }}
</style></head><body>
<header><h1>{JOURS[now.weekday()]} {now.day} {MOIS[now.month - 1]}</h1>
  <div class="city">{e(CITY)}</div></header>
<main>
  <section>{_bloc_meteo(meteo)}</section>
  <section>{_bloc_taches(data, today)}</section>
  <section>{_bloc_courses(data)}</section>
</main>
<footer>Mis à jour à {now:%H:%M}</footer>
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

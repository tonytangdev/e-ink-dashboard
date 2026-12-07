# Dashboard e-ink pour Kindle

Un écran en **paysage** pour la Kindle Paperwhite 4 (1448 × 1072, gris 8 bits), en trois colonnes :

- **Météo** : maintenant + 6 jours, via Open-Meteo (gratuit, sans clé)
- **Tâches** : aujourd’hui (avec les tâches en retard) + les 7 prochains jours
- **Liste de courses**

Les tâches et les courses se modifient depuis le téléphone ou l'ordi, n'importe où grâce à Tailscale (étape 4).

![aperçu](apercu.png)

Le serveur tourne sur n'importe quelle machine Linux ou macOS allumée en permanence (PC, mini-PC, Raspberry Pi…), sur le même réseau que la Kindle.

## 1. Installer

```bash
git clone https://github.com/tonytangdev/e-ink-dashboard && cd e-ink-dashboard
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install --with-deps chromium   # sur macOS : sans --with-deps
cp config.env.exemple config.env    # puis régler ville / coordonnées / port
```

Police conseillée : Inter (`sudo apt install fonts-inter` sur Debian/Ubuntu). Sinon, DejaVu Sans est utilisée.

## 2. Tester

```bash
./start.sh --once test.png --mock   # données factices
./start.sh --once test.png          # vraies données
./start.sh                          # serveur : http://localhost:8080/
```

## 3. Démarrage automatique

Le serveur écoute sur toutes les interfaces : la Kindle l'atteint via l'IP locale de la machine. Donne-lui une IP fixe (réservation DHCP sur la box), sinon l'URL côté Kindle peut changer.

Exemple sous Linux avec un service systemd utilisateur, `~/.config/systemd/user/e-ink-dashboard.service` :

```ini
[Unit]
Description=Dashboard e-ink Kindle
After=network-online.target

[Service]
WorkingDirectory=%h/e-ink-dashboard
ExecStart=%h/e-ink-dashboard/start.sh
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now e-ink-dashboard
sudo loginctl enable-linger $USER   # démarre au boot, sans session ouverte
journalctl --user -u e-ink-dashboard -f   # logs
```

Si un pare-feu est actif, ouvrir le port (8080 par défaut) pour le réseau local.

## 4. Accès depuis le téléphone / l'ordi avec Tailscale

Installer Tailscale sur la machine du serveur, sur le téléphone et sur l'ordi, avec le même compte. Puis, sur le serveur :

```bash
tailscale serve --bg 8080
```

La page d'édition est alors sur `https://<nom-de-la-machine>.<ton-tailnet>.ts.net/` (l'adresse exacte est affichée par `tailscale serve status`). Elle n'est accessible qu'aux appareils de ton tailnet, jamais depuis Internet. HTTPS est nécessaire pour installer la PWA : sur le téléphone, « Ajouter à l'écran d'accueil ».

> La première fois, Tailscale peut demander d'activer HTTPS et MagicDNS dans la console d'administration : suivre le lien affiché.

Sans `serve` : `http://<nom-de-la-machine>:8080/` (MagicDNS) ou `http://100.x.y.z:8080/`, mais sans PWA.

La Kindle n'a pas besoin de Tailscale : elle utilise l'IP locale du serveur (étape 5).

## 5. Côté Kindle : kindle-dash (recommandé pour la batterie)

[kindle-dash](https://github.com/pascalw/kindle-dash) arrête l'interface de la Kindle, télécharge l'image, l'affiche, puis **met la Kindle en veille profonde (suspend to RAM, Wi-Fi coupé)** jusqu'au prochain rafraîchissement. Avec KOReader, la Kindle reste allumée en permanence : c'est beaucoup plus gourmand.

La version officielle est faite pour la Kindle 4 et ne marche pas telle quelle sur Paperwhite (pas de `/etc/init.d/framework`, réveil RTC différent, voir [l'issue #25](https://github.com/pascalw/kindle-dash/issues/25)). Le dossier `kindle/` contient une version corrigée :

| Fichier                         | Rôle                                                                 |
|---------------------------------|----------------------------------------------------------------------|
| `kindle/dash.sh`                | boucle adaptée Paperwhite (upstart, `wakealarm`, éclairage à 0, détaché de KUAL) |
| `kindle/local/env.sh`           | **réglages** : URL du serveur, horaires (cron), fuseau               |
| `kindle/local/fetch-dashboard.sh` | télécharge `DASH_URL` ; en cas d'erreur, l'écran garde l'ancienne image |
| `kindle/Dashboard.sh`           | lanceur : apparaît comme un livre « Dashboard » (comme `KOReader.sh`) |
| `kindle/kual/`                  | bouton « Lancer le dashboard » dans KUAL (si KUAL est installé)      |
| `kindle/preparer.sh`            | récupère la release officielle (binaires ARM `next-wakeup` et `xh`) et assemble `kindle/dist/` |

Prérequis : Kindle jailbreakée (scriptlets dans la bibliothèque, comme `KOReader.sh`), Wi-Fi configuré, et `ROTATE=90` dans `config.env` (l'image doit être en 1072 × 1448, `eips` ne la tourne pas). Une IP fixe pour le PC est fortement conseillée.

1. Sur l'ordi : copier `kindle/local/env.sh` en `kindle/local/env.perso.sh` (non versionné) et y régler `DASH_URL` (IP du PC + port), `REFRESH_SCHEDULE`, `TIMEZONE`. Puis `./kindle/preparer.sh`.
2. Brancher la Kindle en USB : `COPYFILE_DISABLE=1 rsync -rt --no-perms kindle/dist/dashboard/ /Volumes/Kindle/dashboard/ && cp kindle/dist/documents/Dashboard.sh /Volumes/Kindle/documents/` (le dossier `local/` contient tes réglages).
3. Éjecter, puis ouvrir le « livre » **Dashboard** dans la bibliothèque. L'interface s'arrête, l'image s'affiche, et la Kindle s'endort ~10 s après.
4. Journal : `dashboard/logs/dash.log` (niveau de batterie à chaque réveil).

Réglages :
- `REFRESH_SCHEDULE="0 6-22 * * *"` : toutes les heures de 6 h à 22 h, puis veille jusqu'au matin (remplace `REFRESH_SECONDS` / `NIGHT_*`, qui ne servent plus qu'au mode TRMNL).
- `FULL_DISPLAY_REFRESH_RATE=4` : un rafraîchissement complet (flash) toutes les 4 mises à jour.

À savoir :
- **Pour arrêter** : maintenir le bouton marche ~20 s jusqu'au redémarrage ; la Kindle revient sur son interface normale (le dashboard ne se relance pas tout seul). Ou en SSH pendant les 10 s d'éveil : `/mnt/us/dashboard/stop.sh`.
- Pendant la veille, la Kindle ne répond ni au réseau ni au port USB : pour recopier des fichiers, l'arrêter d'abord.
- Sur certains modèles, la Kindle ne charge pas pendant la veille profonde ([issue #18](https://github.com/pascalw/kindle-dash/issues/18)) : pour recharger, l'arrêter.
- Si le serveur ne répond pas (PC éteint), la Kindle garde l'image précédente et réessaie au créneau suivant.

## 5 bis. Alternative : KOReader + plugin TRMNL

Plus simple (pas de veille), mais la Kindle reste allumée : la batterie dure beaucoup moins.

Pas besoin de compte TRMNL : le plugin parle directement à ce serveur.

1. Télécharger https://github.com/usetrmnl/trmnl-koreader
2. Mettre n'importe quel texte dans `trmnl.koplugin/apikey.txt` (la clé n'est pas vérifiée).
3. Copier `trmnl.koplugin` dans `koreader/plugins/` sur la Kindle, puis redémarrer KOReader.
4. **Mettre KOReader en paysage** (menu du haut → icône écran → Rotation).
   Si tu préfères garder la Kindle en portrait, mets `ROTATE=90` (ou `270`) dans `config.env` : l'image sera tournée.
5. Outils → TRMNL Display → Configure TRMNL
   - Base URL : `http://IP-DU-PC:8080`
   - Activer « Use server refresh interval »
6. Outils → TRMNL Display → Fetch screen now, puis Enable auto-refresh.
7. Pour que l'écran reste affiché : Outils → Plus d'outils → Keep alive, et désactiver la mise en veille automatique.

Pour la batterie : éclairage à zéro, intervalle long (`REFRESH_SECONDS`), pas de mise à jour la nuit (`NIGHT_START` / `NIGHT_END`).

## Fonctionnement

| Route          | Rôle                                                         |
|----------------|--------------------------------------------------------------|
| `/`            | Page d'édition des tâches et des courses (téléphone)        |
| `/api/display` | Route TRMNL : fabrique l'image et donne l'intervalle        |
| `/dash.png`    | Image toute neuve, pour kindle-dash                          |
| `/kindle.png`  | Dernière image générée                                       |
| `/preview`     | Le dashboard en HTML, pour retoucher le design au navigateur |
| `/api/data`    | GET / POST des données (JSON)                                |

- Les données sont dans `data.json` (créé au premier ajout).
- **Tâches récurrentes** : règle iCalendar `RRULE` (RFC 5545), la date de la tâche servant de `DTSTART`. La page d'édition propose les cas courants (tous les jours, du lundi au vendredi, chaque semaine, toutes les 2 semaines, chaque mois, chaque année) et une saisie libre, par exemple `FREQ=MONTHLY;BYDAY=-1FR` (dernier vendredi du mois) ou `FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20270630`. `FREQ` doit être `DAILY`, `WEEKLY`, `MONTHLY` ou `YEARLY`. Chaque occurrence se coche séparément. Une occurrence manquée ne reste pas « en retard », sinon une tâche quotidienne s'empilerait. Sur la Kindle, elles sont marquées d'un ↻. Les combinaisons de règles que la description française ne sait pas décrire exactement (`BYSETPOS`, `BYMONTH`…) sont affichées en RRULE brute.
- **Ajouter une tâche** : bouton « + Nouvelle tâche » (écran séparé de la liste : jour, répétition, aperçu des prochaines dates).
- **Modifier une tâche** : la toucher dans la liste ; Supprimer est dans cet écran (avec « Annuler » pendant quelques secondes). Pour une tâche récurrente, c'est toute la série qui est modifiée ; les occurrences déjà cochées restent cochées.
- **Courses habituelles** : chaque produit ajouté est gardé dans un historique (`historique` dans `data.json`, avec le nombre d'achats). La section « Racheter » les remet dans la liste d'un toucher (les plus fréquents d'abord) ; « Gérer » permet d'en oublier. Pendant la saisie, des suggestions apparaissent (sans tenir compte des accents).
- Une tâche passée et non faite remonte dans « Aujourd'hui » avec l'étiquette *en retard*.
- Les tâches faites restent barrées le jour même, puis disparaissent de l'écran.
- Si une liste est trop longue, elle est coupée avec « + N autres ».
- Si la météo est en panne, le reste du dashboard s'affiche quand même.
- Pas de mot de passe : accessible seulement sur ton réseau local et ton tailnet. Ne jamais l'ouvrir sur Internet (pas de redirection de port sur la box, pas de `tailscale funnel`).

PWA : `static/sw.js` (service worker, « réseau d'abord » : hors ligne, l'app s'ouvre avec les dernières données en lecture seule), manifeste servi par `server.py`, icônes générées par `python outils/icones.py`.

Fichiers : `server.py` (HTTP), `rendu.py` (page + PNG), `meteo.py`, `donnees.py`, `editeur.html`, `kindle/` (kindle-dash pour Paperwhite).

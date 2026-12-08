# Dashboard e-ink pour Kindle

Un écran en **paysage** pour la Kindle Paperwhite 4 (1448 × 1072, gris 8 bits) :

- **Météo**, en bandeau sous la date : aujourd'hui en détail, les 6 jours suivants en symboles (Open-Meteo, gratuit, sans clé)
- **Tâches** : aujourd’hui (avec les tâches en retard) + les 7 prochains jours
- **Liste de courses**
- **Santé** (optionnel, via Health Connect sur Android) : courbe du poids, pas et distance du jour et des 7 derniers jours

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
4. Journal : `dashboard/logs/dash.log` (niveau de batterie à chaque réveil). Le niveau est aussi envoyé au serveur (`/dash.png?batterie=84`) et affiché en bas à gauche du dashboard, avec « à recharger » sous 15 %.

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

## Santé (optionnel) : poids, pas et distance via Health Connect (Android)

- **Poids** (colonne Santé) : dernière pesée, variation et courbe sur `POIDS_JOURS` jours (30 par défaut).
- **Activité** (sous le poids) : pas et km du jour, barres des pas sur 7 jours, avec la moyenne des 6 jours précédents en pointillés.

Les données viennent de **Health Connect** sur le téléphone (Feelfit ou toute balance, Google Fit, montre…), envoyées au serveur par l'appli [HC Webhook](https://github.com/mcnaveen/health-connect-webhook) (Play Store, ou APK gratuit sur GitHub). Le serveur n'interroge rien : il garde ce qu'il reçoit dans `sante.json`.

1. Sur le serveur, une clé secrète dans `config.env`, puis redémarrer :
   ```bash
   echo "SANTE_CLE=$(openssl rand -hex 24)" >> config.env
   ```
2. Dans les applis sources (Feelfit…), activer l'écriture dans Health Connect.
3. Dans HC Webhook, donner l'accès **Poids**, **Pas** et **Distance** dans Health Connect, puis ajouter un webhook :
   - URL : `https://<nom-de-la-machine>.<ton-tailnet>.ts.net/api/sante?cle=<SANTE_CLE>` (Tailscale, étape 4) ou `http://<IP-du-serveur>:8080/api/sante?cle=<SANTE_CLE>` (à la maison seulement). La clé peut aussi aller dans un en-tête `x-api-key` plutôt que dans l'URL.
   - types : **Weight**, **Steps**, **Distance** ; pour les pas et la distance, une résolution par tranche (ex. 60 min) avec « Count overlapping apps once », pour ne pas compter deux fois les pas vus par le téléphone et la montre ; synchro par intervalle (ex. toutes les heures)
4. Pour l'historique : une synchro manuelle avec une plage de dates (ex. les 60 derniers jours).

Sans données reçues, les blocs n'apparaissent pas. Clé refusée (401) : le journal du serveur indique les en-têtes reçus, la longueur et le début/la fin de la clé reçue (la clé n'y est jamais écrite en entier).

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
- **Échéance** (tâches sans répétition) : date limite optionnelle, choisie à l'ajout ou en modifiant une tâche existante (dans 3 jours, dans 1 semaine, fin du mois ou une date au choix). Sur la Kindle, la tâche porte l'étiquette *pour ven. 11* ; *pour aujourd’hui* et *échéance dépassée* s'affichent en noir. Une tâche avec échéance dont la date est passée reste dans « Aujourd'hui » et n'est *en retard* qu'une fois l'échéance dépassée. Les tâches avec échéance prévues au-delà des 7 prochains jours (même dans plusieurs mois) restent visibles en bas de la colonne, dans « Échéances à venir », triées par date limite avec le délai restant (*dans 6 sem.*, *dans 4 mois*).
- Les tâches faites restent barrées le jour même, puis disparaissent de l'écran.
- Si une liste est trop longue, elle est coupée avec « + N autres ».
- Si la météo est en panne, le reste du dashboard s'affiche quand même.
- Pas de mot de passe : accessible seulement sur ton réseau local et ton tailnet. Ne jamais l'ouvrir sur Internet (pas de redirection de port sur la box, pas de `tailscale funnel`).

PWA : `static/sw.js` (service worker, « réseau d'abord » : hors ligne, l'app s'ouvre avec les dernières données en lecture seule), manifeste servi par `server.py`, icônes générées par `python outils/icones.py`.

Fichiers : `server.py` (HTTP), `rendu.py` (page + PNG), `meteo.py`, `donnees.py`, `editeur.html`, `kindle/` (kindle-dash pour Paperwhite).

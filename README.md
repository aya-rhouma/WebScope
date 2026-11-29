# WebScope

Navigateur de bureau pédagogique en Python, PySide6 et Qt WebEngine.

## Démarrage

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

La fenêtre comprend des onglets placés au-dessus de la barre de requête, des icônes SVG et des commandes précédent/suivant/actualiser. Le thème clair est actif au démarrage; le bouton lune/soleil bascule entre clair et sombre, y compris pour la page d'accueil et l'affichage du corps des réponses reçues. Les pages Web externes conservent leur style. Entrez une URL complète ou un nom de domaine. Un texte sans domaine est recherché sur le Web. Un exemple de serveur local est indiqué sur la page d'accueil : `http://127.0.0.1:8000/`.

## Navigation de base

Le socle UI et WebEngine est prêt : barre d'adresse, navigation et onglets.

## Requêtes HTTP et inspection

La barre de requête comprend la méthode HTTP, l'URL, une liste d'en-têtes et le corps. Choisissez un en-tête courant (par exemple `Accept`, `Authorization`, `Content-Type` ou `Transfer-Encoding`) pour obtenir des valeurs suggérées; les deux listes restent éditables pour les valeurs et noms personnalisés. Ajoutez ou retirez les en-têtes selon la requête. Les méthodes GET, POST, PUT, PATCH, DELETE, HEAD et OPTIONS peuvent être envoyées. La réponse serveur apparaît sous le formulaire de requête et au-dessus de la page : statut, durée, en-têtes et aperçu du corps. La réponse est aussi rendue dans la zone de navigation. Le panneau HTTP Inspector sépare les détails de la requête et de la réponse en deux onglets. Les termes sans domaine lancent une recherche Web en GET. Les URL HTTP/HTTPS sont acceptées et HTTP est préservé pour `localhost` et les adresses loopback, par exemple `http://127.0.0.1:8000/`.

L'inspecteur latéral affiche les requêtes manuelles avec leur statut, durée, en-têtes et corps de réponse, ainsi que les autres requêtes observées par Qt WebEngine. Le panneau peut être masqué ou réaffiché via **Affichage**.

L'intercepteur Qt ne fournit pas les réponses HTTP ni leurs corps, et certains en-têtes ne sont pas encore présents au stade de l'interception. Une URL HTTPS est signalée comme destination HTTPS, mais le tunnel `CONNECT` ne sera visible qu'avec le proxy prévu au jour 3. L'accès direct à une URL locale fonctionne déjà sans proxy.

L'installation de PySide6 et PySide6-WebEngine est nécessaire pour lancer l'application : `python -m pip install -r requirements.txt`.

## Cache Redis

Le proxy utilise Redis pour les réponses GET/HEAD locales publiques avec
`Cache-Control: max-age` ou `public`. Le panneau **Cache** de l'inspecteur
affiche les événements MISS, HIT et REVALIDATED. Les réponses `private`,
`no-store` et les requêtes authentifiées ne sont pas mises en cache.

Redis sur `127.0.0.1:6379` est utilisé en priorité. En son absence, le proxy
emploie un cache mémoire local pour les réponses cacheables; les événements
correspondants indiquent `MEMORY_MISS` puis `MEMORY_HIT`. Ce cache disparaît au
redémarrage du proxy.

## Historique des échanges

Les échanges du proxy et les requêtes HTTP manuelles sont persistés dans
`http_history.sqlite3`. La base contient les tables `requests`, `responses`,
`transactions` et `cache_events`. L'onglet **History** de l'inspecteur affiche
les 500 communications les plus récentes, y compris après un redémarrage de
l'application.

## Détails de l'inspection HTTP

L'HTTP Inspector affiche maintenant, lorsqu'ils sont disponibles, la méthode,
l'URL, la version HTTP, les en-têtes et le corps de la requête, puis le statut
(avec son libellé), les en-têtes et le corps de la réponse. Les événements
transitant par le proxy indiquent aussi l'origine, la taille du corps et la
durée mesurée. Les erreurs amont et les réponses HTTP courantes (notamment
404, 500 et 502) restent visibles avec leur code et leur contenu; les champs
non accessibles sont signalés comme indisponibles.

## Serveur local et proxy

Le serveur local FastAPI et le proxy HTTP minimal sont disponibles.

```powershell
python -m uvicorn server_app:app --host 127.0.0.1 --port 8000
python proxy_server.py
python main.py
```

Pour effectuer le test dans WebScope, ouvrez :

```text
http://127.0.0.1:8000/tests
```

Cette page charge ses fichiers HTML, CSS, JavaScript et SVG depuis le serveur
local, puis déclenche des requêtes GET, POST et 404 directement depuis le
navigateur créé par l'application.

### Tester FixIt Campus avec WebScope

Les commandes suivantes lancent FixIt sur le port `8010` et WebScope avec son
proxy sur le port `8888`. Ouvrez deux fenêtres PowerShell et gardez-les
ouvertes pendant les essais. Dans le premier terminal, placez-vous à la racine
du dossier `FixItCampus`; dans le second, à la racine du projet WebScope.

Dans la première fenêtre, démarrez FixIt :

```powershell
$env:FIXIT_DATABASE = "$env:TEMP\fixit-campus-webscope.sqlite3"
$env:FIXIT_UPLOAD_DIR = "$env:TEMP\fixit-campus-webscope-uploads"
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8010
```

Dans la seconde fenêtre, démarrez WebScope :

```powershell
.\.venv\Scripts\Activate.ps1
python main.py
```

Pour inspecter les réponses des appels effectués par les formulaires du vrai
site, ouvrez `http://fixit.test/`. Cet alias est routé par le proxy vers FixIt
sur `127.0.0.1:8010`; son nom évite le contournement du proxy par Chromium pour
les requêtes loopback. Il permet à l'inspecteur d'associer les réponses du
proxy aux appels Fetch du site. Pour les essais manuels des méthodes, ouvrez
`http://fixit.test/api/demo/resource`. Le cache se teste à
`http://fixit.test/api/demo/cache`, et l'en-tête `Accept` à
`http://fixit.test/api/demo/accept-html`. FixIt conserve ses données de
démonstration dans les fichiers définis sous `$env:TEMP`. Redis est facultatif;
le proxy passe au cache mémoire s'il n'est pas disponible.

Les rapports des essais FixIt sont conservés avec le dossier FixItCampus,
qui reste séparé de ce dépôt WebScope.

## Validation et démonstration

Les tâches finales couvrent les scénarios suivants :

- navigation HTTPS réelle : les métadonnées accessibles sont affichées, sans
  déchiffrement du contenu TLS ;
- navigation locale sur `http://127.0.0.1:8000/` ;
- opérations GET, POST, PUT, PATCH, DELETE, HEAD et OPTIONS ;
- inspection des en-têtes et corps sur les réponses locales ;
- transfert via le proxy local sur `127.0.0.1:8888` ;
- démonstration Redis MISS puis HIT pour une réponse fraîche ;
- revalidation avec `ETag`/`If-None-Match` lorsque disponible ;
- persistance SQLite après fermeture et redémarrage de l'application ;
- finalisation du thème clair/sombre, des onglets et du panneau inspecteur.

### Vérification automatisée

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Les tests couvrent les pages locales, les endpoints CRUD, les réponses 404,
les règles de cache Redis simulées, le schéma SQLite et la lecture après
réouverture de la base.

### Déroulé de démonstration

1. Démarrer Redis sur `127.0.0.1:6379` si ce service est disponible.
2. Lancer `python main.py`. L'application démarre automatiquement FastAPI et
   le proxy lorsqu'ils ne sont pas déjà actifs.
3. Ouvrir un site HTTPS réel pour montrer les métadonnées accessibles.
4. Ouvrir `http://127.0.0.1:8000/`, puis `http://127.0.0.1:8000/api/products`.
5. Recharger `/api/products` avec `Cache-Control: no-cache` retiré de la
   requête : le premier échange est `MISS`, le suivant `HIT` tant que la
   réponse reste fraîche.
6. Utiliser `Cache-Control: no-store` pour contourner le cache.
7. Exécuter un POST, puis PUT et DELETE sur les produits depuis la barre
   HTTP; ouvrir l'onglet 404 ou `/not-found` pour vérifier le code d'erreur.
8. Ouvrir les onglets Requête, Réponse, Cache et History dans l'inspecteur.
9. Fermer puis relancer l'application pour montrer que l'historique SQLite est
   conservé.

### Dépannage

- Si Redis n'est pas disponible, le proxy utilise son cache mémoire pour les
  réponses cacheables; l'application reste utilisable.
- Si le proxy ou FastAPI était déjà démarré, l'application réutilise le service
  existant sur les ports `8888` et `8000`.
- Les erreurs réseau, 404 et 502 sont affichées avec leur statut et leur corps
  lorsque celui-ci est disponible.

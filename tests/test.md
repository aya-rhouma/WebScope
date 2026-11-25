# Guide de test HTTP - WebScope

## Préparation

1. Depuis le dossier du projet, lancer le serveur FastAPI :

   ```powershell
   python -m uvicorn server_app:app --host 127.0.0.1 --port 8000
   ```

2. Dans un second terminal, lancer le proxy :

   ```powershell
   python proxy_server.py
   ```

3. Lancer l'application :

   ```powershell
   python main.py
   ```

Redis est facultatif. Pour tester le cache, démarrer Redis sur `127.0.0.1:6379` avec :

```powershell
redis-server
```

## Page principale de test

**Requête :** `GET http://127.0.0.1:8000/tests`

**Réponse attendue :**

- Statut : `200 OK`
- Type : `text/html`
- Page contenant le titre `Cas de test HTTP réel`
- Chargement des fichiers CSS, JavaScript, SVG, TXT, JSON et XML

Vérifier dans l'inspecteur la méthode, l'URL, les en-têtes, le corps et la durée.

## Fichiers statiques

| Requête URL | Méthode | Réponse attendue |
|---|---|---|
| `http://127.0.0.1:8000/tests/assets/style.css` | GET | `200 OK`, type `text/css` |
| `http://127.0.0.1:8000/tests/assets/app.js` | GET | `200 OK`, type JavaScript |
| `http://127.0.0.1:8000/tests/assets/link.svg` | GET | `200 OK`, type `image/svg+xml` |
| `http://127.0.0.1:8000/tests/assets/sample.txt` | GET | `200 OK`, type `text/plain`, texte lisible |
| `http://127.0.0.1:8000/tests/assets/sample.json` | GET | `200 OK`, type `application/json`, projet `WebScope` |
| `http://127.0.0.1:8000/tests/assets/sample.xml` | GET | `200 OK`, contenu XML valide |

## Endpoints CRUD

### Lire les produits

**Requête :**

```text
GET http://127.0.0.1:8000/api/products
```

**Réponse attendue :** `200 OK`, JSON contenant une propriété `products`, en-tête `Cache-Control: public, max-age=30`.

### Créer un produit

**Requête :**

```text
POST http://127.0.0.1:8000/api/products
Content-Type: application/json

{"name":"Produit navigateur","price":25.5}
```

**Réponse attendue :** `201 Created`, objet JSON contenant `id`, `name` et `price`.

Conserver l'identifiant retourné pour les tests suivants.

### Lire un produit

**Requête :**

```text
GET http://127.0.0.1:8000/api/products/{id}
```

**Réponse attendue :** `200 OK` pour un identifiant existant.

### Modifier un produit

**Requête :**

```text
PUT http://127.0.0.1:8000/api/products/{id}
Content-Type: application/json

{"name":"Produit modifié","price":30}
```

**Réponse attendue :** `200 OK`, objet JSON contenant les nouvelles valeurs.

### Supprimer un produit

**Requête :**

```text
DELETE http://127.0.0.1:8000/api/products/{id}
```

**Réponse attendue :** `204 No Content`, sans corps.

Relire l'identifiant supprimé :

```text
GET http://127.0.0.1:8000/api/products/{id}
```

**Réponse attendue :** `404 Not Found`.

## Tests d'erreur

| Cas | Requête | Réponse attendue |
|---|---|---|
| Route absente | `GET /404-test` | `404 Not Found` |
| Produit absent | `GET /api/products/999999` | `404 Not Found`, détail `Produit introuvable` |
| Route locale absente | `GET /not-found` | `404 Not Found`, détail `Ressource locale introuvable` |
| JSON invalide | `POST /api/products` avec `{"name":` | `422 Unprocessable Entity` |

## Tests du cache Redis

### Premier chargement - MISS

1. Vider Redis ou attendre l'expiration :

   ```powershell
   redis-cli FLUSHDB
   ```

2. Envoyer :

   ```text
   GET http://127.0.0.1:8000/api/products
   ```

**Réponse attendue :**

- Statut : `200 OK`
- Cache : `MISS`
- Origine : serveur
- Corps JSON contenant les produits

### Deuxième chargement - HIT

Avant le délai de 30 secondes, renvoyer exactement la même URL.

**Réponse attendue :**

- Statut : `200 OK`
- Cache : `HIT`
- Origine : cache
- Même corps JSON

### Contournement du cache

Ajouter dans WebScope :

```text
Cache-Control: no-store
```

Puis envoyer de nouveau :

```text
GET http://127.0.0.1:8000/api/products
```

**Réponse attendue :** `BYPASS` ou accès serveur, selon la réponse du proxy.

## Tests ETag

### Obtenir l'ETag

**Requête :**

```text
GET http://127.0.0.1:8000/api/etag
```

**Réponse attendue :** `200 OK`, en-tête `ETag: "myhttp-etag-v1"`, corps JSON.

### Requête conditionnelle

**Requête :**

```text
GET http://127.0.0.1:8000/api/etag
If-None-Match: "myhttp-etag-v1"
```

**Réponse attendue :** `304 Not Modified`, sans corps, avec l'ETag conservé.

## Test du proxy

Ouvrir dans WebScope :

```text
http://127.0.0.1:8000/tests
```

Le terminal du proxy doit afficher une ligne comparable à :

```text
[proxy] GET http://127.0.0.1:8000/tests
```

Vérifier dans l'inspecteur :

- Méthode
- URL
- Version HTTP
- En-têtes de requête
- Corps de requête
- Statut
- En-têtes de réponse
- Corps de réponse
- Durée
- Origine serveur ou cache
- Adresse du proxy

### Page spécialisée du proxy

**Requête :**

```text
http://127.0.0.1:8000/tests/proxy
```

Sans cookie de session, la réponse doit être :

```text
403 Forbidden
Connexion requise
```

Ouvrir ensuite la page publique de connexion :

```text
http://127.0.0.1:8000/tests/proxy/login
```

Se connecter avec `demo` / `proxy123`, puis retourner sur :

```text
http://127.0.0.1:8000/tests/proxy
```

La page doit alors répondre `200 OK`.

Cette page charge ses propres fichiers dans :

```text
tests/proxy/index.html
tests/proxy/assets/style.css
tests/proxy/assets/app.js
tests/proxy/assets/sample.json
tests/proxy/assets/proxy.svg
```

Utiliser les boutons de la page pour tester séparément HTML, CSS, JavaScript,
JSON, SVG, les produits, une réponse 404 et le contournement `no-store`.

Pour chaque bouton, vérifier :

- le statut HTTP ;
- le corps retourné ;
- le type de contenu ;
- `X-MyHTTP-Cache` ;
- `X-MyHTTP-Origin` ;
- `X-MyHTTP-Proxy` ;
- `X-MyHTTP-Duration-Ms` ;
- la présence ou l'absence du cache Redis.

### Tests avec cookies et authentification

Sur la page `tests/proxy`, utiliser le groupe **Authentification et cookies** :

1. Cliquer sur **Connexion + cookie**.
   - Requête : `POST /api/login`
   - Identifiants : `demo` / `proxy123`
   - Réponse attendue : `200 OK`
   - Le serveur crée un cookie `myhttp_session`.
   - Une copie JSON de la session est enregistrée dans `tests/cookies`.
2. Cliquer sur **Vérifier la session**.
   - Requête : `GET /api/session`
   - Réponse attendue : `200 OK` avec le nom d'utilisateur.
   - La requête doit contenir le cookie `myhttp_session`.
3. Appeler directement `/api/session` après suppression du cookie.
   - Réponse attendue : `403 Forbidden`.
4. Cliquer sur **Déconnexion**.
   - Requête : `POST /api/logout`
   - Réponse attendue : `200 OK`
   - Le cookie est supprimé et le fichier JSON de session est effacé.
5. Cliquer sur **Authentification proxy 407**.
   - Requête : `GET /api/proxy-auth`
   - Sans authentification : `407 Proxy Authentication Required`.
   - Avec un en-tête `Proxy-Authorization` valide : `200 OK`.

Les réponses contenant un cookie ou un en-tête `Authorization` ne doivent pas
être enregistrées dans Redis. Le navigateur utilise les cookies persistants de
Qt WebEngine, tandis que les sessions de démonstration sont conservées dans
`tests/cookies/*.json`.

### Onglet Cookies dans l'inspecteur

L'onglet **Cookies** apparaît immédiatement après **History**.

Il affiche :

- le cookie envoyé dans l'en-tête `Cookie` ;
- le contenu reçu dans `Set-Cookie` ;
- le miroir pédagogique `X-MyHTTP-Set-Cookie` ;
- le statut HTTP ;
- l'URL ;
- la méthode de la requête.

Après la connexion, sélectionner un échange `/api/login` permet de voir la
réponse `200 OK` et son `Set-Cookie`. Après `/api/session`, l'onglet montre
le cookie renvoyé au serveur. Après `/api/logout`, il montre la suppression du
cookie. Les erreurs `403` et `407` restent visibles dans les onglets
**Requête** et **Réponse**.

## Vérifier la configuration du cache

Les routes de démonstration `/tests` et `/tests/assets/...` retournent :

```text
Cache-Control: public, max-age=30
```

Dans l'inspecteur, l'onglet `Cache` doit afficher :

- `MISS` lors du premier transfert depuis Redis vers le serveur ;
- `HIT` lors du transfert suivant tant que l'entrée est fraîche ;
- `REVALIDATED` si une réponse avec ETag a été revalidée ;
- `UNAVAILABLE` si Redis n'est pas démarré ;
- `BYPASS` si la requête contient `Cache-Control: no-store`.

Le cache interne de Qt WebEngine est désactivé dans l'application afin qu'il ne
masque pas les résultats Redis.

## Test HTTPS réel

**Requête :**

```text
https://example.com
```

**Réponse attendue :**

- Chargement du site HTTPS
- Destination reconnue comme HTTPS
- Métadonnées accessibles affichées
- Corps TLS indiqué comme non observable
- Éventuelle observation du tunnel `CONNECT`

Le contenu HTTPS chiffré ne doit pas être présenté comme entièrement inspectable dans le MVP.

## Test de persistance SQLite

1. Effectuer plusieurs requêtes HTTP.
2. Vérifier les nouveaux éléments dans l'onglet `History`.
3. Fermer complètement l'application.
4. Relancer `python main.py`.
5. Vérifier que les anciens échanges restent visibles.

La base utilisée est `http_history.sqlite3`.

## Résultat global attendu

Un test est réussi lorsque :

- La requête correspond à la méthode et à l'URL indiquées.
- Le statut HTTP retourné correspond au tableau.
- Les en-têtes disponibles sont visibles.
- Les corps JSON, HTML, texte ou XML sont lisibles.
- Les erreurs restent explicites.
- Le proxy reçoit et transfère les requêtes locales.
- Redis affiche MISS puis HIT.
- SQLite conserve l'historique après redémarrage.

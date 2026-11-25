# WebScope

## Cahier des charges et plan de réalisation --- version 7 jours

**Type :** application Desktop\
**Langage principal :** Python\
**Durée cible :** 7 jours\
**Objectif :** réaliser un navigateur de recherche qui permet de
consulter des sites Web réels et des ressources locales, tout en
visualisant les échanges HTTP entre le client, le proxy, le cache et le
serveur.

------------------------------------------------------------------------

## 1. Présentation du projet

WebScope est une application Desktop pédagogique qui combine une
expérience de navigation Web et un outil d'observation des
communications HTTP.

L'utilisateur saisit une URL dans une barre de navigation, comme dans un
navigateur classique. L'application charge la ressource et présente,
dans un panneau d'inspection, les informations disponibles sur la
communication : méthode HTTP, URL, en-têtes, code de statut, durée,
source de la réponse et, lorsque le contexte le permet, corps de la
requête et de la réponse.

Le projet doit prendre en charge deux environnements :

1.  **Sites Web réels sur Internet** : navigation dans des sites publics
    en HTTP/HTTPS. Pour HTTPS, le MVP observe les métadonnées
    accessibles et le passage par le proxy, sans déchiffrer le trafic
    TLS.
2.  **Serveur local de test** : navigation vers des pages et endpoints
    locaux, par exemple `http://127.0.0.1:8000/` et
    `http://127.0.0.1:8000/api/products`. Cet environnement sert aux
    démonstrations détaillées des requêtes, réponses, en-têtes, corps,
    proxy et cache.

L'application ne doit **pas ressembler à Postman**. Son écran principal
doit rester celui d'un navigateur : barre d'adresse, boutons
précédent/suivant/actualiser, onglets et zone d'affichage des pages. Les
informations techniques sont présentées dans un inspecteur latéral ou
inférieur, et non dans un formulaire API occupant toute la fenêtre.

## 2. Objectifs pédagogiques et fonctionnels

Le projet doit permettre de :

-   rechercher et consulter des ressources Web en saisissant une URL ;
-   distinguer les principales méthodes HTTP : GET, POST, PUT, PATCH,
    DELETE, HEAD et OPTIONS ;
-   observer les en-têtes de requête et de réponse ;
-   afficher le code de statut HTTP et le temps de réponse ;
-   comprendre le rôle d'un proxy entre le client et le serveur ;
-   comprendre les notions de cache HIT, MISS et REVALIDATION ;
-   observer des directives de cache telles que `Cache-Control`, `ETag`,
    `If-None-Match` et `Last-Modified` ;
-   conserver un historique des navigations et des échanges ;
-   comparer, dans l'environnement local, une réponse obtenue depuis le
    serveur et une réponse servie depuis Redis.

## 3. Technologies retenues

  -----------------------------------------------------------------------------------
  Composant               Technologie                         Rôle
  ----------------------- ----------------------------------- -----------------------
  Langage                 Python 3.11 ou version compatible   Logique de
                                                              l'application

  Interface Desktop       PySide6 / Qt Widgets                Fenêtre, barre de
                                                              navigation, panneaux et
                                                              onglets

  Moteur de navigation    Qt WebEngine                        Affichage des vrais
                                                              sites et pages locales

  Observation des         `QWebEngineUrlRequestInterceptor`   Observer certaines
  requêtes du navigateur                                      métadonnées des
                                                              requêtes sortantes

  Client HTTP             HTTPX                               Tests et échanges HTTP
  complémentaire                                              contrôlés avec le
                                                              serveur local

  Proxy                   Proxy HTTP développé en Python      Recevoir et transférer
                                                              les requêtes

  Cache                   Redis                               Stockage temporaire des
                                                              réponses HTTP éligibles

  Historique              SQLite                              Historique,
                                                              transactions et
                                                              événements

  Serveur de test         FastAPI + Uvicorn                   Pages et endpoints HTTP
                                                              locaux

  Tests                   Pytest                              Tests unitaires et
                                                              d'intégration
  -----------------------------------------------------------------------------------

### Pourquoi ces technologies ?

-   **PySide6** fournit une interface Desktop native et permet de
    structurer les panneaux de l'application.
-   **Qt WebEngine** affiche les pages Web réelles dans l'application.
-   **Redis** joue le rôle d'un service de cache indépendant. La logique
    de cache HTTP (directives, validation, expiration et sélection des
    réponses stockables) doit être développée dans le projet : Redis ne
    l'implémente pas automatiquement.
-   **SQLite** conserve l'historique même après la fermeture de
    l'application.
-   **FastAPI** fournit un serveur local contrôlé pour les
    démonstrations.

## 4. Interface utilisateur attendue

L'interface doit évoquer un navigateur moderne et ne pas reprendre
l'organisation de Postman.

### 4.1 Barre supérieure de navigation

Elle contient :

-   boutons précédent, suivant et actualiser ;
-   barre d'adresse / recherche ;
-   bouton de lancement de la navigation ;
-   sélecteur de méthode HTTP pour les scénarios pédagogiques qui en ont
    besoin ;
-   gestion des onglets.

La saisie d'une URL doit permettre de naviguer vers un site réel ou une
ressource locale. Une URL telle que `http://127.0.0.1:8000/api/products`
doit fonctionner comme une destination de navigation.

### 4.2 Zone centrale

Elle affiche :

-   les pages HTML rendues par Qt WebEngine ;
-   les pages locales ;
-   les résultats JSON ou texte de manière lisible, si la ressource
    n'est pas une page HTML.

### 4.3 Inspecteur HTTP

Un panneau latéral ou inférieur présente les détails de l'échange
sélectionné :

-   méthode et URL ;
-   version HTTP, lorsqu'elle est disponible ;
-   code de statut et libellé ;
-   en-têtes de requête ;
-   en-têtes de réponse ;
-   corps de requête et de réponse, uniquement lorsqu'ils sont
    accessibles ;
-   durée et taille, lorsque mesurables ;
-   origine de la réponse : serveur ou cache ;
-   informations sur le passage par le proxy.

Les informations non disponibles ne doivent pas être inventées.
L'interface doit indiquer clairement lorsqu'un corps ou un en-tête n'est
pas observable.

### 4.4 Panneau inférieur

Prévoir des onglets simples :

-   **Journal des échanges** : liste chronologique des requêtes ;
-   **Cache** : événements HIT, MISS et REVALIDATION ;
-   **Proxy** : état du proxy et journaux de transfert ;
-   **Historique** : navigations précédentes.

## 5. Architecture logique

``` text
+------------------------------------------------------+
|                 WebScope                       |
|       PySide6 + Qt WebEngine + onglets                |
|                                                      |
|  Barre d'adresse / navigation                       |
|  Zone d'affichage Web                                |
|  Inspecteur HTTP                                     |
|  Journal / Cache / Proxy / Historique                |
+---------------------------+--------------------------+
                            |
                            | Requêtes du navigateur
                            v
                  +--------------------+
                  |   Proxy Python     |
                  | réception/transfer|
                  +---------+----------+
                            |
                  +---------v----------+
                  |   Cache Manager    |
                  | règles HTTP + Redis|
                  +---------+----------+
                            |
                            v
                    Serveur Web distant
                    ou serveur local

        +----------------+     +----------------+
        |     Redis      |     |    SQLite      |
        | réponses cache |     | historique/logs|
        +----------------+     +----------------+
```

### 5.1 Parcours d'une requête locale

1.  L'utilisateur saisit une URL locale dans la barre d'adresse.
2.  Qt WebEngine envoie la requête via le proxy configuré.
3.  Le proxy reçoit la requête et relève les informations disponibles :
    méthode, cible, en-têtes et corps éventuel.
4.  Le gestionnaire de cache vérifie si une réponse réutilisable existe
    dans Redis.
5.  En cas de MISS ou de revalidation nécessaire, le proxy contacte le
    serveur local.
6.  Le serveur FastAPI retourne une réponse HTTP.
7.  Le gestionnaire applique les règles de cache et stocke
    éventuellement la réponse dans Redis.
8.  Le proxy transmet la réponse au navigateur.
9.  L'application enregistre la transaction dans SQLite et l'affiche
    dans l'inspecteur.

### 5.2 Parcours d'un site HTTPS réel

1.  L'utilisateur saisit une URL HTTPS.
2.  Qt WebEngine passe par le proxy configuré.
3.  Le proxy établit un tunnel avec la méthode CONNECT.
4.  Le trafic TLS reste chiffré de bout en bout.
5.  Sans interception TLS et certificat local explicitement installé, le
    proxy ne peut pas lire les en-têtes HTTP ni le corps chiffré.
6.  L'application peut afficher les informations effectivement
    accessibles : URL, méthode observée, destination, tunnel et
    événements de connexion.

**Limite importante :** un tunnel HTTPS CONNECT n'est pas une
interception du contenu HTTP. Le projet ne doit pas prétendre afficher
les corps ou tous les en-têtes des sites HTTPS réels. L'inspection
complète est démontrée avec le serveur local HTTP contrôlé.
L'interception TLS, qui nécessite une configuration de confiance et des
précautions de sécurité, est hors périmètre du MVP de 7 jours.

### 5.3 Rôle de l'intercepteur Qt WebEngine

`QWebEngineUrlRequestInterceptor` peut observer et, dans certaines
limites, modifier ou bloquer les requêtes sortantes du moteur Web. Il ne
fournit pas à lui seul le corps complet des réponses HTTP. Pour observer
les réponses complètes des scénarios locaux, utiliser le proxy HTTP
comme point d'observation. Ne pas présenter l'intercepteur Qt comme un
outil de capture complète du trafic.

## 6. Fonctionnalités du MVP

### Priorité 1 --- indispensables

-   application Desktop qui démarre ;
-   barre d'adresse et navigation Web ;
-   prise en charge des sites réels et du serveur local ;
-   affichage d'une page HTML et d'une réponse JSON ;
-   journal des navigations et requêtes observées ;
-   proxy HTTP fonctionnel pour les scénarios locaux ;
-   inspection des méthodes, URL, en-têtes, statuts et corps accessibles
    ;
-   Redis pour les réponses locales mises en cache ;
-   SQLite pour conserver l'historique ;
-   démonstration de cache MISS puis HIT.

### Priorité 2 --- si le temps le permet

-   choix manuel d'une méthode HTTP et envoi de requêtes de test ;
-   affichage détaillé des événements de revalidation ETag ;
-   filtres par méthode, code de statut et domaine ;
-   export d'un journal d'échanges ;
-   affichage de statistiques simples.

### Hors périmètre des 7 jours

-   remplacement complet de Chrome ou Firefox ;
-   compatibilité exhaustive avec tous les protocoles et mécanismes Web
    ;
-   interception et déchiffrement de tout le trafic HTTPS ;
-   authentification complexe, gestion avancée des certificats et des
    sessions ;
-   prise en charge exhaustive de HTTP/2 et HTTP/3 ;
-   outil complet de test d'API comparable à Postman.

## 7. Organisation des données

### 7.1 Redis

Redis stocke temporairement les réponses locales éligibles au cache. Une
entrée peut contenir :

-   clé calculée à partir de la méthode, de l'URL et des paramètres
    pertinents ;
-   code de statut ;
-   en-têtes utiles ;
-   corps de la réponse ;
-   date de stockage ;
-   durée de fraîcheur ou expiration ;
-   ETag et Last-Modified, s'ils existent.

La clé de cache doit tenir compte des éléments qui changent la
représentation, notamment la méthode et, si nécessaire, les en-têtes
indiqués par `Vary`. Ne mettre en cache que les réponses autorisées par
les règles HTTP et la configuration du projet. Éviter de mettre en cache
les données privées ou les réponses contenant des informations
sensibles.

### 7.2 SQLite

Tables suggérées :

  -----------------------------------------------------------------------
  Table                               Champs principaux
  ----------------------------------- -----------------------------------
  `requests`                          id, url, method, request_headers,
                                      request_body, timestamp

  `responses`                         id, status_code, response_headers,
                                      response_body, duration_ms

  `transactions`                      id, request_id, response_id,
                                      source, proxy_used

  `cache_events`                      id, transaction_id, event_type,
                                      cache_key, timestamp

  `proxy_logs`                        id, method, target, event,
                                      timestamp
  -----------------------------------------------------------------------

Pour limiter la complexité, les en-têtes et corps peuvent être
enregistrés sous forme JSON ou texte. Les corps volumineux peuvent être
tronqués dans l'historique.

## 8. Plan de réalisation 

### 1 --- Initialisation et interface Desktop

**Objectifs :** - créer le dépôt et l'environnement Python ; - installer
PySide6 et Qt WebEngine ; - créer la fenêtre principale ; - ajouter la
barre d'adresse et les boutons précédent, suivant et actualiser ; -
intégrer une première vue Web ; - afficher une page locale ou publique.

**Livrable :** une application Desktop qui ouvre une URL et affiche une
page Web.

### 2 --- Navigation et observation des requêtes

**Objectifs :** - gérer la saisie d'URL ; - gérer les onglets si le
temps le permet ; - intégrer `QWebEngineUrlRequestInterceptor` ; -
enregistrer les métadonnées observables des requêtes ; - créer le
panneau Inspecteur HTTP ; - distinguer les données disponibles et non
disponibles.

**Livrable :** navigation fonctionnelle et premier journal des requêtes
observées.

### 3 --- Serveur local et proxy HTTP

**Objectifs :** - créer le serveur FastAPI ; - créer quelques endpoints
de test ; - développer un proxy HTTP minimal ; - configurer Qt WebEngine
pour utiliser le proxy ; - faire passer les scénarios locaux par le
proxy ; - afficher les requêtes reçues et les réponses transférées.

**Livrable :** échange local client → proxy → serveur → proxy → client
fonctionnel.

### 4 --- Inspection détaillée des échanges

**Objectifs :** - afficher méthode, URL, en-têtes et statut ; -
récupérer les corps des requêtes et réponses dans les scénarios locaux
; - afficher le type et la taille des réponses ; - gérer les erreurs
HTTP courantes ; - enregistrer les transactions dans un format
exploitable par l'interface.

**Livrable :** inspecteur complet pour les scénarios HTTP locaux pris en
charge.

### 5 --- Cache Redis

**Objectifs :** - installer et connecter Redis ; - créer un gestionnaire
de cache ; - implémenter une politique de cache limitée mais cohérente
; - gérer Cache-Control et TTL ; - démontrer MISS puis HIT ; - ajouter
une première validation ETag si le temps le permet.

**Livrable :** réponses locales éligibles mises en cache et événements
visibles dans l'application.

### 6 --- Historique SQLite et intégration

**Objectifs :** - créer la base SQLite ; - enregistrer navigations,
requêtes, réponses et événements de cache ; - afficher le journal des
échanges ; - relier les panneaux de l'interface aux données ; - vérifier
le comportement avec et sans cache.

**Livrable :** historique persistant et application intégrée.

### 7 --- Tests et démonstration

**Objectifs :** - tester une navigation vers un site HTTPS réel ; -
tester plusieurs endpoints locaux ; - tester GET, POST et les erreurs
404 ; - vérifier le proxy ; - vérifier MISS et HIT ; - corriger les
problèmes bloquants ; - rédiger un README et préparer une démonstration
courte.

**Livrable :** version MVP exécutable, documentée et démontrable.

## 9. Scénarios de test et démonstration

Créer ces endpoints dans le serveur FastAPI :

  Endpoint               Méthode   Résultat attendu
  ---------------------- --------- ------------------------------------------------
  `/`                    GET       Page HTML d'accueil
  `/api/products`        GET       Liste de produits JSON, cacheable
  `/api/products`        POST      Création d'un produit de test
  `/api/products/{id}`   GET       Détail d'un produit
  `/api/products/{id}`   PUT       Modification d'un produit
  `/api/products/{id}`   DELETE    Suppression d'un produit
  `/api/etag`            GET       Réponse avec ETag et validation conditionnelle
  `/not-found`           GET       Réponse 404

### Démonstration recommandée

1.  Ouvrir un site Web réel et montrer la navigation ainsi que les
    informations de requête effectivement accessibles.
2.  Ouvrir `http://127.0.0.1:8000/` et montrer la page locale.
3.  Naviguer vers `/api/products` et afficher le JSON ainsi que les
    détails de l'échange.
4.  Recharger la même ressource et montrer le cache HIT si la réponse
    est toujours fraîche et éligible.
5.  Montrer le journal des échanges et l'historique SQLite.
6.  Présenter le trajet client → proxy → cache → serveur.

## 10. Structure de dossiers proposée

``` text
WebScope/
│
├── main.py
├── requirements.txt
├── README.md
│
├── app/
│   ├── main_window.py
│   ├── browser_view.py
│   ├── navigation_bar.py
│   ├── inspector_panel.py
│   └── exchange_panel.py
│
├── browser/
│   ├── web_engine.py
│   └── request_interceptor.py
│
├── proxy/
│   ├── proxy_server.py
│   └── proxy_handler.py
│
├── cache/
│   └── redis_cache.py
│
├── database/
│   └── history_manager.py
│
├── server/
│   ├── app.py
│   └── routes.py
│
├── models/
│   └── http_transaction.py
│
└── tests/
    ├── test_proxy.py
    ├── test_cache.py
    ├── test_server.py
    └── test_history.py
```

Cette structure est une proposition de départ : elle peut être
simplifiée pendant les sept jours si nécessaire. Éviter de créer des
abstractions ou des fichiers qui n'apportent pas de fonctionnalité
réelle.

## 11. Critères d'acceptation

Le MVP est considéré comme réussi si :

-   [ ] L'application Desktop démarre sans erreur.
-   [ ] L'utilisateur peut saisir une URL et naviguer vers un site réel.
-   [ ] L'utilisateur peut ouvrir le serveur local de test.
-   [ ] L'interface ne ressemble pas à Postman : la navigation est
    l'écran principal.
-   [ ] Les métadonnées HTTP accessibles sont visibles.
-   [ ] Les échanges HTTP locaux passent par le proxy.
-   [ ] Les requêtes et réponses locales sont inspectables, y compris
    leurs corps pour les cas pris en charge.
-   [ ] Redis permet de démontrer au minimum un cache MISS et un cache
    HIT.
-   [ ] SQLite conserve l'historique après redémarrage.
-   [ ] Les limites d'inspection HTTPS sont expliquées honnêtement.
-   [ ] Une démonstration de bout en bout peut être réalisée.

## 12. Conseils de réalisation

1.  Développer d'abord une navigation Desktop minimale avant d'ajouter
    le proxy et le cache.
2.  Valider le proxy sur un endpoint HTTP local avant de tester les
    sites Internet.
3.  Garder l'inspection HTTPS réelle limitée aux métadonnées accessibles
    et aux informations de tunnel.
4.  Ne pas développer une seconde interface de type client API : la
    barre d'adresse du navigateur doit rester le point d'entrée
    principal.
5.  Garder un seul serveur local de test avec plusieurs endpoints pour
    toutes les démonstrations.
6.  Tester chaque composant dès qu'il est développé.
7.  Si le délai devient trop court, privilégier la navigation,
    l'inspection locale, le proxy et la démonstration Redis HIT/MISS
    avant les fonctionnalités secondaires.

------------------------------------------------------------------------

**Résumé :** WebScope est un navigateur Desktop pédagogique
développé en Python/PySide6. Il permet de rechercher des ressources sur
Internet et sur un serveur local, d'observer les échanges HTTP, et
d'étudier le rôle d'un proxy, d'un cache Redis et d'un historique
SQLite. Le MVP est limité à sept jours et privilégie une interface de
navigateur plutôt qu'une interface de type Postman.

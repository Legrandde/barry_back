# barry_back — API du mini CMS du portfolio d'Alhassane Barry

API FastAPI inspirée de `cherfiBack`, permettant de modifier tout le contenu du portfolio (`../Barry`) — textes, images, projets, compétences, parcours, formations, témoignages, visibilité des sections, médias, messages de contact et statistiques de visite — **sans toucher au code ni redéployer** le front.

## Démarrage

```bash
cp .env.example .env        # puis définir SECRET_KEY et ADMIN_PASSWORD
uv sync
uv run uvicorn main:app --reload
```

- Documentation interactive (Swagger) : http://localhost:8000/docs
- Au premier démarrage, la base SQLite (`cms.db`) est créée et remplie avec tout le contenu actuel du portfolio d'Alhassane Barry, et le compte admin est créé à partir de `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
- Créer ou réinitialiser un compte admin en CLI : `uv run python -m db.create_admin`
- Tests : `uv run pytest`
- Lint et formatage : `uvx ruff check .` puis `uvx ruff format .`

## Migrations de base de données (Alembic)

Les migrations en attente sont appliquées automatiquement au démarrage de l'API. Une base créée
avant Alembic est reconnue, mise à niveau puis marquée au schéma initial, sans perte de données.

Après toute modification d'un modèle (`models/`) :

```bash
uv run alembic revision --autogenerate -m "ajoute le champ X"   # génère migrations/versions/...
# relire le fichier généré (ex. booléens : server_default=sa.false(), pas sa.text('0'))
uv run alembic upgrade head                                     # applique en local
```

Le test `tests/test_migrations.py` échoue si un modèle a changé sans migration.

## Architecture

```
main.py      application, CORS, gestion des erreurs, montage de /media
core/        configuration (.env), sécurité (hash scrypt, JWT, TOTP, IP client), limites de débit
db/          moteur SQLAlchemy, initialisation et contenu initial (seed_data.py)
migrations/  migrations Alembic du schéma
models/      tables SQLAlchemy
schemas/     schémas Pydantic (JSON en camelCase, comme les types TypeScript du front)
services/    logique métier (sections, collections, médias + compression vidéo, contact, analytics)
routers/     endpoints HTTP
tests/       tests pytest
```

Le contenu est découpé en deux familles :

| Type | Contenu | Stockage |
|---|---|---|
| **Sections** (blocs uniques) | `site`, `theme`, `hero`, `about`, `services`, `skills`, `stats`, `parcours`, `formation`, `process`, `projects`, `testimonials`, `contact`, `cta` | table `sections`, JSON validé par un schéma par section + drapeau `isVisible` |
| **Collections** (listes ordonnées) | projets, services, catégories de compétences, parcours, formations, témoignages, réseaux sociaux | une table par liste, avec `position` et `isPublished` |

## Endpoints

### Santé & Public (utilisés par le portfolio)

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/health` | Vérification de l'état de l'API |
| GET | `/api/public/content?lang=en` | **Tout le contenu publié du portfolio en un seul appel** (`lang` optionnel) |
| GET | `/api/public/sections/{key}?lang=en` | Une section visible |
| GET | `/api/public/projects/{slug}?lang=en` | Un projet publié par son slug |
| POST | `/api/public/contact` | Envoyer un message depuis le formulaire de contact (avec anti-spam honeypot) |
| POST | `/api/public/track` | Enregistrer une visite (`pageview`) ou une action sans cookies |

### Admin

Le back-office est authentifié par un **cookie httpOnly** (`barry_admin_session`, posé par `login`,
`verify-2fa` et `username`), envoyé avec l'en-tête `X-Requested-With` (protection CSRF) depuis une
origine de `CORS_ORIGINS`. Le header `Authorization: Bearer <token>` reste accepté pour Swagger et les scripts.
`AUTH_COOKIE_SAMESITE` : `lax` si site et API partagent un domaine, `none` sinon (cookie `Secure; Partitioned`) — `none` par défaut en production.

| Méthode | Route | Description |
|---|---|---|
| POST | `/api/auth/login` | Connexion (`username` / `password`) → `access_token` |
| POST | `/api/auth/logout` | Supprime le cookie de session |
| GET | `/api/auth/me` | Admin connecté |
| PUT | `/api/auth/password` | `{ currentPassword, newPassword }` |
| PUT | `/api/auth/username` | `{ currentPassword, newUsername }` → nouveau token |
| GET | `/api/admin/sections` | Toutes les sections |
| GET / PUT / PATCH | `/api/admin/sections/{key}` | Lire, remplacer, ou modifier certains champs d'une section |
| GET / PUT | `/api/admin/sections/{key}/visibility` | Lire / basculer la visibilité d'une section (sauf `site` et `theme`) |
| GET | `/api/admin/sections/{key}/translations` | Traductions de la section : `{ en: {...}, wo: {...}, ff: {...} }` |
| PUT | `/api/admin/sections/{key}/translations/{lang}` | Remplacer la traduction d'une langue (`en`, `wo`, `ff`) |
| GET / POST | `/api/admin/{collection}` | Lister (y compris brouillons) / créer |
| GET / PATCH / DELETE | `/api/admin/{collection}/{id}` | Lire / modifier / supprimer |
| PUT | `/api/admin/{collection}/reorder` | `{ ids: [...] }` dans le nouvel ordre |
| GET | `/api/admin/{collection}/{id}/translations` | Traductions d'un élément : `{ en: {...}, wo: {...}, ff: {...} }` |
| PUT | `/api/admin/{collection}/{id}/translations/{lang}` | Remplacer la traduction d'une langue d'un élément |
| GET / POST / DELETE | `/api/admin/media` / `/{id}` | Lister / téléverser (`multipart`, champ `file`) / supprimer |
| GET / PATCH / DELETE | `/api/admin/messages` / `/{id}` | Lister les messages, marquer lu/non lu, supprimer |
| GET | `/api/admin/messages/unread-count` | Compteur de messages non lus |
| GET | `/api/admin/analytics/summary?days=30` | Tableau de bord statistiques (sans cookies ni IP stockée) |

`{collection}` : `projects`, `services`, `skill-categories`, `experiences`, `educations`, `testimonials`, `social-links`.

## Contenu multilingue

Le français est la langue de base : c'est le contenu édité par les routes habituelles. Trois langues
de traduction sont proposées : `en` (anglais), `wo` (wolof) et `ff` (pulaar).

- Chaque section et chaque élément de liste stocke ses traductions dans une colonne `translations`
  (`{ "en": {...}, "wo": {...}, "ff": {...} }`). Une traduction est une **surcharge partielle**
  en camelCase, de même forme que le JSON public : seuls les champs traduits sont envoyés.
- Fusion : objets fusionnés récursivement ; listes fusionnées élément par élément (par index,
  ex. `{"items": [{}, {"label": "Clients"}]}` traduit le libellé du 2e chiffre clé en gardant sa valeur) ;
  un champ absent, `null` ou vide retombe sur le français ; les champs inconnus sont ignorés.
- À l'enregistrement, le contenu traduit est validé avec le schéma de la section ou de l'élément
  (URL sûres, couleurs, types...) : `422` en cas d'erreur. `id`, `slug`, `position`, `isPublished` et
  `updatedAt` ne se traduisent pas. Envoyer `{}` supprime la traduction d'une langue.
- Côté public, `?lang=en|wo|ff` renvoie le contenu traduit (`en-US` est accepté) ; `fr`, une langue
  inconnue ou l'absence du paramètre renvoient le contenu français.

## Médias & Compression vidéo

- Images acceptées : JPEG, PNG, WebP, GIF, AVIF (20 Mo max), vérifiées par signature binaire (magic bytes).
- Vidéos acceptées : MP4, WebM (300 Mo max), compressées automatiquement en arrière-plan via ffmpeg (`imageio-ffmpeg`) au-delà de `VIDEO_COMPRESSION_THRESHOLD_MB` (15 Mo par défaut).
"# barry_back" 

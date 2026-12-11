# Genesis

Genesis is a Django web app for reading and sharing web novels. Readers can browse, search, bookmark,
rate and comment; authors can publish novels and chapters; every novel can be downloaded as an EPUB.

## Features
- Accounts with profiles (avatar, bio, location), password rules enforced at sign-up, and `?next=` redirects after login.
- Novels with genres, cover images, chapter lists, view counts and a four-part rating (story, writing, world, characters).
- Threaded comments on novels and chapters with likes and dislikes.
- Bookmarks, plus "Continue reading" that remembers the last chapter you opened in each novel.
- **Reading settings** on chapter pages: text size, font, line spacing and theme (site, sepia, light, night). Saved in
  your browser. Left and right arrow keys move between chapters.
- Live search in the header, paginated search results, sortable novel list.
- EPUB download for any novel.
- Authors can add, edit and delete their novels and chapters (deletes ask for confirmation).

## Run it
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then edit it
python manage.py migrate
python manage.py createsuperuser                       # optional, for /admin
python manage.py runserver                             # http://localhost:8000
```
With no database settings the app uses a local SQLite file. To use PostgreSQL or Redis, fill in the
`DB_*` or `REDIS_URL` lines in `.env` (see `.env.example`). Without `REDIS_URL` an in-memory cache is used.

## Settings (`.env`)
| Variable | Meaning |
|---|---|
| `SECRET_KEY` | long random string; **required in production** |
| `DEBUG` | `True` for development, `False` in production |
| `ALLOWED_HOSTS` | comma-separated host names |
| `CSRF_TRUSTED_ORIGINS` | needed when served from another origin, e.g. `https://example.com` |
| `DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL; leave `DB_ENGINE` empty for SQLite |
| `REDIS_URL` | e.g. `redis://127.0.0.1:6379/1`; empty means in-memory cache |

Never commit `.env`. It is listed in `.gitignore`.

## Layout
| Path | Purpose |
|---|---|
| `genesis/settings.py` | configuration read from the environment |
| `novel/models.py` | User, Novel, Chapter, Comment, Rating, Bookmark, Tag, Genre |
| `novel/views.py` | all pages and the JSON endpoints used by the scripts |
| `novel/helpers.py` | small pure functions (escaping, validation, file names) |
| `novel/forms.py` | profile, novel and chapter forms |
| `novel/templatetags/math_extras.py` | `stars` filter that draws rating stars |
| `novel/static/novel/` | `common.js` (CSRF-aware fetch), `reader.js`, `comments.js`, `ratings.js`, `tabs.js`, `styles.css` |
| `ebook.py` | optional script that exports every novel in the database to `ebooks/` |
| `tests_js/` | browser test for the reading settings |

## JSON endpoints
All changes use POST (or PUT for editing a comment) and need the CSRF token, which `common.js` adds.

| URL | Method | Does |
|---|---|---|
| `/rating/<novel>` | GET, POST | read or add a 1-10 rating in four categories |
| `/compose/<novel or chapter>` | POST | add a comment: `{"text": ..., "id": ...}` |
| `/reply/<comment>` | POST | reply to a comment |
| `/like/<comment>`, `/dislike/<comment>` | POST | toggle a reaction |
| `/editcomments/<comment>` | PUT | edit your own comment |
| `/bookmark/<novel>` | POST | toggle a bookmark |
| `/last_read/<novel>/<chapter>` | POST | remember reading position |
| `/search/0?q=...` | GET | up to 10 matching titles |

## Tests
```bash
python -m pytest novel/tests/test_helpers.py     # no database needed
python manage.py test                            # everything, including the view tests
```
The reading-settings script has its own browser test: see the top of `tests_js/reader.test.js`.

## Notes
- Chapter and description text is shown without escaping because scraped chapters contain HTML. New text typed by
  authors is escaped when saved. Content saved before this change is shown as it was stored.
- `ebook.py` talks to PostgreSQL directly, so it only works when `DB_ENGINE` is PostgreSQL.

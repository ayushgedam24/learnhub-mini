# LearnHub Mini: a cloud-based online learning platform

A small, runnable version of the "Cloud-Based Online Learning Platform" case study.
Learners browse courses, register, enroll, watch YouTube lessons, and track progress.

## How progress works

Each course has three YouTube videos. Each video is worth about a third of the course.
Marking a video as watched moves progress to 33%, then 67%, then 100%, and the course shows as Completed.
Learners tick a video off by hand, because the page can't tell when an embedded video has finished without the YouTube player API.

## Mapping to the case study

| Layer (deck, slide 3) | This mini project |
|---|---|
| Front end | `static/`: HTML, CSS and vanilla JavaScript (the deck suggests React; plain JS keeps the project dependency-free) |
| Back end | `app.py`: Flask JSON API with session-based login and password hashing |
| Database | SQLite via `sqlite3` (the deck suggests PostgreSQL; the schema is portable) |
| Cloud & DevOps | `Dockerfile` (gunicorn server), `.dockerignore`, environment-based config |

## Run locally

```bash
pip install -r requirements.txt
python app.py                                  # http://localhost:5000
python -m unittest discover -s tests -v        # run the tests
```

## Run in Docker

```bash
docker build -t learnhub-mini .
docker run -p 8000:8000 -e SECRET_KEY="change-me" learnhub-mini   # http://localhost:8000
```

Set `SECRET_KEY` in any real deployment. The default is for local development only.

## Adding or changing videos

Edit `SEED_VIDEOS` in `app.py`. Each entry is `(title, youtube_id)`. The seed only runs when the `videos` table is empty,
so for an existing database, delete `learning.db` (or the Docker volume) to reload.

## API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/register` | none | Create account `{name, email, password}` and log in |
| POST | `/api/login` | none | Log in `{email, password}` |
| POST | `/api/logout` | none | End session |
| GET | `/api/me` | yes | Current user |
| GET | `/api/courses?q=` | none | Course catalogue with optional search and video counts |
| GET | `/api/courses/<id>/videos` | none | Videos for a course (includes `watched` when logged in) |
| POST | `/api/courses/<id>/enroll` | yes | Enroll in a course |
| POST | `/api/courses/<id>/videos/<video_id>/watched` | yes | Body `{watched: true/false}`; returns the new course progress |
| GET | `/api/dashboard` | yes | Enrolled courses with their videos, progress, and average |

## Scope

This is a teaching project, not a production system. It has no email verification, no CSRF tokens
beyond SameSite cookies, no pagination, and no admin interface for adding courses. Video titles come from
search results and should be checked against the live YouTube pages before use.

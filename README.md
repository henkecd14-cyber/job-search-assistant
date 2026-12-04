# Job Search Assistant

A local-first dashboard that ranks job postings against a resume, explains why a role is a fit, and prepares outreach and interview drafts. **It never applies, emails, or messages anyone on your behalf.** Drafts stay on your machine until you copy or send them yourself.

![Synthetic demo of the jobs list](docs/images/demo-jobs.png)

The screenshot above uses fictional companies and salaries for this repository. Real job-search data is not included.

## What it does

- Collects postings from connected public sources and stored mail snapshots
- Filters by your settings (for example, remote US and a pay floor)
- Scores each role and shows a short, plain-language explanation
- Tracks status, prep notes, and whether you have already been in contact
- Helps you draft outreach — send nothing from the app

## Stack

- **FastAPI** — local API on `127.0.0.1:8010`
- **Next.js** — dashboard UI on `127.0.0.1:3010`
- **Postgres** — jobs, scores, layout preferences, contact events, and company enrichment, with pgvector for retrieval

The dashboard is password-protected (web and `/api/*`). Contact history and company enrichment live in local Postgres only and are not part of this repository.

## Run locally with synthetic demo data

**Requirements:** Python 3.11+, Node.js 20+, and a local Postgres database running on `localhost:5432`.

```bash
git clone https://github.com/henkecd14-cyber/job-search-assistant.git
cd job-search-assistant
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Set DATABASE_URL to a local database used only for demo data.
export FIXTURES_DIR="$PWD/testdata/demo"

# Create a strong dashboard password (chmod 600). Do not commit this file.
mkdir -p .secrets
python3 -c 'import secrets,pathlib; p=pathlib.Path(".secrets/dashboard_password"); p.write_text(secrets.token_urlsafe(24)+"\n"); p.chmod(0o600)'

# Start the API and the UI from the repo root
chmod +x scripts/start.sh
./scripts/start.sh
```

Open [http://127.0.0.1:3010](http://127.0.0.1:3010) and sign in with the password stored in `.secrets/dashboard_password`. The password is never printed by the start script.

`testdata/demo` contains fictional listings only. Keep real mail, resumes, and job snapshots in gitignored `fixtures/` or in Postgres on your machine.

## Privacy

This public repository contains **source code and synthetic sample data only**. Personal mail, hiring contacts, live job listings, screenshots of a real search, environment secrets, and internal working notes are gitignored and are not in git history. Evaluation cases in `evals/` use made-up recruiter names and message IDs, and ranking labels refer to job-board IDs only. Pay floors in the code and `.env.example` are example values; set your own in `.env` or Settings.

If you fork this project, do not commit `.env`, `.secrets/`, `fixtures/`, `profile/`, or `notes/`.

## License

Private-use project published as a portfolio source sample. All rights reserved. Please ask before redistributing.

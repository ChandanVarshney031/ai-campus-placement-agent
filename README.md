# AI Campus Placement Agent

> **Language / भाषा:** **English** | [हिन्दी (Hindi)](README.hi.md) &nbsp;|&nbsp; **Contributing:** [English](CONTRIBUTING.md) | [हिन्दी](CONTRIBUTING.hi.md)

[![CI](https://github.com/deepikagandla74/ai-campus-placement-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/deepikagandla74/ai-campus-placement-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11 | 3.12](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)](pyproject.toml)
[![Open Source](https://img.shields.io/badge/Open%20Source-Yes-success.svg)](https://github.com/deepikagandla74/ai-campus-placement-agent)

## About the Project

**AI Campus Placement Agent** is an open-source Flask application that helps students prepare for campus recruitment. It combines resume analysis, job-description matching, skill-gap insights, personalized study planning, interview practice, application tracking, and placement-report exports.

The project is independently developed and is part of ***Nexus Spring of Code (NSoC) 2026 - Winter Edition***.

Our goal is to provide a practical, transparent preparation workspace for students while keeping advanced setup and deployment information accessible for maintainers and contributors.

---

## Key Features

- Upload PDF/DOCX resumes or provide resume text.
- Compare resume content with a target job description and review matched and missing keywords.
- Review ATS-style, section-level resume scoring and improvement guidance.
- Prioritize skill gaps and generate a personalized six-week preparation roadmap.
- Practice technical, behavioral, and HR interview questions, with optional timed answers.
- Build "Tell Me About Yourself" scripts and practice STAR stories.
- Practice campus group discussions and review structured feedback.
- Track placement applications and deadlines.
- Compare offer CTC and estimated in-hand salary.
- Export placement reports as PDF, Markdown, or JSON.
- Try the application in demo mode without an AI API key.
- Use light/dark themes and installable PWA support.

The availability of a provider-backed feature depends on the configured AI provider and API credentials.

---

## Project at a Glance

| Category | Details |
| --- | --- |
| Project | AI Campus Placement Agent |
| Domain | Campus placement preparation / career technology |
| Application | Python Flask web application |
| Default database | SQLite |
| Production database option | PostgreSQL |
| AI providers | Gemini and pluggable/local provider support |
| Frontend | HTML5, CSS3, JavaScript modules, Bootstrap 5.3 |
| Document processing | PyPDF2, python-docx, ReportLab |
| Testing | pytest, Vitest |
| Deployment | Local Flask/Gunicorn, Docker, Vercel/serverless |
| License | MIT |

---

## Application Areas

| Area | Purpose |
| --- | --- |
| Resume analysis | Extract resume content and review ATS-style scoring |
| Job matching | Compare candidate evidence with target role requirements |
| Skill gaps | Prioritize missing skills and learning areas |
| Study roadmap | Generate role-oriented preparation plans |
| Interview practice | Rehearse technical, behavioral, and HR questions |
| Introduction/STAR coaching | Build and practice placement-introduction responses |
| Group discussions | Practice timed contributions and review feedback |
| Application tracker | Record drives, deadlines, rounds, and results |
| Offer calculator | Estimate in-hand pay and compare offers |
| Report exports | Download placement reports in PDF, Markdown, or JSON |

The exact set of enabled features can depend on configuration and deployment mode.

---

## Architecture

The application uses a coordinated multi-agent workflow:

1. The coordinator receives candidate/resume context and the target role or job description.
2. Specialized agents handle resume analysis, job matching, skill gaps, roadmaps, and interviews.
3. Validated results are combined for dashboard, practice, and report workflows.
4. Local data is stored in SQLite by default; PostgreSQL can be configured for supported deployments.

For detailed diagrams and component documentation, see [System Architecture](docs/architecture.md). Architecture choices are recorded in [Architecture Decision Records](docs/adr/README.md).

```mermaid
graph TD
    Student --> Flask[Flask application]
    Flask --> Coordinator[Coordinator agent]
    Coordinator --> Resume[Resume agent]
    Coordinator --> Match[Job match agent]
    Coordinator --> Gaps[Skill gap agent]
    Coordinator --> Roadmap[Roadmap agent]
    Coordinator --> Interview[Interview agent]
    Resume --> Results[Dashboard and reports]
    Match --> Results
    Gaps --> Results
    Roadmap --> Results
    Interview --> Results
    Flask --> Database[(SQLite or PostgreSQL)]
```

---

## Tech Stack

| Technology | Purpose |
| --- | --- |
| Python 3.11+ | Backend runtime |
| Flask | Web application and REST routes |
| SQLite / PostgreSQL | Local and production data storage |
| Gemini / pluggable providers | Optional AI analysis and interview features |
| HTML, CSS, JavaScript | Responsive browser interface |
| Bootstrap 5.3 | UI components and layout |
| PyPDF2 / python-docx | Resume text extraction |
| ReportLab | PDF report generation |
| pytest / Vitest | Python and JavaScript testing |

---

## Project Structure

```text
.
├── app.py                  # Flask application entry point
├── agents/                 # Specialized AI agents
├── blueprints/             # Feature blueprints
├── routes/                 # Application and API routes
├── browser_extension/      # Job-description browser extension
├── data/                   # Role, company, and application datasets
├── docs/                   # Architecture and operational documentation
├── locales/                # Internationalization catalogs
├── scripts/                # Maintenance and quality scripts
├── static/                 # CSS, JavaScript, icons, PWA assets
├── templates/              # HTML templates
├── tests/                  # Python and JavaScript tests
├── utils/                  # Backend support and report utilities
├── .env.example            # Safe environment-variable template
├── Dockerfile
├── docker-compose.yml
└── vercel.json
```

---

## Getting Started

Follow these steps to run the project locally.

### Prerequisites

- Git
- Python 3.11 or 3.12
- pip
- Node.js and npm for JavaScript tests or frontend tooling
- GNU Make is optional

Verify the tools:

```bash
git --version
python --version
npm --version
```

### 1. Clone the Repository

```bash
git clone https://github.com/deepikagandla74/ai-campus-placement-agent.git
cd ai-campus-placement-agent
```

### 2. Create a Virtual Environment

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

Windows Command Prompt:

```bat
py -m venv .venv
.venv\Scripts\activate.bat
```

### 3. Install Dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

For the repository's pinned, hashed setup, GNU Make users can run:

```bash
make setup
```

### 4. Configure Environment Variables

Linux/macOS:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Windows Command Prompt:

```bat
copy .env.example .env
```

Important settings:

```env
FLASK_SECRET_KEY=replace_with_a_long_random_value
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_api_key_here
```

To use demo/offline behavior for local exploration, follow the provider settings in `.env.example`. Never commit `.env` or real credentials.

For all supported variables and provider options, read [.env.example](.env.example) and [LLM Providers](docs/LLM_PROVIDERS.md).

### 5. Start the Development Server

```bash
python app.py
```

Open `http://127.0.0.1:5000`. Demo mode is available at `/demo` and can be used without an AI API key.

GNU Make users can use:

```bash
make run
```

### 6. Run Tests

Python tests:

```bash
python -m pytest
```

JavaScript tests:

```bash
npm test
```

Linters:

```bash
make lint
```

The exact CI-equivalent commands and environment variables are documented in [CONTRIBUTING.md](CONTRIBUTING.md).

### 7. Build and Run with Docker

```bash
docker compose up --build
```

Open `http://localhost:5000`. Configure required secrets through your shell or Compose environment before starting.

---

## Deployment

Choose a deployment model based on persistence, scaling, and storage requirements.

### Docker or persistent host

This is the recommended full-feature setup for persistent SQLite or managed PostgreSQL, uploads, generated reports, and background work.

- Run the app behind Gunicorn using `wsgi:app`.
- Persist uploads, reports, backups, and the database (or use PostgreSQL/object storage).
- Set `FLASK_SECRET_KEY`, `APP_ENV=production`, and provider credentials.
- Use HTTPS and configure trusted proxies and allowed hosts.
- Mount a persistent volume for SQLite when SQLite is used.

See [Deployment Guide](docs/DEPLOYMENT_GUIDE.md) and [Campus Deployment Playbook](docs/CAMPUS_DEPLOYMENT_PLAYBOOK.md).

### Vercel/serverless

The repository includes `vercel.json` and `api/index.py`.

Before deployment:

1. Import the repository into Vercel.
2. Set `FLASK_SECRET_KEY`, `APP_ENV=production`, and provider variables.
3. Configure managed PostgreSQL through `DATABASE_URL` or `POSTGRES_URL` for durable application data.
4. Set function timeouts below the platform limit for external AI calls.
5. Treat `/tmp` uploads, reports, SQLite files, and backups as ephemeral.
6. Configure allowed hosts, canonical application URL, and required redirect URLs.
7. Test public pages, demo mode, login flows, database access, and report downloads.

Serverless platforms are suitable for previews and stateless features, but persistent user accounts and full-file functionality require managed PostgreSQL/object storage or a persistent host. See [Serverless Guide](docs/SERVERLESS.md).

### Deployment checklist

- Use a strong production secret and never expose credentials in frontend variables.
- Configure HTTPS and production host restrictions.
- Configure PostgreSQL or persistent storage.
- Verify database migrations/backups.
- Test uploads and report downloads.
- Configure the AI provider timeout and fallback behavior.
- Check logs, health endpoints, privacy controls, and reverse-proxy settings.
- See [Reverse Proxy and Host Security](docs/REVERSE_PROXY_AND_HOST_SECURITY.md).

---

## API Documentation

- [API Endpoints Reference](docs/API_ENDPOINTS_REFERENCE.md)
- [API Versioning](docs/API_VERSIONING.md)
- [OpenAPI document](docs/openapi.json)

---

## Privacy and Security

- Candidate consent and optional PII redaction are implemented in the application workflows.
- CSRF protection, session controls, upload validation, and security scanning are included.
- Never commit `.env`, API keys, account credentials, or sensitive student data.
- For operational details, see [Security and Sandbox Model](docs/SECURITY_AND_SANDBOX_MODEL.md), [Static Security Analysis](docs/STATIC_SECURITY_ANALYSIS.md), and [Dependency Security](docs/DEPENDENCY_SECURITY.md).

---

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, issue selection, branch and commit conventions, testing, and pull-request requirements.

- [Hindi contributing guide](CONTRIBUTING.hi.md)
- [First-time contributor checklist](docs/FIRST_TIME_CONTRIBUTOR_CHECKLIST.md)
- [Pull request template](.github/PULL_REQUEST_TEMPLATE.md)
- [Bug report template](.github/ISSUE_TEMPLATE/bug_report.md)
- [Feature request template](.github/ISSUE_TEMPLATE/feature_request.md)

When changing English README or contributing documentation, keep the corresponding Hindi document synchronized where practical.

---

## Community and Support

Community contributors are acknowledged in [CONTRIBUTORS.md](CONTRIBUTORS.md).

- [Support Guide](SUPPORT.md)
- [Issue Tracker](https://github.com/deepikagandla74/ai-campus-placement-agent/issues)
- [Production Incident Runbook](docs/RUNBOOK.md)
- [Authors](AUTHORS.md)

---

## Troubleshooting

| Issue | Likely cause | Fix |
| --- | --- | --- |
| `ModuleNotFoundError` | Virtual environment or dependencies are missing | Activate `.venv` and install requirements |
| Weak/default Flask secret warning | Secret key is missing or a placeholder | Set a strong `FLASK_SECRET_KEY` in `.env` |
| Port 5000 is occupied | Another process is using the port | Stop that process or run on another configured port |
| AI features are unavailable | Provider/API configuration is missing | Configure the provider/key or use supported demo/offline mode |
| SQLite database is locked | Multiple processes or stale locks | Stop extra instances and run `python scripts/clean_local_artifacts.py --apply` |
| `make` is not recognized on Windows | GNU Make is not installed | Use the manual commands in this README |

See [SUPPORT.md](SUPPORT.md) and [Troubleshooting/Runbook documentation](docs/RUNBOOK.md) for more detail.

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

If you find this repository useful, please consider giving it a star.

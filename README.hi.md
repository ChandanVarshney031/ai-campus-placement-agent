# AI Campus Placement Agent

> **भाषा / Language:** [English](README.md) | **हिन्दी (Hindi)** &nbsp;|&nbsp; **योगदान मार्गदर्शिका:** [English](CONTRIBUTING.md) | [हिन्दी](CONTRIBUTING.hi.md)

[![CI](https://github.com/deepikagandla74/ai-campus-placement-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/deepikagandla74/ai-campus-placement-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11 | 3.12](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)](pyproject.toml)
[![Open Source](https://img.shields.io/badge/Open%20Source-Yes-success.svg)](https://github.com/deepikagandla74/ai-campus-placement-agent)

## प्रोजेक्ट के बारे में

**AI Campus Placement Agent** एक ओपन-सोर्स Flask एप्लिकेशन है जो छात्रों को कैंपस भर्ती की तैयारी में मदद करता है। इसमें रेज़्यूमे विश्लेषण, जॉब विवरण मिलान, स्किल-गैप जानकारी, व्यक्तिगत अध्ययन योजना, इंटरव्यू अभ्यास, एप्लिकेशन ट्रैकिंग और प्लेसमेंट रिपोर्ट एक्सपोर्ट शामिल हैं।

यह प्रोजेक्ट स्वतंत्र रूप से विकसित है और **Nexus Spring of Code (NSoC) 2026 - Winter Edition** का हिस्सा है।

हमारा लक्ष्य छात्रों के लिए एक व्यावहारिक और स्पष्ट तैयारी प्लेटफ़ॉर्म देना तथा मेंटेनर्स और योगदानकर्ताओं के लिए सेटअप व डेप्लॉयमेंट जानकारी उपलब्ध रखना है।

---

## मुख्य विशेषताएँ

- PDF/DOCX रेज़्यूमे अपलोड करें या रेज़्यूमे टेक्स्ट दें।
- रेज़्यूमे को टारगेट जॉब विवरण से मिलाएँ और matched/missing keywords देखें।
- ATS-style सेक्शन स्कोरिंग और सुधार सुझाव देखें।
- Skill gaps को प्राथमिकता दें और 6-सप्ताह का व्यक्तिगत अध्ययन रोडमैप बनाएँ।
- तकनीकी, व्यवहारिक और HR इंटरव्यू प्रश्नों का अभ्यास करें; timed answers वैकल्पिक हैं।
- “Tell Me About Yourself” स्क्रिप्ट बनाएँ और STAR stories का अभ्यास करें।
- कैंपस group discussion का अभ्यास और structured feedback लें।
- कैंपस ड्राइव, deadlines, rounds और results ट्रैक करें।
- ऑफ़र CTC और अनुमानित in-hand salary की तुलना करें।
- PDF, Markdown या JSON में प्लेसमेंट रिपोर्ट एक्सपोर्ट करें।
- AI API key के बिना demo mode आज़माएँ।
- Light/dark theme और PWA support का उपयोग करें।

Provider-आधारित सुविधाएँ तभी उपलब्ध हो सकती हैं जब संबंधित AI provider और credentials कॉन्फ़िगर हों।

---

## प्रोजेक्ट की एक झलक

| श्रेणी | विवरण |
| --- | --- |
| प्रोजेक्ट | AI Campus Placement Agent |
| क्षेत्र | कैंपस प्लेसमेंट तैयारी / career technology |
| एप्लिकेशन | Python Flask web application |
| डिफ़ॉल्ट database | SQLite |
| प्रोडक्शन database विकल्प | PostgreSQL |
| AI providers | Gemini और pluggable/local provider support |
| Frontend | HTML5, CSS3, JavaScript modules, Bootstrap 5.3 |
| Document processing | PyPDF2, python-docx, ReportLab |
| Testing | pytest, Vitest |
| Deployment | Local Flask/Gunicorn, Docker, Vercel/serverless |
| लाइसेंस | MIT |

---

## एप्लिकेशन क्षेत्र

| क्षेत्र | उद्देश्य |
| --- | --- |
| Resume analysis | रेज़्यूमे content निकालना और ATS-style scoring देखना |
| Job matching | उम्मीदवार के evidence को target role से मिलाना |
| Skill gaps | missing skills और learning areas को प्राथमिकता देना |
| Study roadmap | role-oriented तैयारी योजना बनाना |
| Interview practice | तकनीकी, व्यवहारिक और HR प्रश्नों का अभ्यास |
| Introduction/STAR coaching | placement-introduction responses बनाना और अभ्यास करना |
| Group discussions | timed contributions और feedback का अभ्यास |
| Application tracker | drives, deadlines, rounds और results रिकॉर्ड करना |
| Offer calculator | in-hand pay का अनुमान और offers की तुलना |
| Report exports | PDF, Markdown और JSON report डाउनलोड |

सक्षम सुविधाएँ कॉन्फ़िगरेशन और deployment mode पर निर्भर हो सकती हैं।

---

## आर्किटेक्चर

एप्लिकेशन coordinated multi-agent workflow का उपयोग करता है:

1. Coordinator उम्मीदवार/रेज़्यूमे context और target role या job description प्राप्त करता है।
2. Specialized agents resume analysis, job matching, skill gaps, roadmaps और interviews संभालते हैं।
3. Validated results dashboard, practice और report workflows के लिए संयुक्त किए जाते हैं।
4. स्थानीय डेटा डिफ़ॉल्ट रूप से SQLite में रहता है; समर्थित deployments में PostgreSQL कॉन्फ़िगर किया जा सकता है।

विस्तृत diagrams और component documentation के लिए [System Architecture](docs/architecture.md) देखें। Architecture decisions [Architecture Decision Records](docs/adr/README.md) में दर्ज हैं।

---

## टेक स्टैक

| Technology | उपयोग |
| --- | --- |
| Python 3.11+ | Backend runtime |
| Flask | Web application और REST routes |
| SQLite / PostgreSQL | Local और production storage |
| Gemini / pluggable providers | वैकल्पिक AI analysis और interview features |
| HTML, CSS, JavaScript | Responsive browser interface |
| Bootstrap 5.3 | UI components और layout |
| PyPDF2 / python-docx | Resume text extraction |
| ReportLab | PDF report generation |
| pytest / Vitest | Python और JavaScript testing |

---

## प्रोजेक्ट संरचना

```text
.
├── app.py                  # Flask application entry point
├── agents/                 # Specialized AI agents
├── blueprints/             # Feature blueprints
├── routes/                 # Application और API routes
├── browser_extension/      # Job-description browser extension
├── data/                   # Role, company और application datasets
├── docs/                   # Architecture और operational documentation
├── locales/                # Internationalization catalogs
├── scripts/                # Maintenance और quality scripts
├── static/                 # CSS, JavaScript, icons, PWA assets
├── templates/              # HTML templates
├── tests/                  # Python और JavaScript tests
├── utils/                  # Backend support और report utilities
├── .env.example            # Safe environment-variable template
├── Dockerfile
├── docker-compose.yml
└── vercel.json
```

---

## शुरुआत कैसे करें

नीचे दिए चरणों से प्रोजेक्ट को locally चलाएँ।

### पूर्वापेक्षाएँ

- Git
- Python 3.11 या 3.12
- pip
- JavaScript tests/frontend tooling के लिए Node.js और npm
- GNU Make वैकल्पिक है

टूल्स की जाँच:

```bash
git --version
python --version
npm --version
```

### 1. Repository Clone करें

```bash
git clone https://github.com/deepikagandla74/ai-campus-placement-agent.git
cd ai-campus-placement-agent
```

### 2. Virtual Environment बनाएँ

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

### 3. Dependencies इंस्टॉल करें

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

GNU Make उपलब्ध होने पर pinned/hashed setup चला सकते हैं:

```bash
make setup
```

### 4. Environment Variables कॉन्फ़िगर करें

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

महत्वपूर्ण settings:

```env
FLASK_SECRET_KEY=replace_with_a_long_random_value
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_api_key_here
```

Local exploration के लिए `.env.example` में दिए provider/offline settings देखें। `.env` या वास्तविक credentials commit न करें।

सभी supported variables और provider options के लिए [.env.example](.env.example) और [LLM Providers](docs/LLM_PROVIDERS.md) देखें।

### 5. Development Server चलाएँ

```bash
python app.py
```

`http://127.0.0.1:5000` खोलें। `/demo` demo mode उपलब्ध है और AI API key के बिना उपयोग किया जा सकता है।

GNU Make users:

```bash
make run
```

### 6. Tests चलाएँ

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

CI-equivalent commands और environment variables [CONTRIBUTING.hi.md](CONTRIBUTING.hi.md) में देखें।

### 7. Docker से चलाएँ

```bash
docker compose up --build
```

`http://localhost:5000` खोलें। Start करने से पहले आवश्यक secrets shell या Compose environment में कॉन्फ़िगर करें।

---

## Deployment

Persistence, scaling और storage requirements के अनुसार deployment model चुनें।

### Docker या persistent host

Persistent SQLite या managed PostgreSQL, uploads, generated reports और background work के लिए यह recommended full-feature setup है।

- Gunicorn का उपयोग करके `wsgi:app` चलाएँ।
- Uploads, reports, backups और database persist करें या PostgreSQL/object storage उपयोग करें।
- `FLASK_SECRET_KEY`, `APP_ENV=production` और provider credentials कॉन्फ़िगर करें।
- HTTPS उपयोग करें तथा trusted proxies और allowed hosts कॉन्फ़िगर करें।
- SQLite उपयोग करने पर persistent volume mount करें।

[Deployment Guide](docs/DEPLOYMENT_GUIDE.md) और [Campus Deployment Playbook](docs/CAMPUS_DEPLOYMENT_PLAYBOOK.md) देखें।

### Vercel/serverless

Repository में `vercel.json` और `api/index.py` शामिल हैं।

Deployment से पहले:

1. Repository को Vercel में import करें।
2. `FLASK_SECRET_KEY`, `APP_ENV=production` और provider variables सेट करें।
3. Durable application data के लिए managed PostgreSQL को `DATABASE_URL` या `POSTGRES_URL` से कॉन्फ़िगर करें।
4. External AI calls के लिए function timeout platform limit से नीचे रखें।
5. `/tmp` uploads, reports, SQLite files और backups को ephemeral मानें।
6. Allowed hosts, canonical application URL और आवश्यक redirect URLs कॉन्फ़िगर करें।
7. Public pages, demo mode, login flows, database access और report downloads जाँचें।

Serverless previews और stateless features के लिए उपयुक्त हो सकता है, लेकिन durable user accounts और full-file functionality के लिए managed PostgreSQL/object storage या persistent host चाहिए। [Serverless Guide](docs/SERVERLESS.md) देखें।

### Deployment checklist

- Strong production secret उपयोग करें और credentials को frontend variables में expose न करें।
- HTTPS और production host restrictions कॉन्फ़िगर करें।
- PostgreSQL या persistent storage कॉन्फ़िगर करें।
- Database migrations/backups verify करें।
- Uploads और report downloads test करें।
- AI provider timeout और fallback behavior कॉन्फ़िगर करें।
- Logs, health endpoints, privacy controls और reverse-proxy settings जाँचें।
- [Reverse Proxy and Host Security](docs/REVERSE_PROXY_AND_HOST_SECURITY.md) देखें।

---

## API दस्तावेज़

- [API Endpoints Reference](docs/API_ENDPOINTS_REFERENCE.md)
- [API Versioning](docs/API_VERSIONING.md)
- [OpenAPI document](docs/openapi.json)

---

## गोपनीयता और सुरक्षा

- एप्लिकेशन workflows में candidate consent और optional PII redaction शामिल हैं।
- CSRF protection, session controls, upload validation और security scanning शामिल हैं।
- `.env`, API keys, account credentials या sensitive student data commit न करें।
- विवरण के लिए [Security and Sandbox Model](docs/SECURITY_AND_SANDBOX_MODEL.md), [Static Security Analysis](docs/STATIC_SECURITY_ANALYSIS.md) और [Dependency Security](docs/DEPENDENCY_SECURITY.md) देखें।

---

## योगदान

Contributions का स्वागत है। Setup, issue selection, branch/commit conventions, testing और pull-request requirements के लिए [CONTRIBUTING.hi.md](CONTRIBUTING.hi.md) पढ़ें।

- [English contributing guide](CONTRIBUTING.md)
- [First-time contributor checklist](docs/FIRST_TIME_CONTRIBUTOR_CHECKLIST.md)
- [Pull request template](.github/PULL_REQUEST_TEMPLATE.md)
- [Bug report template](.github/ISSUE_TEMPLATE/bug_report.md)
- [Feature request template](.github/ISSUE_TEMPLATE/feature_request.md)

English README या contribution documentation बदलते समय जहाँ संभव हो corresponding Hindi document को भी sync रखें।

---

## समुदाय और सहायता

Community contributors को [CONTRIBUTORS.md](CONTRIBUTORS.md) में acknowledge किया गया है।

- [Support Guide](SUPPORT.md)
- [Issue Tracker](https://github.com/deepikagandla74/ai-campus-placement-agent/issues)
- [Production Incident Runbook](docs/RUNBOOK.md)
- [Authors](AUTHORS.md)

---

## समस्या निवारण

| समस्या | संभावित कारण | समाधान |
| --- | --- | --- |
| `ModuleNotFoundError` | Virtual environment या dependencies missing | `.venv` activate करें और requirements install करें |
| Weak/default Flask secret warning | Secret key missing या placeholder | `.env` में strong `FLASK_SECRET_KEY` सेट करें |
| Port 5000 occupied | कोई अन्य process port उपयोग कर रहा है | Process रोकें या दूसरा configured port चलाएँ |
| AI features unavailable | Provider/API configuration missing | Provider/key कॉन्फ़िगर करें या supported demo/offline mode उपयोग करें |
| SQLite database locked | Multiple processes या stale locks | Extra instances रोकें और `python scripts/clean_local_artifacts.py --apply` चलाएँ |
| Windows पर `make` नहीं मिलता | GNU Make installed नहीं | इस README के manual commands उपयोग करें |

अधिक विवरण के लिए [SUPPORT.md](SUPPORT.md) और [Troubleshooting/Runbook documentation](docs/RUNBOOK.md) देखें।

---

## लाइसेंस

यह प्रोजेक्ट MIT License के तहत उपलब्ध है। [LICENSE](LICENSE) देखें।

यदि यह repository उपयोगी लगे तो repository को star देने पर विचार करें।

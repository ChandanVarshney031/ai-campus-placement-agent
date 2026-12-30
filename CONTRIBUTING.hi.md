# AI Campus Placement Agent में योगदान देना (Contributing Guide)

> 🌐 **भाषा / Language:** [English](CONTRIBUTING.md) | **हिन्दी (Hindi)** &nbsp;|&nbsp; **प्रोजेक्ट दस्तावेज़ (README):** [English](README.md) | [हिन्दी](README.hi.md)

AI Campus Placement Agent में योगदान देने में आपकी रुचि के लिए धन्यवाद! इस ओपन-सोर्स प्रोजेक्ट को बेहतर बनाने के लिए हम समुदाय के योगदान का स्वागत करते हैं।

> **अनुवाद को सिंक में रखने का नोट (Keeping Translations in Sync):** यदि आप अंग्रेजी [CONTRIBUTING.md](CONTRIBUTING.md) या [README.md](README.md) को अपडेट करते हैं, तो कृपया उसी Pull Request में (या छोटे फ़ॉलो-अप `docs:` PR में) [CONTRIBUTING.hi.md](CONTRIBUTING.hi.md) और [README.hi.md](README.hi.md) को भी अपडेट करें। सभी कमांड, कोड ब्लॉक, फ़ाइल पथ, JSON कुंजियाँ और एनवायरनमेंट वेरिएबल अंग्रेजी में और अपरिवर्तित (unchanged) रखें। हिन्दी अनुवाद वाले बदलावों की समीक्षा मर्ज करने से पहले किसी हिन्दी भाषी योगदानकर्ता/समीक्षक से अवश्य करवाएँ।

## विषय-सूची (Table of Contents)

- [आचार संहिता (Code of Conduct)](#आचार-संहिता-code-of-conduct)
- [सिस्टम आर्किटेक्चर (System Architecture)](#सिस्टम-आर्किटेक्चर-system-architecture)
- [शुरुआत करें (Getting Started)](#शुरुआत-करें-getting-started)
- [डेवलपमेंट सेटअप (Development Setup)](#डेवलपमेंट-सेटअप-development-setup)
- [योगदान दिशानिर्देश (Contributing Guidelines)](#योगदान-दिशानिर्देश-contributing-guidelines)
- [डॉकस्ट्रिंग शैली और API दस्तावेज़](#डॉकस्ट्रिंग-शैली-और-api-दस्तावेज़)
- [प्रॉम्प्ट इंजीनियरिंग और वर्ज़निंग](#प्रॉम्प्ट-इंजीनियरिंग-और-वर्ज़निंग)
- [कंपनी इंटरव्यू तैयारी गाइड जोड़ना](#कंपनी-इंटरव्यू-तैयारी-गाइड-जोड़ना)
- [Pull Request प्रक्रिया](#pull-request-प्रक्रिया)
- [रिलीज़ प्रक्रिया और Semantic Versioning](#रिलीज़-प्रक्रिया-और-semantic-versioning)
- [समस्याएँ रिपोर्ट करना (Reporting Issues)](#समस्याएँ-रिपोर्ट-करना-reporting-issues)

## आचार संहिता (Code of Conduct)

इस प्रोजेक्ट में भाग लेकर आप हमारी [Code of Conduct](CODE_OF_CONDUCT.md) का पालन करने के लिए सहमत होते हैं।

## सिस्टम आर्किटेक्चर (System Architecture)

कोड परिवर्तन सबमिट करने या नई सुविधाएँ देखने से पहले, योगदानकर्ताओं को [System Architecture Guide](docs/architecture.md) पढ़ने की सलाह दी जाती है। इसमें शामिल हैं:
- **Request Flow**: रेज़्यूमे अपलोड से लेकर पार्सिंग, सैनिटाइज़ेशन, AI मूल्यांकन और डैशबोर्ड रेंडरिंग तक।
- **Agent Pipeline**: `CoordinatorAgent`, `ResumeAgent`, `RolePrepAgent`, `RoadmapAgent`, और `InterviewAgent` की भूमिका।
- **Interview Lifecycle**: सेशन चेकपॉइंट्स, STAR ग्रेडिंग, पॉज़िंग और ट्रांसक्रिप्ट्स का स्टेट मशीन डायग्राम।
- **Relational Schema**: मुख्य डेटाबेस तालिकाओं (`users`, `analyses`, `interviews`, `job_applications`, `student_profiles` आदि) का ER डायग्राम।

## प्रॉम्प्ट इंजीनियरिंग और वर्ज़निंग

सभी AI प्रॉम्प्ट टेम्पलेट्स `prompts/*.txt` में रहते हैं। किसी मौजूदा प्रॉम्प्ट को संपादित करने या नया जोड़ने से पहले [docs/prompts.md](docs/prompts.md) और [docs/PROMPT_CATALOG.md](docs/PROMPT_CATALOG.md) पढ़ें।

## शुरुआत करें (Getting Started)

### पूर्वापेक्षाएँ
- Python 3.11 या उससे उच्च संस्करण
- pip (Python पैकेज मैनेजर)
- Git

### Fork और Clone करें
1. GitHub पर रिपॉज़िटरी को Fork करें।
2. अपने Fork को लोकल मशीन पर Clone करें और `upstream` रिमोट जोड़ें:
   ```bash
   git clone https://github.com/<your-username>/ai-campus-placement-agent.git
   cd ai-campus-placement-agent
   git remote add upstream https://github.com/deepikagandla74/ai-campus-placement-agent.git
   ```

## डेवलपमेंट सेटअप (Development Setup)

नए क्लोन पर सबसे तेज़ विकल्प (या नीचे दिए गए मैन्युअल चरण अपनाएँ):

```bash
make setup   # creates .venv, installs hashed lockfile & dev tools, copies .env.example -> .env
make run     # starts local app server (python app.py)
make test    # runs pytest with CI defaults
make test-js # runs Vitest + jsdom client-side unit tests (`npm test`)
make lint    # runs flake8 and black --check matching CI
make clean   # removes caches and temporary coverage/build artifacts
```

1. वर्चुअल एनवायरनमेंट बनाएँ और सक्रिय करें:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS / Linux:
   source .venv/bin/activate
   ```

2. हैश-सत्यापित निर्भरताएँ (टेस्टिंग और लिंटिंग टूल्स सहित) इंस्टॉल करें:
   ```bash
   python -m pip install --upgrade pip
   pip install --require-hashes --no-deps -r requirements-lock.txt
   pip install -r requirements.txt
   pip install flake8 black isort pytest pytest-cov pre-commit ruff
   ```

### Dependency Lock File (`requirements-lock.txt`) अपडेट करना

जब भी आप `requirements.txt` में कोई पैकेज जोड़ें, हटाएँ या अपग्रेड करें:
1. `requirements.txt` में बदलाव करें।
2. `pip-tools` से हैश सहित `requirements-lock.txt` पुनः जनरेट करें:
   ```bash
   pip install pip-tools
   pip-compile --generate-hashes --output-file=requirements-lock.txt requirements.txt
   ```
3. कमिट करने से पहले सत्यापित करें:
   ```bash
   python utils/lockfile_validator.py
   ```
   यदि `requirements.txt` की कोई निर्भरता `requirements-lock.txt` में गायब, अनपिन या `--hash=sha256:...` रहित होगी तो CI फेल हो जाएगा।

2. Pre-commit हुक्स सेटअप करें:
   ```bash
   pre-commit install
   ```

3. एनवायरनमेंट वेरिएबल्स सेट करें:
   - `.env.example` को `.env` में कॉपी करें:
     ```bash
     cp .env.example .env
     ```
   - `FLASK_SECRET_KEY` और वैकल्पिक `GEMINI_API_KEY` सेट करें:
     ```env
     FLASK_SECRET_KEY=replace_with_a_long_random_secret
     GEMINI_API_KEY=your_gemini_api_key_here
     ```

3. सिंथेटिक लोकल डेवलपमेंट डेटा भरें (वैकल्पिक लेकिन अनुशंसित):
   ```bash
   # Seed an isolated local development database
   python utils/seed_data.py
   # or
   flask seed run

   # Test logins:
   # Student: contributor.demo@seed.local / Password123!
   # Admin:   admin.demo@seed.local / AdminPassword123!
   ```

4. एप्लिकेशन चलाएँ:
   ```bash
   # Standard development startup (safe default, debug mode disabled):
   python app.py

   # Development startup with debug mode and hot reloading enabled:
   python app.py --debug
   # or
   FLASK_DEBUG=1 python app.py

   # To use the seeded development database:
   # Linux / macOS:
   export DATABASE_PATH="placement_agent_dev.db" && python app.py
   # Windows (PowerShell):
   $env:DATABASE_PATH="placement_agent_dev.db"; python app.py

   # Test production WSGI server locally (Gunicorn, debug mode strictly disabled):
   gunicorn --config gunicorn.conf.py wsgi:app
   ```
   *नोट: डेवलपमेंट में डिबग मोड सक्रिय करने पर सर्वर सुरक्षा के लिए केवल `127.0.0.1` पर बाइंड होता है। प्रोडक्शन में (`APP_ENV=production`), डिबग मोड हमेशा बंद (`DEBUG=False`) रहता है।*

5. ब्राउज़र में `http://127.0.0.1:5000/` खोलें।

6. लोकल टेस्ट, सुरक्षा स्कैन और लिंट जाँच चलाएँ (CI वर्कफ़्लो के अनुरूप):
   ```bash
   # Run flake8 critical syntax and undefined name checks
   flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics

   # Run automated pytest test suite
   pytest

   # Run Bandit AST static security scan with baseline
   bandit -r . -c .bandit.yaml -b .bandit-baseline.json -lll

   # Run dead code (Vulture) and dependency hygiene (Deptry) baseline checks
   python scripts/check_dead_code.py

   # Run pre-flight diagnostic validators
   python utils/ci_pipeline_validator.py
   python utils/deployment_check.py
   python scripts/validate_api_doc_examples.py

   # Optimize newly added static images (WebP + responsive srcset) and check 100 KB budget
   python scripts/optimize_images.py
   python scripts/optimize_images.py --check --max-bytes 102400 --verify-webp
   ```

   सीक्रेट स्कैनिंग और डेड-कोड बेसलाइन के लिए [docs/STATIC_SECURITY_ANALYSIS.md](docs/STATIC_SECURITY_ANALYSIS.md) और [docs/DEAD_CODE_AND_DEPENDENCIES.md](docs/DEAD_CODE_AND_DEPENDENCIES.md) देखें।

## योगदान दिशानिर्देश (Contributing Guidelines)

### आप क्या योगदान कर सकते हैं?
- **Bug fixes**: बग ठीक करने और स्थिरता बढ़ाने में मदद करें
- **New features**: नई प्लेसमेंट-संबंधी सुविधाएँ प्रस्तावित और लागू करें
- **Documentation**: दस्तावेज़ सुधारें, उदाहरण जोड़ें, या हिन्दी अनुवाद अद्यतन रखें
- **UI/UX improvements**: यूज़र इंटरफ़ेस और एक्सेसिबिलिटी बेहतर बनाएँ
- **Performance optimizations**: एप्लिकेशन को तेज़ और कुशल बनाएँ
- **Test coverage**: विश्वसनीयता बढ़ाने के लिए यूनिट/ई2ई टेस्ट जोड़ें

### Issue पर काम करना

कोई बड़ा बदलाव शुरू करने से पहले, कृपया किसी [Issue](https://github.com/deepikagandla74/ai-campus-placement-agent/issues) को चुनें या खोलें और मेंटेनर्स से प्रस्तावित समाधान की पुष्टि करें।

| स्तर लेबल (Level Label) | किसके लिए उपयुक्त | सामान्य कार्यक्षेत्र |
|---|---|---|
| `good first issue` / `level: easy` | पहली बार योगदान करने वाले | दस्तावेज़ अपडेट, छोटे UI सुधार, यूनिट टेस्ट, या JSON डेटा प्रविष्टियाँ |
| `level: medium` | Python/Flask से परिचित योगदानकर्ता | नए रूट + सर्विस हेल्पर, फ्रंटएंड घटक, या वैलिडेशन सुधार |
| `level: hard` | अनुभवी योगदानकर्ता | मल्टी-फ़ाइल आर्किटेक्चर बदलाव, सुरक्षा/प्रदर्शन सुधार, या AI पाइपलाइन अपडेट |

### डेवलपमेंट वर्कफ़्लो

1. वर्णनात्मक उपसर्ग (`feat/`, `fix/`, `docs/`, `test/`, `refactor/`) के साथ नई ब्रांच बनाएँ:
   ```bash
   git checkout -b feat/<issue-number>-short-description
   # or
   git checkout -b fix/<issue-number>-short-description
   ```

2. PEP 8 दिशानिर्देशों और **Conventional Commit** शैली (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`) का पालन करें (उदाहरण: `feat(resume): add timeline gap check (#840)`).

3. सभी जाँच और टेस्ट चलाएँ:
   - `flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics`
   - `pytest`
   - `python utils/ci_pipeline_validator.py` और `python utils/deployment_check.py`

4. बदलाव कमिट करें:
   ```bash
   git add .
   git commit -m "Short description of your changes"
   ```

### कोडिंग मानक
- **Python**: PEP 8 शैली का पालन करें
- **HTML/CSS/JS**: आधुनिक मानकों और एक्सेसिबिलिटी का पालन करें
- **Comments**: मॉड्यूल, क्लास और फ़ंक्शंस के लिए Google-शैली docstring लिखें
- **Error handling**: उचित एरर हैंडलिंग और लॉगिंग जोड़ें

### डॉकस्ट्रिंग शैली और API दस्तावेज़

हम CI में **pdoc** और **interrogate** द्वारा जाँची जाने वाली **Google-style Python docstrings** उपयोग करते हैं (#1147):

```python
def convert_grade(value: float, from_scale: str = "cgpa_10", multiplier: float = 9.5) -> dict:
    """Convert an academic score across 10-point CGPA, percentage, and 4.0 GPA scales.

    Args:
        value: Input numeric score in the selected scale.
        from_scale: Source scale identifier (``cgpa_10``, ``percentage``, or ``gpa_4``).
        multiplier: University-specific CGPA-to-percentage factor (default ``9.5``).

    Returns:
        Dictionary containing converted values and formula explanation strings.

    Raises:
        GradeConversionError: If the score, scale, or multiplier is outside valid bounds.
    """
```

लोकल जांच कमांड:
```bash
pip install pdoc interrogate

# Check docstring coverage against [tool.interrogate] in pyproject.toml
interrogate agents blueprints db routes utils --config pyproject.toml

# Generate static HTML API/module docs under docs/api/
pdoc --docformat google -o docs/api agents blueprints db routes utils
```

### डेटाबेस स्कीमा, डेटा डिक्शनरी और अपग्रेड स्नैपशॉट

किसी भी तालिका या कॉलम में बदलाव करने पर [docs/data-dictionary.md](docs/data-dictionary.md) को अपडेट करें और जांचें:
```bash
python scripts/generate_data_dictionary.py
python scripts/generate_data_dictionary.py --check
```
माइग्रेशन अपग्रेड स्नैपशॉट टेस्ट (`tests/fixtures/schema_snapshots/` और `snapshots_manifest.json`) सत्यापित करने के लिए:
```bash
pytest tests/test_migration_upgrade_snapshots.py -v
```

### कोड फ़ॉर्मेटिंग, लिंटिंग और Pre-Commit हुक्स

#### 1. Pre-Commit हुक्स सेटअप
```bash
# Install pre-commit tool and linters/formatters
pip install pre-commit black isort flake8

# Install the git hook scripts into your local repository (.git/hooks/)
pre-commit install
```

#### 2. Pre-Commit मैन्युअल रूप से चलाना
```bash
# Run all pre-commit hooks across all files
pre-commit run --all-files

# Run individual checks matching CI
pre-commit run trailing-whitespace --all-files
pre-commit run end-of-file-fixer --all-files
pre-commit run black --all-files
pre-commit run isort --all-files
pre-commit run flake8 --all-files
pre-commit run detect-private-key --all-files
pre-commit run gitleaks --all-files
```
> **नोट:** कभी भी `.env` फ़ाइलें, वास्तविक API कुंजियाँ (`GEMINI_API_KEY`, `OPENAI_API_KEY`), या प्राइवेट कुंजियाँ कमिट न करें।

#### 3. Black और isort चलाना
```bash
# Auto-format all Python files using Black (line length: 100)
black .
# or using python module:
python -m black .

# Auto-sort and organize imports using isort
isort .
# or using python module:
python -m isort .

# Verify formatting without modifying files (matching CI check)
black --check .
isort --check-only .
```

#### 4. Flake8 और Ruff लिंटर चलाना
```bash
# Run Flake8 across the repository (configured via .flake8)
flake8 .
# or using python module:
python -m flake8 .

# Check for critical syntax errors and undefined names
flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics

# Optional: Ultra-fast linting and automatic fixes with Ruff
ruff check .
ruff check --fix .
```

#### 5. JavaScript लिंटिंग और फ़ॉर्मेटिंग (ESLint & Prettier) (#2310)
1. Node.js (v20+) निर्भरताएँ इंस्टॉल करें:
   ```bash
   npm install
   ```
2. लोकल ESLint और Prettier जांच चलाएँ:
   ```bash
   # Lint all custom JavaScript under static/js/
   npm run lint:js

   # Verify Prettier formatting without modifying files
   npm run format:js:check

   # Auto-format JavaScript under static/js/
   npm run format:js
   ```
3. किसी विशेष बदली हुई फ़ाइल पर चलाएँ:
   ```bash
   npx eslint static/js/modules/analysis.js
   npx prettier --check static/js/modules/analysis.js
   ```

### फ्रंटएंड लाइब्रेरी के लिए Subresource Integrity (SRI) (#648)

`templates/` में लोड होने वाली सभी बाहरी CDN स्क्रिप्ट और स्टाइलशीट में पिन किया गया वर्ज़न, `integrity="sha384-..."`, और `crossorigin="anonymous"` होना आवश्यक है।

SHA-384 हैश निकालने के कमांड:
```bash
curl -sSL "https://cdn.jsdelivr.net/npm/package@1.2.3/dist/file.min.js" | openssl dgst -sha384 -binary | openssl base64 -A
```
```bash
python -c "import urllib.request, hashlib, base64; d = urllib.request.urlopen('https://cdn.jsdelivr.net/npm/package@1.2.3/dist/file.min.js').read(); print('sha384-' + base64.b64encode(hashlib.sha384(d).digest()).decode())"
```
उदाहरण टैग:
```html
<!-- Script -->
<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"
        integrity="sha384-geWF76RCwLtnZ8qwWowPQNguL3RmwHVBC9FhGdlKrxdiJJigb/j/68SIy3Te4Bkz"
        crossorigin="anonymous"></script>

<!-- Stylesheet -->
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css"
      rel="stylesheet"
      integrity="sha384-9ndCyUaIbzAi2FUVXJi0CjmCapSmO7SnpJef0486qhLnuZ2cdeRhO02iuK6FUUVM"
      crossorigin="anonymous">
```
वैलिडेटर चलाएँ:
```bash
python utils/sri_validator.py
```

### Hypothesis के साथ Property-Based Testing (#692)
```bash
# Run the complete property-based test suite
pytest tests/test_property_based.py -v

# Run with custom verbosity or statistics
pytest tests/test_property_based.py -v --hypothesis-show-statistics
```
उदाहरण पैटर्न:
```python
from hypothesis import given, settings, strategies as st
from utils.file_validation_service import sanitize_filename

@settings(max_examples=50, deadline=None)
@given(
    raw_name=st.one_of(st.text(max_size=300), st.none()),
    max_length=st.integers(min_value=10, max_value=200)
)
def test_prop_sanitize_filename_invariants(raw_name: str | None, max_length: int):
    clean = sanitize_filename(raw_name, max_length=max_length)
    assert isinstance(clean, str)
    assert 0 < len(clean) <= max_length
    assert "/" not in clean and "\\" not in clean and "\x00" not in clean
    # Idempotent
    assert sanitize_filename(clean, max_length=max_length) == clean
```

### Forced Colors परीक्षण
Windows हाई-कॉन्ट्रास्ट थीम चालू करें या Chromium DevTools में `forced-colors: active` अनुकरण करें और जांचें कि फ़ोकस आउटलाइन, स्टेटस बैज और डैशबोर्ड चार्ट/टेबल टॉगल सही काम कर रहे हैं।

### Playwright के साथ End-to-End ब्राउज़र UI परीक्षण (#858, #2326)
```bash
pip install pytest-playwright playwright
```
```bash
playwright install chromium
```
```bash
LLM_PROVIDER=stub AI_STUB_ENABLED=true pytest tests/test_playwright_student_journey.py -v
```
```bash
pytest tests/test_playwright_student_journey.py -v --tracing=retain-on-failure --screenshot=only-on-failure --output=test-results
```
```bash
playwright show-trace test-results/.../trace.zip
```

### OWASP ZAP बेसलाइन सुरक्षा स्कैन (#890)
```bash
# Run local passive baseline scan
python utils/zap_scanner.py --rules .zap/rules.tsv --report zap-report.html --json zap-report.json

# Or run tests verifying rules and header enforcement
pytest tests/test_zap_baseline_scan.py -v
```
```bash
docker run --rm -v $(pwd):/zap/wrk/:rw -t ghcr.io/zaproxy/zaproxy:stable zap-baseline.py \
  -t http://host.docker.internal:5000 \
  -c .zap/rules.tsv \
  -r zap-report.html
```
विस्तृत जानकारी के लिए [docs/ZAP_SECURITY_SCAN.md](docs/ZAP_SECURITY_SCAN.md) पढ़ें।

### रूट संगठन और नए रूट कहाँ जोड़ें (#553, #2081)

यह एप्लिकेशन [`routes/__init__.py`](routes/__init__.py) में `create_app(config_override=None)` फैक्ट्री पैटर्न उपयोग करता है। **`app.py` में सीधे `@app.route(...)` कभी न जोड़ें**—हमेशा संबंधित Blueprint (`routes/resume.py`, `routes/analysis.py`, `routes/interview.py`, `routes/tracker.py`, `routes/practice.py`, `routes/coding_practice.py`, `routes/admin.py`, `routes/auth.py`, `routes/jobs.py`, `routes/reports.py`, `routes/api.py`, या `routes/common.py`) में जोड़ें और टेस्ट फिक्स्चर के लिए [`tests/conftest.py`](tests/conftest.py) का उपयोग करें।

## कंपनी इंटरव्यू तैयारी गाइड जोड़ना

> **कोई कोड बदलाव आवश्यक नहीं:** विस्तृत चरणों और उदाहरणों के लिए [docs/CONTRIBUTING_COMPANY_GUIDE.md](docs/CONTRIBUTING_COMPANY_GUIDE.md) देखें।

- **`data/companies.json`**: मुख्य भर्ती और हायरिंग गाइड प्रोफ़ाइल
- **`data/company_interview_prep.json`**: इंटरव्यू तैयारी गाइड, राउंड और विषय
- **`data/company_contribution_template.json`**: नई कंपनी जोड़ने का संदर्भ टेम्पलेट

[`data/schemas/company.schema.json`](data/schemas/company.schema.json) के अनुसार सभी आवश्यक फ़ील्ड सहित वर्णानुक्रम में जोड़ें (अतिरिक्त/गलत कुंजियाँ अस्वीकृत होती हैं):

```json
  "ExampleCorp": {
    "overview": "ExampleCorp builds cloud developer tools and distributed data platforms.",
    "hiring_process": "Online Assessment -> Technical Interview 1 -> Technical Interview 2 -> HR Interview.",
    "technical_rounds": "Covers Data Structures, Algorithms, SQL, and REST API design.",
    "hr_rounds": "Focuses on ownership, teamwork, and situational behavioral questions.",
    "frequent_topics": [
      "Arrays & HashMaps",
      "Trees & Graphs",
      "SQL Queries & Indexing"
    ],
    "required_skills": [
      "Python or Java",
      "Data Structures & Algorithms",
      "Relational Databases"
    ],
    "prep_tips": "Practice medium coding problems, review SQL joins, and walk through trade-offs clearly.",
    "eligibility": "Minimum 6.5 CGPA with no active backlogs; open to CS, IT, and ECE graduates.",
    "last_updated": "2026-12-01",
    "source": "ExampleCorp Careers Portal (https://careers.examplecorp.com/students)",
    "source_name": "ExampleCorp Careers Portal",
    "source_url": "https://careers.examplecorp.com/students",
    "min_cgpa": 6.5,
    "max_backlogs": 0,
    "branches": ["CS", "IT", "ECE"],
    "eligibility_source": "ExampleCorp Campus Drive Guidelines",
    "is_verified": false,
    "verification_status": "pending",
    "verified_by": null
  }
```

PR खोलने से पहले वैलिडेटर चलाएँ:
```bash
python scripts/validate_company_data.py --strict
```
```bash
# Run the companies.json schema validation test
pytest tests/test_companies_schema.py

# Validate standard company data files in data/
python utils/company_data_validator.py

# Or run using the scripts runner
python scripts/validate_company_data.py

# Or run via Flask CLI
flask validate-company-data
```
उन्नत विकल्प:
```bash
python scripts/validate_company_data.py path/to/my_company.json
```
```bash
python scripts/validate_company_data.py --live
```
```bash
python scripts/validate_company_data.py --strict
```
```bash
python scripts/validate_company_data.py --json
```
```bash
python scripts/validate_company_data.py --quiet
```

## मुफ़्त लर्निंग संसाधन जोड़ना (#885)

`data/learning_resources.json` में केवल 100% मुफ़्त और `https://` लिंक ही जोड़ें (`tests/test_learning_resources_schema.py` द्वारा सत्यापित)।
बाहरी लिंक की वैधता जांचने के लिए (#1799):
```bash
# Check all URLs under data/ with retries and backoff
python scripts/check_resource_links.py

# Check specific files or emit JSON output
python scripts/check_resource_links.py --files data/learning_resources.json --retries 3 --json
```

## Pull Request प्रक्रिया

1. **दस्तावेज़ अपडेट करें**: यदि आपके बदलाव कार्यप्रणाली प्रभावित करते हैं, तो `README.md` / `CONTRIBUTING.md` और उनके हिन्दी अनुवाद (`README.hi.md` / `CONTRIBUTING.hi.md`) भी अपडेट करें।
2. **स्पष्ट कमिट संदेश लिखें**: `feat:`, `fix:`, `docs:`, `refactor:` उपसर्गों का उपयोग करें।
3. **अपने Fork पर पुश करें**:
   ```bash
   git push origin feature/your-feature-name
   ```
4. **Pull Request बनाएँ**: GitHub पर "New Pull Request" चुनें, PR टेम्पलेट भरें, संबंधित `#issue-number` लिंक करें, और हिन्दी अनुवाद बदलावों के लिए किसी हिन्दी भाषी समीक्षक से समीक्षा करवाएँ।

### PR चेकलिस्ट
- [ ] कोड प्रोजेक्ट की शैली दिशानिर्देशों का पालन करता है
- [ ] बदलावों का परीक्षण किया गया है; PR में चलाए गए चेक का विवरण है
- [ ] आवश्यकता अनुसार अंग्रेजी व हिन्दी दस्तावेज़ अपडेट किए गए हैं
- [ ] कमिट संदेश स्पष्ट और वर्णनात्मक हैं
- [ ] `main` ब्रांच के साथ कोई मर्ज विवाद नहीं है
- [ ] PR विवरण बताता है कि बदलाव क्यों और क्या करता है

## स्वचालित PR और Issue लेबलिंग (#2726)

[`.github/workflows/labeler.yml`](.github/workflows/labeler.yml) न्यूनतम अनुमतियों (`contents: read` और कार्य-वार `pull-requests: write` / `issues: write`) व पिन किए गए Actions का उपयोग करके बदले गए फ़ाइल पथ के आधार पर PR और शीर्षक उपसर्ग/कीवर्ड के आधार पर Issues पर स्वतः लेबल लगाता है:

- **PR पथ मैपिंग ([`.github/labeler.yml`](.github/labeler.yml))**: `area: backend`, `area: frontend`, `area: data`, `area: tests`, `area: ci-cd`, `documentation`, और `dependencies`।
- **Issue शीर्षक मैपिंग ([`.github/issue-labeler.yml`](.github/issue-labeler.yml) + [`scripts/classify_issue_labels.py`](scripts/classify_issue_labels.py))**: `[NSoC26][BUG]`, `[NSoC26][FEATURE]`, `feat:`, `fix:`, `docs:`, `security:`, `test:`, `ci:`, `[a11y]`, और `chore:` जैसे उपसर्गों व कीवर्ड से `bug`, `enhancement`, `documentation`, `security`, `testing`, `ci/cd`, `accessibility`, और `chore` लेबल लगाता है।

## निष्क्रिय (Stale) Issue और Pull Request नीति

नए योगदानकर्ताओं के लिए सक्रिय कार्यों को स्पष्ट रखने हेतु [`.github/workflows/stale.yml`](.github/stale.yml) प्रतिदिन निर्धारित समय (`cron: "15 3 * * *"`) पर चलता है:

- **30 दिनों की निष्क्रियता**: बिना किसी गतिविधि के 30 दिनों के बाद issues और pull requests पर `stale` लेबल और एक सूचना टिप्पणी जोड़ी जाती है।
- **स्वचालित सक्रियण**: कोई भी नई टिप्पणी, कमिट या अपडेट `stale` लेबल को अपने आप हटा देता है।
- **अतिरिक्त 14 दिनों के बाद बंद**: `stale` लेबल के बाद 14 और दिनों तक निष्क्रिय रहने वाले items बंद कर दिए जाते हैं (आवश्यक होने पर उन्हें पुनः खोला जा सकता है)।
- **छूट वाले लेबल**: `pinned`, `security`, और `good first issue` (issues) तथा `pinned` और `security` (pull requests) लेबल वाले items कभी stale या auto-close नहीं होते।

## रिलीज़ प्रक्रिया और Semantic Versioning

1. `pyproject.toml` में `[project].version` (`X.Y.Z`) और `CHANGELOG.md` अपडेट करें।
2. `vX.Y.Z` टैग बनाएँ और पुश करें (यह [`.github/workflows/release.yml`](.github/workflows/release.yml) ट्रिगर करता है):
   ```bash
   git checkout main
   git pull origin main
   git tag -a vX.Y.Z -m "Release vX.Y.Z"
   git push origin vX.Y.Z
   ```

## समस्याएँ रिपोर्ट करना (Reporting Issues)

- **Bug Reports**: स्पष्ट शीर्षक, विवरण, पुनरुत्पादन चरण, अपेक्षित बनाम वास्तविक व्यवहार, और स्क्रीनशॉट शामिल करें।
- **Feature Requests**: स्पष्ट शीर्षक, विवरण, उपयोग केस, प्रस्तावित समाधान और विकल्प शामिल करें।
- **सवाल**: [Issues](https://github.com/deepikagandla74/ai-campus-placement-agent/issues) में प्रश्न पूछें।

## सम्मान (Recognition)

योगदानकर्ताओं को प्रोजेक्ट की CONTRIBUTORS फ़ाइल में पहचान दी जाएगी।

AI Campus Placement Agent में योगदान देने के लिए धन्यवाद! 🚀

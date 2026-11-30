# PharmaLead AI — Backend

PharmaLead AI is an intelligent lead qualification, scoring, and opportunity acceleration backend designed specifically for the pharmaceutical and life sciences industries.

This backend project provides a modular architecture powered by FastAPI, Pydantic, Groq (OpenAI open models), DuckDuckGo (DDGS), LangChain, and LangGraph to drive free-first autonomous research, lead extraction, and web discovery workflows.

---

## Free-First AI & Web Discovery Architecture

The Lead Collection Agent is configured with a free-first design:
- **Primary LLM Provider:** Groq API (`GROQ_API_KEY`)
- **Primary Model:** `openai/gpt-oss-120b` (fast inference, high accuracy structured extraction)
- **Fallback Model:** `openai/gpt-oss-20b` (automated fallback if primary hits rate limits)
- **Web Search Provider:** DuckDuckGo Search via the maintained `ddgs` library (**100% free, requires NO API key**)
- **Zero Gemini Quota Dependency:** The agent executes end-to-end query planning, web search, scraping, and lead extraction without depleting Gemini API quotas.
- **Quota Circuit Breaker:** If Groq rate limits are hit across both models, the agent stops further search waves and cleanly finalizes collected leads without failing silently.

---

## Folder Structure

```text
pharmalead-ai/
├── app/
│   ├── main.py                     # FastAPI application entrypoint and middleware
│   ├── api/
│   │   └── routes/                 # Versioned API routes (/health, /api/v1/leads/*)
│   ├── agents/
│   │   └── lead_collection/        # Autonomous Lead Collection Agent & LangGraph workflow
│   ├── workflows/                  # Multi-agent pipelines and orchestrations
│   ├── services/
│   │   ├── llm.py                  # Groq LLM integration with structured Pydantic outputs and 429 fallback
│   │   └── search/                 # DDGS search provider and Google Search grounding abstraction
│   ├── models/
│   │   ├── lead.py                 # Structured LeadRecord, DiscoverySource, completeness metrics
│   │   └── requests.py             # Request & response contracts
│   ├── prompts/
│   │   └── lead_prompts.py         # System prompts, query planning, and extraction instructions
│   ├── tools/
│   │   ├── ssrf_guard.py           # SSRF validator, NAT64 prefix handler, private IP & loopback protection
│   │   ├── robots_checker.py       # Robots.txt compliance checker with caching
│   │   ├── web_fetcher.py          # Safe HTTP client, size limiter, CAPTCHA/bot challenge detector
│   │   ├── link_discovery.py       # Internal link discovery and relevance ranking
│   │   ├── crawler.py              # Multi-page website explorer & contact aggregator
│   │   └── data_validator.py       # Data cleaner, prompt injection defense, completeness scorer
│   ├── knowledge_base/             # RAG indices and clinical guidelines (future)
│   ├── database/                   # ORM models and database connections (future)
│   ├── utils/                      # Shared helpers and loggers
│   └── config/                     # Pydantic Settings configuration system
├── tests/                          # Comprehensive pytest automated test suite (41 tests)
├── docs/                           # Architecture diagrams and technical documentation
├── .env                            # Local environment configuration
├── .env.example                    # Template file for environment variable keys
├── .gitignore                      # Git ignore rules for Python, virtualenv, and secrets
├── requirements.txt                # Python project dependencies
└── README.md                       # Project documentation and getting started guide
```

---

## Features: Autonomous Lead Collection Agent

The Lead Collection Agent (`app/agents/lead_collection/`) autonomously discovers, crawls, verifies, and catalogs pharmaceutical and life-sciences leads without requiring hardcoded lists or URLs.

### Operating Modes

1. **Autonomous Discovery (`POST /api/v1/leads/discover`)**
   - The user supplies business criteria (e.g. target organization type, geography, therapeutic area, desired count).
   - The agent analyzes the goal, plans search angles, and dynamically generates optimized queries via Groq (`openai/gpt-oss-120b`).
   - Executes free web discovery via DuckDuckGo (`ddgs`), finding official organization homepages without requiring search API credits.
   - Evaluates search results and selects relevant candidate websites.
   - Explores each organization's website across key pages (About, Clinical Trials, Services, Departments, Leadership, Contact).
   - Extracts structured facts into a `LeadRecord` adhering to strict factual evidence.
   - Evaluates sufficiency and iteratively refines queries if more leads are required.

2. **Targeted URL Scraping (`POST /api/v1/leads/scrape-url`)**
   - The user supplies a website URL.
   - The agent explores the homepage, identifies high-value internal links, and traverses relevant subpages (up to a configurable limit).
   - Extracts business overview, contact persons, clinical services, products, and contact details.

### Security & Compliance Safeguards

- **SSRF Guard (`app/tools/ssrf_guard.py`)**: Blocks requests to loopback addresses (`127.0.0.1`, `localhost`), internal private subnets (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), link-local IPs, cloud metadata endpoints (`169.254.169.254`), and non-HTTP schemes. Safely validates IPv6 NAT64 (`64:ff9b::/96`) addresses by inspecting the embedded IPv4 address. Validates IP addresses upon redirect.
- **Anti-Bot & CAPTCHA Detection**: Detects Cloudflare or challenge gates and marks target sites as blocked without attempting unauthorized bypasses.
- **Robots.txt Respect**: Automatically checks and honors domain crawling policies.
- **Prompt Injection Defense**: Treats website text as untrusted data; strips prompt injection phrases (`ignore previous instructions`, etc.) and isolates content from system instructions.
- **Controlled Limits**: Configurable request timeouts, per-domain rate limiting, and 2MB page size streaming limits.

---

## Getting Started (Windows Guide)

### Prerequisites

- **Python 3.10+** (Python 3.10, 3.11, or 3.14)
- **Git**

```powershell
python --version
```

---

### Step 1: Create and Activate Virtual Environment

**In PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

*(If script execution is disabled in PowerShell, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`)*

**In Command Prompt (cmd.exe):**

```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

---

### Step 2: Install Dependencies

```powershell
pip install -r requirements.txt
```

---

### Step 3: Configure Environment Variables

Create your local `.env` file from the template:

```powershell
Copy-Item .env.example .env
```

Configure your parameters in `.env`:

```ini
APP_NAME=PharmaLead AI
APP_ENV=development
HOST=127.0.0.1
PORT=8000
DEBUG=True

# Primary Free-First AI Configuration (Groq)
GROQ_API_KEY=your_actual_groq_api_key_here
GROQ_MODEL=openai/gpt-oss-120b
GROQ_FALLBACK_MODEL=openai/gpt-oss-20b

# Free Web Search Provider (Requires NO API key)
SEARCH_PROVIDER=ddgs

# Legacy / Secondary Gemini Configuration (Optional fallback)
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.5-flash
GEMINI_SEARCH_GROUNDING=False

# Web Crawler Controls
CRAWLER_MAX_PAGES_PER_DOMAIN=5
CRAWLER_TIMEOUT_SECONDS=10.0
CRAWLER_MAX_CONTENT_BYTES=2097152
CRAWLER_RATE_LIMIT_DELAY=0.5
CRAWLER_RESPECT_ROBOTS_TXT=True
SSRF_PROTECTION_ENABLED=True

# Agent Workflow Controls
AGENT_MAX_SEARCH_ITERATIONS=3
AGENT_MAX_LEADS_PER_RUN=10
```

> **Note:** Only `GROQ_API_KEY` is required. DuckDuckGo search requires no credentials or API key.

---

### Step 4: Start the Development Server

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive documentation is available at:
- **Swagger UI:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **ReDoc:** [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

---

## API Endpoints & Examples

### 1. Provider Status
**`GET /api/v1/leads/status`**

```powershell
curl http://127.0.0.1:8000/api/v1/leads/status
```

Response:
```json
{
  "status": "healthy",
  "groq_configured": true,
  "groq_model": "openai/gpt-oss-120b",
  "groq_fallback_model": "openai/gpt-oss-20b",
  "active_llm_provider": "groq",
  "gemini_configured": false,
  "gemini_model": "gemini-3.5-flash",
  "gemini_search_grounding": false,
  "search_provider": "ddgs",
  "ssrf_protection_enabled": true,
  "supported_modes": [
    "autonomous_discovery",
    "url_scraping"
  ]
}
```

---

### 2. Autonomous Lead Discovery
**`POST /api/v1/leads/discover`**

Payload:
```json
{
  "organization_type": "Hospitals and healthcare providers",
  "location": "Bengaluru, India",
  "keywords": ["multispecialty hospital", "clinical research"],
  "desired_number_of_leads": 1
}
```

Example cURL:
```powershell
curl -X POST http://127.0.0.1:8000/api/v1/leads/discover `
  -H "Content-Type: application/json" `
  -d '{"organization_type": "Hospitals and healthcare providers", "location": "Bengaluru, India", "desired_number_of_leads": 1}'
```

Sample Response:
```json
{
  "success": true,
  "summary": {
    "mode": "autonomous",
    "total_sources_discovered": 5,
    "websites_explored": 1,
    "pages_crawled": 1,
    "leads_collected": 1,
    "search_queries_used": [
      "Bengaluru multispecialty hospital official website clinical trials pharma partnership",
      "Bengaluru hospital directory \"multispecialty\" \"clinical research\" site:.in"
    ],
    "execution_time_seconds": 27.95,
    "notes": [
      "Generated 4 dynamic search queries based on criteria.",
      "Executed search wave 1; discovered 5 sources and 5 candidate websites.",
      "Crawled websites. Total qualified leads collected: 1/1.",
      "Collection completed with 1 verified lead records."
    ]
  },
  "leads": [
    {
      "organization_name": "Aster Hospitals",
      "organization_type": "Hospital / Healthcare Network",
      "website": "https://www.asterhospitals.in",
      "business_phone": "080-6604-0400",
      "city": "Bengaluru",
      "state": "Karnataka",
      "country": "India",
      "pharmaceutical_relevance": "High",
      "source_urls": [
        "https://www.asterhospitals.in"
      ],
      "data_completeness_score": 0.75
    }
  ],
  "sources": [
    {
      "query": "Bengaluru multispecialty hospital official website",
      "title": "Aster Hospitals Bangalore",
      "url": "https://www.asterhospitals.in",
      "snippet": "Aster Hospitals is a leading multispeciality healthcare group in Bengaluru."
    }
  ],
  "errors": []
}
```

---

### 3. Targeted URL Scraping
**`POST /api/v1/leads/scrape-url`**

Payload:
```json
{
  "url": "https://www.who.int",
  "max_pages": 1,
  "follow_links": false
}
```

---

## Testing

Execute the automated test suite without requiring live API keys or external network calls:

```powershell
pytest -v
```

The test suite (41 tests) covers:
- **Groq & DDGS Integration:** LLM provider initialization, structured Pydantic extraction, 429 rate-limit fallback to `openai/gpt-oss-20b`, quota exhaustion circuit breaker, DDGS response parsing, empty results, timeouts, and internal URL discarding (`tests/test_groq_and_ddgs.py`).
- **SSRF Prevention & Security:** IP filtering, loopback / private blocklists, IPv6 NAT64 validation, scheme validation (`tests/test_ssrf_and_security.py`).
- **Web & Exploration Tools:** Internal link ranking, text extraction, anti-bot challenge detection, multi-page crawling, email/phone discovery, and prompt-injection sanitization (`tests/test_tools.py`).
- **LangGraph Agent Workflow:** Planning, iterative search refinement, crawler execution, deduplication, and completion (`tests/test_agent_workflow.py`).
- **Edge Cases & Error Handling:** Empty search results, all-blocked websites, missing fields, and rate limiting (`tests/test_agent_edge_cases.py`).
- **API Endpoints:** Health, status, discovery, and URL scraping HTTP contracts (`tests/test_api_endpoints.py`).

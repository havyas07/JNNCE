# PharmaLead AI — API Integration Guide & Contract

This technical integration document provides external frontend, web, and mobile developers with the complete specification required to connect to the **PharmaLead AI** backend.

---

## 1. Backend Overview

**PharmaLead AI** is an autonomous intelligence backend designed for pharmaceutical, medical device, and life sciences commercial teams. It automates the end-to-end sales intelligence pipeline across six automated agents:

1. **Agent 1: Lead Collection & Extraction** — Crawls candidate websites, performs autonomous multi-step search queries, and extracts structured organizational data (contacts, location, specialties, departments).
2. **Agent 2: Lead Understanding & Classification** — Classifies entities into standard healthcare/pharma archetypes (e.g. Hospital, Clinic, Diagnostic Lab, Pharma Company, CRO, etc.) with evidence excerpts and confidence metrics.
3. **Agent 3: Lead Potential & Network Intelligence** — Scores macro commercial potential (Direct vs. Network Potential, Priority level High/Medium/Low, discovered institutional partnerships, hospital networks, and research relationships).
4. **Agent 4: Sales Representative Assignment** — Matches leads to qualified sales representatives based on geographical territory, clinical domain expertise, workload capacity, and availability status.
5. **Agent 5: Next Best Action Recommendation** — Determines optimal outreach action (`Call`, `Email`, `Schedule Meeting`, `Follow Up`, `Research First`), urgency, timing, talking points, and specific research tasks.
6. **Agent 6: Business Opportunity Prediction** — Calculates commercial conversion likelihood (`0–100`), conversion tiers, deal loss risk (`Low`, `Medium`, `High`), positive conversion catalysts, friction factors, and tactical sales focus.

### Use Cases for External Websites & Mobile Apps
- **Prospecting Portals:** Allow sales reps or admins to search for targeted life sciences leads by location, entity type, and therapeutic interests.
- **Single URL Lead Enrichment:** Enable reps to paste any hospital, diagnostic center, or pharma company website to generate an intelligence briefing.
- **Field Representative App:** Mobile app for sales reps to view assigned leads, priority scores, next best actions, and talking points before visiting a healthcare client.

---

## 2. API Base URL & Networking

### Local Development URL
When running locally on the development machine:
```
http://127.0.0.1:8000
```
- **API Version 1 Prefix:** `http://127.0.0.1:8000/api/v1`
- **Swagger / OpenAPI Documentation:** `http://127.0.0.1:8000/docs`
- **Interactive UI:** `http://127.0.0.1:8000/ui`
- **Health Check:** `http://127.0.0.1:8000/health`

### Local Area Network (LAN) Testing (Wi-Fi / Mobile Device / Other PC)
By default, the server runs on `127.0.0.1`, which is loopback-only and **cannot be reached from other devices** on the local Wi-Fi.

To make the backend reachable from a mobile device or second laptop on the same local network:
1. Start the server binding to `0.0.0.0`:
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
2. Find the host computer's local IP address (e.g. `192.168.1.150` via `ipconfig` or `ifconfig`).
3. Point the mobile app or second computer to:
   ```
   http://192.168.1.150:8000/api/v1
   ```
4. Ensure the host firewall allows inbound connections on TCP port `8000`.

### Production Cloud Deployment
When deployed to a cloud platform (e.g. AWS, GCP, Render, Railway, DigitalOcean):
```
https://api.yourdomain.com/api/v1
```
*(All endpoints documented below are relative to `/api/v1`).*

---

## 3. Endpoints Specification

### 3.1 Autonomous AI Lead Discovery

Autonomously searches for and identifies candidate organizations, crawls relevant pages, and processes each through the 6-agent pipeline.

- **HTTP Method:** `POST`
- **Endpoint:** `/api/v1/leads/discover`
- **Headers:** `Content-Type: application/json`, `Accept: application/json`

#### Request JSON Schema (`AutonomousDiscoveryRequest`)

| Field | Type | Required | Default | Validation / Constraints | Description |
|---|---|:---:|---|---|---|
| `organization_type` | `string` | No | `null` | Allowed/recommended values: `"Hospitals"`, `"Doctors"`, `"Clinics"`, `"Diagnostic Laboratories"`, `"Pharmacies"`, `"Distributors"`, `"Wholesalers"`, `"Pharmaceutical Companies"`, `"Research Institutions"`, `"CROs"`, `"Medical Colleges"`, `"Other"` | Target entity archetype |
| `location` | `string` | No | `null` | E.g. `"Bengaluru, India"`, `"Mumbai"`, `"Germany"` | Target geographic city, state, or country |
| `industry` | `string` | No | `"Pharmaceutical & Life Sciences"` | Industry scope | Industry or sector focus |
| `keywords` | `array[string]` | No | `[]` | List of string tokens, e.g. `["oncology", "clinical trials"]` | Keywords to steer query generation |
| `product_service_interest` | `string` | No | `null` | E.g. `"Cancer care and trial execution"` | Therapy area, product, or service interest |
| `desired_number_of_leads` | `integer` | No | `5` | `ge: 1`, `le: 25` | Target number of qualified leads to discover |

#### Verified Example Request
```json
{
  "organization_type": "Hospitals",
  "location": "Bengaluru, India",
  "keywords": ["oncology", "clinical trials", "multispecialty"],
  "product_service_interest": "Oncology clinical trials and healthcare partnerships",
  "desired_number_of_leads": 2
}
```

#### Response Structure (`LeadCollectionResponse`)
- **Status Code:** `200 OK`
- Contains:
  - `success` (`boolean`): Whether discovery completed.
  - `status` (`string`): `"completed"`, `"degraded"`, or `"failed"`.
  - `summary` (`object`): Metrics (`mode`, `websites_explored`, `pages_crawled`, `leads_collected`, `execution_time_seconds`, `notes`).
  - `leads` (`array[LeadRecord]`): Full lead records with Agents 1–6 attached.
  - `sources` (`array[DiscoverySource]`): Web queries and sources discovered.
  - `errors` (`array[string]`): Non-fatal audit warnings or provider notes.

---

### 3.2 Manual Website Scraping

Crawls a single specified organization website (homepage and relevant internal pages up to `max_pages`) and processes the extracted lead through the 6-agent pipeline.

- **HTTP Method:** `POST`
- **Endpoint:** `/api/v1/leads/scrape-url`
- **Headers:** `Content-Type: application/json`, `Accept: application/json`

#### Request JSON Schema (`UrlScrapeRequest`)

| Field | Type | Required | Default | Validation / Constraints | Description |
|---|---|:---:|---|---|---|
| `url` | `string` | **Yes** | — | Must be a valid HTTP or HTTPS URL (e.g. `"https://www.examplehospital.com"`) | Target organization website to crawl |
| `max_pages` | `integer` | No | `5` | `ge: 1`, `le: 15` | Maximum number of internal subpages to explore |
| `focus_areas` | `array[string]` | No | `[]` | E.g. `["departments", "clinical trials", "leadership"]` | Specific site sections to prioritize |

#### Verified Example Request
```json
{
  "url": "https://bbh.org.in/",
  "max_pages": 3,
  "focus_areas": ["departments", "clinical research", "contact"]
}
```

---

### 3.3 Supporting Utility Endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/leads/status` | `GET` | Health check, active LLM provider (`groq`/`gemini`/`heuristic`), search engine status. |
| `/api/v1/leads/classify` | `POST` | Agent 2 direct classification on a standalone `LeadRecord`. |
| `/api/v1/leads/analyze-potential` | `POST` | Agent 3 direct potential scoring on a standalone `LeadRecord`. |
| `/api/v1/leads/assign-rep` | `POST` | Agent 4 direct sales rep matching on a standalone `LeadRecord`. |
| `/api/v1/leads/recommend-action` | `POST` | Agent 5 direct next best action on a standalone `LeadRecord`. |
| `/api/v1/leads/predict-opportunity` | `POST` | Agent 6 direct conversion prediction on a standalone `LeadRecord`. |

---

## 4. Full Agent 1–6 Output Response Schema

Every lead returned in the `leads` array of `LeadCollectionResponse` follows the `LeadRecord` structure below.

```json
{
  "organization_name": "Bangalore Baptist Hospital",
  "organization_type": "Hospital",
  "description": "Bangalore Baptist Hospital is an 80-bed multi-specialty institution providing healthcare and clinical research.",
  "website": "https://bbh.org.in/",
  "public_contact_person": null,
  "designation": null,
  "business_email": "contact@bbh.org.in",
  "business_phone": "+91-80-2202-4444",
  "address": "Bellary Road, Hebbal",
  "city": "Bengaluru",
  "state": "Karnataka",
  "country": "India",
  "services": [
    "Inpatient care",
    "Clinical research",
    "Diagnostics",
    "Oncology daycare"
  ],
  "departments": [
    "General Medicine",
    "Obstetrics & Gynaecology",
    "Oncology"
  ],
  "products_or_technologies": [],
  "pharmaceutical_relevance": "High",
  "relevance_summary": "Active hospital with clinical departments representing key drug consumption touchpoints.",
  "source_urls": [
    "https://bbh.org.in/",
    "https://bbh.org.in/departments/"
  ],
  "collection_timestamp": "2026-11-30T20:19:30.123456Z",
  "data_completeness_score": 0.88,
  "completeness_breakdown": {
    "name": true,
    "type": true,
    "website": true,
    "email": true,
    "phone": true,
    "address_or_city": true,
    "services_or_products": true,
    "relevance": true
  },

  "classification": {
    "entity_type": "Hospital",
    "entity_subtype": "Multi-Specialty Hospital",
    "confidence": 0.95,
    "reason": "Name explicitly includes 'Hospital' and services include inpatient care and diagnostics.",
    "evidence": [
      "Name: Bangalore Baptist Hospital",
      "Departments: General Medicine, Oncology"
    ]
  },

  "potential": {
    "overall_score": 78,
    "priority": "High",
    "direct_potential_score": 80,
    "network_potential_score": 75,
    "confidence_score": 0.85,
    "positive_signals": [
      "Located in major tier-1 pharma hub (Bengaluru)",
      "High bed capacity and inpatient volume"
    ],
    "risk_signals": [
      "Key procurement leadership names not directly indexed on homepage"
    ],
    "network_connections": [
      {
        "entity_name": "Baptist Health Network",
        "relationship_type": "Parent Organization",
        "description": "Regional hospital parent network",
        "verified": true,
        "evidence": "Affiliated with Baptist institutional health system.",
        "evidence_url": "https://bbh.org.in/about/"
      }
    ],
    "value_summary": "High priority healthcare institution with substantial inpatient volume.",
    "identified_opportunities": [
      "Formulary inclusion for hospital pharmacy",
      "Clinical trial site engagement"
    ],
    "network_impact_assessment": "Entry point for broader regional network collaboration.",
    "missing_information": [],
    "score_breakdown": "Overall 78/100 = (Direct 80 × 60%) + (Network 75 × 40%)",
    "confidence_basis": "Verified phone, email, and departments identified.",
    "analysis_source": "LLM",
    "recommended_approach": "Direct commercial presentation to medical director and chief pharmacist."
  },

  "assignment": {
    "assigned": true,
    "representative_id": "REP-001",
    "representative_name": "Vikram Malhotra",
    "match_score": 88,
    "location_match_score": 100,
    "expertise_match_score": 85,
    "workload_score": 80,
    "availability_score": 100,
    "rep_availability_status": "Available",
    "rep_current_workload": 5,
    "rep_max_capacity": 15,
    "assignment_explanation": "Assigned to Vikram Malhotra based on territory alignment (Bengaluru) and Hospital expertise.",
    "matched_territory": "Bengaluru",
    "matched_expertise": ["Hospital", "Clinical Trials"]
  },

  "next_action": {
    "action_type": "Call",
    "urgency": "Immediate",
    "recommended_timing": "Within 24 hours",
    "reason": "Direct verified business phone available for immediate qualification.",
    "action_goal": "Connect with head of pharmacy or clinical procurement.",
    "talking_point": "Present specialized pharmaceutical portfolio suited for hospital departments.",
    "confidence": 0.9,
    "required_contact_method": "phone",
    "research_tasks": []
  },

  "opportunity_prediction": {
    "conversion_score": 85,
    "conversion_category": "Likely to Convert",
    "loss_risk": "Low",
    "confidence": 0.88,
    "positive_factors": [
      "Institutional scale: High commercial purchasing capacity as a Hospital",
      "High pharmaceutical therapy and product relevance",
      "Verified official web presence"
    ],
    "risk_factors": [
      "Low commercial friction",
      "Clear direct contact channels available"
    ],
    "explanation": "Bangalore Baptist Hospital demonstrates high commercial readiness (85/100) with confirmed contactability and clear therapeutic alignment.",
    "recommended_sales_focus": "Initiate direct executive briefing and request formulary submission review.",
    "missing_information": [],
    "score_breakdown": "Conversion Score 85/100 = (Fit 90 × 25%) + (Evidence 90 × 20%) + (Contact 90 × 20%) + (Rep 80 × 15%) + (Action 75 × 20%)"
  }
}
```

---

## 5. Error Responses & Status Codes

All errors return standard JSON conforming to FastAPI's error format:
```json
{
  "detail": "Descriptive error message explaining the failure"
}
```

| HTTP Status | Cause | How External Frontend / App Should Handle |
|---|---|---|
| `400 Bad Request` | SSRF Security Policy Violation (e.g. user provided `http://127.0.0.1`, `http://localhost`, private subnet IP, or non-HTTP scheme). | Display alert: *"The requested URL is blocked by security policies."* |
| `422 Unprocessable Entity` | Schema validation error (e.g. missing required `url` field or `max_pages` $> 15$). | Display input validation error on the offending field. |
| `429 Too Many Requests` | External search or AI provider rate limit. Backend seamlessly falls back to rule-based heuristics. | Handled automatically in degraded mode. |
| `500 Internal Server Error` | Unhandled backend exception or network timeout during crawl. | Prompt user to retry request. Form input state is preserved. |

---

## 6. Frontend Integration Examples (Web)

### Vanilla JavaScript (`fetch`)

```javascript
const API_BASE_URL = 'http://127.0.0.1:8000/api/v1'; // or your deployed domain

// 1. Autonomous AI Lead Discovery
async function discoverLeads(criteria) {
  try {
    const response = await fetch(`${API_BASE_URL}/leads/discover`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json'
      },
      body: JSON.stringify({
        organization_type: criteria.leadType,          // e.g. "Hospitals"
        location: criteria.location,                   // e.g. "Bengaluru, India"
        keywords: criteria.keywords || [],             // e.g. ["oncology", "trials"]
        product_service_interest: criteria.requirements || "",
        desired_number_of_leads: criteria.count || 3
      })
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(errorData.detail || 'Lead discovery failed');
    }

    const data = await response.json();
    console.log(`Discovered ${data.leads.length} leads in ${data.summary.execution_time_seconds}s`);
    return data.leads;
  } catch (error) {
    console.error('Error discovering leads:', error);
    throw error;
  }
}

// 2. Manual Website Scraping
async function scrapeLeadWebsite(url, focusAreas = []) {
  try {
    const response = await fetch(`${API_BASE_URL}/leads/scrape-url`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json'
      },
      body: JSON.stringify({
        url: url,                                     // e.g. "https://bbh.org.in/"
        max_pages: 5,
        focus_areas: focusAreas                       // e.g. ["departments", "contact"]
      })
    });

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(errorData.detail || 'Scraping failed');
    }

    const data = await response.json();
    return data.leads[0]; // Extracted and enriched lead record
  } catch (error) {
    console.error('Error scraping website:', error);
    throw error;
  }
}
```

### React / Next.js Component Example

```jsx
import React, { useState } from 'react';

const API_BASE_URL = process.env.NEXT_PUBLIC_PHARMALEAD_API || 'http://127.0.0.1:8000/api/v1';

export default function LeadDiscoveryWidget() {
  const [leadType, setLeadType] = useState('Hospitals');
  const [location, setLocation] = useState('Bengaluru, India');
  const [leads, setLeads] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError(null);

    try {
      const res = await fetch(`${API_BASE_URL}/leads/discover`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          organization_type: leadType,
          location: location,
          desired_number_of_leads: 3
        })
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || 'Discovery failed');
      }

      const data = await res.json();
      setLeads(data.leads);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-6 max-w-4xl mx-auto">
      <form onSubmit={handleSubmit} className="space-y-4 bg-white p-6 rounded-xl shadow">
        <div>
          <label className="block text-sm font-bold">Target Entity</label>
          <select value={leadType} onChange={(e) => setLeadType(e.target.value)} className="w-full border p-2 rounded">
            <option value="Hospitals">Hospitals</option>
            <option value="Diagnostic Laboratories">Diagnostic Laboratories</option>
            <option value="Pharmaceutical Companies">Pharmaceutical Companies</option>
            <option value="Clinics">Clinics</option>
          </select>
        </div>

        <div>
          <label className="block text-sm font-bold">Location</label>
          <input value={location} onChange={(e) => setLocation(e.target.value)} className="w-full border p-2 rounded" />
        </div>

        <button type="submit" disabled={loading} className="bg-blue-600 text-white px-4 py-2 rounded">
          {loading ? 'Executing 6-Agent Pipeline...' : 'Discover Leads'}
        </button>
      </form>

      {error && <div className="mt-4 p-3 bg-red-50 text-red-700 rounded">{error}</div>}

      <div className="mt-6 space-y-4">
        {leads.map((lead, idx) => (
          <div key={idx} className="border p-4 rounded-xl bg-slate-50">
            <h3 className="text-lg font-bold">{lead.organization_name}</h3>
            <p className="text-sm text-slate-600">{lead.city}, {lead.state}</p>

            {/* Agent 3 Opportunity */}
            <div className="mt-2 text-sm">
              <span className="font-semibold">Agent 3 Priority:</span> {lead.potential?.priority} ({lead.potential?.overall_score}/100)
            </div>

            {/* Agent 4 Sales Rep Assignment */}
            <div className="mt-1 text-sm">
              <span className="font-semibold">Assigned Rep:</span> {lead.assignment?.representative_name} ({lead.assignment?.match_score}% match)
            </div>

            {/* Agent 5 Next Best Action */}
            <div className="mt-1 text-sm">
              <span className="font-semibold">Recommended Action:</span> {lead.next_action?.action_type} ({lead.next_action?.recommended_timing})
            </div>

            {/* Agent 6 Opportunity Prediction */}
            <div className="mt-1 text-sm">
              <span className="font-semibold">Conversion Likelihood:</span> {lead.opportunity_prediction?.conversion_category} ({lead.opportunity_prediction?.conversion_score}/100) &bull; Loss Risk: {lead.opportunity_prediction?.loss_risk}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
```

---

## 7. Mobile Application Integration (Flutter / Dart)

A mobile app built with Flutter (iOS and Android) can communicate directly with the same backend.

```dart
import 'dart:convert';
import 'package:http/http.dart' as http;

class PharmaLeadService {
  // Use http://10.0.2.2:8000 for Android Emulator connecting to host localhost,
  // or your host machine's LAN IP (e.g. http://192.168.1.150:8000),
  // or production URL (https://api.yourdomain.com).
  static const String baseUrl = 'http://10.0.2.2:8000/api/v1';

  static Future<List<dynamic>> discoverLeads({
    required String leadType,
    required String location,
    int count = 3,
  }) async {
    final uri = Uri.parse('$baseUrl/leads/discover');
    final response = await http.post(
      uri,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'organization_type': leadType,
        'location': location,
        'desired_number_of_leads': count,
      }),
    );

    if (response.statusCode == 200) {
      final data = jsonDecode(response.body);
      return data['leads'] as List<dynamic>;
    } else {
      final error = jsonDecode(response.body);
      throw Exception(error['detail'] ?? 'Failed to discover leads');
    }
  }

  static Future<Map<String, dynamic>> scrapeWebsite(String url) async {
    final uri = Uri.parse('$baseUrl/leads/scrape-url');
    final response = await http.post(
      uri,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'url': url,
        'max_pages': 5,
      }),
    );

    if (response.statusCode == 200) {
      final data = jsonDecode(response.body);
      final leads = data['leads'] as List<dynamic>;
      if (leads.isNotEmpty) {
        return leads[0] as Map<String, dynamic>;
      }
      throw Exception('No lead data extracted from website');
    } else {
      final error = jsonDecode(response.body);
      throw Exception(error['detail'] ?? 'Failed to scrape website');
    }
  }
}
```

---

## 8. CORS Configuration (Important Verification)

### Current Status
- **Inspection Finding:** In the current `app/main.py`, FastAPI's `CORSMiddleware` is **not yet registered**.
- **Impact:**
  - Same-origin calls (e.g. serving from the backend's own UI at `http://127.0.0.1:8000/ui`) work seamlessly.
  - Native mobile applications (Flutter/React Native/iOS/Android) are not restricted by browser CORS and can call the API directly.
  - **Cross-origin web browsers** (e.g. if the other developer runs a React/Next.js app on `http://localhost:3000` or a separate domain) will encounter browser CORS preflight blocking until CORS middleware is enabled on the backend.

### Required Backend Addition for Production / Cross-Origin Web
When ready to connect the external web app, the following standard middleware should be added to `app/main.py`:

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",       # Developer's local React / Next.js web app
        "https://your-frontend-domain.com", # Production web domain
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

---

## 9. API Integration Architecture Flow

```
+-------------------------------------------------------------+
|        External Client (Website / Flutter Mobile App)       |
+-------------------------------------------------------------+
                              |
                     HTTP POST JSON Request
       (/api/v1/leads/discover  OR  /api/v1/leads/scrape-url)
                              v
+-------------------------------------------------------------+
|              PharmaLead AI (FastAPI Backend)                |
|  - Input validation (Pydantic)                              |
|  - SSRF Security Guard (URL verification)                   |
+-------------------------------------------------------------+
                              |
                              v
+-------------------------------------------------------------+
|                 Orchestrated 6-Agent Cascade                |
|                                                             |
|  1. LeadCollectionAgent     -> Web search / site crawl      |
|  2. LeadUnderstandingAgent  -> Entity classification        |
|  3. LeadPotentialAgent      -> Opportunity & network score  |
|  4. LeadAssignmentAgent     -> Sales representative match   |
|  5. NextActionAgent         -> Outreach action & timing     |
|  6. OpportunityPrediction   -> Conversion & deal loss risk  |
+-------------------------------------------------------------+
                              |
                     Unified JSON Response
                    (LeadCollectionResponse)
                              v
+-------------------------------------------------------------+
|        External UI Rendering (Web / Tablet / Mobile)        |
|  - Lead Overview & Contact Info                             |
|  - Priority Score & Classification Badge                    |
|  - Assigned Representative Pill                             |
|  - Next Best Action Button & Talking Points                 |
|  - Conversion Likelihood & Risk Alerts                      |
+-------------------------------------------------------------+
```

---

## 10. External Developer Integration Checklist

Use this checklist to track frontend/mobile integration progress:

- [ ] **Base URL Setup:** Configure client environment variable (`NEXT_PUBLIC_API_URL` or Flutter constant) pointing to the running backend (`http://<ip>:8000/api/v1`).
- [ ] **Health Check Checkpoint:** Test `GET /api/v1/leads/status` to ensure network connectivity before initiating queries.
- [ ] **Discovery Form:** Implement Mode A UI with `organization_type`, `location`, `keywords`, and `desired_number_of_leads`.
- [ ] **Scraping Form:** Implement Mode B UI with URL field enforcing `http://` or `https://`.
- [ ] **Loading State:** Show an animated spinner or progress banner (lead extraction and multi-agent synthesis takes 5–25 seconds depending on crawl depth).
- [ ] **Timeout Setting:** Set HTTP client timeout to at least **60 seconds** to accommodate real-time web exploration.
- [ ] **Card Component Rendering:**
  - [ ] Render basic organization info (`organization_name`, `website`, `city`, `business_phone`, `business_email`).
  - [ ] Render Agent 2 badge (`classification.entity_type`, `classification.confidence`).
  - [ ] Render Agent 3 metrics (`potential.overall_score`, `potential.priority`, `potential.value_summary`).
  - [ ] Render Agent 4 assignment (`assignment.representative_name`, `assignment.match_score`).
  - [ ] Render Agent 5 recommendation (`next_action.action_type`, `next_action.urgency`, `next_action.talking_point`).
  - [ ] Render Agent 6 prediction (`opportunity_prediction.conversion_score`, `opportunity_prediction.conversion_category`, `opportunity_prediction.loss_risk`).
- [ ] **Graceful Degradation:** Check `data.status === 'degraded'` to inform users if AI provider quotas defaulted to deterministic heuristics.
- [ ] **Error Handling:** Handle HTTP 400 (SSRF blocked) and HTTP 422 (validation error) with friendly user alerts.

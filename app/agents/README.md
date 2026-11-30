# Agents Module

This directory houses the autonomous AI agents for PharmaLead AI.

## Implemented Agents

### 1. Lead Collection Agent (`app/agents/lead_collection/`)
An autonomous research and discovery agent powered by Google Gemini, LangChain, and LangGraph.

- **Autonomous Discovery Mode**: Intelligently plans queries, grounds searches with Google Search, crawls candidate organizational websites, extracts verified facts, and assesses relevance to pharmaceutical operations.
- **URL Scraping Mode**: Autonomously discovers and navigates internal pages (About, Clinical Trials, Services, Leadership, Contact) of a user-supplied website to extract a complete lead profile.
- **Security & Safety**: Integrates SSRF protection, anti-bot challenge detection, robots.txt compliance, and prompt-injection sanitization.

---

## Future Planned Agents

- **Qualification Agent**: Scores fit against specific therapy areas, trial phases, and target buyer profiles.
- **Assignment Agent**: Matches qualified leads to the most appropriate sales or medical science liaisons (MSLs).
- **Opportunity Acceleration Agent**: Suggests high-converting next steps and personalized engagement collateral.

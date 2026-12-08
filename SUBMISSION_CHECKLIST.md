# MemoraX SNH'26 Submission Checklist (`SUBMISSION_CHECKLIST.md`)

## Engineering & Security Readiness
- [x] Complete `backend/` and `frontend/` source verified present and modular
- [x] `ruff check .` passes with `0` errors
- [x] `pytest -v` passes all `155` tests (including Scenarios A/B/C and HttpOnly cookie/CSRF tests)
- [x] Frontend `tsc --noEmit`, `next lint`, `vitest run` (`28` tests / `8` files), and `next build` (`14` routes) pass
- [x] Playwright Chrome 15-step E2E workflow (`npm run test:e2e`) passes cleanly
- [x] Live Gemini `gemini-2.5-flash` extraction, conflict proposal, chat, and `503` retry verified
- [x] Server-managed `HttpOnly` cookie session + `X-CSRF-Token` + `Origin` guardrails active (`localStorage` raw-key storage eliminated)
- [x] `.env`, `frontend/.env.local`, and `*.sqlite` excluded from VCS & release archive
- [x] Reproducible benchmark reports (`eval` 60 + `all` 150) generated in `backend/reports/`
- [x] Documentation suite complete (`README.md`, `ARCHITECTURE.md`, `docs/DIAGRAMS.md`, `API_DOCUMENTATION.md`, `DATABASE_SCHEMA.md`, `EVALUATION.md`, `DEPLOYMENT.md`, `SECURITY.md`, `LIMITATIONS.md`, `THIRD_PARTY.md`, `THIRD_PARTY_DISCLOSURES.md`, `DEMO_SCRIPT.md`, `REQUIREMENTS_TRACEABILITY.md`, `TEST_RESULTS.md`, `FINAL_AUDIT.md`, `SUBMISSION_CHECKLIST.md`)
- [x] Clean distributable source archive `MemoraX_Final_Verified.zip` built, secret-scanned, extracted, and checksummed (`ARCHIVE_MANIFEST.txt`)

## Blocked / External Post-Submission Actions
- [ ] Run `alembic upgrade head` against live Supabase PostgreSQL + `pgvector`
- [ ] Provision Render backend (`render.yaml`) & Vercel frontend (`frontend/vercel.json`) with production credentials
- [ ] Execute live smoke checks against deployed cloud endpoints

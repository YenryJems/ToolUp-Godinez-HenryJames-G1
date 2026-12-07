# ToolUp — Verified Cebu City Service Provider Directory & Job Map

**Live Deployment:** https://toolup-gamma.vercel.app/  
**GitHub Repository:** https://github.com/YenryJems/ToolUp-Godinez-HenryJames-G1

**ToolUp** is a Django 6 + PostgreSQL (Supabase) web application that connects **Cebu City Clients** with **Admin-verified Service Providers** across **12 local service specialties** and all **80 Cebu City barangays**.

Built with a **Natural Trust** UI (`#F4F7F5` / `#134E4A` / `#10B981`), ToolUp combines an interactive **Cebu City Job Map** (OpenFreeMap + MapLibre GL JS), a **Verified Service Provider Directory**, a **Double-Booking-Protected Direct Booking Lifecycle**, **Dual-Role Credential Verification** backed by private **Supabase Storage**, and **Mutual 5-Star Ratings**.

---

## Core Features

### 1. Interactive Cebu City Job Map (`/map/`)
- **75% Map | 25% Live Job Rail** powered by **OpenFreeMap + MapLibre GL JS** (zero API key required) with real Cebu City building footprints and instant toggle between **Clean Map** (`liberty`) and **GTA6 Mono** (`positron` monochrome white building blocks).
- **Drop-Pin Job Posting with Editable Address Autofill**: Clients click anywhere on the Cebu City map (or use the GPS locate button) to drop a pin; keyless ArcGIS reverse geocoding automatically fills the street/barangay address while keeping the input editable.
- **Role-Driven Map Workflow**:
  - **Clients** post jobs, filter by specialty/barangay, review incoming provider requests, accept/decline providers, and lock/unlock jobs.
  - **Verified Service Providers** browse open Cebu City map pins, submit job requests, and mark accepted map jobs as `COMPLETED`.
  - **Admins** oversee live map postings and moderate locked/open status.

### 2. Verified Service Provider Directory (`/directory/`)
- Search and filter Admin-verified, booking-accepting Service Providers by **12 specialties**, keyword, and any of the **80 Cebu City barangays** (`config/constants.py`).
- **Multi-Specialty Support**: Service Providers can register a primary trade plus multiple additional specialties (`TechnicianProfile.specialties` M2M) across:
  - Plumbing, Electrical, IT Troubleshooting, Construction & Masonry, Cashier & Retail Staff, Security Guard, Carpentry & Furniture, Aircon & Refrigeration, Housekeeping & Cleaning, Painting & Finishing, Delivery & Logistics, and Event Staff & Catering.

### 3. Direct Booking Lifecycle & Double-Booking Guard (`/bookings/`)
- **Fixed 2-Hour Time Slots**: Clients book future dates in `08:00-10:00`, `10:00-12:00`, `13:00-15:00`, or `15:00-17:00` slots (`/bookings/create/<technician_id>/`).
- **Database-Level Double-Booking Protection**: Active `PENDING` and `ACCEPTED` slots are disabled in the UI and enforced at the database layer via a conditional `UniqueConstraint` (`unique_active_booking_slot`).
- **Role-Enforced State Transitions** (`/bookings/<id>/`):
  - `PENDING -> ACCEPTED` (assigned Service Provider only)
  - `PENDING -> CANCELLED` (Client cancels or Service Provider declines)
  - `ACCEPTED -> COMPLETED` (assigned Service Provider only)
  - `ACCEPTED -> CANCELLED` (Client or assigned Service Provider)
  - `COMPLETED` and `CANCELLED` are terminal states.

### 4. Dual-Role Verification & Private Supabase Storage
- **Service Providers** (`/technicians/verification/`) and **Clients** (`/accounts/verification/`) upload government IDs, Cebu City barangay clearances, and trade licenses.
- **Private Bucket Storage**: Credentials upload to a private **Supabase Storage** bucket (`verification-documents`) with automatic local-disk fallback when `SUPABASE_SERVICE_ROLE_KEY` is not configured.
- **Signed-URL Admin Review** (`/dashboard/admin/verifications/` & `/technicians/documents/<pk>/`): Admins inspect credentials securely via short-lived signed URLs, approve or reject with a required reason, and grant **Verified** badges to both Clients and Service Providers.

### 5. Mutual Public Profiles & 5-Star Ratings
- **Public Service Provider Profiles** (`/technicians/<pk>/`): Displays verification status, all specialties, Cebu City service barangay, average star rating, and verified client reviews.
- **Public Client Profiles** (`/clients/<pk>/`): Displays client verification status, neighborhood, and mutual rating history (Admin accounts return `404`).
- **Mutual Reviews**: 1–5 star ratings and comments on completed direct bookings (`/reviews/create/<booking_id>/`) and completed map job requests (`/reviews/job-request/<request_id>/`).

### 6. Strict Role-Access Barriers & Unified Top-Nav UI
- **Compact Top Header + Upper-Right Profile Dropdown**: No redundant sidebars or duplicated page-header buttons. Every role sees only the navigation tabs and actions relevant to its responsibilities:

| Role | Top Header Navigation | Access Boundaries |
| :--- | :--- | :--- |
| **Guest** | Home, Sign In, Register | View landing page, register, or sign in. All core feature views (`/map/`, `/directory/`, dashboards, profiles, bookings) require authentication (`LoginRequiredMixin`). |
| **Client** | Client Dashboard, Cebu Job Map, Service Providers | Post map jobs, hire from `/directory/`, book slots, manage own bookings, upload Client verification docs. |
| **Service Provider** | Provider Dashboard, Cebu Job Map, Client Bookings | Apply to map jobs, manage incoming Client bookings, edit multi-specialty profile, upload Provider verification docs. Blocked (`403 Forbidden`) from `/directory/`. |
| **Admin** | Admin Dashboard, Cebu Job Map, Verification Queue | Search/filter/toggle user accounts, review dual-role verification documents, moderate map jobs. |

---

## Tech Stack

- **Backend**: Python 3.12+ (tested on 3.13), Django `6.1.3`, `psycopg[binary]` `3.3.9`, `whitenoise` `6.12.0`
- **Hosting & Database**: **Vercel** (`@vercel/python` WSGI serverless runtime) + **Supabase PostgreSQL** (automatic local SQLite fallback for offline dev & unit tests) + **Supabase Storage** private bucket
- **Frontend**: Django MVT Templates, Bootstrap 5.3, Custom Natural Trust CSS (`static/css/custom.css`), Vanilla ES6 JavaScript (`static/js/app.js`, `static/js/cebu_map.js`)
- **Mapping & Geocoding**: MapLibre GL JS + OpenFreeMap vector styles (`liberty`, `positron`) + keyless ArcGIS reverse geocoding
- **Quality & Tooling**: Ruff (`0.17.6`), Coverage (`7.17.5`, 91% total coverage), Django `TestCase` suite (48 tests)

---

## Setup & Run Steps

### 1. Clone and install dependencies
```powershell
git clone https://github.com/YenryJems/ToolUp-Godinez-HenryJames-G1.git
cd ToolUp-Godinez-HenryJames-G1
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure environment variables (`.env`)
Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```
- **Local SQLite (default offline dev)**: Leave `DATABASE_URL`, `DB_HOST`, and `DB_NAME` blank (or keep the placeholder `DB_PASSWORD`). Django automatically uses `db.sqlite3`.
- **Supabase PostgreSQL**: Set `SECRET_KEY` and paste your Supabase **Session Pooler** URI (IPv4-compatible, port `5432`) into `DATABASE_URL` — or set the individual `DB_HOST`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_PORT=5432`, and `DB_SSLMODE=require` values.
- **Supabase Private Storage (optional)**: Create a private bucket named `verification-documents` in Supabase Storage, then set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_STORAGE_BUCKET=verification-documents` in `.env`. Without these, uploads fall back to local `media/`.

### 3. Apply database migrations
```powershell
python manage.py migrate
```

### 4. Seed demo accounts and Cebu City showcase data
Run the core demo seeder (creates the 3 baseline categories, sample bookings/reviews, and the 3 demo role accounts):
```powershell
python manage.py seed_test_accounts
```

*(Optional)* Populate the full Cebu City showcase dataset (**12 specialties**, **47 multi-specialty Service Providers**, **7 Clients**, **39 Cebu City Map Jobs**, requests, and reviews):
```powershell
python manage.py seed_cebu_showcase
```

#### Demo Accounts
| Role | Username | Email | Password |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin_demo` | `admin.demo@toolup.cebu.ph` | `ToolUpDemo2026!` |
| **Service Provider** | `tech_demo` | `tech.demo@toolup.cebu.ph` | `ToolUpDemo2026!` |
| **Client** | `client_demo` | `client.demo@toolup.cebu.ph` | `ToolUpDemo2026!` |

### 5. Run the development server
```powershell
python manage.py runserver
```
Open `http://127.0.0.1:8000/` in your browser.

---

## Production Deployment (Vercel + Supabase PostgreSQL)

- **Live URL:** https://toolup-gamma.vercel.app/
- **Production Branch:** `main`
- **Database:** Hosted PostgreSQL on **Supabase** (`ap-southeast-1` Session Pooler)

### Test Accounts (Live & Local)
| Role | Username | Email | Password |
| :--- | :--- | :--- | :--- |
| **Admin** | `admin_demo` | `admin.demo@toolup.cebu.ph` | `ToolUpDemo2026!` |
| **Service Provider** | `tech_demo` | `tech.demo@toolup.cebu.ph` | `ToolUpDemo2026!` |
| **Client** | `client_demo` | `client.demo@toolup.cebu.ph` | `ToolUpDemo2026!` |

### Deployment Steps Followed
1. **Hosted Database Provisioning (Supabase):** Created a PostgreSQL project on Supabase, configured the IPv4-compatible Session Pooler connection (`port 5432`, `sslmode=require`), ran `python manage.py migrate` to apply all 28 migrations, and seeded baseline + Cebu City showcase data (`seed_test_accounts` and `seed_cebu_showcase`).
2. **Production Packaging & WSGI Entrypoint:** Declared runtime dependencies (`Django==6.1.3`, `psycopg[binary]==3.3.9`, `whitenoise==6.12.0`) under PEP 621 `[project]` in `pyproject.toml` (and `requirements.txt`), exposed `app = application` in `toolup/wsgi.py`, and configured `vercel.json` to route all requests to `toolup/wsgi.py` on `python3.12`.
3. **Static Files & Security Hardening:** Added `whitenoise.middleware.WhiteNoiseMiddleware` with `WHITENOISE_USE_FINDERS = True` in `toolup/settings.py` so CSS/JS/SVG assets serve cleanly under `DEBUG=False`, and enabled HTTPS proxy headers + secure session/CSRF cookies (`SECURE_PROXY_SSL_HEADER`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `X_FRAME_OPTIONS = "DENY"`).
4. **Vercel Environment Variables:** Configured Production secrets strictly in Vercel Project Settings (never committed to Git): `SECRET_KEY`, `DJANGO_DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DB_ENGINE`, `DB_HOST`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_PORT`, `DB_SSLMODE`, `SUPABASE_URL`, and `SUPABASE_STORAGE_BUCKET`.
5. **Deploy & Live Verification:** Deployed `main` to Vercel without build cache, promoted the production build to `https://toolup-gamma.vercel.app/`, and verified HTTPS access, static assets, live Supabase data (43 verified providers across 12 specialties), Cebu City Job Map, role-based access control, and the custom `404` page.

---

## Quality Checks, Linting & Testing

```powershell
# Static lint check (Ruff)
ruff check .

# Django system checks
python manage.py check

# Full test suite (48 tests)
python manage.py test
```

> **Note when `.env` points to live Supabase PostgreSQL**: Clear `DATABASE_URL`/`DB_HOST`/`DB_NAME` in your shell session so Django runs tests against an isolated in-memory SQLite database instead of attempting `CREATE DATABASE` on Supabase's pooler:
> ```powershell
> $env:DATABASE_URL=""; $env:DB_HOST=""; $env:DB_NAME=""; python manage.py test
> ```

---

## Key URLs Reference

| Route | Purpose |
| :--- | :--- |
| `/` | Landing page |
| `/map/` | Interactive Cebu City Job Map (75% Map \| 25% Job Rail) |
| `/directory/` | Verified Service Provider Directory (Authenticated Clients & Admins; `403` for Providers, login redirect for Guests) |
| `/technicians/<id>/` | Public Service Provider Profile & Reviews |
| `/clients/<id>/` | Public Client Profile & Reviews (`404` for Admins) |
| `/accounts/dashboard/` | Role-aware redirect to Client, Provider, or Admin Dashboard |
| `/accounts/verification/` | Client verification document upload |
| `/technicians/verification/` | Service Provider verification document upload |
| `/technicians/profile/edit/` | Service Provider multi-specialty & availability settings |
| `/dashboard/admin/verifications/` | Admin dual-role Verification Queue |
| `/technicians/documents/<id>/` | Authorized signed-URL credential preview |
| `/bookings/create/<technician_id>/` | Direct booking creation with slot availability guard |
| `/bookings/<id>/` | Booking detail & role-enforced status transitions |
| `/reviews/create/<booking_id>/` | Client review for completed direct booking |
| `/reviews/job-request/<request_id>/` | Mutual review for completed map job request |

---

## Project Layout

```text
toolup/          Django settings, root URLs, WSGI/ASGI entrypoints
config/          80 Cebu City barangays, fixed booking slots, shared constants
accounts/        CustomUser, auth, role mixins, dashboards, client profiles, seed commands
services/        ServiceCategory model and Verified Service Provider Directory view
technicians/     TechnicianProfile (multi-specialty M2M), VerificationDocument, Supabase Storage adapter
bookings/        Booking (conditional active-slot constraint), JobPost, JobRequest, Cebu Map views
reviews/         Review (direct booking & mutual map job reviews with 1..5 check constraint)
templates/       Natural Trust Bootstrap 5 templates, top navbar, profile dropdown, role dashboards
static/          Custom CSS (Natural Trust theme) and Vanilla ES6 JS (app.js, cebu_map.js)
docs/            Implementation & completion reports
```

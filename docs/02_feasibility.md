# 5. Feasibility analysis

## Technical feasibility — high
All components use mature open-source software: Django 5.2 LTS (security support to April 2028), PostgreSQL 16,
DRF, ReportLab (with arabic-reshaper and python-bidi for Urdu shaping and RTL), WhiteNoise, Gunicorn. The
prototype was built and tested end to end on a single 4-vCPU machine; the measured throughput (docs/PERFORMANCE.md)
comfortably exceeds the expected load of a district pilot. The only hard dependencies that are *not* technically
available are official government interfaces (NADRA, police systems), which is an institutional, not a technical,
limitation; the provider architecture lets them be added without changing the workflow.

## Operational feasibility — medium
Landlords and tenants already have smartphones and CNICs; the UI is bilingual and mobile-responsive. Police and legal
officers need a short orientation (Administrator manual). Risks: low digital literacy among some landlords (mitigated
by property-dealer role), and the need for police stations to accept an electronic application — which requires a
provincial decision (see Legal matrix L-05, open question 3).

## Legal feasibility — conditional
KP Act XIV of 2014 requires a written, referenced, notarised agreement and police information within 7 days. The
platform supports these steps but notarisation, stamp duty and the official police receipt remain outside it. ETO
s.31(1)(e) creates uncertainty about purely electronic execution of tenancy agreements. A legal opinion is required
before production (docs/10_legal_traceability_matrix.md).

## Economic feasibility — high
Hosting for a district pilot fits within a small managed PaaS budget (one web service, managed PostgreSQL, a private
object-storage bucket, SMS gateway). There are no licence fees. Main recurring costs: SMS OTP messages and
operations staff.

## Schedule feasibility
The prototype was delivered in a single development phase; a production pilot would additionally need legal review,
security penetration testing, an SMS gateway contract, and an MoU with the district police.

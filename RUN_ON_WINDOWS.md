# Run PakRent Verify on Windows

Two ways. **Option A (Docker)** needs the fewest installs. **Option B (Python)** runs directly on Windows.
Both give the same site at http://localhost:8000 with fictional demonstration accounts.

First, unzip `pakrent_verify_v0.1.1.zip`, for example to `C:\pakrent_verify`. In File Explorer open that
folder, click the address bar, type `powershell` and press Enter: a PowerShell window opens **in that folder**.
Run every command below in that window.

---

## Option A — Docker Desktop

1. Install **Docker Desktop** from https://www.docker.com/products/docker-desktop/ and start it. Wait until it says
   *Engine running*. (It may ask to install WSL 2 and restart Windows the first time — accept.)
2. Install **Python 3.13** from https://www.python.org/downloads/ — on the first installer screen tick
   **"Add python.exe to PATH"**. (Only used once, to generate the secret keys.)
3. In PowerShell, in the project folder:

```powershell
py scripts\setup_local.py --docker
docker compose up --build
```

   The first build takes a few minutes. It is ready when you see `Booting worker`. Leave this window open.

4. Open a **second** PowerShell window in the same folder and create the demo accounts and the example agreement:

```powershell
docker compose exec web python manage.py seed_demo_accounts
docker compose exec -e EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend web python manage.py run_demo_scenario
```

   The first command prints the demo e-mail addresses and passwords. Copy them somewhere.

5. Open **http://localhost:8000** (use `localhost`, not `127.0.0.1`) and sign in.

Stop: press `Ctrl+C` in the first window. Start again later: `docker compose up` (data is kept).
Delete everything: `docker compose down -v`.

---

## Option B — Python + PostgreSQL (no Docker)

1. Install **Python 3.13** from https://www.python.org/downloads/ and tick **"Add python.exe to PATH"**.
2. Install **PostgreSQL 16** from https://www.postgresql.org/download/windows/ (EDB installer). Keep the default
   port 5432 and **remember the password you choose for the `postgres` user**. You can untick Stack Builder.
3. In PowerShell, in the project folder:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\setup_local.py
```

   The last command asks for the PostgreSQL password (typing is hidden), then creates the database, the demo
   accounts and the example agreement. It ends with **Setup complete**. Demo logins are in `demo_credentials.txt`.

4. Start the site:

```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

5. Open **http://127.0.0.1:8000** and sign in. Stop with `Ctrl+C`; start again later with step 4 only.

These commands call the virtual environment's Python directly, so you never need `Activate.ps1` and the
"running scripts is disabled" error cannot happen.

---

## Signing in

| Account | Notes |
|---|---|
| landlord, tenant, tenant2, dealer | password only |
| legal, police, district_admin, provincial_admin, sysadmin | after the password, a 6-digit code is required. In demo mode it is **shown in a yellow box on the screen** — no SMS is sent |

Click **اردو** in the top bar to switch the whole site to Urdu.

## If something goes wrong

| Message | Fix |
|---|---|
| `py` is not recognized | Python is not installed or not on PATH: reinstall and tick "Add python.exe to PATH", then open a new PowerShell window |
| `Could not connect to PostgreSQL` | PostgreSQL service not running (Windows: Services → postgresql-x64-16 → Start) or wrong password: run `.\.venv\Scripts\python.exe scripts\setup_local.py --force-env` |
| `docker` is not recognized / `cannot connect to the Docker daemon` | Start Docker Desktop and wait for *Engine running* |
| `set POSTGRES_PASSWORD in .env` | Run `py scripts\setup_local.py --docker` first, in the project folder |
| Port 8000 already in use | Close the other program, or run `runserver 8001` (Option B) and open http://127.0.0.1:8001 |
| Forgot demo passwords | Option B: open `demo_credentials.txt`. Option A: run the `seed_demo_accounts` command again (it prints new passwords) |

Everything in this demo is fictional. Identity and police checks are simulated, and every PDF says
"DEMONSTRATION DOCUMENT — NOT AN OFFICIAL GOVERNMENT REGISTRATION CERTIFICATE".

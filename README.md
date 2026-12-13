# Elmassreen Daily Retail Orders Automation

Scrapes yesterday's **"تحت التوصيل"** orders from `https://khairelmasreen.tech/retail-orders` order-by-order and appends them to the **`تحت التوصيل`** tab of your Google Sheet every day at **9:00 AM Cairo time**.

## 1. Local Setup & Test

1. Copy `.env.example` to `.env` and fill in `SITE_EMAIL` and `SITE_PASSWORD`.
2. Activate the virtual environment and run a dry-run test (prints scraped rows without touching Google Sheets):
   ```powershell
   .\.venv\Scripts\python.exe scraper.py --dry-run
   ```
3. To test a specific date:
   ```powershell
   .\.venv\Scripts\python.exe scraper.py --dry-run --date 2026-11-27
   ```

## 2. Create Free Google Service Account (Required for Unattended / GitHub Actions Writes)

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create (or select) a free project.
2. Enable the **Google Sheets API** and **Google Drive API**.
3. Go to **IAM & Admin → Service Accounts → Create Service Account** (any name, e.g., `elmassreen-sheets-bot`).
4. Open the created Service Account → **Keys → Add Key → Create new key → JSON** and download it.
5. Copy the service account's `client_email` (looks like `...@...iam.gserviceaccount.com`), open your Google Sheet (`1LXUAJ8fXxf8yd2HaqYJmGyeuYMjUjMM1PZUNKgAfvY8`), click **Share**, and give that email **Editor** access.
6. For local runs, save the downloaded JSON as `D:\elmassreen automation\service_account.json` (git-ignored) and run:
   ```powershell
   .\.venv\Scripts\python.exe scraper.py
   ```

## 3. Deploy to GitHub Actions (Runs Free Even When Your PC Is Off)

1. Create a **private** GitHub repository and push this folder (`git init`, `git add .`, `git commit`, `git push`).
   - `.gitignore` excludes `.env`, `service_account.json`, and `.venv/` so secrets stay off GitHub.
2. In your GitHub repo go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `SITE_EMAIL`: your khairelmasreen.tech login email
   - `SITE_PASSWORD`: your khairelmasreen.tech login password
   - `SPREADSHEET_ID`: `1LXUAJ8fXxf8yd2HaqYJmGyeuYMjUjMM1PZUNKgAfvY8`
   - `GOOGLE_SERVICE_ACCOUNT_JSON`: paste the **entire contents** of the downloaded service account `.json` file
3. Go to the **Actions** tab → **Daily Retail Orders Sync** → **Run workflow** to test it once in the cloud.
4. From then on, it runs automatically every day at `07:00 UTC` (`09:00 AM` Egypt winter time `UTC+2`). During Egypt Summer DST (`UTC+3`), update the cron in `.github/workflows/daily_orders.yml` to `0 6 * * *`.

## 4. Streamlit Web App (Date Picker + Preview + Reorder on Mobile & Laptop)

Run the web interface locally:
```powershell
.\.venv\Scripts\streamlit.exe run app.py
```
*(Optional: add `APP_PASSWORD=...` to `.env` to protect the app with a password.)*

### Deploy Free on Streamlit Community Cloud (Access from Any Phone or Laptop)
1. Push this folder to a **private** GitHub repository (`.gitignore` excludes `.env`, `service_account.json`, and `.streamlit/secrets.toml`).
2. Sign in to [share.streamlit.io](https://share.streamlit.io/) with GitHub → click **Create app** → choose your repo, branch (`main`), and main file path `app.py`.
3. Click **Advanced settings → Secrets** and paste the contents formatted like `.streamlit/secrets.toml.example` (including `APP_PASSWORD`, `SITE_EMAIL`, `SITE_PASSWORD`, `SPREADSHEET_ID`, `SHEET_TAB_NAME`, and `[gcp_service_account]` fields from your `service_account.json`).
4. Click **Deploy!** You'll get an HTTPS URL you can open from any phone or laptop to pick a date, preview orders, move orders up/down, and write them to Google Sheets.

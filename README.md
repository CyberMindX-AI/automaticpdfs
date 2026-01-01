# Google Drive Monitor Setup Guide

## 1. Google Cloud Setup
1. Go to [Google Cloud Console](https://console.cloud.google.com/).
2. Create a new project.
3. Enable **Google Drive API** and **Google Sheets API** for that project.
4. Go to **Credentials** -> **Create Credentials** -> **OAuth client ID**.
   - Application type: **Desktop app**.
5. Download the JSON file, rename it to `credentials.json`, and place it in this folder (`checkingnewdoc`).

## 2. Google Sheet Setup
1. Create a new Google Sheet.
2. The script uses `Sheet1` by default.
3. Copy the **Spreadsheet ID** from the URL:
   `https://docs.google.com/spreadsheets/d/SpreadsheetID/edit`

## 3. Configuration
1. Rename `.env.example` to `.env`.
2. Open `.env` and fill in:
   - `GOOGLE_SHEET_ID`: Your sheet ID from step 2.
   - `N8N_WEBHOOK_URL`: Your n8n webhook URL.

## 4. Run the Script
Double-click `run_monitor.bat` or run:
```powershell
.\venv\Scripts\python monitor.py
```

*Note: On the first run, a browser window will open asking you to log in to your Google account to authorize the app.*

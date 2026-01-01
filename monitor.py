import os
import time
import requests
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from dotenv import load_dotenv
import threading
from flask import Flask

# Load environment variables
load_dotenv()

# --- Render Web Service Fix ---
# Render Web Services require a port to be bound to pass health checks.
# If you are using a "Background Worker", this is not needed, but it helps if you are on the "Web Service" tier.
app = Flask(__name__)

@app.route('/')
def home():
    return "Monitor is running OK", 200

def run_web_server():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)
# ------------------------------

# Configuration
SCOPES = [
    'https://www.googleapis.com/auth/drive.metadata.readonly',
    'https://www.googleapis.com/auth/spreadsheets'
]

# Render provides env vars, but local uses file
# We will check if we have the JSON content in an ENV VAR (common for Render) 
# or a file path
SERVICE_ACCOUNT_FILE = 'service_account.json'
SPREADSHEET_ID = os.getenv('GOOGLE_SHEET_ID')
WEBHOOK_URL = os.getenv('N8N_WEBHOOK_URL')
CHECK_INTERVAL = int(os.getenv('CHECK_INTERVAL', 600)) # Default 10 minutes

import json

def authenticate():
    """Authenticates using Service Account from Env Var or File."""
    creds = None
    
    # Option 1: Load from Environment Variable (Best for Render)
    json_creds = os.getenv('GOOGLE_SERVICE_ACCOUNT_JSON')
    if json_creds:
        try:
            service_account_info = json.loads(json_creds)
            creds = service_account.Credentials.from_service_account_info(
                service_account_info, scopes=SCOPES)
            print("Authenticated using Environment Variable.")
            return creds
        except json.JSONDecodeError as e:
            print(f"Error parsing GOOGLE_SERVICE_ACCOUNT_JSON: {e}")
            return None

    # Option 2: Load from Local File (Best for Local Dev)
    if os.path.exists(SERVICE_ACCOUNT_FILE):
        creds = service_account.Credentials.from_service_account_file(
            SERVICE_ACCOUNT_FILE, scopes=SCOPES)
        print(f"Authenticated using local file: {SERVICE_ACCOUNT_FILE}")
    else:
        print(f"Error: Credentials not found. Set GOOGLE_SERVICE_ACCOUNT_JSON env var or place {SERVICE_ACCOUNT_FILE} in folder.")
        return None
    return creds

def get_all_google_docs(service):
    """Retrieve a list of all Google Docs."""
    print("Fetching list of Google Docs from Drive...")
    docs = []
    page_token = None
    while True:
        try:
            response = service.files().list(
                q="mimeType='application/vnd.google-apps.document' and trashed=false",
                spaces='drive',
                fields='nextPageToken, files(id, name, webViewLink)',
                pageToken=page_token
            ).execute()
            
            for file in response.get('files', []):
                docs.append(file)
                
            page_token = response.get('nextPageToken', None)
            if page_token is None:
                break
        except Exception as e:
            print(f"Error fetching docs: {e}")
            break
            
    print(f"Found {len(docs)} docs in Drive.")
    return docs

def get_stored_docs(service, spreadsheet_id):
    """Retrieve the list of doc IDs already stored in the Google Sheet."""
    print("Fetching stored docs from Sheet...")
    try:
        result = service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id, range="'Sheet1'!A:A").execute()
        rows = result.get('values', [])
        stored_ids = {row[0] for row in rows if row}
        print(f"Found {len(stored_ids)} docs already tracked in Sheet.")
        return stored_ids
    except HttpError as err:
        print(f"Error reading sheet: {err}")
        return set()

def append_doc_to_sheet(service, spreadsheet_id, doc):
    """Append a single doc details to the sheet."""
    values = [[doc['id'], doc['name'], doc['webViewLink']]]
    body = {'values': values}
    try:
        service.spreadsheets().values().append(
            spreadsheetId=spreadsheet_id, 
            range="'Sheet1'!A:C",
            valueInputOption="USER_ENTERED", 
            body=body
        ).execute()
        print(f"Saved to sheet: {doc['name']}")
    except HttpError as err:
        print(f"Error writing to sheet: {err}")

def save_all_to_sheet(service, spreadsheet_id, docs):
    """Bulk save all docs to sheet (Used for First Run)."""
    values = [[doc['id'], doc['name'], doc['webViewLink']] for doc in docs]
    body = {'values': values}
    try:
        service.spreadsheets().values().append(
            spreadsheetId=spreadsheet_id, 
            range="'Sheet1'!A:C",
            valueInputOption="USER_ENTERED", 
            body=body
        ).execute()
        print(f"Bulk saved {len(docs)} docs to sheet.")
    except HttpError as err:
        print(f"Error writing to sheet: {err}")

def notify_n8n(doc, webhook_url):
    """Send doc data to n8n webhook and wait for response."""
    print(f"New Doc found: {doc['name']} - Sending to n8n...")
    payload = {
        "id": doc['id'],
        "name": doc['name'],
        "url": doc['webViewLink'],
        "timestamp": "new"
    }
    
    try:
        response = requests.post(webhook_url, json=payload, timeout=120) 
        if response.status_code == 200:
            print("n8n acknowledged (200 OK).")
            return True
        else:
            print(f"n8n returned error: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        print(f"Error sending to n8n: {e}")
        return False

def check_for_new_docs():
    """Main logic to check for new docs."""
    creds = authenticate()
    if not creds:
        return

    try:
        drive_service = build('drive', 'v3', credentials=creds)
        sheet_service = build('sheets', 'v4', credentials=creds)

        current_docs = get_all_google_docs(drive_service)
        stored_ids = get_stored_docs(sheet_service, SPREADSHEET_ID)

        if not stored_ids:
            print("First run detected (Sheet is empty). Saving all docs...")
            if current_docs:
                save_all_to_sheet(sheet_service, SPREADSHEET_ID, current_docs)
            else:
                print("No docs found in Drive to save.")
        else:
            print("Comparing results...")
            new_docs_count = 0
            for doc in current_docs:
                if doc['id'] not in stored_ids:
                    # NEW DOC DETECTED
                    new_docs_count += 1
                    if WEBHOOK_URL:
                        success = notify_n8n(doc, WEBHOOK_URL)
                        if success:
                            append_doc_to_sheet(sheet_service, SPREADSHEET_ID, doc)
                        else:
                            print(f"Skipping save for {doc['name']} because n8n did not respond with success.")
                    else:
                        print(f"New doc found: {doc['name']}, but N8N_WEBHOOK_URL is not set. Saving locally only.")
                        append_doc_to_sheet(sheet_service, SPREADSHEET_ID, doc)
            
            if new_docs_count == 0:
                print("No new docs found.")
                
    except Exception as e:
        print(f"An unexpected error occurred: {e}")

def main():
    if not SPREADSHEET_ID:
        print("Please set GOOGLE_SHEET_ID in .env")
        return

    print(f"Starting Monitor... Checking every {CHECK_INTERVAL} seconds.")
    
    # Start the dummy web server in the background to keep Render happy
    t = threading.Thread(target=run_web_server)
    t.daemon = True
    t.start()
    
    while True:
        print("\n--- Starting Check ---")
        check_for_new_docs()
        print(f"--- Check Complete. Sleeping for {CHECK_INTERVAL} seconds ---")
        time.sleep(CHECK_INTERVAL)

if __name__ == '__main__':
    main()

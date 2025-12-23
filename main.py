import os
import asyncio
import nest_asyncio
import json
import sqlite3
import hashlib
import threading
import time
from datetime import datetime
import logging
from imap_tools import MailBox, A
import re
from telegram import Update
from telegram.ext import ContextTypes, Application, CommandHandler, MessageHandler, filters
import google.generativeai as genai
import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN=os.getenv("TELEGRAM_BOT_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ALLOWED_USER_ID = [int(id) for id in os.getenv("ALLOWED_USER_ID").split(",")]  # Your Telegram User ID(s)

EMAIL_USER = os.getenv("EMAIL_USER")
EMAIL_PASS = os.getenv("EMAIL_PASS")
IMAP_SERVER = os.getenv("IMAP_SERVER")
DB_FILE = "expenses.db"

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

class Database:
    def __init__(self, db_file):
        self.db_file = db_file
        self.init_db()

    def init_db(self):
        conn = sqlite3.connect(self.db_file)
        c = conn.cursor()
        c.execute('''
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT,
                description TEXT,
                amount REAL,
                category TEXT,
                mode TEXT,
                notes TEXT,
                raw_text TEXT,
                hash TEXT UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.commit()
        conn.close()

    def add_transaction(self, data, raw_text):
        # Create hash to prevent duplicates (Date + Amount + Description)
        unique_str = f"{data.get('date')}{data.get('amount')}{data.get('description')}"
        tx_hash = hashlib.md5(unique_str.encode()).hexdigest()

        conn = sqlite3.connect(self.db_file)
        c = conn.cursor()
        try:
            if data.get('amount') in [None, 0] or data.get('description') is None:
                raise Exception("Missing amount or description")
            
            c.execute('''
                INSERT INTO transactions (date, description, amount, category, mode, notes, raw_text, hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                data.get('date'),
                data.get('description'),
                data.get('amount'),
                data.get('category'),
                data.get('mode'),
                data.get('notes'),
                raw_text,
                tx_hash
            ))
            conn.commit()
            return True
        
        except Exception as e:
            logger.error(f"Invalid input: {e}")
            return False
        
        except sqlite3.IntegrityError:
            logger.info(f"Duplicate detected: {data.get('description')}")
            return False
        finally:
            conn.close()

# Initialize Database
db = Database(DB_FILE)

# Initialize Gemini
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash') # Or 'gemini-1.5-flash', etc.

model = genai.GenerativeModel(
    'gemini-2.5-flash-lite',
    generation_config={"response_mime_type": "application/json"}
)


# --- SYNCHRONOUS BRAIN ---
# We make this synchronous so the Email Thread can use it directly.
# The Telegram Bot will wrap it in asyncio.to_thread to stay async.
def parse_text_sync(text):
    prompt = f"""
    You are a financial transaction parser. 
    Extract the following fields from the text:
    
    Text: "{text}"
    
    Required JSON Structure:
    {{
        "description": "Short name of service in title case.",
        "amount": 0.00,
        "category": "One of [Food, Transport, Shopping, Groceries, Bills, Entertainment, Health, Church]",
        "date": "YYYY-MM-DD" (use today {datetime.now().strftime('%Y-%m-%d')} if not specified),
        "mode": "One of [PayNow, Cash, Credit]" (default to Cash if not indicated),
        "notes": "Any extra details. If merchant name is provided, indicate it here."
    }}

    If there are multiple entries of transactions given, return multiple JSON objects.
    """
    try:
        response = model.generate_content(prompt)
        return json.loads(response.text)
    except Exception as e:
        logger.error(f"Gemini Parsing Error: {e}")
        return None
    
# --- TELEGRAM HANDLER ---
async def telegram_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ALLOWED_USER_ID:
        return 

    text = update.message.text
    status_msg = await update.message.reply_text("🤔 Analyzing...")
    
    # Run the Sync Brain in a separate thread to keep Telegram responsive
    data = await asyncio.to_thread(parse_text_sync, text)

    if len(data) > 0:
        if not isinstance(data, list):
            data = [data]
        
        for entry in data:
            print(entry)
            success = db.add_transaction(entry, text)
            if success:
                response = (
                    f"✅ *Logged*\n"
                    f"🛒 {entry['description']}\n"
                    f"💰 ${entry['amount']}\n"
                    f"📂 {entry['category']}"
                )
            else:
                response = "⚠️ Duplicate transaction or invalid data."

            await update.message.reply_text(response, parse_mode='Markdown')
    else:
        response = "❌ Could not understand that."

    # await status_msg.edit_text(response, parse_mode='Markdown')

# --- EMAIL LISTENER (THREADED) ---
# This runs in a permanent background thread
def email_background_loop():
    logger.info("📧 Email Listener started...")
    while True:
        try:
            # Connect to Gmail
            with MailBox(IMAP_SERVER).login(EMAIL_USER, EMAIL_PASS) as mailbox:
                # Wait up to 60s for a new event
                responses = mailbox.idle.wait(timeout=60)
                
                if responses:
                    # Fetch ONLY unseen emails to avoid re-processing old stuff
                    for msg in mailbox.fetch(A(seen=False), limit=5, reverse=True):
                        
                        logger.info(f"📩 New Email from: {msg.from_} | Subject: {msg.subject}")
                        
                        # --- FILTER LOGIC ---
                        # Relaxed filter for debugging. 
                        # Check if 'transaction' or 'alert' is in the subject OR body
                        # content_to_check = (msg.subject + msg.text).lower()
                        
                        # if "transaction" in content_to_check or "alert" in content_to_check:
                        if msg.from_ == 'bryan.loo@outlook.com' and 'transaction' in msg.subject.lower():
                            logger.info("Processing Transaction Email...")
                            
                            # Clean body
                            clean_body = re.sub('<[^<]+?>', '', msg.text or msg.html)[:1000]
                            
                            # Call Brain (Directly, because we are already in a background thread)
                            data = parse_text_sync(clean_body)
                            
                            if data:
                                success = db.add_transaction(data, clean_body)
                                if success:
                                    logger.info(f"✅ Email Saved: {data['description']} - ${data['amount']}")
                                else:
                                    logger.info("Duplicate or Invalid Email Transaction")
                            else:
                                logger.warning("Gemini could not extract JSON from email")
                        else:
                            logger.info("Email ignored (did not match filter keywords).")

        except Exception as e:
            logger.error(f"Email Loop Error: {e}")
            time.sleep(10) # Wait before reconnecting

def main():
    # Apply nest_asyncio to allow nested event loops if needed
    nest_asyncio.apply()
    
    # Start Email Listener in a separate Thread
    email_thread = threading.Thread(target=email_background_loop, daemon=True)
    email_thread.start()

    # Start Telegram Bot
    logger.info("🚀 Bot started...")
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, telegram_handler))
    application.run_polling()
    
if __name__ == '__main__':
    main()
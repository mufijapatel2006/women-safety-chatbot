from twilio.rest import Client
from dotenv import load_dotenv
import os

# Load .env once
load_dotenv()

print("SID:", os.getenv("TWILIO_SID"))
print("AUTH:", os.getenv("TWILIO_AUTH"))
print("NUMBER:", os.getenv("TWILIO_NUMBER"))

# Initialize Twilio client
client = Client(os.getenv("TWILIO_SID"), os.getenv("TWILIO_AUTH"))

try:
    message = client.messages.create(
        body="🚨 Test SMS from hackathon app",
        from_=os.getenv("TWILIO_NUMBER"),
        to=os.getenv("TEST_PHONE_NUMBER", "+91XXXXXXXXXX")  # Your verified number
    )
    print("✅ SMS sent! SID:", message.sid)
except Exception as e:
    print("❌ Failed to send SMS:", e)

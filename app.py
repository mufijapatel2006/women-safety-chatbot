from flask import Flask, request, jsonify
import os
from twilio.rest import Client
from dotenv import load_dotenv
from flask_cors import CORS
from google.cloud import dialogflow
import random
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from tinydb import TinyDB

app = Flask(__name__)
CORS(app)

# -------------------- DATABASE SETUP --------------------
# SQLAlchemy (for alerts)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///alerts.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
sqldb = SQLAlchemy(app)

# TinyDB (for contacts)
db = TinyDB('contacts.json')
contacts_table = db.table('contacts')

# -------------------- CALMING TIPS --------------------
calming_tips = [
    "Take a deep breath in... and out. Repeat 5 times.",
    "It’s okay to feel this way. You are stronger than you think.",
    "Drink a glass of water and give yourself a short break.",
    "Try writing down your thoughts, it often clears the mind.",
    "Remember: tough times don’t last, but tough people do 💪."
]

def get_random_tip():
    return random.choice(calming_tips)

# -------------------- ENV SETUP --------------------
os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "serviceACC.json"
load_dotenv()

last_intent = {"awaiting_confirmation": False, "type": None}

TWILIO_SID = os.getenv("TWILIO_SID")
TWILIO_AUTH = os.getenv("TWILIO_AUTH")
TWILIO_NUMBER = os.getenv("TWILIO_NUMBER")
client = Client(TWILIO_SID, TWILIO_AUTH)

# -------------------- ALERT MODEL --------------------
class Alert(sqldb.Model):
    id = sqldb.Column(sqldb.Integer, primary_key=True)
    user_name = sqldb.Column(sqldb.String(100), nullable=False)
    phone = sqldb.Column(sqldb.String(15), nullable=False)
    message = sqldb.Column(sqldb.String(250), nullable=False)
    latitude = sqldb.Column(sqldb.Float, nullable=True)
    longitude = sqldb.Column(sqldb.Float, nullable=True)
    timestamp = sqldb.Column(sqldb.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<Alert {self.id} - {self.user_name}>"

# Create SQLAlchemy tables
with app.app_context():
    sqldb.create_all()

# -------------------- CONTACTS --------------------
@app.route("/contacts", methods=["POST"])
def add_contact():
    data = request.json
    name = data.get("name")
    phone = data.get("phone")
    if not name or not phone:
        return jsonify({"error": "Name and phone required"}), 400
    contacts_table.insert({'name': name, 'phone': phone})
    return jsonify({"message": "Contact added"})

@app.route("/contacts", methods=["GET"])
def get_contacts():
    all_contacts = contacts_table.all()
    return jsonify({"contacts": all_contacts})

# -------------------- DIALOGFLOW --------------------
DIALOGFLOW_PROJECT_ID = "womensafetybot-jxm9"
DIALOGFLOW_LANGUAGE_CODE = "en"

def detect_intent_texts(session_id, text):
    session_client = dialogflow.SessionsClient()
    session = session_client.session_path(DIALOGFLOW_PROJECT_ID, session_id)
    text_input = dialogflow.TextInput(text=text, language_code=DIALOGFLOW_LANGUAGE_CODE)
    query_input = dialogflow.QueryInput(text=text_input)
    response = session_client.detect_intent(session=session, query_input=query_input)
    return response.query_result

# -------------------- SAFETY TIMER ALERT --------------------
@app.route('/api/send-sms-checkin', methods=['POST'])
def send_sms_checkin():
    data = request.json
    lat = data.get('lat')
    lon = data.get('lon')

    # Compose message
    url = f"https://www.google.com/maps?q={lat},{lon}" if lat and lon else "Location not available"
    body = f"⚠️ ALERT: Your contact may need help. Location: {url}"

    contacts = contacts_table.all()[:3]  # limit to first 3 contacts
    if not contacts:
        return jsonify({"error": "No contacts available"}), 400

    for c in contacts:
        try:
            message = client.messages.create(
                body=body,
                from_=TWILIO_NUMBER,
                to=c["phone"]
            )
            print(f"SMS sent to {c['name']} ({c['phone']}), SID: {message.sid}")
        except Exception as e:
            print(f"Failed to send SMS to {c['phone']}: {e}")
            return jsonify({"error": f"Failed to send SMS to {c['phone']}"}), 500

    return jsonify({"status": "ok", "message": "Safety timer alert sent!"})

# -------------------- CHATBOT --------------------
@app.route("/chat", methods=["POST"])
def chat():
    data = request.json
    user_msg = data.get("message", "")
    lat = data.get("lat")
    lon = data.get("lon")
    session_id = data.get("session_id", "default")

    user_reply = user_msg.strip().lower()

    # if intent == "Emergency Alert":
    #     last_intent.update({"awaiting_confirmation": True, "type": "emergency"})
    #     reply = "Emergency alert detected! Do you want me to alert your contacts immediately?"

    # SOS keyword
    if "sos" in user_reply:
        send_sms_to_contacts(lat, lon)
        return jsonify({"reply": f"Contacts alerted! Location: https://www.google.com/maps?q={lat},{lon}"})

    # YES/NO confirmation flow
    if last_intent.get("awaiting_confirmation"):
        if user_reply == "yes":
            if last_intent.get("type") == "alert":
                send_sms_to_contacts(lat, lon)
                reply = f"Contacts alerted! Location: https://www.google.com/maps?q={lat},{lon}"
            elif last_intent.get("type") == "sad":
                reply = get_random_tip()
            elif last_intent.get("type") == "emergency":
                send_sms_to_contacts(lat, lon)  # same SMS function
                reply = f"Emergency contacts alerted! Location: https://www.google.com/maps?q={lat},{lon}"

        elif user_reply == "no":
            if last_intent.get("type") == "alert":
                reply = "Okay, I won't alert anyone. Stay safe."
            elif last_intent.get("type") == "sad":
                reply = "Okay, I’m here if you need me."

            elif last_intent.get("type") == "emergency":
                reply = "Okay, no emergency alert sent."
        else:
            reply = "Please reply with 'yes' or 'no'."

        # Reset after handling
        last_intent.update({"awaiting_confirmation": False, "type": None})
        return jsonify({"reply": reply})
    
    

    # Otherwise, check Dialogflow
    result = detect_intent_texts(session_id, user_msg)
    intent = result.intent.display_name
    reply = result.fulfillment_text

    # Custom mapping
    if intent in ["Danger Alert", "Request Help"]:
        last_intent.update({"awaiting_confirmation": True, "type": "alert"})
        reply = "Do you want me to alert your contacts?"

    elif intent == "Emergency Alert":
        last_intent.update({"awaiting_confirmation": True, "type": "emergency"})
        reply = "Emergency alert detected! Do you want me to alert your contacts immediately?"

    elif intent == "Companion Response":
        last_intent.update({"awaiting_confirmation": True, "type": "sad"})
        reply = "I’m here for you. Would you like some calming tips?"

    return jsonify({"reply": reply})


# -------------------- SEND SMS --------------------
def send_sms_to_contacts(lat=None, lon=None):
    location = f"https://www.google.com/maps?q={lat},{lon}" if lat and lon else "Location not available"
    body = f"⚠️ ALERT: Your contact needs help. Location: {location}"
    contacts = contacts_table.all()[:3]
    if not contacts:
        print("No contacts to alert.")
        return
    for c in contacts:
        try:
            message = client.messages.create(
                body=body,
                from_=TWILIO_NUMBER,
                to=c["phone"]
            )
            print(f"SMS sent to {c['name']} ({c['phone']}), SID: {message.sid}")
            # Save alert in DB
            new_alert = Alert(user_name=c['name'], phone=c['phone'], message=body, latitude=lat, longitude=lon)
            sqldb.session.add(new_alert)
            sqldb.session.commit()
        except Exception as e:
            print(f"Failed to send SMS to {c['phone']}: {e}")

# -------------------- VIEW ALERTS --------------------
@app.route("/alerts", methods=["GET"])
def get_alerts():
    all_alerts = Alert.query.order_by(Alert.timestamp.desc()).all()
    alerts_list = []
    for alert in all_alerts:
        alerts_list.append({
            "id": alert.id,
            "user_name": alert.user_name,
            "phone": alert.phone,
            "message": alert.message,
            "latitude": alert.latitude,
            "longitude": alert.longitude,
            "timestamp": alert.timestamp.strftime("%Y-%m-%d %H:%M:%S")
        })
    return jsonify({"alerts": alerts_list})


# -------------------- DELETE / CLEAR ALERTS --------------------
@app.route("/alerts/<int:alert_id>", methods=["DELETE"])
def delete_alert(alert_id):
    alert = Alert.query.get(alert_id)
    if not alert:
        return jsonify({"error": "Alert not found"}), 404
    sqldb.session.delete(alert)
    sqldb.session.commit()
    return jsonify({"message": f"Alert {alert_id} deleted"})


@app.route("/alerts", methods=["DELETE"])
def clear_alerts():
    try:
        num_deleted = Alert.query.delete()
        sqldb.session.commit()
        return jsonify({"message": f"All alerts cleared ({num_deleted})"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# -------------------- MAIN --------------------
if __name__ == "__main__":
    app.run(debug=True)

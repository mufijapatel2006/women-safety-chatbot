from app import sqldb, Alert, app

with app.app_context():
    alerts = Alert.query.all()
    for a in alerts:
        print(f"{a.id} | {a.user_name} | {a.phone} | {a.message} | {a.latitude}, {a.longitude} | {a.timestamp}")

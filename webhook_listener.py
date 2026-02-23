from flask import Flask, request, jsonify
import subprocess
import logging
import os
import xml.etree.ElementTree as ET

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

@app.route('/webhook', methods=['POST'])
def webhook():
    logging.info(f"Request method: {request.method}, content-type: {request.content_type}")
    raw_data = request.get_data(as_text=True)
    logging.info(f"Raw webhook data (length {len(raw_data)}): {raw_data}")
    
    data = None
    try:
        data = request.get_json(force=True)
    except Exception as e:
        logging.warning(f"JSON parse failed: {e}, trying XML")
        try:
            root = ET.fromstring(raw_data)
            data = {}
            for child in root:
                if child.tag == 'Event':
                    data['Event'] = child.text
                elif child.tag == 'Item':
                    item = {}
                    for item_child in child:
                        if item_child.tag == 'Type':
                            item['Type'] = item_child.text
                        elif item_child.tag == 'Name':
                            item['Name'] = item_child.text
                        elif item_child.tag == 'UserData':
                            userdata = {}
                            for ud_child in item_child:
                                if ud_child.tag == 'Played' and ud_child.text:
                                    userdata['Played'] = ud_child.text.lower() == 'true'
                            item['UserData'] = userdata
                    data['Item'] = item
        except Exception as xml_e:
            logging.error(f"XML parse also failed: {xml_e}")
            return jsonify({"status": "error", "message": "Invalid JSON or XML"}), 400
    
    if not data:
        logging.warning("No data parsed from webhook request")
        return jsonify({"status": "error", "message": "No data"}), 400
    
    logging.info(f"Webhook event: {data.get('Event')}, Item: {data.get('Item', {}).get('Name', 'Unknown')}")
    
    event = data.get("Event")
    item_type = data.get("Item", {}).get("Type")
    played = data.get("Item", {}).get("UserData", {}).get("Played", False)
    
    if event == "UserDataSaved" and item_type == "Episode" and played:
        logging.info(f"Episode watched: {data.get('Item', {}).get('Name')} - Triggering playlist recreation.")
        try:
            # Run jellyfin.py in the background (non-blocking)
            subprocess.Popen(["python", "D:/Scripts/Jellyfin/jellyfin.py"], cwd=os.path.dirname("D:/Scripts/Jellyfin/jellyfin.py"))
        except Exception as e:
            logging.error(f"Failed to run jellyfin.py: {e}")
            return jsonify({"status": "error", "message": str(e)}), 500
    else:
        logging.info("Ignored non-matching event.")
    
    return jsonify({"status": "ok"}), 200

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
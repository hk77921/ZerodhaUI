###############################################################################
#
# The MIT License (MIT)
#
# Copyright (c) Zerodha Technology Pvt. Ltd.
#
# This is simple Flask based webapp to generate access token and get basic
# account info like holdings and order.
#
# To run this you need Kite Connect python client and Flask webserver
#
#   pip install Flask
#   pip install kiteconnect
#
#   python examples/flask_app.py
###############################################################################
import os
import json
import logging
from datetime import date, datetime
from decimal import Decimal

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

from flask import Flask, request, jsonify, session, redirect, url_for
from kiteconnect import KiteConnect

logging.basicConfig(level=logging.DEBUG)

# Base settings
PORT = int(os.getenv("PORT", 5000))
HOST = "127.0.0.1"

# Kite Connect App settings
kite_api_key = os.getenv("KITE_API_KEY")
kite_api_secret = os.getenv("KITE_API_SECRET")
redirect_uri = os.getenv("KITE_REDIRECT_URI", f"http://{HOST}:{PORT}/login/callback")
flask_secret_key = os.getenv("FLASK_SECRET_KEY")


def serializer(obj):
    """JSON serializer for objects not serializable by default json code"""
    if isinstance(obj, (date, datetime, Decimal)):
        return str(obj)
    return None


# Kite connect console url
console_url = "https://developers.kite.trade/apps/{api_key}".format(api_key=kite_api_key)

# App
app = Flask(__name__)
app.secret_key = flask_secret_key or os.urandom(24)

# Templates
index_template = """
<!DOCTYPE html>
<html>
<head>
    <title>Kite Connect Trading Bot</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; }}
        a {{ display: block; margin: 10px 0; padding: 10px; background: #007bff; color: white; text-decoration: none; border-radius: 5px; width: 200px; }}
        .error {{ color: red; }}
        .success {{ color: green; }}
    </style>
</head>
<body>
    <h1>Kite Connect Trading Bot</h1>
    <div>
        <p>Make sure your app with api_key - <b>{api_key}</b> has set redirect to <b>{redirect_uri}</b>.</p>
        <p>If not, set it from your <a href="{console_url}">Kite Connect developer console</a>.</p>
    </div>
    <a href="{login_url}">Login to Zerodha</a>
</body>
</html>
"""

login_template = """
<!DOCTYPE html>
<html>
<head>
    <title>Login Success</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; }}
        a {{ display: block; margin: 10px 0; padding: 10px; background: #28a745; color: white; text-decoration: none; border-radius: 5px; width: 200px; }}
        pre {{ background: #f4f4f4; padding: 10px; overflow: auto; }}
    </style>
</head>
<body>
    <h2 style="color: green">✓ Success</h2>
    <div>Access token: <b>{access_token}</b></div>
    <h4>User login data</h4>
    <pre>{user_data}</pre>
    <a href="/profile">View Profile</a>
    <a href="/holdings.json">Fetch Holdings</a>
    <a href="/orders.json">Fetch Orders</a>
    <a href="/">Home</a>
</body>
</html>
"""


def get_kite_client():
    """Returns a kite client object"""
    kite = KiteConnect(api_key=kite_api_key)
    if "access_token" in session:
        kite.set_access_token(session["access_token"])
    return kite


@app.route("/")
def index():
    login_url = "https://kite.zerodha.com/connect/login?api_key={api_key}&redirect_url={redirect_uri}".format(
        api_key=kite_api_key,
        redirect_uri=redirect_uri
    )
    return index_template.format(
        api_key=kite_api_key,
        redirect_uri=redirect_uri,
        console_url=console_url,
        login_url=login_url
    )


@app.route("/login/callback")
def login_callback():
    """Callback after user logs in on Zerodha"""
    request_token = request.args.get("request_token")
    print("Request token:", request_token)

    if not request_token:
        return """
            <h2 style="color: red">✗ Error</h2>
            <span style="color: red">
                Error while generating request token. Please try again.
            </span><br>
            <a href='/'>Go back</a>"""

    kite = get_kite_client()
    try:
        data = kite.generate_session(request_token, api_secret=kite_api_secret)  # type: ignore
        # Store access token in session
        session["access_token"] = data["access_token"]  # type: ignore
        session["user_id"] = data.get("user_id")  # type: ignore
    except Exception as e:
        logging.error(f"Failed to generate session: {e}")
        return f"""
            <h2 style="color: red">✗ Error</h2>
            <span style="color: red">
                Failed to generate session: {e}
            </span><br>
            <a href='/'>Go back</a>"""

    return login_template.format(
        access_token=data["access_token"],  # type: ignore
        user_data=json.dumps(
            data,
            indent=4,
            sort_keys=True,
            default=serializer
        )
    )


@app.route("/profile")
def profile():
    """Get user profile"""
    if "access_token" not in session:
        return redirect(url_for("index"))
    
    kite = get_kite_client()
    try:
        profile = kite.profile()
        margins = kite.margins()
        return jsonify({"profile": profile, "margins": margins})
    except Exception as e:
        logging.error(f"Failed to fetch profile: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/holdings.json")
def holdings():
    """Get user holdings"""
    if "access_token" not in session:
        return redirect(url_for("index"))
    
    kite = get_kite_client()
    try:
        holdings = kite.holdings()
        return jsonify(holdings=holdings)
    except Exception as e:
        logging.error(f"Failed to fetch holdings: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/orders.json")
def orders():
    """Get user orders"""
    if "access_token" not in session:
        return redirect(url_for("index"))
    
    kite = get_kite_client()
    try:
        orders = kite.orders()
        return jsonify(orders=orders)
    except Exception as e:
        logging.error(f"Failed to fetch orders: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/place_order", methods=["POST"])
def place_order():
    """Place an order. Expects JSON body with keys:
      - tradingsymbol (str)
      - exchange (NSE/BSE) (str)
      - transaction_type (BUY/SELL) (str)
      - quantity (int)
      - order_type (MARKET/LIMIT) optional, default MARKET
      - price (float) required when order_type == LIMIT
      - product (MIS/NORMAL/CNC) optional, default MIS
    """
    if "access_token" not in session:
        return jsonify({"error": "Not authenticated"}), 401

    try:
        payload = request.get_json(force=True)
    except Exception as e:
        return jsonify({"error": f"Invalid JSON: {e}"}), 400

    required = ["tradingsymbol", "exchange", "transaction_type", "quantity"]
    for key in required:
        if key not in payload:
            return jsonify({"error": f"Missing field: {key}"}), 400

    order_type = payload.get("order_type", "MARKET")
    product = payload.get("product", "MIS")
    price = payload.get("price")

    kite = get_kite_client()
    try:
        order_id = kite.place_order(
            variety=kite.VARIETY_REGULAR,
            exchange=payload["exchange"],
            tradingsymbol=payload["tradingsymbol"],
            transaction_type=payload["transaction_type"],
            quantity=int(payload["quantity"]),
            order_type=order_type,
            product=product,
            price=price
        )
        return jsonify({"order_id": order_id}), 201
    except Exception as e:
        logging.error(f"Failed to place order: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/logout")
def logout():
    """Logout user"""
    session.clear()
    return redirect(url_for("index"))


if __name__ == "__main__":
    logging.info("Starting server: http://{host}:{port}".format(host=HOST, port=PORT))
    app.run(host=HOST, port=PORT, debug=True)
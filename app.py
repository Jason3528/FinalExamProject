import os

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
if not app.config["SECRET_KEY"]:
    raise RuntimeError("SECRET_KEY is missing. Copy .env.example to .env and set it.")

ORS_API_KEY = os.getenv("ORS_API_KEY")
AI_API_KEY = os.getenv("AI_API_KEY")
DATABASE_PATH = os.getenv("DATABASE_PATH", "routes.db")


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    return jsonify(
        status="ok",
        ors_key_loaded=bool(ORS_API_KEY),
        ai_key_loaded=bool(AI_API_KEY),
    )


if __name__ == "__main__":
    app.run(debug=True)

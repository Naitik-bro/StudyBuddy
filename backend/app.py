from flask import Flask, render_template, request, redirect, url_for, flash, jsonify

from flask_sqlalchemy import SQLAlchemy

from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user

from werkzeug.security import generate_password_hash, check_password_hash

from datetime import datetime

import os

import requests

from PyPDF2 import PdfReader

from io import BytesIO



try:

    from dotenv import load_dotenv

    load_dotenv()

except ImportError:

    pass



app = Flask(__name__)



app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'studybuddysecret')

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///users.db'

app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024



db = SQLAlchemy(app)



login_manager = LoginManager()

login_manager.init_app(app)

login_manager.login_view = 'login'





# DATABASE MODELS

class User(UserMixin, db.Model):

    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(db.String(100), unique=True)

    email = db.Column(db.String(100), unique=True)

    password = db.Column(db.String(200))

    chat_sessions = db.relationship('ChatSession', backref='user', lazy=True, cascade='all, delete-orphan')





class ChatSession(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    title = db.Column(db.String(200), default='New Chat')

    pdf_filename = db.Column(db.String(255), nullable=True)

    pdf_context = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    messages = db.relationship('ChatMessage', backref='session', lazy=True, cascade='all, delete-orphan', order_by='ChatMessage.created_at')





class ChatMessage(db.Model):

    id = db.Column(db.Integer, primary_key=True)

    session_id = db.Column(db.Integer, db.ForeignKey('chat_session.id'), nullable=False)

    role = db.Column(db.String(20), nullable=False)

    content = db.Column(db.Text, nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)





@login_manager.user_loader

def load_user(user_id):

    return db.session.get(User, int(user_id))





def get_user_session(session_id):

    return ChatSession.query.filter_by(id=session_id, user_id=current_user.id).first()





def session_title_from_message(text):

    title = text.strip().replace('\n', ' ')[:48]

    return title + ('…' if len(text.strip()) > 48 else '')





# LANDING PAGE

@app.route("/")

def home():

    return render_template("landing.html")





# SIGNUP

@app.route("/signup", methods=["GET", "POST"])

def signup():

    if request.method == "POST":

        username = request.form.get("username")

        email = request.form.get("email")

        password = request.form.get("password")

        hashed_password = generate_password_hash(password)

        new_user = User(username=username, email=email, password=hashed_password)

        db.session.add(new_user)

        db.session.commit()

        flash("Account created successfully!")

        return redirect(url_for("login"))

    return render_template("signup.html")





# LOGIN

@app.route("/login", methods=["GET", "POST"])

def login():

    if request.method == "POST":

        email = request.form.get("email")

        password = request.form.get("password")

        user = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password, password):

            login_user(user)

            return redirect(url_for("dashboard"))

        flash("Invalid credentials")

    return render_template("login.html")





# DASHBOARD

@app.route("/dashboard")

@login_required

def dashboard():

    return render_template("dashboard.html", user=current_user)





# CHATBOT PAGE

@app.route("/chatbot")

@login_required

def chatbot():

    return render_template("chatbot.html")





# LOGOUT

@app.route("/logout")

@login_required

def logout():

    logout_user()

    return redirect(url_for("home"))





# CHAT HISTORY API

@app.route("/api/chat/sessions", methods=["GET"])

@login_required

def list_sessions():

    sessions = (

        ChatSession.query.filter_by(user_id=current_user.id)

        .order_by(ChatSession.updated_at.desc())

        .all()

    )

    return jsonify({

        "sessions": [

            {

                "id": s.id,

                "title": s.title,

                "updated_at": s.updated_at.isoformat() if s.updated_at else None,

                "has_pdf": bool(s.pdf_filename),

            }

            for s in sessions

        ]

    })





@app.route("/api/chat/sessions", methods=["POST"])

@login_required

def create_session():

    session = ChatSession(user_id=current_user.id, title="New Chat")

    db.session.add(session)

    db.session.commit()

    return jsonify({"id": session.id, "title": session.title})





@app.route("/api/chat/sessions/<int:session_id>", methods=["GET"])

@login_required

def get_session(session_id):

    session = get_user_session(session_id)

    if not session:

        return jsonify({"error": "Not found"}), 404

    return jsonify({

        "id": session.id,

        "title": session.title,

        "pdf_filename": session.pdf_filename,

        "messages": [

            {

                "role": m.role,

                "content": m.content,

                "created_at": m.created_at.isoformat() if m.created_at else None,

            }

            for m in session.messages

        ],

    })





@app.route("/api/chat/sessions/<int:session_id>", methods=["DELETE"])

@login_required

def delete_session(session_id):

    session = get_user_session(session_id)

    if not session:

        return jsonify({"error": "Not found"}), 404

    db.session.delete(session)

    db.session.commit()

    return jsonify({"success": True})





# PDF UPLOAD

@app.route("/api/upload-pdf", methods=["POST"])

@login_required

def upload_pdf():

    session_id = request.form.get("session_id", type=int)

    file = request.files.get("file")



    if not file or not file.filename.lower().endswith('.pdf'):

        return jsonify({"error": "Please upload a valid PDF file."}), 400



    if session_id:

        session = get_user_session(session_id)

        if not session:

            return jsonify({"error": "Session not found."}), 404

    else:

        session = ChatSession(user_id=current_user.id, title="PDF Chat")

        db.session.add(session)

        db.session.flush()



    try:

        reader = PdfReader(BytesIO(file.read()))

        pages_text = []

        for page in reader.pages[:30]:

            text = page.extract_text()

            if text:

                pages_text.append(text)

        extracted = '\n'.join(pages_text).strip()

        if not extracted:

            return jsonify({"error": "Could not read text from this PDF."}), 400

        session.pdf_context = extracted[:50000]

        session.pdf_filename = file.filename

        session.updated_at = datetime.utcnow()

        db.session.commit()

        return jsonify({

            "success": True,

            "session_id": session.id,

            "filename": file.filename,

            "message": f"PDF uploaded: {file.filename}",

        })

    except Exception:

        return jsonify({"error": "Failed to process PDF."}), 500





# AI CHAT ROUTE

@app.route("/ask", methods=["POST"])

@login_required

def ask():

    data = request.json or {}

    question = (data.get("message") or "").strip()

    session_id = data.get("session_id")



    if not question:

        return jsonify({"reply": "Please enter a message.", "session_id": session_id})



    if session_id:

        session = get_user_session(session_id)

        if not session:

            return jsonify({"reply": "Chat session not found.", "session_id": None}), 404

    else:

        session = ChatSession(user_id=current_user.id, title="New Chat")

        db.session.add(session)

        db.session.flush()



    user_msg = ChatMessage(session_id=session.id, role="user", content=question)

    db.session.add(user_msg)

    db.session.flush()



    if session.title in ("New Chat", "PDF Chat"):

        session.title = session_title_from_message(question)



    session.updated_at = datetime.utcnow()



    api_key = os.getenv("OPENROUTER_API_KEY")

    if not api_key:

        db.session.commit()

        return jsonify({

            "reply": "API key not configured. Add OPENROUTER_API_KEY to .env",

            "session_id": session.id,

        })



    headers = {

        "Authorization": f"Bearer {api_key}",

        "Content-Type": "application/json",

    }



    messages = []

    if session.pdf_context:

        messages.append({

            "role": "system",

            "content": (

                "The user uploaded a PDF. Use this content to answer their questions:\n\n"

                + session.pdf_context[:12000]

            ),

        })



    history = (

        ChatMessage.query.filter_by(session_id=session.id)

        .order_by(ChatMessage.created_at)

        .all()

    )

    for msg in history:

        messages.append({"role": msg.role, "content": msg.content})



    payload = {

        "model": "meta-llama/llama-3-8b-instruct",

        "messages": messages,

    }



    try:

        response = requests.post(

            "https://openrouter.ai/api/v1/chat/completions",

            headers=headers,

            json=payload,

            timeout=60,

        )

        result = response.json()

    except requests.RequestException:

        db.session.commit()

        return jsonify({

            "reply": "Error: Could not reach AI service.",

            "session_id": session.id,

        })



    if "choices" in result:

        reply = result["choices"][0]["message"]["content"]

    else:

        reply = "Error: AI not responding properly"



    bot_msg = ChatMessage(session_id=session.id, role="assistant", content=reply)

    db.session.add(bot_msg)

    db.session.commit()



    return jsonify({

        "reply": reply,

        "session_id": session.id,

        "title": session.title,

    })





if __name__ == "__main__":

    with app.app_context():

        db.create_all()

    app.run(debug=True)



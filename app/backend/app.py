import os
import socket
import pymysql
from pymysql.cursors import DictCursor
from flask import Flask, jsonify, request

app = Flask(__name__)

HOSTNAME = socket.gethostname()
DB_HOST = os.getenv("DB_HOST", "rocky-db")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "taskdb")
DB_USER = os.getenv("DB_USER", "taskuser")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

_schema_initialized = False


def get_db_connection():
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=True,
    )


def ensure_schema():
    global _schema_initialized
    if _schema_initialized:
        return
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    username VARCHAR(64) NOT NULL,
                    title VARCHAR(255) NOT NULL,
                    status ENUM('pending', 'done') NOT NULL DEFAULT 'pending',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
                """
            )
        _schema_initialized = True
    finally:
        conn.close()


@app.route("/api/health", methods=["GET"])
def health():
    try:
        ensure_schema()
        return jsonify({"status": "ok", "served_by": HOSTNAME, "db_host": DB_HOST}), 200
    except Exception as exc:
        return jsonify({"status": "error", "served_by": HOSTNAME, "detail": str(exc)}), 500


@app.route("/api/tasks", methods=["GET"])
def list_tasks():
    ensure_schema()
    user_filter = request.args.get("user", "").strip()
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            if user_filter:
                cur.execute(
                    "SELECT id, username, title, status, "
                    "DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS created_at "
                    "FROM tasks WHERE username = %s ORDER BY id DESC",
                    (user_filter,),
                )
            else:
                cur.execute(
                    "SELECT id, username, title, status, "
                    "DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS created_at "
                    "FROM tasks ORDER BY id DESC"
                )
            rows = cur.fetchall()
        return jsonify({"tasks": rows, "served_by": HOSTNAME}), 200
    finally:
        conn.close()


@app.route("/api/tasks", methods=["POST"])
def create_task():
    ensure_schema()
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    title = (data.get("title") or "").strip()

    if not username or not title:
        return jsonify({"error": "Both username and title are required", "served_by": HOSTNAME}), 400

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO tasks (username, title, status) VALUES (%s, %s, 'pending')",
                (username[:64], title[:255]),
            )
            task_id = cur.lastrowid
            cur.execute(
                "SELECT id, username, title, status, "
                "DATE_FORMAT(created_at, '%%Y-%%m-%%d %%H:%%i:%%s') AS created_at "
                "FROM tasks WHERE id = %s",
                (task_id,),
            )
            task = cur.fetchone()
        return jsonify({"task": task, "served_by": HOSTNAME}), 201
    finally:
        conn.close()


@app.route("/api/tasks/<int:task_id>", methods=["PUT"])
def update_task(task_id):
    ensure_schema()
    data = request.get_json(silent=True) or {}
    fields = []
    values = []

    if "title" in data and str(data["title"]).strip():
        fields.append("title = %s")
        values.append(str(data["title"]).strip()[:255])

    if "status" in data and data["status"] in ("pending", "done"):
        fields.append("status = %s")
        values.append(data["status"])

    if not fields:
        return jsonify({"error": "Provide valid title or status", "served_by": HOSTNAME}), 400

    values.append(task_id)
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = %s", tuple(values))
        return jsonify({"updated": True, "id": task_id, "served_by": HOSTNAME}), 200
    finally:
        conn.close()


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    ensure_schema()
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        return jsonify({"deleted": True, "id": task_id, "served_by": HOSTNAME}), 200
    finally:
        conn.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
import csv
import io
import sqlite3
from contextlib import closing
from pathlib import Path
from flask import Flask, abort, flash, redirect, render_template, request, url_for

app = Flask(__name__)
app.secret_key = "study-project"
DB = Path(__file__).with_name("warehouse.db")
LOW_LIMIT = 5


def query(sql, params=()):
    with closing(sqlite3.connect(DB)) as con, con:
        con.row_factory = sqlite3.Row
        return con.execute(sql, params).fetchall()


query("""CREATE TABLE IF NOT EXISTS products(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity >= 0),
    price REAL NOT NULL CHECK(price >= 0))""")


query("""CREATE TABLE IF NOT EXISTS operations(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    kind TEXT NOT NULL, product TEXT NOT NULL, quantity INTEGER NOT NULL)""")

KINDS = {"income": ("Приход", 1), "expense": ("Расход", -1)}


@app.route("/move/<kind>", methods=["GET", "POST"])
def move(kind):
    if kind not in KINDS:
        abort(404)
    title, sign = KINDS[kind]
    if request.method == "POST":
        pid = request.form.get("pid", type=int)
        count = request.form.get("count", type=int)
        with closing(sqlite3.connect(DB)) as con, con:
            done = count and count > 0 and con.execute(
                "UPDATE products SET quantity=quantity+? WHERE id=? AND quantity+?>=0",
                (sign * count, pid, sign * count)).rowcount
            if done:
                con.execute("INSERT INTO operations(kind,product,quantity) "
                            "SELECT ?,name,? FROM products WHERE id=?", (title, count, pid))
        flash(f"{title} проведён." if done else "Не проведено: проверьте товар и остаток.")
        return redirect(url_for("move", kind=kind))
    return render_template("move.html", title=title,
                           items=query("SELECT * FROM products ORDER BY name"))


@app.get("/journal")
def journal():
    return render_template("journal.html", rows=query("SELECT * FROM operations ORDER BY id DESC"))


@app.get("/")
def index():
    edit_id = request.args.get("edit", type=int)
    items = query("SELECT * FROM products ORDER BY name")
    edit = next((p for p in items if p["id"] == edit_id), None)
    q = request.args.get("q", "").strip()
    items = [p for p in items if p is edit or q.lower() in (p["name"] + " " + p["sku"]).lower()]
    return render_template("products.html", q=q, items=items, edit=edit, limit=LOW_LIMIT)


@app.post("/save")
@app.post("/save/<int:pid>")
def save(pid=None):
    try:
        f = request.form
        row = (f["sku"].strip(), f["name"].strip(), f["category"].strip(),
               int(f["quantity"]), float(f["price"]))
        if not all(row[:3]):
            raise ValueError
        if pid is None:
            query("INSERT INTO products(sku,name,category,quantity,price) VALUES(?,?,?,?,?)", row)
        else:
            query("UPDATE products SET sku=?,name=?,category=?,quantity=?,price=? WHERE id=?", row + (pid,))
        flash("Товар сохранён.")
    except (ValueError, sqlite3.IntegrityError):
        flash("Не сохранено: заполните поля, числа не меньше нуля, артикул не должен повторяться.")
    return redirect(url_for("index", edit=pid) if pid else url_for("index"))


@app.post("/delete/<int:pid>")
def delete(pid):
    query("DELETE FROM products WHERE id=?", (pid,))
    flash("Товар удалён.")
    return redirect(url_for("index"))


@app.get("/report")
def report():
    items = query("SELECT * FROM products ORDER BY quantity, name")
    return render_template("report.html", items=items, limit=LOW_LIMIT,
                           total=sum(p["quantity"] * p["price"] for p in items))


@app.get("/report.csv")
def report_csv():
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Артикул", "Название", "Категория", "Количество", "Цена", "Сумма"])
    for p in query("SELECT * FROM products ORDER BY name"):
        w.writerow([p["sku"], p["name"], p["category"], p["quantity"],
                    f'{p["price"]:.2f}'.replace(".", ","),
                    f'{p["quantity"] * p["price"]:.2f}'.replace(".", ",")])
    return app.response_class(
        out.getvalue().encode("utf-8-sig"), mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=ostatki.csv"})


if __name__ == "__main__":
    app.run(debug=True, port=5001)  # порт 5000 на macOS часто занят AirPlay

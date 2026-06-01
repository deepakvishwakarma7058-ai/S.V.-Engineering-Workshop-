from flask import Flask, render_template, request, jsonify, send_file
import sqlite3
import datetime
import os
import io

app = Flask(__name__)
DB = "workshop.db"

# ── DB SETUP ──────────────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT,
            phone TEXT,
            item TEXT,
            total REAL,
            advance REAL,
            balance REAL,
            status TEXT,
            created_date TEXT
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS payments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            amount REAL,
            note TEXT,
            paid_date TEXT,
            FOREIGN KEY(order_id) REFERENCES orders(id)
        )
    """)
    conn.commit()
    conn.close()

init_db()

# ── ROUTES ────────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/dashboard")
def dashboard():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) as cnt FROM orders")
    total = c.fetchone()["cnt"]
    c.execute("SELECT COALESCE(SUM(total),0) as s FROM orders")
    revenue = c.fetchone()["s"]
    c.execute("SELECT COALESCE(SUM(balance),0) as s FROM orders WHERE balance>0")
    pending = c.fetchone()["s"]
    c.execute("SELECT COUNT(*) as cnt FROM orders WHERE status IN ('Completed','Delivered')")
    completed = c.fetchone()["cnt"]
    c.execute("SELECT COUNT(*) as cnt FROM orders WHERE status='In Progress'")
    progress = c.fetchone()["cnt"]
    conn.close()
    return jsonify(total=total, revenue=revenue, pending=pending,
                   completed=completed, progress=progress)

@app.route("/api/orders")
def get_orders():
    search = request.args.get("search", "").strip()
    filter_type = request.args.get("filter", "all")
    conn = get_db()
    c = conn.cursor()
    if filter_type == "pending":
        c.execute("SELECT * FROM orders WHERE balance>0 ORDER BY id DESC")
    elif search:
        c.execute("""SELECT * FROM orders
                     WHERE customer_name LIKE ? OR phone LIKE ?
                     ORDER BY id DESC""",
                  (f"%{search}%", f"%{search}%"))
    else:
        c.execute("SELECT * FROM orders ORDER BY id DESC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(rows)

@app.route("/api/orders", methods=["POST"])
def add_order():
    d = request.json
    try:
        name    = d["customer_name"].strip()
        phone   = d["phone"].strip()
        item    = d["item"].strip()
        total   = float(d["total"])
        advance = float(d["advance"])
        status  = d.get("status", "Pending")
        balance = round(total - advance, 2)
        date    = datetime.date.today().strftime("%d-%m-%Y")

        if not name or not item:
            return jsonify(error="Customer Name and Item are required."), 400
        if advance < 0 or advance > total:
            return jsonify(error="Advance must be between 0 and Total."), 400
        if balance == 0 and status not in ("Completed", "Delivered"):
            status = "Completed"

        conn = get_db()
        c = conn.cursor()
        c.execute("""INSERT INTO orders
                     (customer_name,phone,item,total,advance,balance,status,created_date)
                     VALUES (?,?,?,?,?,?,?,?)""",
                  (name, phone, item, total, advance, balance, status, date))
        new_id = c.lastrowid
        if advance > 0:
            c.execute("""INSERT INTO payments (order_id,amount,note,paid_date)
                         VALUES (?,?,?,?)""",
                      (new_id, advance, "Initial advance", date))
        conn.commit()
        conn.close()
        return jsonify(success=True, id=new_id)
    except Exception as e:
        return jsonify(error=str(e)), 400

@app.route("/api/orders/<int:order_id>", methods=["DELETE"])
def delete_order(order_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM payments WHERE order_id=?", (order_id,))
    c.execute("DELETE FROM orders WHERE id=?", (order_id,))
    conn.commit()
    conn.close()
    return jsonify(success=True)

@app.route("/api/orders/<int:order_id>/status", methods=["PATCH"])
def update_status(order_id):
    status = request.json.get("status")
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
    conn.commit()
    conn.close()
    return jsonify(success=True)

@app.route("/api/payments", methods=["POST"])
def add_payment():
    d = request.json
    try:
        order_id = int(d["order_id"])
        amount   = float(d["amount"])
        note     = d.get("note", "Payment") or "Payment"

        if amount <= 0:
            return jsonify(error="Amount must be > 0"), 400

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT total,advance,balance,status,customer_name FROM orders WHERE id=?",
                  (order_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify(error=f"Order #{order_id} not found"), 404

        if amount > row["balance"]:
            conn.close()
            return jsonify(error=f"Payment ₹{amount:,.2f} exceeds balance ₹{row['balance']:,.2f}"), 400

        new_advance = round(row["advance"] + amount, 2)
        new_balance = round(row["total"] - new_advance, 2)
        new_status  = row["status"]
        if new_balance == 0 and row["status"] not in ("Completed", "Delivered"):
            new_status = "Completed"

        paid_date = datetime.date.today().strftime("%d-%m-%Y")
        c.execute("UPDATE orders SET advance=?,balance=?,status=? WHERE id=?",
                  (new_advance, new_balance, new_status, order_id))
        c.execute("INSERT INTO payments (order_id,amount,note,paid_date) VALUES (?,?,?,?)",
                  (order_id, amount, note, paid_date))
        conn.commit()
        conn.close()
        return jsonify(success=True, new_balance=new_balance, new_status=new_status)
    except Exception as e:
        return jsonify(error=str(e)), 400

@app.route("/api/payments/<int:order_id>")
def get_payments(order_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT p.*, o.customer_name, o.total, o.advance, o.balance
                 FROM payments p JOIN orders o ON o.id=p.order_id
                 WHERE p.order_id=? ORDER BY p.id ASC""", (order_id,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(rows)

@app.route("/api/export/excel")
def export_excel():
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM orders ORDER BY id DESC")
        orders = c.fetchall()

        wb = Workbook()
        ws = wb.active
        ws.title = "Orders"

        hfill = PatternFill("solid", fgColor="7C3AED")
        hfont = Font(color="FFFFFF", bold=True, name="Calibri", size=10)
        thin  = Border(
            left=Side(style="thin", color="CCCCCC"),
            right=Side(style="thin", color="CCCCCC"),
            top=Side(style="thin", color="CCCCCC"),
            bottom=Side(style="thin", color="CCCCCC"),
        )
        headers = ["ID","Customer Name","Phone","Item","Total (₹)","Advance (₹)","Balance (₹)","Status","Date"]
        ws.append(headers)
        for i, _ in enumerate(headers, 1):
            cell = ws.cell(row=1, column=i)
            cell.fill = hfill; cell.font = hfont
            cell.alignment = Alignment(horizontal="center"); cell.border = thin

        alt  = PatternFill("solid", fgColor="F3F0FF")
        red  = Font(color="EF4444", name="Calibri", size=9)
        grn  = Font(color="16A34A", name="Calibri", size=9)
        dft  = Font(name="Calibri", size=9)

        for ri, row in enumerate(orders, 2):
            ws.append(list(row))
            for ci in range(1, len(headers)+1):
                cell = ws.cell(row=ri, column=ci)
                cell.border = thin; cell.font = dft
                cell.alignment = Alignment(horizontal="center")
                if ri % 2 == 0: cell.fill = alt
            bal = ws.cell(row=ri, column=7)
            bal.font = red if row["balance"] > 0 else grn

        for i, w in enumerate([6,20,14,22,12,12,12,14,12], 1):
            ws.column_dimensions[get_column_letter(i)].width = w

        # Payment History sheet
        ws2 = wb.create_sheet("Payment History")
        ph  = ["Pmt #","Order ID","Customer","Amount (₹)","Note","Date"]
        ws2.append(ph)
        for i, _ in enumerate(ph, 1):
            cell = ws2.cell(row=1, column=i)
            cell.fill = hfill; cell.font = hfont
            cell.alignment = Alignment(horizontal="center"); cell.border = thin

        c.execute("""SELECT p.id,p.order_id,o.customer_name,p.amount,p.note,p.paid_date
                     FROM payments p JOIN orders o ON o.id=p.order_id ORDER BY p.id ASC""")
        for ri, row in enumerate(c.fetchall(), 2):
            ws2.append(list(row))
            for ci in range(1, 7):
                cell = ws2.cell(row=ri, column=ci)
                cell.border = thin; cell.font = dft
                cell.alignment = Alignment(horizontal="center")
                if ri % 2 == 0: cell.fill = alt

        conn.close()
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return send_file(buf, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         as_attachment=True,
                         download_name=f"workshop_export_{datetime.date.today()}.xlsx")
    except Exception as e:
        return jsonify(error=str(e)), 500

@app.route("/api/export/pdf")
def export_pdf():
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib import colors

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM orders ORDER BY id DESC")
        orders = c.fetchall()
        c.execute("SELECT COUNT(*),COALESCE(SUM(total),0),COALESCE(SUM(balance),0) FROM orders")
        cnt, rev, bal = c.fetchone()
        conn.close()

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                                leftMargin=30, rightMargin=30,
                                topMargin=30, bottomMargin=30)
        story = []
        purple = colors.HexColor("#7C3AED")

        t1 = ParagraphStyle("t1", fontSize=16, fontName="Helvetica-Bold", textColor=purple, spaceAfter=4)
        t2 = ParagraphStyle("t2", fontSize=9,  fontName="Helvetica", textColor=colors.grey, spaceAfter=14)

        story.append(Paragraph("S.V. Engineering Workshop — Orders Report", t1))
        story.append(Paragraph(f"Generated: {datetime.datetime.now().strftime('%d %b %Y  %H:%M')}", t2))

        summary = Table(
            [["Total Orders","Total Revenue","Pending Balance"],
             [str(cnt), f"Rs {rev:,.2f}", f"Rs {bal:,.2f}"]],
            colWidths=[150,150,150]
        )
        summary.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,0),purple),("TEXTCOLOR",(0,0),(-1,0),colors.white),
            ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("FONTSIZE",(0,0),(-1,0),9),
            ("FONTNAME",(0,1),(-1,1),"Helvetica-Bold"),("FONTSIZE",(0,1),(-1,1),13),
            ("ALIGN",(0,0),(-1,-1),"CENTER"),("VALIGN",(0,0),(-1,-1),"MIDDLE"),
            ("BOX",(0,0),(-1,-1),0.5,colors.HexColor("#CCCCCC")),
            ("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6),
        ]))
        story.append(summary)
        story.append(Spacer(1, 16))

        data = [["ID","Customer","Phone","Item","Total","Advance","Balance","Status","Date"]]
        for row in orders:
            data.append([str(x) for x in row])

        tbl = Table(data, colWidths=[30,100,80,130,65,65,65,75,70], repeatRows=1)
        rstyles = [
            ("BACKGROUND",(0,0),(-1,0),purple),("TEXTCOLOR",(0,0),(-1,0),colors.white),
            ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
            ("FONTSIZE",(0,0),(-1,-1),8),("ALIGN",(0,0),(-1,-1),"CENTER"),
            ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
            ("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#DDDDDD")),
            ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
        ]
        for i, row in enumerate(orders, 1):
            bg = colors.HexColor("#F9F7FF") if i%2==0 else colors.white
            rstyles.append(("BACKGROUND",(0,i),(-1,i),bg))
            col = colors.HexColor("#EF4444") if row["balance"]>0 else colors.HexColor("#16A34A")
            rstyles.append(("TEXTCOLOR",(6,i),(6,i),col))
        tbl.setStyle(TableStyle(rstyles))
        story.append(tbl)
        doc.build(story)
        buf.seek(0)
        return send_file(buf, mimetype="application/pdf", as_attachment=True,
                         download_name=f"workshop_orders_{datetime.date.today()}.pdf")
    except Exception as e:
        return jsonify(error=str(e)), 500

@app.route("/api/receipt/<int:order_id>")
def receipt(order_id):
    try:
        from reportlab.lib.pagesizes import A6
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib import colors

        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM orders WHERE id=?", (order_id,))
        order = c.fetchone()
        if not order:
            conn.close()
            return jsonify(error="Order not found"), 404
        c.execute("SELECT * FROM payments WHERE order_id=? ORDER BY id ASC", (order_id,))
        pmts = c.fetchall()
        conn.close()

        buf    = io.BytesIO()
        purple = colors.HexColor("#7C3AED")
        doc    = SimpleDocTemplate(buf, pagesize=A6,
                                   leftMargin=20, rightMargin=20,
                                   topMargin=20, bottomMargin=20)
        story = []
        h1 = ParagraphStyle("h1", fontSize=14, fontName="Helvetica-Bold", textColor=purple, alignment=1)
        h2 = ParagraphStyle("h2", fontSize=9,  fontName="Helvetica", textColor=colors.grey, alignment=1, spaceAfter=8)

        story.append(Paragraph("S.V. Engineering WORKSHOP", h1))
        story.append(Paragraph("Work Receipt", h2))
        story.append(HRFlowable(width="100%", thickness=1, color=purple))
        story.append(Spacer(1, 8))

        info = [
            ["Receipt #", f"ORD-{order_id:04d}"],
            ["Date",      str(order["created_date"])],
            ["Customer",  str(order["customer_name"])],
            ["Phone",     str(order["phone"])],
            ["Item/Work", str(order["item"])],
            ["Status",    str(order["status"])],
        ]
        t = Table(info, colWidths=[90, 150])
        t.setStyle(TableStyle([
            ("FONTSIZE",(0,0),(-1,-1),8),("FONTNAME",(0,0),(0,-1),"Helvetica-Bold"),
            ("FONTNAME",(1,0),(1,-1),"Helvetica"),("ALIGN",(0,0),(-1,-1),"LEFT"),
            ("BOTTOMPADDING",(0,0),(-1,-1),4),("TOPPADDING",(0,0),(-1,-1),4),
            ("ROWBACKGROUNDS",(0,0),(-1,-1),[colors.HexColor("#F3F0FF"), colors.white]),
        ]))
        story.append(t)
        story.append(Spacer(1, 8))
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey))
        story.append(Spacer(1, 6))

        if pmts:
            prows = [["Date","Amount","Note"]]
            for p in pmts:
                prows.append([p["paid_date"], f"Rs {p['amount']:,.2f}", p["note"]])
            pt = Table(prows, colWidths=[70,70,100])
            pt.setStyle(TableStyle([
                ("BACKGROUND",(0,0),(-1,0),purple),("TEXTCOLOR",(0,0),(-1,0),colors.white),
                ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("FONTSIZE",(0,0),(-1,-1),7),
                ("ALIGN",(0,0),(-1,-1),"CENTER"),
                ("GRID",(0,0),(-1,-1),0.3,colors.lightgrey),
                ("TOPPADDING",(0,0),(-1,-1),3),("BOTTOMPADDING",(0,0),(-1,-1),3),
            ]))
            story.append(Paragraph("Payment History", ParagraphStyle(
                "ph", fontSize=8, fontName="Helvetica-Bold", textColor=purple, spaceAfter=4)))
            story.append(pt)
            story.append(Spacer(1, 8))

        bal_color = colors.HexColor("#EF4444") if order["balance"]>0 else colors.HexColor("#16A34A")
        amt = Table([
            ["Total Amount",  f"Rs {order['total']:,.2f}"],
            ["Advance Paid",  f"Rs {order['advance']:,.2f}"],
            ["Balance Due",   f"Rs {order['balance']:,.2f}"],
        ], colWidths=[110,130])
        amt.setStyle(TableStyle([
            ("FONTSIZE",(0,0),(-1,-1),9),("FONTNAME",(0,0),(0,-1),"Helvetica-Bold"),
            ("FONTNAME",(1,0),(1,-1),"Helvetica"),("ALIGN",(1,0),(1,-1),"RIGHT"),
            ("BOTTOMPADDING",(0,0),(-1,-1),5),("TOPPADDING",(0,0),(-1,-1),5),
            ("LINEBELOW",(0,2),(-1,2),1,purple),
            ("TEXTCOLOR",(1,2),(1,2),bal_color),("FONTNAME",(1,2),(1,2),"Helvetica-Bold"),
        ]))
        story.append(amt)
        story.append(Spacer(1, 12))

        note = "FULLY PAID" if order["balance"]==0 else f"Balance Due: Rs {order['balance']:,.2f}"
        story.append(Paragraph(note, ParagraphStyle(
            "note", fontSize=9, fontName="Helvetica-Bold", textColor=bal_color, alignment=1)))
        story.append(Spacer(1, 6))
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey))
        story.append(Spacer(1, 4))
        story.append(Paragraph("Thank you for your business!", ParagraphStyle(
            "ty", fontSize=8, fontName="Helvetica", textColor=colors.grey, alignment=1)))

        doc.build(story)
        buf.seek(0)
        return send_file(buf, mimetype="application/pdf", as_attachment=True,
                         download_name=f"receipt_ORD{order_id:04d}.pdf")
    except Exception as e:
        return jsonify(error=str(e)), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)

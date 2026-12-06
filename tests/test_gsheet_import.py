import json
from datetime import datetime

import openpyxl
from sqlalchemy import func, select

from app.models import User
from app.models.erp import Document, PaymentAdjustment, ProductionJob, Receipt
from app.services.erp.gsheet_import import Importer


def _workbook():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    sheets = {
        "Customers": [["Phone", "Name", "Address"], [9820809898.0, "Mahesh", "Kharghar"]],
        "Bills": [
            ["Bill No", "Date", "Phone", "Customer", "Delivery Date", "Items JSON", "Total", "Status"],
            ["MAD021", datetime(2026, 12, 3), 9820809898.0, "Mahesh", datetime(2026, 12, 4), json.dumps([
                {"desc": "wedding card", "qty": 40, "rate": 40, "amount": 1600, "rateType": "Piece", "v72DesignCharge": 500},
                {"desc": "Designing Charges – wedding card", "qty": 1, "rate": 500, "amount": 500, "v7ChargeFor": "JOB7-MAD021-1"},
            ]), 2100.0, "Active"],
            ["MAD022", datetime(2026, 12, 3), 9820809898.0, "Mahesh", None, json.dumps([
                {"desc": "Flex", "qty": 1, "rate": 15, "amount": 450, "rateType": "Sq.ft", "width": 10, "height": 3, "unit": "ft"},
            ]), 450.0, "Cancelled"],
        ],
        "V7Jobs": [["ID", "Bill", "Line", "Phone", "Customer", "Product", "Spec", "Due", "Department", "Status"],
                   ["JOB7-MAD021-1", "MAD021", 0.0, 9820809898.0, "Mahesh", "wedding card", "", "2026-12-03T18:30:00.000Z", "Digital Printing", "Ready"]],
        "Payments": [["Receipt No", "Date", "Bill No", "Amount", "Mode"],
                     ["REC001", datetime(2026, 12, 3), "MAD021", 1000.0, "UPI"],
                     ["REC002", datetime(2026, 12, 3), "MAD022", 450.0, "Cash"],
                     ["REC003", datetime(2026, 12, 3), "MAD022", -450.0, "Refund already completed"]],
        "Cancellation Log": [["Date", "Bill", "Reason", "Adjustment type", "Reversed amount"],
                             [datetime(2026, 12, 3), "MAD022", "Demo", "Refund already completed", 450.0]],
    }
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    return wb


def test_import_is_idempotent_and_reconciles(db_session):
    actor = User(display_name="Owner", username="import_owner", password_hash="x", role="OWNER")
    db_session.add(actor)
    db_session.flush()
    wb = _workbook()
    first = Importer(db_session, wb, actor).run()
    assert first["reconciliation"]["active_sales"] == {"sheet": "2100.00", "ours": "2100.00"}
    assert first["reconciliation"]["net_collections"] == {"sheet": "1000.00", "ours": "1000.00"}
    assert "total_mismatch" not in first["issues"]
    second = Importer(db_session, wb, actor).run()
    assert "bills_created" not in second["counts"] and "receipts_created" not in second["counts"]
    assert db_session.scalar(select(func.count()).select_from(Document)) == 2
    assert db_session.scalar(select(func.count()).select_from(Receipt)) == 2
    assert db_session.scalar(select(func.count()).select_from(PaymentAdjustment)) == 1
    jobs = {j.status for j in db_session.scalars(select(ProductionJob))}
    assert jobs == {"READY", "CANCELLED"}

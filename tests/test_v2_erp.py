from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.services.erp.pricing import line_amount
from tests.auth_support import login_header, seed_user

V2 = "/api/v2"


@pytest.fixture
def owner(api_client: TestClient, schema_engine: Engine) -> dict[str, str]:
    user, pw = seed_user(schema_engine, role="OWNER")
    return login_header(api_client, user.username, pw)


def _role(api_client, schema_engine, role):
    user, pw = seed_user(schema_engine, role=role)
    return user, login_header(api_client, user.username, pw)


def _depts(api_client, h):
    return {d["name"]: d["id"] for d in api_client.get(f"{V2}/departments", headers=h).json()}


def _bill(api_client, h, items, **extra):
    body = {"doc_type": "BILL", "customer_name": "Mahesh Choudhary", "phone": "98208 09898",
            "items": items, **extra}
    r = api_client.post(f"{V2}/documents", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


MAD013 = [
    {"description": "Flex Printing", "quantity": 1, "rate": 15, "width": 10, "height": 3,
     "unit": "ft", "rate_type": "SQ_FT", "needs_design": False},
    {"description": "visiting card", "quantity": 1000, "rate": 2},
    {"description": "Brochure", "quantity": 1000, "rate": 12},
    {"description": "Sticker Printing", "quantity": 100, "rate": 25},
]


def test_line_amount_rules():
    assert line_amount(quantity=1, rate=15, width=10, height=3, unit="ft", rate_type="SQ_FT") == Decimal("450.00")
    assert line_amount(quantity=2, rate=1, width=12, height=12, unit="inch", rate_type="SQ_IN") == Decimal("288.00")
    assert line_amount(quantity=1, rate=10, discount=50) == Decimal("0.00")


def test_mad013_flow_matches_sheet(api_client, owner):
    depts = _depts(api_client, owner)
    MAD013[2]["target_department_id"] = depts["Outsource"]
    bill = _bill(api_client, owner, MAD013, advance=1000, advance_mode="UPI")
    assert bill["total"] == "16950.00"
    assert bill["received"] == "1000.00"
    assert bill["number"].startswith("MAD")
    jobs = api_client.get(f"{V2}/jobs", params={"q": bill["number"]}, headers=owner).json()["items"]
    assert len(jobs) == 4
    by_desc = {j["description"]: j for j in jobs}
    assert by_desc["Flex Printing"]["status"] == "QUEUED"
    assert by_desc["Flex Printing"]["department"] == "Flex & Vinyl"
    for desc, charge in (("visiting card", 300), ("Brochure", 1200), ("Sticker Printing", 300)):
        job = by_desc[desc]
        assert job["status"] == "DESIGN_PENDING"
        r = api_client.post(f"{V2}/jobs/{job['id']}/design-ready",
                            json={"final_design_charge": charge, "file_location": "C:/files"},
                            headers=owner)
        assert r.status_code == 200, r.text
    assert by_desc["Brochure"]["target_department_id"] == depts["Outsource"]
    doc = api_client.get(f"{V2}/documents/{bill['id']}", headers=owner).json()
    assert doc["total"] == "18750.00"
    assert doc["balance"] == "17750.00"
    flex = by_desc["Flex Printing"]
    for status in ("PRINTING", "FINISHING", "READY", "DELIVERED"):
        r = api_client.post(f"{V2}/jobs/{flex['id']}/status", json={"to_status": status}, headers=owner)
        assert r.status_code == 200, r.text
    bad = api_client.post(f"{V2}/jobs/{flex['id']}/status", json={"to_status": "PRINTING"}, headers=owner)
    assert bad.status_code == 409


def test_area_rule_and_overpayment(api_client, owner):
    r = api_client.post(f"{V2}/documents", headers=owner, json={
        "doc_type": "BILL", "customer_name": "A", "phone": "9000000001",
        "items": [{"description": "Banner", "rate": 10, "rate_type": "SQ_FT"}]})
    assert r.status_code == 422
    bill = _bill(api_client, owner, [{"description": "Card", "quantity": 1, "rate": 100}])
    r = api_client.post(f"{V2}/payments", headers=owner,
                        json={"document_id": bill["id"], "amount": 150, "mode": "CASH"})
    assert r.status_code == 409
    r = api_client.post(f"{V2}/payments", headers=owner,
                        json={"document_id": bill["id"], "amount": -5, "mode": "CASH"})
    assert r.status_code == 422


def test_cancel_refund_gross_net(api_client, owner):
    bill = _bill(api_client, owner, [{"description": "Poster", "quantity": 1, "rate": 500}],
                 advance=200, advance_mode="CASH")
    r = api_client.post(f"{V2}/documents/{bill['id']}/cancel", headers=owner,
                        json={"reason": "customer cancelled", "adjustment_type": "UNPAID_CANCELLATION"})
    assert r.status_code == 422
    r = api_client.post(f"{V2}/documents/{bill['id']}/cancel", headers=owner,
                        json={"reason": "customer cancelled", "adjustment_type": "REFUND_COMPLETED"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "CANCELLED"
    report = api_client.get(f"{V2}/reports/collections-by-mode", headers=owner).json()
    assert Decimal(report["gross"]) - Decimal(report["refunds"]) == Decimal(report["net"])
    assert Decimal(report["refunds"]) >= 200


def test_revision_requires_reason_and_keeps_history(api_client, owner):
    bill = _bill(api_client, owner, [{"description": "Card", "quantity": 1, "rate": 100}])
    item = bill["items"][0]
    r = api_client.post(f"{V2}/documents/{bill['id']}/revisions", headers=owner,
                        json={"reason": "", "items": [item]})
    assert r.status_code == 422
    r = api_client.post(f"{V2}/documents/{bill['id']}/revisions", headers=owner, json={
        "reason": "rate fix", "items": [{**item, "rate": 120},
                                        {"description": "Lamination", "quantity": 1, "rate": 30}]})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == "150.00"
    doc = api_client.get(f"{V2}/documents/{bill['id']}", headers=owner).json()
    assert len(doc["revisions"]) == 1 and len(doc["jobs"]) == 2


def test_role_restrictions(api_client, schema_engine, owner):
    _, office = _role(api_client, schema_engine, "OFFICE")
    designer_user, designer = _role(api_client, schema_engine, "DESIGNER")
    assert api_client.post(f"{V2}/documents", headers=office, json={
        "doc_type": "BILL", "customer_name": "B", "phone": "9000000002",
        "items": [{"description": "x", "rate": 1}]}).status_code == 403
    assert api_client.get(f"{V2}/users", headers=office).status_code == 403
    bill = _bill(api_client, owner, [{"description": "Flyer", "quantity": 1, "rate": 100},
                                     {"description": "Flex", "quantity": 1, "rate": 100,
                                      "needs_design": False}])
    jobs = api_client.get(f"{V2}/jobs", params={"q": bill["number"]}, headers=owner).json()["items"]
    design_job = next(j for j in jobs if j["status"] == "DESIGN_PENDING")
    queued = next(j for j in jobs if j["status"] == "QUEUED")
    r = api_client.post(f"{V2}/jobs/{design_job['id']}/status", headers=designer,
                        json={"to_status": "DESIGNING", "attributed_user_id": str(designer_user.id)})
    assert r.status_code == 200, r.text
    assert api_client.post(f"{V2}/jobs/{queued['id']}/status", headers=designer,
                           json={"to_status": "PRINTING"}).status_code == 403
    assert api_client.post(f"{V2}/jobs/{queued['id']}/status", headers=office,
                           json={"to_status": "PRINTING"}).status_code == 403
    stale = api_client.post(f"{V2}/jobs/{design_job['id']}/status", headers=owner,
                            json={"to_status": "APPROVAL_PENDING", "expected_status": "DESIGN_PENDING"})
    assert stale.status_code == 409
    history = api_client.get(f"{V2}/jobs/{design_job['id']}/history", headers=owner).json()
    assert history[-1]["attributed"] == designer_user.display_name


def test_force_logout_invalidates_token(api_client, schema_engine, owner):
    user, h = _role(api_client, schema_engine, "OFFICE")
    assert api_client.get(f"{V2}/me", headers=h).status_code == 200
    assert api_client.post(f"{V2}/users/{user.id}/force-logout", headers=owner).status_code == 200
    assert api_client.get(f"{V2}/me", headers=h).status_code == 401


def test_numbering_is_sequential(api_client, owner, schema_engine):
    a = _bill(api_client, owner, [{"description": "a", "rate": 1}])
    b = _bill(api_client, owner, [{"description": "b", "rate": 1}])
    assert int(b["number"][3:]) == int(a["number"][3:]) + 1
    with schema_engine.connect() as c:
        assert c.execute(text("select count(*) from activity_log where action='saveDocument'")).scalar() >= 2


def test_khata_is_isolated_from_bills(api_client, schema_engine, owner):
    phone, name = "9000011122", "ABC Printers Khata"
    bill = _bill(api_client, owner, [{"description": "Visiting Card", "quantity": 500, "rate": 1.2}],
                 customer_name=name, phone=phone)
    party = api_client.post(f"{V2}/khata/parties", headers=owner, json={"name": name, "phone": phone})
    assert party.status_code == 201, party.text
    pid = party.json()["id"]
    found = api_client.get(f"{V2}/khata/parties", headers=owner, params={"q": name}).json()["items"]
    assert {row["id"] for row in found} == {pid}
    customers = api_client.get(f"{V2}/customers", headers=owner, params={"q": name}).json()["items"]
    assert {row["id"] for row in customers} == {bill["customer_id"]}
    job = api_client.post(f"{V2}/khata/parties/{pid}/entries", headers=owner, json={
        "kind": "JOB", "name": "Khata Only Flex", "qty": 100, "rate": 15,
    })
    assert job.status_code == 201, job.text
    second = api_client.post(f"{V2}/khata/parties/{pid}/entries", headers=owner, json={
        "kind": "JOB", "name": "Visiting Card", "qty": 500, "rate": 1.2,
    })
    assert second.status_code == 201, second.text
    body = api_client.get(f"{V2}/khata/parties/{pid}", headers=owner).json()
    assert Decimal(body["total_work"]) == Decimal("2100.00")
    assert Decimal(body["outstanding"]) == Decimal("2100.00")
    assert len([row for row in body["items"] if row["kind"] == "JOB"]) == 2
    docs = api_client.get(f"{V2}/documents", headers=owner, params={"q": "Khata Only Flex"}).json()["items"]
    assert docs == []
    jobs = api_client.get(f"{V2}/jobs", headers=owner, params={"q": "Khata Only Flex"}).json()["items"]
    assert jobs == []
    paid = api_client.post(f"{V2}/khata/parties/{pid}/entries", headers=owner,
                           json={"kind": "PAYMENT", "amount": 800, "mode": "UPI"})
    assert paid.status_code == 201, paid.text
    after = api_client.get(f"{V2}/khata/parties/{pid}", headers=owner).json()
    assert Decimal(after["outstanding"]) == Decimal("1300.00")
    assert Decimal(after["total_received"]) == Decimal("800.00")
    listed = api_client.get(f"{V2}/khata/parties", headers=owner).json()
    assert Decimal(listed["outstanding_total"]) == Decimal("1300.00")
    assert Decimal(listed["received_total"]) == Decimal("800.00")
    row = next(item for item in listed["items"] if item["id"] == pid)
    assert Decimal(row["total_work"]) == Decimal("2100.00")
    assert Decimal(row["total_received"]) == Decimal("800.00")
    assert Decimal(row["outstanding"]) == Decimal("1300.00")
    assert listed["items"][0]["id"] == pid
    quiet = api_client.post(f"{V2}/khata/parties", headers=owner, json={"name": "Zero Balance Vyapari", "phone": "9000011123"})
    assert quiet.status_code == 201, quiet.text
    ranked = api_client.get(f"{V2}/khata/parties", headers=owner, params={"sort": "outstanding"}).json()["items"]
    assert ranked[0]["id"] == pid
    by_name = api_client.get(f"{V2}/khata/parties", headers=owner, params={"sort": "name"}).json()["items"]
    assert [item["name"] for item in by_name] == sorted(item["name"] for item in by_name)
    outside = api_client.get(f"{V2}/khata/parties", headers=owner,
                             params={"date_from": "2000-01-01", "date_to": "2000-01-02"}).json()
    stale = next(item for item in outside["items"] if item["id"] == pid)
    assert Decimal(stale["outstanding"]) == Decimal("0.00")
    assert Decimal(stale["total_received"]) == Decimal("0.00")
    payments = api_client.get(f"{V2}/payments", headers=owner).json()["items"]
    assert all(row.get("bill_number") != "Khata Only Flex" for row in payments)
    over = api_client.post(f"{V2}/khata/parties/{pid}/entries", headers=owner,
                           json={"kind": "PAYMENT", "amount": 5000, "mode": "CASH"})
    assert over.status_code == 409
    share = api_client.get(f"{V2}/khata/parties/{pid}/share-text", headers=owner)
    assert share.status_code == 200
    assert "account statement" in share.json()["text"].lower()
    renamed = api_client.patch(f"{V2}/khata/parties/{pid}", headers=owner,
                               json={"name": "ABC Printers Updated", "phone": phone, "address": "Kharghar"})
    assert renamed.status_code == 200, renamed.text
    billed = api_client.get(f"{V2}/documents/{bill['id']}", headers=owner).json()
    assert billed["customer_name"] == name
    edited = api_client.patch(f"{V2}/khata/entries/{job.json()['id']}", headers=owner,
                              json={"name": "Khata Only Flex", "qty": 100, "rate": 20})
    assert edited.status_code == 200, edited.text
    latest = api_client.get(f"{V2}/khata/parties/{pid}", headers=owner).json()
    assert Decimal(latest["total_work"]) == Decimal("2600.00")
    _, office = _role(api_client, schema_engine, "OFFICE")
    assert api_client.get(f"{V2}/khata/parties/{pid}", headers=office).status_code == 403
    blank = api_client.post(f"{V2}/khata/parties", headers=owner, json={"name": "  ", "phone": "9000099900"})
    assert blank.status_code == 422


def test_customer_rename_updates_invoice(api_client, schema_engine, owner):
    phone, name = "9000011133", "ABC Printers Shop"
    first = _bill(api_client, owner, [{"description": "Visiting Card", "quantity": 1, "rate": 10}],
                  customer_name=name, phone=phone)
    cid = first["customer_id"]
    created = api_client.post(f"{V2}/customers", headers=owner, json={"phone": "9000099900", "name": "PQR Graphics"})
    assert created.status_code == 201
    renamed = api_client.patch(f"{V2}/customers/{cid}", headers=owner,
                               json={"name": "ABC Printers Updated", "phone": phone, "address": "Kharghar"})
    assert renamed.status_code == 200, renamed.text
    billed = api_client.get(f"{V2}/documents/{first['id']}", headers=owner).json()
    assert billed["customer_name"] == "ABC Printers Updated"
    assert billed["customer_phone"] == phone
    _, office = _role(api_client, schema_engine, "OFFICE")
    assert api_client.patch(f"{V2}/customers/{cid}", headers=office,
                            json={"name": "Nope", "phone": phone}).status_code == 403


def test_customer_name_and_mobile_are_validated(api_client, owner):
    blank_name = api_client.post(f"{V2}/customers", headers=owner, json={"name": "  ", "phone": "9820809898"})
    assert blank_name.status_code == 422
    bad_phone = api_client.post(f"{V2}/customers", headers=owner, json={"name": "Ravi", "phone": "12345"})
    assert bad_phone.status_code == 422
    landline = api_client.post(f"{V2}/customers", headers=owner, json={"name": "Ravi", "phone": "02227701234"})
    assert landline.status_code == 422
    bill = api_client.post(f"{V2}/documents", headers=owner, json={
        "doc_type": "BILL", "customer_name": "", "phone": "9820809898",
        "items": [{"description": "Flex", "quantity": 1, "rate": 10}],
    })
    assert bill.status_code == 422


def test_payments_list_includes_filtered_total(api_client, owner):
    def amount(**params):
        return Decimal(api_client.get(f"{V2}/payments", headers=owner, params=params).json()["amount_total"])
    before, before_cash = amount(), amount(mode="CASH")
    bill = _bill(api_client, owner, [{"description": "Diary", "quantity": 1, "rate": 200}])
    paid = api_client.post(f"{V2}/payments", headers=owner,
                           json={"document_id": bill["id"], "amount": 75, "mode": "CASH"})
    assert paid.status_code == 201, paid.text
    listed = api_client.get(f"{V2}/payments", headers=owner).json()
    assert amount() == before + Decimal("75.00")
    assert amount(mode="CASH") == before_cash + Decimal("75.00")
    assert listed["page_size"] >= 1


def test_rate_books_are_isolated_from_purchases(api_client, schema_engine, owner):
    payload = {
        "book": "OUTSOURCE",
        "product": "Pamphlet",
        "description": "A4, 100 GSM, Both Side, GST Included",
        "supplier": "Gogari",
        "quantity": "1000",
        "purchase_rate": "2800",
        "selling_rate": "5500",
        "rate_date": "2026-12-09",
    }
    saved = api_client.post(f"{V2}/rate-book", headers=owner, json=payload)
    assert saved.status_code == 201, saved.text
    rid = saved.json()["id"]
    listed = api_client.get(f"{V2}/rate-book", headers=owner, params={"book": "OUTSOURCE"}).json()["items"]
    assert any(row["id"] == rid and row["selling_rate"] == "5500.00" for row in listed)
    house = api_client.get(f"{V2}/rate-book", headers=owner, params={"book": "INHOUSE"}).json()["items"]
    assert all(row["id"] != rid for row in house)
    search = api_client.get(f"{V2}/rate-book", headers=owner, params={"book": "OUTSOURCE", "q": "A4 Gogari"}).json()["items"]
    assert any(row["id"] == rid for row in search)
    purchases = api_client.get(f"{V2}/purchases", headers=owner).json()["items"]
    assert all(row.get("id") != rid for row in purchases)
    rates = api_client.get(f"{V2}/purchase-rates", headers=owner).json()
    assert all(row.get("id") != rid for row in rates)
    patched = api_client.patch(f"{V2}/rate-book/{rid}", headers=owner, json={**payload, "selling_rate": "6000"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["selling_rate"] == "6000.00"
    copy = api_client.post(f"{V2}/rate-book", headers=owner, json={**payload, "selling_rate": "6200"})
    assert copy.status_code == 201
    gone = api_client.delete(f"{V2}/rate-book/{rid}", headers=owner)
    assert gone.status_code == 200
    after = api_client.get(f"{V2}/rate-book", headers=owner, params={"book": "OUTSOURCE"}).json()["items"]
    assert all(row["id"] != rid for row in after)
    assert any(row["selling_rate"] == "6200.00" for row in after)
    missing = api_client.post(f"{V2}/rate-book", headers=owner, json={**payload, "book": "STORE"})
    assert missing.status_code == 422
    _, office = _role(api_client, schema_engine, "OFFICE")
    assert api_client.get(f"{V2}/rate-book", headers=office, params={"book": "OUTSOURCE"}).status_code == 403


def test_dashboard_summary(api_client, owner):
    r = api_client.get(f"{V2}/dashboard/summary", headers=owner)
    assert r.status_code == 200
    data = r.json()
    assert set(data["tiles"]) == {"today_sales", "today_collection", "monthly_sales", "outstanding",
                                  "total_customers", "today_bills"}
    assert len(data["week"]) == 7 and len(data["months"]) == 12

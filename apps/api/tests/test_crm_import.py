"""CRM import (spec §18.2, 18.3, 18.7): CSV/XLSX, malformed/unsafe files, limits,
mapping, validation, duplicate policies, DNC preservation, idempotency, errors."""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.auth_helpers import csrf, invite_and_accept, signed_in, workspace_id

pytestmark = pytest.mark.db

CSV = (
    "Name,Mobile,E-mail,Company,Tags,Opt Out,Status\n"
    "Asha Rao,98765 43210,asha@example.com,Rao Traders,VIP; Hot,,interested\n"
    "Bilal Khan,+91 98765 43211,,Khan & Co,,yes,\n"
    "Bad Phone,12345,bad@example.com,,,,\n"
    "Dup In File,9876543210,,,,,\n"
    ",,,,Lonely tag,,\n"
    "Wrong Status,9876543212,,,,,maybe\n"
)


def url(t: str, path: str = "") -> str:
    return f"/api/v1/tenants/{t}/crm{path}"


def upload(c: TestClient, t: str, name: str, data: bytes) -> dict:  # type: ignore[type-arg]
    res = c.post(
        url(t, "/imports"),
        files={"file": (name, data, "application/octet-stream")},
        headers=csrf(c),
    )
    return {**res.json(), "http": res.status_code}


@pytest.fixture
def owner(auth_client: TestClient) -> tuple[TestClient, str]:
    signed_in(auth_client, "imp-owner@example.com")
    return auth_client, workspace_id(auth_client, "Import Co", "import-co")


def test_csv_upload_mapping_preview_run(owner: tuple[TestClient, str], db_session: Session) -> None:
    c, t = owner
    job = upload(c, t, "leads.csv", CSV.encode())
    assert job["http"] == 201 and job["total_rows"] == 6
    assert job["suggested_mapping"] == {
        "Name": "full_name",
        "Mobile": "phone",
        "E-mail": "email",
        "Company": "company_name",
        "Tags": "tags",
        "Opt Out": "do_not_contact",
        "Status": "status",
    }
    mapping = job["suggested_mapping"]
    pv = c.post(
        url(t, f"/imports/{job['id']}/preview"), json={"mapping": mapping}, headers=csrf(c)
    ).json()
    assert (
        pv["valid_rows"] == 3
        and pv["invalid_rows"] == 3
        and pv["duplicate_rows"] == 1
        and pv["new_rows"] == 2
    )
    assert {e["row_number"] for e in pv["errors"]} == {4, 6, 7}
    assert pv["duplicates"] == [{"row_number": 5, "matched_lead_id": None, "in_file": True}]
    # Preview writes nothing.
    assert c.get(url(t, "/leads")).json()["total"] == 0

    run = c.post(
        url(t, f"/imports/{job['id']}/run"),
        json={"mapping": mapping, "duplicate_policy": "skip"},
        headers=csrf(c),
    )
    assert run.status_code == 202
    done = c.get(
        url(t, f"/imports/{job['id']}")
    ).json()  # background task already ran in TestClient
    assert done["status"] == "completed"
    assert (
        done["created_rows"],
        done["updated_rows"],
        done["skipped_rows"],
        done["invalid_rows"],
    ) == (2, 0, 1, 3)
    assert done["sample"] == []  # parsed rows purged after the run
    leads = {x["name"]: x for x in c.get(url(t, "/leads?sort=name&direction=asc")).json()["items"]}
    asha = leads["Asha Rao"]
    assert (
        asha["phone"] == "+919876543210"
        and asha["status"] == "interested"
        and asha["source"] == "import"
    )
    assert {x["name"] for x in asha["tags"]} == {"VIP", "Hot"}
    assert asha["consent_status"] == "unknown"  # import never implies consent
    assert leads["Bilal Khan"]["do_not_contact"] is True
    errs = c.get(url(t, f"/imports/{job['id']}/errors")).json()
    assert {e["row_number"] for e in errs} == {4, 6, 7}
    assert all("12345" not in e["error_message"] for e in errs)  # no raw row data in errors
    csv_report = c.get(url(t, f"/imports/{job['id']}/errors.csv"))
    assert csv_report.status_code == 200 and csv_report.text.startswith("row,field,error")
    # Idempotent: a second run is refused.
    again = c.post(url(t, f"/imports/{job['id']}/run"), json={"mapping": mapping}, headers=csrf(c))
    assert again.status_code == 400 and again.json()["error"]["code"] == "import_not_ready"
    audit = c.get(f"/api/v1/tenants/{t}/audit-events").json()["events"]
    assert any(e["event_type"] == "crm.import.completed" for e in audit)
    activity = c.get(url(t, f"/leads/{asha['id']}/activity")).json()["items"]
    assert activity[0]["event_type"] == "lead.imported"
    assert (
        db_session.execute(
            text("SELECT rows FROM lead_import_jobs WHERE id = :i"), {"i": job["id"]}
        ).scalar()
        is None
    )


def test_update_policy_fills_blanks_and_never_clears_dnc(owner: tuple[TestClient, str]) -> None:
    c, t = owner
    existing = c.post(
        url(t, "/leads"),
        json={"first_name": "Asha", "phone": "+919876543210", "status": "qualified"},
        headers=csrf(c),
    ).json()
    c.patch(
        url(t, f"/leads/{existing['id']}"),
        json={"do_not_contact": True, "dnc_reason": "Asked"},
        headers=csrf(c),
    )
    data = "name,phone,company,status,opt out\nAsha R,9876543210,Rao Traders,new,no\n"
    job = upload(c, t, "update.csv", data.encode())
    mapping = {
        "name": "full_name",
        "phone": "phone",
        "company": "company_name",
        "status": "status",
        "opt out": "do_not_contact",
    }
    pv = c.post(
        url(t, f"/imports/{job['id']}/preview"), json={"mapping": mapping}, headers=csrf(c)
    ).json()
    assert pv["duplicates"][0]["matched_lead_id"] == existing["id"]
    c.post(
        url(t, f"/imports/{job['id']}/run"),
        json={"mapping": mapping, "duplicate_policy": "update"},
        headers=csrf(c),
    )
    assert c.get(url(t, f"/imports/{job['id']}")).json()["updated_rows"] == 1
    lead = c.get(url(t, f"/leads/{existing['id']}")).json()
    assert lead["company_name"] == "Rao Traders"  # blank filled
    assert (
        lead["first_name"] == "Asha" and lead["status"] == "qualified"
    )  # existing values untouched
    assert lead["do_not_contact"] is True  # 'no' in the file never clears DNC
    assert c.get(url(t, "/leads")).json()["total"] == 1


def test_create_policy_imports_duplicates_as_new(owner: tuple[TestClient, str]) -> None:
    c, t = owner
    c.post(
        url(t, "/leads"), json={"first_name": "Old", "email": "same@example.com"}, headers=csrf(c)
    )
    job = upload(c, t, "dup.csv", b"email,name\nsame@example.com,New\n")
    c.post(
        url(t, f"/imports/{job['id']}/run"),
        json={"mapping": {"email": "email", "name": "full_name"}, "duplicate_policy": "create"},
        headers=csrf(c),
    )
    assert c.get(url(t, f"/imports/{job['id']}")).json()["created_rows"] == 1
    assert c.get(url(t, "/leads")).json()["total"] == 2


def test_xlsx_import(owner: tuple[TestClient, str]) -> None:
    from openpyxl import Workbook

    c, t = owner
    wb = Workbook()
    ws = wb.active
    ws.append(["First Name", "Last Name", "Phone", "Budget"])
    ws.append(["Chen", "Li", 919876543215, 50000])  # numeric cells, as Excel stores them
    buf = io.BytesIO()
    wb.save(buf)
    c.post(
        url(t, "/custom-fields"),
        json={"field_key": "budget", "label": "Budget", "field_type": "number"},
        headers=csrf(c),
    )
    job = upload(c, t, "leads.xlsx", buf.getvalue())
    assert job["http"] == 201 and job["sample"] == [["Chen", "Li", "919876543215", "50000"]]
    assert job["suggested_mapping"] == {
        "First Name": "first_name",
        "Last Name": "last_name",
        "Phone": "phone",
        "Budget": "custom:budget",
    }
    c.post(
        url(t, f"/imports/{job['id']}/run"),
        json={"mapping": job["suggested_mapping"]},
        headers=csrf(c),
    )
    lead = c.get(url(t, "/leads")).json()["items"][0]
    assert lead["name"] == "Chen Li" and lead["phone"] == "+919876543215"
    assert c.get(url(t, f"/leads/{lead['id']}")).json()["custom_fields"] == {"budget": 50000}


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("leads.exe", b"MZ...", "unsupported_file"),
        ("leads.xls", b"\xd0\xcf\x11\xe0", "unsupported_file"),
        ("empty.csv", b"", "import_invalid"),
        ("header-only.csv", b"name,phone\n", "import_invalid"),
        ("fake.xlsx", b"not a zip at all", "import_invalid"),
        ("binary.csv", b"name\x00phone\n\x00\x01", "import_invalid"),
    ],
)
def test_rejects_unsafe_or_malformed_files(
    owner: tuple[TestClient, str], name: str, data: bytes, code: str
) -> None:
    c, t = owner
    res = upload(c, t, name, data)
    assert res["http"] == 400 and res["error"]["code"] == code


def test_rejects_macro_workbooks_and_zip_bombs(owner: tuple[TestClient, str]) -> None:
    c, t = owner
    macro = io.BytesIO()
    with zipfile.ZipFile(macro, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/vbaProject.bin", b"\x00" * 10)
    assert "Macro" in upload(c, t, "m.xlsx", macro.getvalue())["error"]["message"]
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/worksheets/sheet1.xml", "0" * (70 * 1024 * 1024))
    assert len(bomb.getvalue()) < 5 * 1024 * 1024
    assert "unsafe size" in upload(c, t, "bomb.xlsx", bomb.getvalue())["error"]["message"]


def test_size_and_row_limits(owner: tuple[TestClient, str]) -> None:
    c, t = owner
    big = upload(c, t, "big.csv", b"name\n" + b"x" * (5 * 1024 * 1024 + 10))
    assert big["http"] == 400 and big["error"]["code"] == "file_too_large"
    many = "name\n" + "\n".join(f"Lead {i}" for i in range(10_001))
    rows = upload(c, t, "many.csv", many.encode())
    assert rows["http"] == 400 and rows["error"]["code"] == "too_many_rows"


def test_mapping_validation(owner: tuple[TestClient, str]) -> None:
    c, t = owner
    job = upload(c, t, "m.csv", b"a,b\nx,y\n")

    def pv(m: dict[str, str]) -> dict:  # type: ignore[type-arg]
        return c.post(
            url(t, f"/imports/{job['id']}/preview"), json={"mapping": m}, headers=csrf(c)
        ).json()

    assert pv({})["error"]["code"] == "invalid_mapping"
    assert pv({"a": "job_title"})["error"]["code"] == "invalid_mapping"  # no identity field
    assert pv({"a": "phone", "b": "phone"})["error"]["code"] == "invalid_mapping"
    assert pv({"zzz": "email"})["error"]["code"] == "invalid_mapping"
    assert pv({"a": "custom:nope"})["error"]["code"] == "invalid_mapping"


def test_import_permissions_and_isolation(auth_env: str) -> None:
    from app.main import create_app

    app = create_app()
    with (
        TestClient(app, client=("203.0.113.230", 1)) as o,
        TestClient(app, client=("203.0.113.231", 1)) as a,
        TestClient(app, client=("203.0.113.232", 1)) as outsider,
    ):
        signed_in(o, "imp-o@example.com")
        signed_in(a, "imp-a@example.com")
        signed_in(outsider, "imp-x@example.com")
        t = workspace_id(o, "Imp Iso", "imp-iso")
        invite_and_accept(o, a, t, "imp-a@example.com", "agent")
        assert upload(a, t, "x.csv", b"name\nX\n")["http"] == 403  # agents cannot import
        job = upload(o, t, "x.csv", b"name\nX\n")
        workspace_id(outsider, "Imp Other", "imp-other")
        assert outsider.get(url(t, f"/imports/{job['id']}")).status_code == 404
        assert (
            outsider.post(
                url(t, f"/imports/{job['id']}/run"),
                json={"mapping": {"name": "full_name"}},
                headers=csrf(outsider),
            ).status_code
            == 404
        )
        assert upload(outsider, t, "x.csv", b"name\nX\n")["http"] == 404

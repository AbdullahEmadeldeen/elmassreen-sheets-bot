"""Scrape yesterday's 'تحت التوصيل' retail orders from khairelmasreen.tech into Google Sheets."""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import gspread
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials

from product_mapping import (
    COL_ADDRESS,
    COL_INDEX,
    COL_NOTES,
    COL_ORDER_CODE,
    COL_TOTAL,
    DEDICATED_PRODUCT_MAP,
    NOTES_PRODUCT_MAP,
    TOTAL_COLUMNS,
    build_header_row,
    normalize_arabic,
)

BASE_URL = "https://khairelmasreen.tech"
LOGIN_PAGE_URL = f"{BASE_URL}/"
LOGIN_POST_URL = f"{BASE_URL}/admin-login"
RETAIL_ORDERS_URL = f"{BASE_URL}/retail-orders"
CAIRO_TZ = ZoneInfo("Africa/Cairo")
STATUS_UNDER_DELIVERY = "4"  # تحت التوصيل

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


@dataclass
class OrderItem:
    name: str
    qty: float


@dataclass
class OrderRecord:
    order_id: str
    order_code: str
    customer_name: str
    phone: str
    address: str
    governorate: str
    total_amount: float | int | str
    items: list[OrderItem]


def parse_number(raw: str) -> int | float:
    """Parse formatted number strings like '1,200.00 ج.م' into int when whole, else float."""
    normalized = (raw or "").replace(",", "")
    match = re.search(r"\d+(?:\.\d+)?", normalized)
    if not match:
        return 0
    val = float(match.group(0))
    return int(val) if val.is_integer() else val


def format_qty_label(qty: float, label: str) -> str:
    """Format an item for Column A (e.g. 'لباني' for qty=1, '2لباني' for qty=2)."""
    qty_num = int(qty) if float(qty).is_integer() else qty
    if qty_num == 1:
        return label
    return f"{qty_num}{label}"


def get_target_date(cli_date: str | None = None) -> date:
    """Return CLI date if passed, otherwise yesterday in Africa/Cairo timezone."""
    if cli_date:
        return date.fromisoformat(cli_date)
    return datetime.now(CAIRO_TZ).date() - timedelta(days=1)


def create_authenticated_session(email: str, password: str, timeout: int = 30) -> requests.Session:
    """Log into khairelmasreen.tech using Laravel CSRF token + form POST."""
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        }
    )

    resp = session.get(LOGIN_PAGE_URL, timeout=timeout)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    token_input = soup.find("input", attrs={"name": "_token"})
    if not token_input or not token_input.get("value"):
        raise RuntimeError("Could not find Laravel CSRF _token on login page.")

    login_resp = session.post(
        LOGIN_POST_URL,
        data={
            "_token": token_input["value"],
            "email": email,
            "password": password,
        },
        headers={
            "Origin": BASE_URL,
            "Referer": LOGIN_PAGE_URL,
            "Sec-Fetch-Site": "same-origin",
        },
        timeout=timeout,
        allow_redirects=True,
    )
    login_resp.raise_for_status()

    # If login fails, Laravel redirects back to the login form containing /admin-login.
    if 'action="https://khairelmasreen.tech/admin-login"' in login_resp.text or "/admin-login" in login_resp.url:
        raise RuntimeError("Login failed: check SITE_EMAIL and SITE_PASSWORD.")

    session.headers.update(
        {
            "Referer": RETAIL_ORDERS_URL,
            "Sec-Fetch-Site": "same-origin",
        }
    )
    return session


def extract_order_ids_from_list_html(html: str) -> tuple[list[str], str | None]:
    """Extract order IDs from /retail-orders table HTML and return (ids, next_page_url)."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id="kt_ecommerce_category_table")
    order_ids: list[str] = []
    seen: set[str] = set()

    if table and table.tbody:
        for row in table.tbody.find_all("tr", recursive=False):
            # Skip date-banner rows (<td colspan="14">) and extract /retail-orders/<id>/show links.
            link = row.find("a", href=re.compile(r"/retail-orders/(\d+)/show"))
            if not link:
                continue
            match = re.search(r"/retail-orders/(\d+)/show", link["href"])
            if match:
                oid = match.group(1)
                if oid not in seen:
                    seen.add(oid)
                    order_ids.append(oid)

    next_link = soup.select_one('ul.pagination a[rel="next"]')
    next_url = next_link["href"] if next_link and next_link.get("href") else None
    return order_ids, next_url


def fetch_filtered_order_ids(
    session: requests.Session,
    target_date: date,
    status_id: str = STATUS_UNDER_DELIVERY,
    timeout: int = 30,
) -> list[str]:
    """Fetch all matching order IDs across all pages for target_date and status_id."""
    date_str = target_date.isoformat()
    params = {
        "search": "",
        "user_id": "",
        "created_by": "",
        "stute_id": status_id,
        "city_id": "",
        "agent_assigned_days": "",
        "created_at_start": date_str,
        "created_at_end": date_str,
        "source": "",
        "has_coupon": "",
        "verification_status": "",
        "sms_sent": "",
        "paginate": "500",
    }

    all_ids: list[str] = []
    seen: set[str] = set()
    next_url: str | None = RETAIL_ORDERS_URL
    first_request = True

    while next_url:
        if first_request:
            resp = session.get(next_url, params=params, timeout=timeout)
            first_request = False
        else:
            resp = session.get(urljoin(BASE_URL, next_url), timeout=timeout)
        resp.raise_for_status()

        if 'action="https://khairelmasreen.tech/admin-login"' in resp.text:
            raise RuntimeError("Session expired or redirected to login while fetching /retail-orders.")

        page_ids, next_url = extract_order_ids_from_list_html(resp.text)
        for oid in page_ids:
            if oid not in seen:
                seen.add(oid)
                all_ids.append(oid)

    return all_ids


def parse_order_detail_html(html: str, order_id: str) -> OrderRecord:
    """Parse /retail-orders/<id>/show HTML into an OrderRecord."""
    soup = BeautifulSoup(html, "html.parser")

    code_el = soup.select_one(".order-number")
    order_code = code_el.get_text(strip=True) if code_el else order_id

    info_fields: dict[str, str] = {}
    for item in soup.select(".info-grid .info-item"):
        label_el = item.select_one(".info-label")
        val_el = item.select_one(".info-value")
        if label_el and val_el:
            info_fields[label_el.get_text(" ", strip=True)] = val_el.get_text(" ", strip=True)

    customer_name = info_fields.get("العميل", "")
    phone = info_fields.get("الهاتف", "")
    address = info_fields.get("العنوان", "")
    governorate = info_fields.get("المحافظة", "")

    total_el = soup.select_one(".total-item.highlight .total-value")
    total_amount: int | float | str = parse_number(total_el.get_text(strip=True)) if total_el else ""

    items: list[OrderItem] = []
    for row in soup.select(".styled-table tbody tr"):
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        prod_name = cells[0].get_text(" ", strip=True)
        qty_raw = cells[1].get_text(strip=True)
        qty = float(parse_number(qty_raw))
        if prod_name and qty > 0:
            items.append(OrderItem(name=prod_name, qty=qty))

    return OrderRecord(
        order_id=order_id,
        order_code=order_code,
        customer_name=customer_name,
        phone=phone,
        address=address,
        governorate=governorate,
        total_amount=total_amount,
        items=items,
    )


def fetch_order_detail(session: requests.Session, order_id: str, timeout: int = 30) -> OrderRecord:
    """Download and parse a single order's /retail-orders/<id>/show page."""
    url = f"{RETAIL_ORDERS_URL}/{order_id}/show"
    resp = session.get(url, timeout=timeout)
    resp.raise_for_status()
    return parse_order_detail_html(resp.text, order_id)


def order_to_sheet_row(order: OrderRecord, row_index: int) -> list[str | int | float]:
    """Convert an OrderRecord into the 20-column (A..T) Google Sheet row."""
    row: list[str | int | float] = [""] * TOTAL_COLUMNS
    dedicated_totals: dict[int, float] = {}
    notes_parts: list[str] = []

    for item in order.items:
        norm_name = normalize_arabic(item.name)
        if norm_name in DEDICATED_PRODUCT_MAP:
            col_idx = DEDICATED_PRODUCT_MAP[norm_name]
            dedicated_totals[col_idx] = dedicated_totals.get(col_idx, 0) + item.qty
        elif norm_name in NOTES_PRODUCT_MAP:
            notes_parts.append(format_qty_label(item.qty, NOTES_PRODUCT_MAP[norm_name]))
        else:
            # Keep any new/unmapped product visible in Column A so nothing is silently dropped.
            qty_clean = int(item.qty) if float(item.qty).is_integer() else item.qty
            notes_parts.append(f"{qty_clean} {item.name}")

    for col_idx, total_qty in dedicated_totals.items():
        row[col_idx] = int(total_qty) if float(total_qty).is_integer() else total_qty

    row[COL_NOTES] = " + ".join(notes_parts)
    address_clean = re.sub(r"\s+", " ", order.address).strip()
    phone_clean = re.sub(r"\s+", " ", order.phone).strip()
    row[COL_ADDRESS] = f"{address_clean} / {phone_clean}".strip(" /")
    row[COL_INDEX] = row_index
    row[COL_TOTAL] = order.total_amount
    row[COL_ORDER_CODE] = order.order_code
    return row


def get_gspread_client(service_account_info: dict | None = None) -> gspread.Client:
    """Authorize gspread from dict, GOOGLE_SERVICE_ACCOUNT_JSON, or GOOGLE_SERVICE_ACCOUNT_FILE."""
    if service_account_info:
        creds = Credentials.from_service_account_info(service_account_info, scopes=SCOPES)
        return gspread.authorize(creds)

    raw_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    file_path = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()

    if raw_json:
        info = json.loads(raw_json)
        creds = Credentials.from_service_account_info(info, scopes=SCOPES)
        return gspread.authorize(creds)

    if file_path:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Service account file not found: {path}")
        creds = Credentials.from_service_account_file(str(path), scopes=SCOPES)
        return gspread.authorize(creds)

    raise RuntimeError(
        "Missing Google Sheets credentials: set GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_FILE."
    )


def append_daily_block(
    spreadsheet_id: str,
    tab_name: str,
    target_date: date,
    rows: list[list[str | int | float]],
    client: gspread.Client | None = None,
) -> int:
    """Append the dated header row + order rows + blank separator row to the target tab."""
    gs_client = client or get_gspread_client()
    spreadsheet = gs_client.open_by_key(spreadsheet_id)

    try:
        worksheet = spreadsheet.worksheet(tab_name)
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(title=tab_name, rows=1000, cols=TOTAL_COLUMNS)

    header_row = build_header_row(f"طلبات {target_date.isoformat()}")
    payload: list[list[str | int | float]] = [header_row]
    if rows:
        payload.extend(rows)
    else:
        empty_note = [""] * TOTAL_COLUMNS
        empty_note[COL_ADDRESS] = "لا توجد طلبات تحت التوصيل لهذا اليوم"
        payload.append(empty_note)
    payload.append([""] * TOTAL_COLUMNS)

    worksheet.append_rows(payload, value_input_option="USER_ENTERED", table_range="A1")
    return len(rows)


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Scrape Khairelmasreen retail orders to Google Sheets.")
    parser.add_argument("--date", help="Target date YYYY-MM-DD (defaults to yesterday in Africa/Cairo).")
    parser.add_argument("--dry-run", action="store_true", help="Scrape and print rows without writing to Google Sheets.")
    args = parser.parse_args()

    email = os.getenv("SITE_EMAIL", "").strip()
    password = os.getenv("SITE_PASSWORD", "").strip()
    spreadsheet_id = os.getenv("SPREADSHEET_ID", "1LXUAJ8fXxf8yd2HaqYJmGyeuYMjUjMM1PZUNKgAfvY8").strip()
    tab_name = os.getenv("SHEET_TAB_NAME", "تحت التوصيل").strip() or "تحت التوصيل"

    if not email or not password:
        raise RuntimeError("Missing SITE_EMAIL or SITE_PASSWORD environment variables.")

    target_date = get_target_date(args.date)
    print(f"Target date (Africa/Cairo): {target_date.isoformat()} | Status: تحت التوصيل (id={STATUS_UNDER_DELIVERY})")

    session = create_authenticated_session(email, password)
    order_ids = fetch_filtered_order_ids(session, target_date)
    print(f"Found {len(order_ids)} order(s): {order_ids}")

    rows: list[list[str | int | float]] = []
    for idx, oid in enumerate(order_ids, start=1):
        order = fetch_order_detail(session, oid)
        row = order_to_sheet_row(order, idx)
        rows.append(row)
        print(f"  [{idx}/{len(order_ids)}] Order {order.order_code} (#{oid}) -> total={order.total_amount} | notes='{row[COL_NOTES]}'")

    if args.dry_run:
        print("\n--- DRY RUN OUTPUT ---")
        print(json.dumps([build_header_row(f"طلبات {target_date.isoformat()}"), *rows], ensure_ascii=False, indent=2))
        return

    written = append_daily_block(spreadsheet_id, tab_name, target_date, rows)
    print(f"Successfully appended {written} order row(s) to tab '{tab_name}' in spreadsheet {spreadsheet_id}.")


if __name__ == "__main__":
    main()

"""Streamlit web UI to preview, reorder, and write Khairelmasreen orders to Google Sheets."""

from __future__ import annotations

import json
import os
from datetime import date

import gspread
import streamlit as st
from dotenv import load_dotenv

from product_mapping import TOTAL_COLUMNS, build_header_row
from scraper import (
    STATUS_UNDER_DELIVERY,
    OrderRecord,
    append_daily_block,
    create_authenticated_session,
    fetch_filtered_order_ids,
    fetch_order_detail,
    get_gspread_client,
    get_target_date,
    order_to_sheet_row,
)

load_dotenv()

STATUS_OPTIONS: dict[str, str] = {
    "تحت التوصيل": "4",
    "بأنتظار العمل علي الطلب": "2",
    "تم التوصيل": "5",
    "تأجيل من طرف العميل": "10",
    "طلب ملغي": "8",
    "مرتجع": "9",
    "جميع الحالات": "",
}

st.set_page_config(
    page_title="خير المصريين | سحب الطلبات",
    page_icon="🧀",
    layout="wide",
)

st.markdown(
    """
    <style>
      .block-container { padding-top: 1.5rem; padding-bottom: 2.5rem; }
      .rtl-card {
        direction: rtl;
        text-align: right;
        background: rgba(248, 250, 252, 0.06);
        border: 1px solid rgba(148, 163, 184, 0.25);
        border-radius: 10px;
        padding: 0.75rem 1rem;
        margin-bottom: 0.35rem;
      }
      .rtl-meta { font-size: 0.9rem; opacity: 0.85; margin-top: 0.2rem; }
      div[data-testid="stButton"] button { min-height: 2.4rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


def get_config(key: str, default: str = "") -> str:
    """Read config from environment variables first, falling back to st.secrets."""
    env_val = os.getenv(key, "").strip()
    if env_val:
        return env_val
    try:
        if key in st.secrets:
            val = st.secrets[key]
            return str(val).strip()
    except Exception:
        pass
    return default


def build_gspread_client() -> gspread.Client:
    """Authorize gspread using st.secrets or local env/service_account.json."""
    try:
        if "gcp_service_account" in st.secrets:
            return get_gspread_client(dict(st.secrets["gcp_service_account"]))
        if "GOOGLE_SERVICE_ACCOUNT_JSON" in st.secrets:
            info = json.loads(str(st.secrets["GOOGLE_SERVICE_ACCOUNT_JSON"]))
            return get_gspread_client(info)
    except Exception:
        pass
    return get_gspread_client()


def check_app_auth() -> bool:
    """Protect the web UI with APP_PASSWORD when configured."""
    app_password = get_config("APP_PASSWORD")
    if not app_password:
        return True

    if st.session_state.get("authenticated"):
        return True

    st.title("🧀 خير المصريين — تسجيل الدخول")
    with st.form("login_form"):
        entered = st.text_input("كلمة مرور التطبيق / App Password", type="password")
        submitted = st.form_submit_button("دخول / Unlock", type="primary")
        if submitted:
            if entered == app_password:
                st.session_state["authenticated"] = True
                st.rerun()
            else:
                st.error("كلمة المرور غير صحيحة / Incorrect password")
    return False


def summarize_order_items(order: OrderRecord) -> str:
    """Return a concise readable summary of order items for preview cards."""
    if not order.items:
        return "لا توجد منتجات"
    return " | ".join(
        f"{int(item.qty) if float(item.qty).is_integer() else item.qty} × {item.name}"
        for item in order.items
    )


def move_order(index: int, delta: int) -> None:
    """Swap order at `index` with `index + delta` inside session_state."""
    items = st.session_state["order_entries"]
    new_index = index + delta
    if 0 <= new_index < len(items):
        items[index], items[new_index] = items[new_index], items[index]


def fetch_orders_for_ui(target_date: date, status_id: str) -> list[dict]:
    """Log in and fetch filtered order details with a Streamlit progress bar."""
    email = get_config("SITE_EMAIL")
    password = get_config("SITE_PASSWORD")
    if not email or not password:
        raise RuntimeError("Missing SITE_EMAIL or SITE_PASSWORD in .env or Streamlit Secrets.")

    with st.spinner("جاري تسجيل الدخول وجلب قائمة الطلبات..."):
        session = create_authenticated_session(email, password)
        order_ids = fetch_filtered_order_ids(session, target_date, status_id=status_id)

    if not order_ids:
        return []

    progress = st.progress(0, text=f"جاري سحب تفاصيل 0 من {len(order_ids)} طلب...")
    entries: list[dict] = []
    for idx, oid in enumerate(order_ids, start=1):
        order = fetch_order_detail(session, oid)
        entries.append({"order": order, "include": True})
        progress.progress(
            idx / len(order_ids),
            text=f"جاري سحب تفاصيل {idx} من {len(order_ids)} طلب (#{order.order_code})...",
        )
    progress.empty()
    return entries


def main() -> None:
    if not check_app_auth():
        return

    spreadsheet_id = get_config("SPREADSHEET_ID", "1LXUAJ8fXxf8yd2HaqYJmGyeuYMjUjMM1PZUNKgAfvY8")
    default_tab = get_config("SHEET_TAB_NAME", "تحت التوصيل")

    st.title("🧀 خير المصريين — سحب وترتيب الطلبات")
    st.caption("اختر التاريخ، راجع ورتّب الطلبات بأزرار التحريك لأعلى وأسفل، ثم اكتبها مباشرة إلى Google Sheet.")

    with st.container(border=True):
        col1, col2, col3 = st.columns([1.2, 1.2, 1.2])
        with col1:
            selected_date = st.date_input(
                "التاريخ / Date",
                value=get_target_date(),
                format="YYYY-MM-DD",
            )
        with col2:
            status_label = st.selectbox(
                "حالة الطلب / Status",
                options=list(STATUS_OPTIONS.keys()),
                index=0,
            )
        with col3:
            tab_name = st.text_input("اسم التبويب في الشيت / Sheet Tab", value=default_tab)

        if st.button("🔍 جلب ومعاينة الطلبات / Fetch & Preview Orders", type="primary", width="stretch"):
            try:
                entries = fetch_orders_for_ui(selected_date, STATUS_OPTIONS[status_label])
                st.session_state["order_entries"] = entries
                st.session_state["original_order_ids"] = [e["order"].order_id for e in entries]
                st.session_state["fetched_date"] = selected_date
                st.session_state["fetched_status"] = status_label
                st.session_state["written_notice"] = None
                if not entries:
                    st.warning(f"لا توجد طلبات ({status_label}) بتاريخ {selected_date.isoformat()}.")
            except Exception as exc:
                st.error(f"حدث خطأ أثناء السحب: {exc}")

    entries: list[dict] = st.session_state.get("order_entries", [])
    fetched_date: date | None = st.session_state.get("fetched_date")

    if not entries or not fetched_date:
        return

    included_entries = [e for e in entries if e["include"]]
    total_sum = sum(
        float(e["order"].total_amount)
        for e in included_entries
        if isinstance(e["order"].total_amount, (int, float))
    )

    st.divider()
    m1, m2, m3 = st.columns(3)
    m1.metric("إجمالي الطلبات المسحوبة", len(entries))
    m2.metric("الطلبات المحددة للكتابة", len(included_entries))
    m3.metric("إجمالي المبلغ (ج.م)", f"{total_sum:,.0f}")

    # Quick arrangement helpers
    q1, q2, q3, q4 = st.columns(4)
    if q1.button("📍 ترتيب حسب المحافظة", width="stretch"):
        entries.sort(key=lambda e: (e["order"].governorate or "", e["order"].address or ""))
        st.rerun()
    if q2.button("↩️ إعادة الترتيب الأصلي", width="stretch"):
        orig = {oid: pos for pos, oid in enumerate(st.session_state.get("original_order_ids", []))}
        entries.sort(key=lambda e: orig.get(e["order"].order_id, 9999))
        st.rerun()
    if q3.button("✅ تحديد الكل", width="stretch"):
        for e in entries:
            e["include"] = True
            st.session_state[f"inc_{e['order'].order_id}"] = True
        st.rerun()
    if q4.button("⬜ إلغاء تحديد الكل", width="stretch"):
        for e in entries:
            e["include"] = False
            st.session_state[f"inc_{e['order'].order_id}"] = False
        st.rerun()

    st.subheader(f"📋 ترتيب الطلبات ({fetched_date.isoformat()})")
    included_counter = 0
    for i, entry in enumerate(entries):
        order: OrderRecord = entry["order"]
        if entry["include"]:
            included_counter += 1
            pos_badge = f"م = {included_counter}"
        else:
            pos_badge = "مستبعد"

        with st.container(border=True):
            c_info, c_controls = st.columns([5, 2])
            with c_info:
                st.markdown(
                    f"""
                    <div class="rtl-card">
                      <div><strong>#{i + 1} ({pos_badge}) — كود {order.order_code}</strong> | {order.customer_name} | <span style="color:#38bdf8;">{order.governorate or '-'}</span> | <strong>{order.total_amount} ج.م</strong></div>
                      <div class="rtl-meta">📍 {order.address} / {order.phone}</div>
                      <div class="rtl-meta">🧀 {summarize_order_items(order)}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_controls:
                b1, b2, b3 = st.columns([1, 1, 1.3])
                if b1.button("⬆️", key=f"up_{order.order_id}", disabled=(i == 0), help="تحريك لأعلى", width="stretch"):
                    move_order(i, -1)
                    st.rerun()
                if b2.button("⬇️", key=f"down_{order.order_id}", disabled=(i == len(entries) - 1), help="تحريك لأسفل", width="stretch"):
                    move_order(i, 1)
                    st.rerun()
                entry["include"] = b3.checkbox(
                    "تضمين",
                    value=entry["include"],
                    key=f"inc_{order.order_id}",
                )

    # Live Google Sheet Preview Table
    arranged_rows = [
        order_to_sheet_row(e["order"], idx)
        for idx, e in enumerate([item for item in entries if item["include"]], start=1)
    ]

    with st.expander("👀 معاينة الجدول كما سيُكتب في Google Sheet", expanded=True):
        headers = build_header_row(f"طلبات {fetched_date.isoformat()}")
        if arranged_rows:
            preview_data = [{h: ("" if v == "" else str(v)) for h, v in zip(headers, r)} for r in arranged_rows]
            st.dataframe(preview_data, width="stretch", hide_index=True)
        else:
            st.info("لم يتم تحديد أي طلبات للكتابة.")

    st.divider()
    if st.button(
        f"📤 كتابة {len(arranged_rows)} طلب إلى Google Sheet ({tab_name})",
        type="primary",
        disabled=(len(arranged_rows) == 0 or not tab_name.strip()),
        width="stretch",
    ):
        try:
            with st.spinner("جاري الكتابة إلى Google Sheet..."):
                client = build_gspread_client()
                written = append_daily_block(
                    spreadsheet_id=spreadsheet_id,
                    tab_name=tab_name.strip(),
                    target_date=fetched_date,
                    rows=arranged_rows,
                    client=client,
                )
            sheet_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"
            st.session_state["written_notice"] = (
                f"تمت كتابة {written} طلب بتاريخ {fetched_date.isoformat()} في تبويب '{tab_name.strip()}' بنجاح!"
            )
            st.success(st.session_state["written_notice"])
            st.link_button("🔗 فتح Google Sheet", sheet_url, width="stretch")
        except Exception as exc:
            st.error(f"فشل الحفظ في Google Sheet: {exc}")
    elif st.session_state.get("written_notice"):
        st.info(f"آخر عملية حفظ: {st.session_state['written_notice']}")


if __name__ == "__main__":
    main()

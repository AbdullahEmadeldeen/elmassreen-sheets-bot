"""Offline unit tests verifying HTML parsing and Google Sheet row mapping."""

from __future__ import annotations

import unittest

from product_mapping import (
    COL_ADDRESS,
    COL_BAQARY,
    COL_BAQARY_KHAIR,
    COL_BLOCK_BAQ,
    COL_INDEX,
    COL_NOTES,
    COL_ORDER_CODE,
    COL_TOTAL,
    TOTAL_COLUMNS,
)
from scraper import (
    extract_order_ids_from_list_html,
    order_to_sheet_row,
    parse_order_detail_html,
)

SAMPLE_LIST_HTML = """
<table id="kt_ecommerce_category_table">
  <tbody>
    <tr><td colspan="14">الجمعة 27 نوفمبر 2026</td></tr>
    <tr>
      <td><input class="checkSingle" id="32291"></td>
      <td>27952214</td>
      <td>
        <a href="https://khairelmasreen.tech/retail-orders/32291/show">[32291]</a>
        <a href="https://khairelmasreen.tech/customers/7941/show">رشا عادل</a>
      </td>
    </tr>
    <tr>
      <td><input class="checkSingle" id="32290"></td>
      <td>27952213</td>
      <td>
        <a href="https://khairelmasreen.tech/retail-orders/32290/show">[32290]</a>
      </td>
    </tr>
  </tbody>
</table>
<ul class="pagination">
  <li class="page-item"><a class="page-link" href="https://khairelmasreen.tech/retail-orders?page=2" rel="next">›</a></li>
</ul>
"""

SAMPLE_DETAIL_HTML = """
<div class="invoice-wrapper">
  <div class="page-header-invoice">
    <div class="order-number">27952214</div>
  </div>
  <div class="info-grid">
    <div class="info-item"><span class="info-label">العميل</span><span class="info-value">رشا عادل</span></div>
    <div class="info-item"><span class="info-label">الهاتف</span><span class="info-value">01205746440</span></div>
    <div class="info-item"><span class="info-label">العنوان</span><span class="info-value">التجمع الخامس اللوتس الشماليه منطقه ٢ عماره ٢٤ الدور الاول شقه ١٠٢, القاهره الجديده</span></div>
    <div class="info-item"><span class="info-label">المحافظة</span><span class="info-value">القاهرة</span></div>
  </div>
  <table class="styled-table">
    <tbody>
      <tr><td>جبنة رومي قديمة بطارخ – 200 جرام (شرائح)</td><td>1</td><td>95.00</td><td>95</td></tr>
      <tr><td>سمن بقري خير المصريين - 500 جم</td><td>1</td><td>260.00</td><td>260</td></tr>
      <tr><td>زبدة بقري المصريين - 1 كجم</td><td>1</td><td>310.00</td><td>310</td></tr>
      <tr><td>سمن بقري خير المصريين - 900 جم</td><td>1</td><td>465.00</td><td>465</td></tr>
      <tr><td>كريمة لباني للطهي -  500 جم</td><td>2</td><td>100.00</td><td>200</td></tr>
    </tbody>
  </table>
  <div class="totals-section">
    <div class="total-item highlight"><div class="total-value">1,200.00 ج.م</div></div>
  </div>
</div>
"""


class ScraperTests(unittest.TestCase):
    def test_extract_order_ids_skips_banner_and_reads_next_page(self) -> None:
        ids, next_url = extract_order_ids_from_list_html(SAMPLE_LIST_HTML)
        self.assertEqual(ids, ["32291", "32290"])
        self.assertEqual(next_url, "https://khairelmasreen.tech/retail-orders?page=2")

    def test_parse_detail_and_map_row(self) -> None:
        order = parse_order_detail_html(SAMPLE_DETAIL_HTML, "32291")
        self.assertEqual(order.governorate, "القاهرة")
        row = order_to_sheet_row(order, row_index=1)
        self.assertEqual(len(row), TOTAL_COLUMNS)
        self.assertEqual(row[COL_INDEX], 1)
        self.assertEqual(row[COL_TOTAL], 1200)
        self.assertEqual(row[COL_ORDER_CODE], "27952214")
        self.assertEqual(row[COL_BAQARY], 1)
        self.assertEqual(
            row[COL_ADDRESS],
            "التجمع الخامس اللوتس الشماليه منطقه ٢ عماره ٢٤ الدور الاول شقه ١٠٢, القاهره الجديده / 01205746440",
        )
        self.assertEqual(row[COL_NOTES], "رومي شرايح + سمن500 + سمن900 + 2لباني")

    def test_renamed_baqary_khair_and_block_aliases(self) -> None:
        from scraper import OrderItem, OrderRecord

        order = OrderRecord(
            order_id="33736",
            order_code="27953585",
            customer_name="عميل",
            phone="01289605999",
            address="شبرا",
            governorate="القاهرة",
            total_amount=5485,
            items=[
                OrderItem("زبدة بقري خير المصريين  بديل النيوزلاندي - 1 كجم", 4),
                OrderItem("بلوك زبدة بقري خير المصريين  بديل النيوزلاندي  -5 كجم", 1),
            ],
        )
        row = order_to_sheet_row(order, row_index=1)
        self.assertEqual(row[COL_BAQARY_KHAIR], 4)
        self.assertEqual(row[COL_BLOCK_BAQ], 1)
        self.assertEqual(row[COL_NOTES], "")


if __name__ == "__main__":
    unittest.main()

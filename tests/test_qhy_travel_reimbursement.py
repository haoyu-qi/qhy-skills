import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = ROOT / "skills" / "qhy-travel-reimbursement"
SCRIPT_PATH = SKILL_ROOT / "scripts" / "calc_reimbursement.py"
SKILL_MD_PATH = SKILL_ROOT / "SKILL.md"


def load_module():
    spec = importlib.util.spec_from_file_location("calc_reimbursement", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_sample_spec(**overrides):
    spec = {
        "meta": {
            "department": "研发部",
            "person": "张三",
            "date": "2026-04-10",
            "reason": "客户现场支持",
            "project": "示例项目",
        },
        "go": {
            "dep_month": 4,
            "dep_day": 6,
            "dep_hour": "14时",
            "dep_place": "出发城市",
            "arr_month": 4,
            "arr_day": 6,
            "arr_hour": "17时",
            "arr_place": "目的城市",
            "people": 1,
            "tool": "高铁",
            "transport_amount": "553.00",
            "doc_count": 5,
        },
        "back": {
            "dep_month": 4,
            "dep_day": 9,
            "dep_hour": "按机票填",
            "dep_place": "目的城市",
            "arr_month": 4,
            "arr_day": 9,
            "arr_hour": "19时",
            "arr_place": "出发城市",
            "people": 1,
            "tool": "飞机",
            "transport_amount": "860.00",
            "doc_count": 1,
        },
        "allowance": {
            "days": "3.5",
            "standard": "60",
        },
        "hotel": "1080.00",
        "city_transport_items": ["38.50", "42.00", "25.00"],
        "merge_city_in_row1": True,
        "itinerary_count": 2,
        "advance": "0",
    }
    spec.update(overrides)
    return spec


class QhyTravelReimbursementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def test_to_cn_upper_and_cells(self):
        cases = [
            (
                Decimal("0.00"),
                "零元整",
                {"万": "⊗", "仟": "⊗", "佰": "⊗", "拾": "⊗", "元": "零", "角": "零", "分": "零"},
            ),
            (
                Decimal("1005.08"),
                "壹仟零伍元零捌分",
                {"万": "⊗", "仟": "壹", "佰": "零", "拾": "零", "元": "伍", "角": "零", "分": "捌"},
            ),
            (
                Decimal("1234.50"),
                "壹仟贰佰叁拾肆元伍角",
                {"万": "⊗", "仟": "壹", "佰": "贰", "拾": "叁", "元": "肆", "角": "伍", "分": "零"},
            ),
            (
                Decimal("10000.00"),
                "壹万元整",
                {"万": "壹", "仟": "零", "佰": "零", "拾": "零", "元": "零", "角": "零", "分": "零"},
            ),
            (
                Decimal("2808.50"),
                "贰仟捌佰零捌元伍角",
                {"万": "⊗", "仟": "贰", "佰": "捌", "拾": "零", "元": "捌", "角": "伍", "分": "零"},
            ),
            (
                Decimal("105000.00"),
                "壹拾万伍仟元整",
                {"万": "壹拾", "仟": "伍", "佰": "零", "拾": "零", "元": "零", "角": "零", "分": "零"},
            ),
        ]
        for amount, expected_str, expected_cells in cases:
            with self.subTest(amount=str(amount)):
                cn_str, cn_cells = self.mod.to_cn_upper(amount)
                self.assertEqual(cn_str, expected_str)
                self.assertEqual(cn_cells, expected_cells)

        with self.assertRaises(ValueError):
            self.mod.to_cn_upper(Decimal("-1.00"))

    def test_decimal_computation_merged_city_and_half_day(self):
        spec = make_sample_spec()
        result = self.mod.compute_reimbursement(spec)

        self.assertTrue(result["ok"])
        # 553 + 210 + 1080 + 105.50 = 1948.50; back = 860.00; total = 2808.50
        self.assertEqual(result["row1"]["allowance_amount"], "210.00")
        self.assertEqual(result["row1"]["city_transport"], "105.50")
        self.assertEqual(result["row1"]["subtotal"], "1948.50")
        self.assertEqual(result["row2"]["city_transport"], "—")
        self.assertEqual(result["row2"]["subtotal"], "860.00")
        self.assertEqual(result["totals"]["transport"], "1413.00")
        self.assertEqual(result["totals"]["grand_total"], "2808.50")
        self.assertEqual(result["totals"]["cn_upper"], "贰仟捌佰零捌元伍角")
        self.assertEqual(result["totals"]["doc_count_invoices"], 6)
        self.assertEqual(result["totals"]["doc_count_with_itineraries"], 8)
        self.assertEqual(result["totals"]["refund_or_pay"], "补 2808.50")

    def test_decimal_precision_and_split_city_rows(self):
        spec = make_sample_spec(
            city_transport_items=["0.10", "0.20"],
            merge_city_in_row1=False,
            row1_city="0.10",
            row2_city="0.20",
            advance="3000.00",
        )
        result = self.mod.compute_reimbursement(spec)
        self.assertEqual(result["totals"]["city_transport"], "0.30")
        self.assertEqual(result["row1"]["city_transport"], "0.10")
        self.assertEqual(result["row2"]["city_transport"], "0.20")
        # grand_total = 1413 + 210 + 1080 + 0.30 = 2703.30; advance 3000 -> 退 296.70
        self.assertEqual(result["totals"]["grand_total"], "2703.30")
        self.assertEqual(result["totals"]["refund_or_pay"], "退 296.70")

    def test_html_render_escapes_and_has_no_personal_defaults(self):
        spec = make_sample_spec(
            meta={
                "reason": "客户支持 <重要>",
                "project": "A&B 项目",
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            html_path = Path(tmp) / "out.html"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                code = self.mod.compute_and_render(str(spec_path), str(html_path))
            self.assertEqual(code, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["html_out"], str(html_path))

            rendered = html_path.read_text(encoding="utf-8")
            self.assertIn("差旅费用报销单", rendered)
            self.assertIn("客户支持 &lt;重要&gt;", rendered)
            self.assertIn("A&amp;B 项目", rendered)
            self.assertIn('class="hint">按机票填</td>', rendered)
            self.assertIn("6 (含行程单8)", rendered)
            self.assertIn('部门：<span class="ink"></span>', rendered)
            self.assertIn('出差人：<span class="ink"></span>', rendered)

    def test_parse_pdf_text_unconfigured_skips_baseline_checks(self):
        sample_invoice = (
            "电子发票（普通发票）\n"
            "发票号码：26000000000012345678\n"
            "开票日期：2026年04月08日\n"
            "名称：示例科技有限公司（北京）\n"
            "纳税人识别号：91110000MA0000000X\n"
            "*代收转付境内机票费*\n"
            "（小写）¥860.00\n"
        )
        item = self.mod.parse_pdf_text("flight.pdf", sample_invoice)
        self.assertEqual(item["kind"], "invoice")
        self.assertEqual(item["invoice_type"], "普票")
        self.assertEqual(item["invoice_no"], "26000000000012345678")
        self.assertEqual(item["amount"], "860.00")
        # 20-digit invoice number must NOT pollute 18-char tax ID extraction
        self.assertEqual(item["detected_tax_ids"], ["91110000MA0000000X"])
        self.assertIsNone(item["buyer_name_ok"])
        self.assertIsNone(item["buyer_tax_ok"])
        self.assertTrue(any("代收转付" in w for w in item["warnings"]))
        self.assertFalse(any("抬头" in w or "税号" in w for w in item["warnings"]))

    def test_parse_pdf_text_company_paren_normalization_and_itinerary(self):
        invoice_txt = (
            "电子发票（增值税专用发票）\n"
            "发票号码：26000000000099999999\n"
            "开票日期：2026年04月09日\n"
            "购买方名称：示例科技有限公司(北京)\n"
            "统一社会信用代码：91110000MA0000000X\n"
            "（小写）￥1080.00\n"
        )
        ok_item = self.mod.parse_pdf_text(
            "hotel.pdf",
            invoice_txt,
            expected_company="示例科技有限公司（北京）",
            expected_tax_id="91110000ma0000000x",
        )
        self.assertEqual(ok_item["invoice_type"], "专票")
        self.assertTrue(ok_item["buyer_name_ok"])
        self.assertTrue(ok_item["buyer_tax_ok"])
        self.assertEqual(ok_item["warnings"], [])

        bad_item = self.mod.parse_pdf_text(
            "hotel.pdf",
            invoice_txt,
            expected_company="另一家示例有限公司",
            expected_tax_id="91110000MA9999999Y",
        )
        self.assertFalse(bad_item["buyer_name_ok"])
        self.assertFalse(bad_item["buyer_tax_ok"])
        self.assertEqual(len(bad_item["warnings"]), 2)

        itinerary_txt = "AMAP ITINERARY\n行程时间：2026-04-06 14:10 - 14:40\n合计 42.00元\n"
        itin_item = self.mod.parse_pdf_text("高德打车行程单.pdf", itinerary_txt)
        self.assertEqual(itin_item["kind"], "itinerary")
        self.assertEqual(itin_item["trip_time"], "2026-04-06 14:10 - 14:40")

    def test_extract_dir_env_vars_and_bracket_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            bracket_dir = Path(tmp) / "trip [2026]"
            bracket_dir.mkdir()
            (bracket_dir / "01_invoice.pdf").write_bytes(b"%PDF-1.4")
            (bracket_dir / "02_itinerary.pdf").write_bytes(b"%PDF-1.4")
            (bracket_dir / ".hidden.pdf").write_bytes(b"%PDF-1.4")

            fake_outputs = {
                "01_invoice.pdf": (
                    "发票号码：26000000000011112222\n"
                    "开票日期：2026年04月06日\n"
                    "示例科技有限公司（上海）\n"
                    "91310000MA0000000Z\n"
                    "（小写）¥120.50\n"
                ),
                "02_itinerary.pdf": "行程时间：2026-04-06 15:00\n金额 120.50\n",
            }

            def fake_run(cmd, capture_output=True, text=True):
                fname = os.path.basename(cmd[2])
                return mock.Mock(stdout=fake_outputs[fname], returncode=0)

            env_patch = {
                "TRAVEL_REIMBURSE_COMPANY": "示例科技有限公司(上海)",
                "TRAVEL_REIMBURSE_TAX_ID": "91310000MA0000000Z",
            }
            buf = io.StringIO()
            with mock.patch.dict(os.environ, env_patch, clear=False), mock.patch.object(
                self.mod.subprocess, "run", side_effect=fake_run
            ), redirect_stdout(buf):
                rc = self.mod.main(["--extract-dir", str(bracket_dir)])

            self.assertEqual(rc, 0)
            summary = json.loads(buf.getvalue())
            self.assertTrue(summary["ok"])
            self.assertEqual(summary["total_pdfs"], 2)
            self.assertEqual(summary["invoice_count"], 1)
            self.assertEqual(summary["itinerary_count"], 1)
            self.assertEqual(summary["invoice_sum"], "120.50")
            self.assertEqual(summary["checks_configured"], {"company": True, "tax_id": True})
            self.assertTrue(summary["items"][0]["buyer_name_ok"])
            self.assertTrue(summary["items"][0]["buyer_tax_ok"])

    def test_cli_invocation_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec_path.write_text(json.dumps(make_sample_spec(), ensure_ascii=False), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--spec", str(spec_path)],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["totals"]["grand_total"], "2808.50")

    def test_public_repo_sanitization(self):
        # 1. Verify no hardcoded company/tax-id defaults when env vars are unset
        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k not in (self.mod.ENV_COMPANY, self.mod.ENV_TAX_ID)
        }
        with mock.patch.dict(os.environ, clean_env, clear=True):
            sample = "发票号码：26000000000012345678\n（小写）¥100.00\n"
            item = self.mod.parse_pdf_text("sample.pdf", sample)
            self.assertIsNone(item["buyer_name_ok"])
            self.assertIsNone(item["buyer_tax_ok"])

        # 2. Verify no 18-char credit code, phone number, or ID card literal in skill files
        tax_id_re = re.compile(r"(?<![0-9A-Z])91[0-9A-Z]{16}(?![0-9A-Z])")
        phone_re = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
        id_card_re = re.compile(
            r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
        )

        for path in [SKILL_MD_PATH, SCRIPT_PATH, SKILL_ROOT / "agents" / "openai.yaml"]:
            content = path.read_text(encoding="utf-8")
            self.assertIsNone(tax_id_re.search(content), f"Real tax-id-like code found in {path}")
            self.assertIsNone(phone_re.search(content), f"Phone-like number found in {path}")
            self.assertIsNone(id_card_re.search(content), f"ID-card-like number found in {path}")


if __name__ == "__main__":
    unittest.main()

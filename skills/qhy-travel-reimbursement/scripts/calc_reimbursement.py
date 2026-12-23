#!/usr/bin/env python3
"""差旅费用报销核票、精确核算与西玛 210-114 填表对照单生成脚本（零外部依赖，Python 3.9+）。"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
from decimal import Decimal, ROUND_HALF_UP

ENV_COMPANY = "TRAVEL_REIMBURSE_COMPANY"
ENV_TAX_ID = "TRAVEL_REIMBURSE_TAX_ID"
TAX_ID_RE = re.compile(r"(?<![0-9A-Z])[0-9A-Z]{18}(?![0-9A-Z])")


def d(val: object) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def normalize_company(text: str) -> str:
    """归一化公司名称：去除空白并统一全/半角括号。"""
    normalized = text.replace("（", "(").replace("）", ")")
    return re.sub(r"\s+", "", normalized)


def _section_to_cn(section: int, digits: str) -> str:
    small_units = ["", "拾", "佰", "仟"]
    out: list[str] = []
    zero = False
    for idx in range(4):
        digit = (section // (10 ** (3 - idx))) % 10
        unit = small_units[3 - idx]
        if digit == 0:
            if out:
                zero = True
        else:
            if zero:
                out.append("零")
                zero = False
            out.append(digits[digit] + unit)
    return "".join(out)


def _int_to_cn(n: int, digits: str) -> str:
    if n == 0:
        return digits[0]
    big_units = ["", "万", "亿", "兆"]
    sections: list[int] = []
    tmp = n
    while tmp > 0:
        sections.append(tmp % 10000)
        tmp //= 10000
    parts: list[str] = []
    need_zero = False
    for i in range(len(sections) - 1, -1, -1):
        sec = sections[i]
        if sec == 0:
            if parts:
                need_zero = True
            continue
        if parts and (need_zero or sec < 1000):
            parts.append("零")
        parts.append(_section_to_cn(sec, digits) + big_units[i])
        need_zero = False
    return "".join(parts)


def to_cn_upper(amount: Decimal) -> tuple[str, dict[str, str]]:
    """返回 (完整中文财务大写, 逐格分位字典 {万, 仟, 佰, 拾, 元, 角, 分})。"""
    if amount < 0:
        raise ValueError("报销金额不能为负数")

    digits = "零壹贰叁肆伍陆柒捌玖"
    val = int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    yuan = val // 100
    jiao = (val % 100) // 10
    fen = val % 10

    # 逐格分位（适配西玛 210-114：万 仟 佰 拾 元 角 分）
    wan_val = yuan // 10000
    if yuan < 10000:
        wan_cell = "⊗"
    elif wan_val < 10:
        wan_cell = digits[wan_val]
    else:
        wan_cell = _int_to_cn(wan_val, digits)

    cells = {
        "万": wan_cell,
        "仟": digits[(yuan // 1000) % 10] if yuan >= 1000 else "⊗",
        "佰": digits[(yuan // 100) % 10] if yuan >= 100 else "⊗",
        "拾": digits[(yuan // 10) % 10] if yuan >= 10 else "⊗",
        "元": digits[yuan % 10],
        "角": digits[jiao],
        "分": digits[fen],
    }

    res = _int_to_cn(yuan, digits) + "元"
    if jiao == 0 and fen == 0:
        res += "整"
    else:
        res += (digits[jiao] + "角") if jiao else "零"
        if fen:
            res += digits[fen] + "分"
    return res, cells


def parse_pdf_text(
    fname: str,
    txt: str,
    expected_company: str = "",
    expected_tax_id: str = "",
) -> dict[str, object]:
    """解析单个 PDF 文本，区分发票与行程单，并按配置核验抬头和税号。"""
    is_itinerary = (
        "行程单" in fname
        or "AMAP ITINERARY" in txt
        or "行程时间：" in txt
        or "行程时间:" in txt
    ) and ("发票号码" not in txt)

    if is_itinerary:
        time_m = re.search(r"行程时间[：:]\s*([^\n]+)", txt)
        return {
            "file": fname,
            "kind": "itinerary",
            "trip_time": time_m.group(1).strip() if time_m else None,
            "note": "行程单附件（不重复计入报销金额）",
        }

    inv_no_m = re.search(r"发\s*票\s*号\s*码[：:]\s*(\d+)", txt)
    date_m = re.search(r"开\s*票\s*日\s*期[：:]\s*(\d{4}年\d{1,2}月\d{1,2}日)", txt)
    amt_m = re.search(r"[（(]\s*小\s*写\s*[）)]\s*[¥￥]?\s*([0-9]+(?:\.[0-9]{1,2})?)", txt)
    amt = d(amt_m.group(1)) if amt_m else None

    detected_tax_ids = list(dict.fromkeys(TAX_ID_RE.findall(txt)))
    compact_txt = re.sub(r"\s+", "", txt)

    company_norm = normalize_company(expected_company)
    tax_id_norm = expected_tax_id.strip().upper()

    buyer_name_ok: bool | None = None
    buyer_tax_ok: bool | None = None
    warnings: list[str] = []

    if not compact_txt:
        warnings.append("PDF 文本为空（可能为扫描图片），建议使用视觉方式读取")
    else:
        if company_norm:
            buyer_name_ok = company_norm in normalize_company(txt)
            if not buyer_name_ok:
                warnings.append("购买方抬头未匹配期望公司名称")
        if tax_id_norm:
            buyer_tax_ok = tax_id_norm in detected_tax_ids
            if not buyer_tax_ok:
                warnings.append(f"未检测到期望税号 {tax_id_norm}")

    inv_type = "专票" if "增值税专用发票" in compact_txt else "普票"
    if "代收转付境内机票费" in compact_txt:
        warnings.append("代理代收转付机票普票（不征税），如财务需抵扣进项建议附数电航空行程单")

    return {
        "file": fname,
        "kind": "invoice",
        "invoice_type": inv_type,
        "invoice_no": inv_no_m.group(1) if inv_no_m else None,
        "issue_date": date_m.group(1) if date_m else None,
        "amount": str(amt) if amt is not None else None,
        "detected_tax_ids": detected_tax_ids,
        "buyer_name_ok": buyer_name_ok,
        "buyer_tax_ok": buyer_tax_ok,
        "warnings": warnings,
    }


def extract_pdfs(
    folder: str,
    expected_company: str = "",
    expected_tax_id: str = "",
) -> int:
    if not os.path.isdir(folder):
        print(json.dumps({"ok": False, "error": f"目录不存在: {folder}"}, ensure_ascii=False, indent=2))
        return 1

    pdfs = sorted(
        os.path.join(folder, name)
        for name in os.listdir(folder)
        if name.lower().endswith(".pdf") and not name.startswith(".")
    )
    if not pdfs:
        print(json.dumps({"ok": False, "error": f"目录中未找到 PDF: {folder}"}, ensure_ascii=False, indent=2))
        return 1

    results: list[dict[str, object]] = []
    invoice_sum = Decimal("0.00")
    invoice_count = 0
    itinerary_count = 0

    for path in pdfs:
        fname = os.path.basename(path)
        try:
            proc = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True)
        except FileNotFoundError:
            print(
                json.dumps(
                    {"ok": False, "error": "未找到 pdftotext 命令，请先安装 poppler 或改用视觉方式读取 PDF"},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 1

        txt = proc.stdout or ""
        item = parse_pdf_text(
            fname=fname,
            txt=txt,
            expected_company=expected_company,
            expected_tax_id=expected_tax_id,
        )
        if item["kind"] == "itinerary":
            itinerary_count += 1
        else:
            invoice_count += 1
            if item["amount"] is not None:
                invoice_sum += d(item["amount"])
        results.append(item)

    summary = {
        "ok": True,
        "folder": folder,
        "total_pdfs": len(pdfs),
        "invoice_count": invoice_count,
        "itinerary_count": itinerary_count,
        "invoice_sum": str(invoice_sum),
        "checks_configured": {
            "company": bool(normalize_company(expected_company)),
            "tax_id": bool(expected_tax_id.strip()),
        },
        "items": results,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def compute_reimbursement(spec: dict) -> dict:
    """基于 Decimal 精确核算差旅报销单数据。"""
    go_transport = d(spec["go"]["transport_amount"])
    back_transport = d(spec["back"]["transport_amount"])
    transport_total = go_transport + back_transport

    days = Decimal(str(spec["allowance"]["days"]))
    std = Decimal(str(spec["allowance"].get("standard", 60)))
    allowance_total = (days * std).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    hotel = d(spec.get("hotel", 0))
    city_items = [d(x) for x in spec.get("city_transport_items", [])]
    city_total = sum(city_items, Decimal("0.00"))

    # 默认按西玛 210-114 常见 2 行布局：全部市内交通合并在第 1 行
    merge_city_row1 = spec.get("merge_city_in_row1", True)
    if merge_city_row1:
        r1_city = city_total
        r2_city = Decimal("0.00")
    else:
        r1_city = d(spec.get("row1_city", 0))
        r2_city = d(spec.get("row2_city", 0))
        if r1_city + r2_city != city_total:
            raise ValueError("row1_city + row2_city 与 city_transport_items 汇总不一致")

    r1_sub = go_transport + allowance_total + hotel + r1_city
    r2_sub = back_transport + r2_city
    grand_total = transport_total + allowance_total + hotel + city_total
    if r1_sub + r2_sub != grand_total:
        raise ValueError("行小计之和与总计不一致")

    advance = d(spec.get("advance", 0))
    diff = grand_total - advance
    if diff > 0:
        refund_label = f"补 {diff}"
    elif diff < 0:
        refund_label = f"退 {abs(diff)}"
    else:
        refund_label = "0"

    cn_upper, cn_cells = to_cn_upper(grand_total)

    r1_docs = int(spec["go"].get("doc_count", 0))
    r2_docs = int(spec["back"].get("doc_count", 0))
    total_docs = r1_docs + r2_docs
    itinerary_docs = int(spec.get("itinerary_count", 0))

    return {
        "ok": True,
        "meta": spec.get("meta", {}),
        "row1": {
            "transport": str(go_transport),
            "days": str(days),
            "allowance_std": str(std),
            "allowance_amount": str(allowance_total),
            "hotel": str(hotel),
            "city_transport": str(r1_city),
            "subtotal": str(r1_sub),
            "doc_count": r1_docs,
        },
        "row2": {
            "transport": str(back_transport),
            "city_transport": str(r2_city) if r2_city else "—",
            "subtotal": str(r2_sub),
            "doc_count": r2_docs,
        },
        "totals": {
            "transport": str(transport_total),
            "days": str(days),
            "allowance": str(allowance_total),
            "hotel": str(hotel),
            "city_transport": str(city_total),
            "grand_total": str(grand_total),
            "cn_upper": cn_upper,
            "cn_cells": cn_cells,
            "doc_count_invoices": total_docs,
            "doc_count_with_itineraries": total_docs + itinerary_docs,
            "advance": str(advance),
            "refund_or_pay": refund_label,
        },
    }


def render_html(spec: dict, result: dict) -> str:
    """渲染西玛 210-114 差旅费用报销单离线对照 HTML。"""
    meta = spec.get("meta", {})
    go = spec["go"]
    back = spec["back"]
    row1 = result["row1"]
    row2 = result["row2"]
    totals = result["totals"]
    cn_cells = totals["cn_cells"]

    def e(val: object) -> str:
        return html.escape(str(val))

    total_docs = totals["doc_count_invoices"]
    with_itineraries = totals["doc_count_with_itineraries"]
    itinerary_docs = with_itineraries - total_docs
    doc_total_str = f"{total_docs}" + (f" (含行程单{with_itineraries})" if itinerary_docs else "")

    hotel_val = d(totals["hotel"])
    r1_city_val = d(row1["city_transport"])
    city_total_val = d(totals["city_transport"])

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0;
    background: var(--background, #ffffff);
    color: var(--foreground, #0f172a);
    font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", var(--font-sans, sans-serif);
  }}
  .sheet {{
    width: 100%; background: #f8fbf8; border: 2px solid #2f7d64;
    border-radius: var(--radius, 8px); padding: 16px; overflow-x: auto; color: #1f5c49;
  }}
  .title {{
    text-align: center; font-size: 20px; font-weight: 700; letter-spacing: 6px;
    border-bottom: 2px double #2f7d64; padding-bottom: 6px; margin: 0 auto 10px; max-width: 280px;
  }}
  .meta {{
    display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 18px;
    font-size: 13px; margin-bottom: 10px;
  }}
  .ink {{ color: #1d4ed8; font-weight: 700; }}
  .hint {{ color: #b45309; font-weight: 700; font-size: 12px; }}
  table {{ width: 100%; min-width: 820px; border-collapse: collapse; font-size: 12.5px; background: #fff; }}
  th, td {{ border: 1px solid #4c9a80; padding: 6px 4px; text-align: center; vertical-align: middle; }}
  th {{ background: #ebf6f2; color: #1f5c49; font-weight: 600; }}
  .total-row td {{ background: #f1f8f5; font-weight: 700; }}
  .big-amt {{
    margin-top: 8px; padding: 8px 12px; border: 1px solid #4c9a80; background: #fff;
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; font-size: 13.5px;
  }}
  .digit-box {{
    display: inline-block; min-width: 24px; text-align: center;
    border-bottom: 1.5px solid #1d4ed8; margin: 0 2px; color: #1d4ed8; font-weight: 700;
  }}
</style>
</head>
<body>
  <div class="sheet">
    <div class="title">差旅费用报销单</div>
    <div class="meta">
      <div>部门：<span class="ink">{e(meta.get('department', ''))}</span></div>
      <div>出差人：<span class="ink">{e(meta.get('person', ''))}</span></div>
      <div>日期：<span class="ink">{e(meta.get('date', ''))}</span></div>
      <div>出差事由：<span class="ink">{e(meta.get('reason', ''))}</span></div>
      <div>项目名称：<span class="ink">{e(meta.get('project', ''))}</span></div>
    </div>
    <table>
      <thead>
        <tr>
          <th colspan="4">出发</th>
          <th colspan="4">到达</th>
          <th rowspan="2">人数</th>
          <th colspan="2">交通</th>
          <th rowspan="2">天数</th>
          <th colspan="2">出差补助</th>
          <th colspan="2">其他费用金额</th>
          <th rowspan="2">小计</th>
          <th rowspan="2">单据张数</th>
        </tr>
        <tr>
          <th>月</th><th>日</th><th>时</th><th>地点</th>
          <th>月</th><th>日</th><th>时</th><th>地点</th>
          <th>工具</th><th>金额</th>
          <th>标准</th><th>金额</th>
          <th>住宿</th><th>市内交通</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td class="ink">{e(go['dep_month'])}</td><td class="ink">{e(go['dep_day'])}</td><td class="ink">{e(go['dep_hour'])}</td><td class="ink">{e(go['dep_place'])}</td>
          <td class="ink">{e(go['arr_month'])}</td><td class="ink">{e(go['arr_day'])}</td><td class="ink">{e(go['arr_hour'])}</td><td class="ink">{e(go['arr_place'])}</td>
          <td class="ink">{e(go.get('people', 1))}</td>
          <td class="ink">{e(go['tool'])}</td><td class="ink">{e(row1['transport'])}</td>
          <td class="ink">{e(row1['days'])}</td>
          <td class="ink">{e(row1['allowance_std'])}</td><td class="ink">{e(row1['allowance_amount'])}</td>
          <td class="ink">{e(row1['hotel']) if hotel_val else '—'}</td><td class="ink">{e(row1['city_transport']) if r1_city_val else '—'}</td>
          <td class="ink">{e(row1['subtotal'])}</td><td class="ink">{e(row1['doc_count'])}</td>
        </tr>
        <tr>
          <td class="ink">{e(back['dep_month'])}</td><td class="ink">{e(back['dep_day'])}</td><td class="{'hint' if '填' in str(back['dep_hour']) else 'ink'}">{e(back['dep_hour'])}</td><td class="ink">{e(back['dep_place'])}</td>
          <td class="ink">{e(back['arr_month'])}</td><td class="ink">{e(back['arr_day'])}</td><td class="ink">{e(back['arr_hour'])}</td><td class="ink">{e(back['arr_place'])}</td>
          <td class="ink">{e(back.get('people', 1))}</td>
          <td class="ink">{e(back['tool'])}</td><td class="ink">{e(row2['transport'])}</td>
          <td>—</td><td>—</td><td>—</td>
          <td>—</td><td class="ink">{e(row2['city_transport'])}</td>
          <td class="ink">{e(row2['subtotal'])}</td><td class="ink">{e(row2['doc_count'])}</td>
        </tr>
        <tr class="total-row">
          <td colspan="9">合　　计</td>
          <td>—</td><td class="ink">{e(totals['transport'])}</td>
          <td class="ink">{e(totals['days'])}</td>
          <td>—</td><td class="ink">{e(totals['allowance'])}</td>
          <td class="ink">{e(totals['hotel']) if hotel_val else '—'}</td><td class="ink">{e(totals['city_transport']) if city_total_val else '—'}</td>
          <td class="ink">{e(totals['grand_total'])}</td><td class="ink">{e(doc_total_str)}</td>
        </tr>
      </tbody>
    </table>
    <div class="big-amt">
      <div>
        金额合计（大写）：
        <span class="digit-box">{e(cn_cells['万'])}</span>万
        <span class="digit-box">{e(cn_cells['仟'])}</span>仟
        <span class="digit-box">{e(cn_cells['佰'])}</span>佰
        <span class="digit-box">{e(cn_cells['拾'])}</span>拾
        <span class="digit-box">{e(cn_cells['元'])}</span>元
        <span class="digit-box">{e(cn_cells['角'])}</span>角
        <span class="digit-box">{e(cn_cells['分'])}</span>分
      </div>
      <div>￥ <span class="ink" style="font-size:16px;">{e(totals['grand_total'])}</span></div>
      <div>预借金额：<span class="ink">{e(totals['advance'])}</span> ｜ 退/补金额：<span class="ink">{e(totals['refund_or_pay'])}</span></div>
    </div>
  </div>
</body>
</html>
"""


def compute_and_render(spec_path: str, html_out: str | None = None) -> int:
    with open(spec_path, encoding="utf-8") as fh:
        spec = json.load(fh)

    result = compute_reimbursement(spec)

    if html_out:
        page = render_html(spec, result)
        os.makedirs(os.path.dirname(os.path.abspath(html_out)), exist_ok=True)
        with open(html_out, "w", encoding="utf-8") as fh:
            fh.write(page)
        result["html_out"] = html_out

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="差旅费用报销核票与核算脚本")
    ap.add_argument("--extract-dir", help="批量提取并校验目录下的 PDF 发票与行程单")
    ap.add_argument(
        "--company",
        default=os.environ.get(ENV_COMPANY, ""),
        help=f"期望的购买方公司名称（可选；亦可通过环境变量 {ENV_COMPANY} 配置）",
    )
    ap.add_argument(
        "--tax-id",
        default=os.environ.get(ENV_TAX_ID, ""),
        help=f"期望的购买方 18 位税号（可选；亦可通过环境变量 {ENV_TAX_ID} 配置）",
    )
    ap.add_argument("--spec", help="报销核算输入 JSON 路径")
    ap.add_argument("--html-out", help="可选：输出西玛 210-114 内联对照 HTML 路径")
    args = ap.parse_args(argv)

    if args.extract_dir:
        return extract_pdfs(args.extract_dir, args.company, args.tax_id)
    if args.spec:
        return compute_and_render(args.spec, args.html_out)
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())

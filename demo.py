from copy import deepcopy
import hashlib
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import uuid
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from bank_portal import (
    clear_api_requests,
    consume_api_request,
    get_latest_api_request,
    open_bank_consent_dialog,
    owner_api_signature,
    render_bank_portal_view,
    submit_api_request,
)
from remit_language import tr, tr_df
from synthetic_data import COST_BENCHMARK_AMOUNTS, PRIVACY_AUDIT_PROBES, SYNTHETIC_ORDERS

D = Decimal
BANKS = ("海湾银行", "明港银行", "远洋银行")
HOURS = ("23:00",) + tuple(f"{h:02}:00" for h in range(8))
# 教学用官方参考值；模拟银行在同一时点加上各自的报价差额。
REFERENCE = tuple(map(D, ("92.10", "92.72", "92.56", "92.42", "92.17",
                          "92.67", "92.78", "92.29", "92.90")))
NORMAL = "正常"
# 演示备注：全部资料均为虚构。按所选收款路径核对登记号码、户名和银行；
# 付款人地址与模拟客户档案比对。回执取自匹配账户的模拟银行脚本。
RECIPIENTS = (
    dict(name="ZHANGSAN", style="pinyin", document="中国大陆居民身份证", sample_id="110101199001010015",
         bank="中大银行", account="1000000001", phone="90000001"),
    dict(name="CHENDAIWEN", style="pinyin", document="香港居民身份证", sample_id="A123456(3)",
         bank="香港银行", account="2000000002", phone="90000002"),
    dict(name="Kevin James", style="english", document="护照", sample_id="P00000001",
         bank="香港银行", account="2000000003", phone="90000003"),
)
RECEIVING_FEES = {"中大银行": D("0"), "香港银行": D("5")}
PROFILES = dict(zip(("张三", "陈大文", "Kevin James"), RECIPIENTS))
PAYER_ADDRESSES = {
    "张三": "Flat B2, 8F, Cedar Court, No.18 Maple Lane, Mong Kok, Kowloon, Hong Kong",
    "陈大文": "Flat A1, 6F, Chinese Hill, No.77 Dai Hok Lane, Sha Tin, New Territories, Hong Kong",
    "Kevin James": "Flat C3, 12F, Willow House, No.32 Laurel Road, Wan Chai, Hong Kong Island, Hong Kong",
}
# 付款账户与收款人独立；比价和更换收款人不会改变资金来源。
ACCOUNTS = {
    "张三": (D("18000"), D("12000"), D("24000")),
    "陈大文": (D("32000"), D("15000"), D("20000")),
    "Kevin James": (D("45000"), D("25000"), D("35000")),
}
# 教学地址模板：先检查英文和标点，再核对固定地区段。
WORDS = r"[A-Za-z]+(?: [A-Za-z]+)*"
ADDRESS_PATTERN = re.compile(
    rf"Flat [A-Za-z0-9]+, [0-9]+F, {WORDS}, No\.[0-9]+ {WORDS}, {WORDS}, {WORDS}, {WORDS}"
)


def address_error(value):
    if not ADDRESS_PATTERN.fullmatch(value):
        return "请检查地址格式：使用英文、半角逗号和一个空格，门牌写作 No.77。"
    district = value.rsplit(", ", 3)[1:]
    if not any(district == addr.rsplit(", ", 3)[1:] for addr in PAYER_ADDRESSES.values()):
        return "无效地址：请核对地区、区域与 Hong Kong 的组合。"
    return None

DB = Path(os.getenv("REMITGUIDE_DB", str(Path.home() / ".remitguide" / "demo.sqlite3")))


def money(value):
    return D(str(value)).quantize(D(".01"), rounding=ROUND_HALF_UP)


def quote(bank, hour, budget, currency, receiving_bank=""): 
    bank = {"海湾银行 A": BANKS[0], "明港银行 B": BANKS[1], "远洋银行 C": BANKS[2]}.get(bank, bank)
    i = BANKS.index(bank)
    amount = money(budget)
    fee = (D("10"), money(max(D("2"), amount * D(".0015"))), D("18"))[i]
    receiving_fee = RECEIVING_FEES[receiving_bank] if receiving_bank else D("0")
    fee += receiving_fee
    cost = REFERENCE[hour] + (D(".20"), D(".08"), D(".40"))[i]
    rate = D("100") / cost if currency == "HKD" else D("1")
    principal = max(D("0"), amount - fee)
    net = money(principal * 100 / cost) if currency == "HKD" else money(principal)
    key = f"{bank}|{hour}|{amount}|{currency}|{rate}|{fee}"
    return dict(receiving_bank=receiving_bank, receiving_fee=str(money(receiving_fee)), bank=bank, hour=hour, total=str(amount), fee=str(money(fee)),
                cost_per_100=str(cost) if currency == "HKD" else None, rate=str(rate), net=str(net), currency=currency,
                ref=hashlib.sha256(key.encode()).hexdigest()[:10].upper())


def rate_label(q):
    if q["currency"] == "CNY":
        return "1 CNY / CNY"
    cost = D(q["cost_per_100"]) if q.get("cost_per_100") else D("100") / D(q["rate"])
    return f"{cost:.2f} CNY / 100 HKD"


def quote_changed(viewed, current):
    return viewed["ref"] != current["ref"]


def check(data, q, issue):
    if not data["name"].strip():
        return "待修正", "请填写收款人姓名。"
    mobile = data["method"] == "香港手机号"
    pattern = r"[0-9]{8}" if mobile else r"[0-9]{8,16}"
    if not re.fullmatch(pattern, data["number"]):
        return "待修正", "本模拟路线要求半角数字，手机号为 8 位，账号为 8 至 16 位。"
    if D(q["total"]) <= D(q["fee"]):
        return "待修正", "付款总额须大于手续费。"
    if issue == "超过累计额度":
        return "受限", "已超出演示账户的可用汇款额度。"
    if issue == "手机号未登记" and mobile:
        return "待修正", "此号码未取得可用收款登记。请核对或改用银行账户。"
    if issue == "收款币种不支持" and q["currency"] == "HKD":
        return "受限", "该收款账户仅支持人民币。请更换币种。"
    results = {
        "证件过期": ("待补资料", "请通过付款银行更新本人身份证件。"),
        "地址待核验": ("银行复核中", "请通过付款银行核对本人留档资料。"),
        "收款资料无法核实": ("待修正", "收款资料未能核实，请与收款人确认。"),
        "账户受限": ("受限", "该账户暂无法办理，请联系付款银行。"),
        "授权失效": ("待授权", "请通过付款银行重新授权。"),
        "用途资料待补充": ("待补资料", "请向付款银行补充用途资料。"),
        "银行风险复核": ("银行复核中", "银行正在复核，请等待通知。"),
        "登记查询超时": ("待核实", "暂时无法取得核验结果，请稍后重新查询。"),
    }
    return results.get(issue, ("已通过", "自动预检已通过。"))


def verify_recipient(data, q):
    decision = check(data, q, NORMAL)
    if decision[0] != "已通过":
        return decision, None
    mobile = data["method"] == "香港手机号"
    key = "phone" if mobile else "account"
    recipient = next((r for r in RECIPIENTS if r[key] == data["number"]), None)
    if mobile and recipient is None:
        return check(data, q, "手机号未登记"), None
    if recipient and recipient["name"] == "CHENDAIWEN" and data.get("bank") == "中大银行":
        return ("待修正", "未能查到收款账户"), None
    if recipient is None:
        return check(data, q, "收款资料无法核实"), None
    if recipient != PROFILES[data["holder"]]:
        return ("待修正", "收款账户与付款人登记身份不一致，请使用本人的收款资料。"), None
    name = data["name"]
    if recipient["style"] == "pinyin":
        if not re.fullmatch("[A-Z]+", name):
            return ("待修正", "请使用英文拼音：需要全部大写并无空格。"), None
        matches = name == recipient["name"]
    else:
        matches = " ".join(name.split()).casefold() == recipient["name"].casefold()
    if not matches:
        hint = "需要全部大写并无空格。" if recipient["style"] == "pinyin" else "请核对英文姓名拼写。"
        return ("待修正", "收款人英文姓名与登记资料不匹配。" + hint), None
    if data["document"] != recipient["document"]:
        return ("待修正", "证件类型与该收款人的演示档案不匹配。"), None
    patterns = {"中国大陆居民身份证": r"[0-9]{17}[0-9X]", "香港居民身份证": r"[A-Z]{1,2}[0-9]{6}\([0-9A]\)", "护照": r"[A-Z][A-Z0-9]{8}"}
    number = data["sample_id"].strip().upper()
    if not re.fullmatch(patterns[data["document"]], number):
        return ("待修正", "请检查证件号码格式，参照使用手册中的虚构示例。"), None
    if number != recipient["sample_id"]:
        return ("待修正", "证件号码与收款人的演示档案不匹配。"), None
    error = address_error(data["address"])
    if error:
        return ("待修正", error), None
    if data["address"] != PAYER_ADDRESSES[data["holder"]]:
        return check(data, q, "地址待核验"), None
    return decision, recipient


def event(order, time, state, message):
    order["state"] = state
    order["events"].append([time, state, message])


def reserve(q, decision, outcome, enhanced=True, submit_time="07:00"):
    order = dict(id=uuid.uuid4().hex[:12].upper(), quote=q.copy(), outcome=outcome,
                 decision=decision, enhanced=enhanced, events=[], sent=0, debit="0.00",
                 refund="0.00", used_rate=None, open_success=False, step=0)
    state, msg = decision
    if enhanced:
        event(order, HOURS[q["hour"]], "已预约" if state == "已通过" else state, msg)
    else:
        event(order, submit_time, "直接提交", "已发起汇款申请。")
    return order


def remittance_precheck(data, quote_record):
    decision, _ = verify_recipient(data, quote_record)
    return {"quote_id": quote_record["ref"], "status": decision[0], "guidance": decision[1]}


def confirm_preorder(owner, payer, quote_record, check_result, parent=None):
    if check_result["quote_id"] != quote_record["ref"]:
        raise ValueError("Pre-check and quote references differ")
    decision = (check_result["status"], check_result["guidance"])
    if decision[0] in ("受限", "待修正"):
        return {"order_id": None, "error": decision[1]}
    order = reserve(quote_record, decision, "延迟回执")
    order.update(payer=payer, parent=parent)
    if quote_record["hour"] == 8:
        advance(order, 1)
    error = save(owner, order)
    return {"order_id": None if error else order["id"], "error": error}


def refund_settlement(order):
    if order["state"] != "退款在途":
        raise ValueError("Refund requires a pending bank return")
    fee = D(order["quote"]["fee"])
    return {"order_id": order["id"], "currency": "CNY",
            "amount": str(money(D(order["debit"]) - fee)), "retained_fee": str(fee)}


def _fmt_hhmm(total_mins: int) -> str:
    m = total_mins % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def advance(o, step):
    """幂等的银行时钟。
    增强版 (enhanced=True): 1=07:00提交, 2=07:05回执, 3=11:00退汇结算。
    传统银行 (enhanced=False): 1=07:00扣款发出(确认中), 2=07:05回执(已到账/已拒绝), 3=07:10退回回执(已退汇)。
    """
    q = o["quote"]
    is_enhanced = o.get("enhanced", True)

    if step >= 1 and o["step"] < 1 and o["state"] in ("已预约", "直接提交"):
        if o["outcome"] == "余额变动":
            event(o, "07:00", "未提交", "执行前余额不足，未扣款。")
        elif not is_enhanced:
            o["sent"] = 1
            o["debit"] = q["total"]
            o["used_rate"] = q["rate"]
            submit_ts = o["events"][0][0] if o["events"] else "07:00"
            event(o, submit_ts, "已提交", "已发送至清算网络。")
            event(o, submit_ts, "确认中", "付款行已扣款，尚待收款行回执。")
        else:
            o["sent"] = 1
            event(o, "07:00", "已提交", "已发送至模拟银行。")
            if o["decision"][0] != "已通过" or o["outcome"] == "银行拒绝":
                event(o, "07:00", "已拒绝", "银行拒绝本次交易，未扣款。")
            else:
                o["debit"] = q["total"]
                o["used_rate"] = q["rate"]
                if o["outcome"] == "即时到账":
                    o["open_success"] = True
                    event(o, "07:00", "已到账", "收款行已确认入账。")
                else:
                    event(o, "07:00", "确认中", "付款行已扣款，尚待收款行回执。")

    if step >= 2 and o["step"] < 2 and o["state"] == "确认中":
        if not is_enhanced:
            rej_ts = o.get("reject_time", "07:05")
            if o["decision"][0] != "已通过" or o["outcome"] in ("银行拒绝", "退汇·仅手续费"):
                reason = o.get("return_reason", "收款行核验未通过，拒绝入账，款项待退回。")
                event(o, rej_ts, "已拒绝", reason)
            else:
                o["open_success"] = o["outcome"] == "即时到账"
                event(o, rej_ts, "已到账", "收款行已确认入账。")
        else:
            if o["outcome"] == "延迟回执":
                event(o, "07:05", "已到账", "原交易收到收款行入账回执。")
            else:
                event(o, "07:05", "退款在途", o.get("return_reason", "收款行退回，等待退款入账。"))

    if step >= 3 and o["step"] < 3:
        if not is_enhanced and o["state"] == "已拒绝" and D(o["debit"]) > D("0"):
            ret_ts = o.get("return_time", "07:10")
            fee = D(q["fee"])
            o["refund"] = str(money(max(D("0"), D(o["debit"]) - fee)))
            event(o, ret_ts, "已退汇", "收到退回回执，款项已退回付款账户，原手续费不退。")
        elif is_enhanced and o["state"] == "退款在途":
            o["refund"] = refund_settlement(o)["amount"]
            event(o, "11:00", "已退汇", "退款已入付款账户，原手续费不退。")

    o["step"] = max(o["step"], step)
    return o


def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS orders(owner TEXT, id TEXT, body TEXT, PRIMARY KEY(owner,id))")
    return conn


def capacity(holder, records):
    balance, single, daily = ACCOUNTS[holder]
    used = D("0")
    for o in records:
        if o.get("payer", "张三") != holder:
            continue
        held = D(o["quote"]["total"]) if o["state"] == "已预约" else D("0")
        spent = held + D(o["debit"])
        balance += D(o["refund"]) - spent
        used += spent
    return max(D("0"), balance), single, max(D("0"), daily - used)


def limits_message(amount, available):
    labels = ("可用余额不足", "超过单笔转账额度", "超过当日剩余转账额度")
    return "；".join(f"{label}（可用 {money(limit)} CNY）"
                    for label, limit in zip(labels, available) if amount > limit)


def _missing_account_body():
    st.error(tr("未能查到收款账户"))
    st.write(tr("陈大文在中大银行没有登记账户，请选择香港银行。"))
    if st.button(tr("返回选择收款行")):
        st.rerun()


@st.dialog("Receiving account check")
def _missing_account_en():
    _missing_account_body()


@st.dialog("收款账户核验")
def _missing_account_zh():
    _missing_account_body()


def missing_account_dialog():
    if st.session_state.get("english", False):
        _missing_account_en()
    else:
        _missing_account_zh()


def _limit_dialog_body(message):
    st.error(tr(message))
    st.write(tr("请降低付款金额，或返回表单选择其他付款账户。"))
    if st.button(tr("返回修改")):
        st.rerun()


@st.dialog("Funding account check failed")
def _limit_dialog_en(message):
    _limit_dialog_body(message)


@st.dialog("付款账户核验未通过")
def _limit_dialog_zh(message):
    _limit_dialog_body(message)


def limit_dialog(message):
    if st.session_state.get("english", False):
        _limit_dialog_en(message)
    else:
        _limit_dialog_zh(message)


def save(owner, order):
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if order.get("payer") and order["decision"][0] == "已通过":
            records = (json.loads(row[0]) for row in con.execute("SELECT body FROM orders WHERE owner=?", (owner,)))
            error = limits_message(D(order["quote"]["total"]), capacity(order["payer"], records))
            if error:
                return error
        con.execute("INSERT OR IGNORE INTO orders VALUES(?,?,?)",
                    (owner, order["id"], json.dumps(order, ensure_ascii=False)))


def orders(owner, step=None, only=None, std_minutes=None):
    with connect() as con:
        if step is not None or std_minutes is not None:
            con.execute("BEGIN IMMEDIATE")
        rows = con.execute("SELECT body FROM orders WHERE owner=? ORDER BY rowid DESC", (owner,))
        result = [json.loads(row[0]) for row in rows]
        for order in result:
            if (step is not None or std_minutes is not None) and (only is None or only == order["id"]):
                if order["state"] == "已预约" and order["step"] == 0:
                    order["outcome"] = "延迟回执"
                    order.pop("return_reason", None)
                if not order.get("enhanced", True) and std_minutes is not None:
                    base_min = order.get("base_min", 420)
                    if std_minutes >= 1380 or std_minutes < 420:
                        target_step = 0
                    elif std_minutes < base_min + 5:
                        target_step = 1
                    elif std_minutes < base_min + 10:
                        target_step = 2
                    else:
                        target_step = 3
                else:
                    target_step = step if step is not None else 0
                if target_step:
                    advance(order, target_step)
                con.execute("UPDATE orders SET body=? WHERE owner=? AND id=?",
                            (json.dumps(order, ensure_ascii=False), owner, order["id"]))
        return result


def suspend_credit(owner, ident):
    """在银行回执到达前，将暂停入账通知关联到这一笔已提交订单。"""
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT body FROM orders WHERE owner=? AND id=?", (owner, ident)).fetchone()
        if row:
            order = json.loads(row[0])
            if order["state"] == "确认中" and order["step"] == 1:
                order["outcome"] = "退汇·仅手续费"
                order["return_reason"] = "收款行通知：提交后账户暂停入账，原路退回。"
                con.execute("UPDATE orders SET body=? WHERE owner=? AND id=?",
                            (json.dumps(order, ensure_ascii=False), owner, ident))


def local_format_check(data, q):
    """纯前端本地语法与格式检查（不访问模拟银行 Open API 客户档案与额度账本）。"""
    if not data["name"].strip():
        return ("待修正", "请填写收款人姓名。")
    mobile = data["method"] == "香港手机号"
    pattern = r"[0-9]{8}" if mobile else r"[0-9]{8,16}"
    if not re.fullmatch(pattern, data["number"]):
        return ("待修正", "本模拟路线要求半角数字，手机号为 8 位，账号为 8 至 16 位。")
    if D(q["total"]) <= D(q["fee"]):
        return ("待修正", "付款总额须大于手续费。")
    if data.get("holder") in ("张三", "陈大文") and not re.fullmatch("[A-Z]+", data["name"]):
        return ("待修正", "请使用英文拼音：需要全部大写并无空格。")
    patterns = {
        "中国大陆居民身份证": r"[0-9]{17}[0-9X]",
        "香港居民身份证": r"[A-Z]{1,2}[0-9]{6}\([0-9A]\)",
        "护照": r"[A-Z][A-Z0-9]{8}",
    }
    doc_type = data.get("document", "")
    if doc_type in patterns and not re.fullmatch(patterns[doc_type], data.get("sample_id", "").strip().upper()):
        return ("待修正", "请检查证件号码格式，参照使用手册中的虚构示例。")
    addr_err = address_error(data.get("address", ""))
    if addr_err:
        return ("待修正", addr_err)
    return ("已通过", "本地语法校验通过。")


def _full_bank_evaluation(data, q, issue):
    """直接调用 demo.py 核心核验链（额度上限 + 跨行档案核验 + 服务限制规则）。"""
    holder = data.get("holder", "张三")
    single_cap = ACCOUNTS[holder][1]
    if D(q["total"]) > single_cap:
        return ("受限", f"超过单笔转账额度（可用 {money(single_cap)} CNY）")
    ver_decision, _ = verify_recipient(data, q)
    if ver_decision[0] != "已通过":
        return ver_decision
    issue_decision = check(data, q, issue)
    if issue_decision[0] != "已通过":
        return issue_decision
    return ("已通过", "自动预检已通过。")


def _best_bank_quote(hour, budget, currency, receiving_bank):
    offers = [quote(b, hour, budget, currency, receiving_bank) for b in BANKS]
    return max(offers, key=lambda item: D(item["net"]))


@st.cache_data(show_spinner=False)
def run_comparative_study():
    """基于 synthetic_data.py 的 200 笔合成样本，运行对照组、仅格式检查组与实验组对比实验。"""
    rows = []
    group_defs = (
        ("对照组（传统银行）", "baseline"),
        ("仅格式检查组", "client_only"),
        ("实验组（RemitGuide）", "remitguide"),
    )

    for case in SYNTHETIC_ORDERS:
        for group_label, mode in group_defs:
            raw_data = deepcopy(case["raw_data"])
            budget = case["budget_cny"]
            currency = case["currency"]
            issue = case["issue"]
            outcome = case["outcome"]
            corrected = False
            reconfirmed = False

            if mode == "baseline":
                exec_hour = 8  # 07:00 开窗直接按默认银行提交
                q = quote(case["default_bank"], exec_hour, budget, currency, raw_data["bank"])
                initial_stage = "未启用"
                final_decision = _full_bank_evaluation(raw_data, q, issue)
                order = reserve(q, final_decision, outcome, enhanced=False)
            elif mode == "client_only":
                exec_hour = 8
                q = quote(case["default_bank"], exec_hour, budget, currency, raw_data["bank"])
                local_dec = local_format_check(raw_data, q)
                initial_stage = local_dec[0]
                use_data = raw_data
                if local_dec[0] != "已通过" and case["error_layer"] == "本地格式层" and case["fixable"]:
                    use_data = deepcopy(case["fixed_data"])
                    q = quote(case["default_bank"], exec_hour, budget, currency, use_data["bank"])
                    corrected = True
                final_decision = _full_bank_evaluation(use_data, q, issue)
                order = reserve(q, final_decision, outcome, enhanced=False)
                if corrected:
                    order["events"].insert(0, ["06:55", "本地已纠错", "客户根据前端语法提示修正格式错误。"])
            else:
                exec_hour = case["booking_hour"]
                use_data = raw_data
                # 若客户原本选了高收费收款行且在中大银行也有本人账户（张三 / Kevin James），支持零入账费优选
                opt_recv = use_data["bank"]
                if (
                    case["error_layer"] == "无"
                    and use_data["holder"] in ("张三", "Kevin James")
                ):
                    opt_recv = "中大银行"
                    use_data = deepcopy(use_data)
                    use_data["bank"] = opt_recv
                q = _best_bank_quote(exec_hour, budget, currency, opt_recv)
                pre_dec = _full_bank_evaluation(use_data, q, issue)
                initial_stage = pre_dec[0]

                if pre_dec[0] != "已通过" and case["fixable"]:
                    use_data = deepcopy(case["fixed_data"])
                    budget = case["fixed_budget_cny"]
                    currency = case["fixed_currency"]
                    if issue == "收款币种不支持" and currency == "CNY":
                        issue = NORMAL
                    q = _best_bank_quote(exec_hour, budget, currency, use_data["bank"])
                    pre_dec = _full_bank_evaluation(use_data, q, issue)
                    corrected = pre_dec[0] == "已通过"

                final_decision = pre_dec
                order = reserve(q, final_decision, outcome, enhanced=True)
                if case["viewed_hour"] != case["booking_hour"]:
                    old_q = quote(q["bank"], case["viewed_hour"], budget, currency, use_data["bank"])
                    if quote_changed(old_q, q):
                        reconfirmed = True
                        order["events"].insert(
                            0,
                            [HOURS[exec_hour], "重新确认", f"跨整点旧报价已过期（原实收 {old_q['net']}），已确认新报价 {q['net']}。"],
                        )
                if corrected:
                    order["events"].insert(0, [HOURS[exec_hour], "预检已纠错", "客户按夜间预检指引修正资料并通过复检。"])

            # 推进幂等时钟（重复调用 step=1 验证防重扣）
            for s in (1, 1, 2, 3):
                advance(order, s)

            # 隐私脱敏断言：订单落盘 JSON 不含原始证件号、8位以上账号/手机号、详细门牌地址
            serialized = json.dumps(order, ensure_ascii=False)
            raw_num = str(raw_data.get("number", ""))
            raw_doc = str(raw_data.get("sample_id", ""))
            pii_clean = (
                (len(raw_num) < 8 or raw_num not in serialized)
                and (len(raw_doc) < 6 or raw_doc not in serialized)
                and all(bldg not in serialized for bldg in ("Cedar Court", "Chinese Hill", "Willow House"))
            )

            settled = order["state"] == "已到账"
            avoidable_clearing_fail = (
                order["sent"] == 1
                and order["state"] in ("已拒绝", "已退汇")
                and case["error_layer"] in ("本地格式层", "跨行OpenAPI层")
            )
            pre_blocked = order["sent"] == 0 and order["state"] in ("受限", "待修正", "银行复核中")
            net_hkd = float(order["quote"]["net"]) if settled and order["quote"]["currency"] == "HKD" else 0.0
            fee_lost = float(order["quote"]["fee"]) if order["state"] == "已退汇" else 0.0

            rows.append({
                "样本编号": case["case_id"],
                "场景类别": case["category"],
                "子场景": case["subtype"],
                "场景说明": case["description"],
                "付款人": case["payer"],
                "错误层级": case["error_layer"],
                "实验组别": group_label,
                "模式代码": mode,
                "报价银行": order["quote"]["bank"],
                "收款方式": raw_data["method"],
                "付款总额CNY": float(order["quote"]["total"]),
                "总手续费CNY": float(order["quote"]["fee"]),
                "收款币种": order["quote"]["currency"],
                "预计实收": float(order["quote"]["net"]),
                "初始预检状态": initial_stage,
                "夜间纠错挽回": corrected,
                "报价过期重确认": reconfirmed,
                "提交清算次数": int(order["sent"]),
                "前置安全拦截": pre_blocked,
                "可避免清算拒付": avoidable_clearing_fail,
                "最终状态": order["state"],
                "07:05有效到账": settled,
                "实收港元HKD": net_hkd,
                "退汇损耗手续费CNY": fee_lost,
                "隐私零泄露通过": pii_clean,
                "报价编号": order["quote"]["ref"],
                "订单号": order["id"],
                "事件轨迹": " → ".join(f"{t} {st_name}" for t, st_name, _ in order["events"]),
            })
    return rows


@st.cache_data(show_spinner=False)
def run_cost_transparency_study(hour_idx: int = 3):
    """计算 7 档汇款金额 × 3 家报价银行 × 各收款行（银行账户与 FPS 均按收款行收费）的综合成本率与实收差异。"""
    ref_cost = D(REFERENCE[hour_idx])  # 官方无加点基准（CNY / 100 HKD）
    records = []
    routes = (
        ("银行账户 · 中大银行 (0收款费)", "银行账户", "中大银行"),
        ("香港手机号 FPS · 中大银行 (0收款费)", "香港手机号", "中大银行"),
        ("银行账户 · 香港银行 (+5 CNY收款费)", "银行账户", "香港银行"),
        ("香港手机号 FPS · 香港银行 (+5 CNY收款费)", "香港手机号", "香港银行"),
    )
    for amt in COST_BENCHMARK_AMOUNTS:
        mid_hkd = D(amt) * D("100") / ref_cost
        for bank_name in BANKS:
            for route_label, _, recv_bank in routes:
                q = quote(bank_name, hour_idx, amt, "HKD", recv_bank)
                net_hkd = D(q["net"])
                implicit_loss_hkd = max(D("0"), mid_hkd - net_hkd)
                all_in_bps = float((implicit_loss_hkd / mid_hkd) * D("10000"))
                fee_tag = "0收款费" if recv_bank == "中大银行" else "+5收款费"
                records.append({
                    "汇款总额CNY": int(amt),
                    "报价银行": bank_name,
                    "收款路径": route_label,
                    "组合方案": f"{bank_name} · {recv_bank} ({fee_tag})",
                    "总手续费CNY": float(q["fee"]),
                    "执行牌价(CNY/100HKD)": float(q["cost_per_100"]),
                    "预计实收HKD": float(net_hkd),
                    "无损中间价理论HKD": float(money(mid_hkd)),
                    "全链路综合成本率(bps)": round(all_in_bps, 1),
                })

    # 计算 23:00–07:00 夜间各时点未锁价情况下的实收港元波动区间 vs 锁价后波动区间
    volatility_rows = []
    for amt in (1000, 5000, 15000):
        for bank_name in BANKS:
            nets = [float(quote(bank_name, h, amt, "HKD", "中大银行")["net"]) for h in range(len(HOURS))]
            spread_range = round(max(nets) - min(nets), 2)
            volatility_rows.append({
                "汇款金额CNY": f"{amt:,} CNY",
                "报价银行": bank_name,
                "未锁价隔夜到账波动区间(HKD)": spread_range,
                "预约锁价后波动区间(HKD)": 0.0,
                "夜间最高实收(HKD)": max(nets),
                "夜间最低实收(HKD)": min(nets),
            })
    return records, volatility_rows


@st.cache_data(show_spinner=False)
def run_privacy_audit_study():
    """执行反枚举攻击探针与 Open API 最小数据暴露合规验证。"""
    from synthetic_data import _make_base_input

    audit_rows = []
    for probe in PRIVACY_AUDIT_PROBES:
        data = _make_base_input(probe["holder"])
        data.update(probe["override"])
        q = quote(BANKS[0], 2, 5000, "HKD", data["bank"])
        api_resp = remittance_precheck(data, q)
        order = reserve(q, (api_resp["status"], api_resp["guidance"]), "即时到账", enhanced=True)
        resp_dump = json.dumps(api_resp, ensure_ascii=False)
        order_dump = json.dumps(order, ensure_ascii=False)
        leaked = [s for s in probe["sensitive_secrets"] if s in resp_dump or s in order_dump]
        audit_rows.append({
            "探针编号": probe["probe_id"],
            "审计场景": probe["attack_vector"],
            "Open API 返回状态": api_resp["status"],
            "脱敏提示信息": api_resp["guidance"],
            "合规防御机制": probe["expected_safe_behavior"],
            "敏感字段泄露数": len(leaked),
            "审计结果": "通过 (0泄露)" if not leaked else "异常",
        })
    return audit_rows


def inputs():
    return dict(name="演示客户", method="银行账户", number="1234567890")


def experiments():
    return run_comparative_study()


def _map_tr(opts):
    snap = {x: tr(x) for x in opts}
    return snap.get


_SITUATION_MAP = {
    "合规夜间预约（多行比价锁价）": "资料填写全部正确",
    "合规同币种预约（CNY）": "资料填写全部正确（人民币同币种）",
    "全角数字输入错误": "收款号码输成了全角数字",
    "拼音大小写或空格格式不符": "英文拼音未全部大写或带有空格",
    "证件号码格式不符": "证件号码少输位数或漏写括号",
    "手机号带区号或位数不符": "香港手机号多填了 +852 区号或不足 8 位",
    "英文地址误用中文全角逗号": "英文地址里误打了中文逗号",
    "登记地址香港区域拼写无效": "英文地址里的香港区域名拼写错误",
    "误选未开立账户的香港收款行": "选错了收款银行（陈大文在中大银行未开户）",
    "8位手机号未登记FPS跨境收款": "填写的 8 位手机号未开通转数快收款",
    "账号末位笔误（位数合法但查无档案）": "收款账号最后一位数字输错",
    "证件号码数值与银行留档不符": "证件号码填错一位数字，与银行留档不符",
    "证件类型与开户留档不一致": "证件类型选错（与开户留档不一致）",
    "非同名他人账户拦截": "填了别人的收款账号（违反本人同名规定）",
    "收款账户仅支持人民币入账": "该收款账户不支持港币，仅收人民币",
    "超出单笔汇款限额": "填写金额超过了单笔汇款上限",
    "超出日累计额度或账户状态受限": "超过当日累计上限或账户状态受限",
    "跨整点旧报价过期重确认并锁价": "看报价跨了整点导致旧汇率过期",
    "留档地址差异触发隐私保护复核": "填写的门牌室号与银行留档地址不一致",
    "07:00确认中至07:05异步回执到账": "资料正确，收款行在 07:05 返回入账回执",
    "开窗提交后收款行暂停入账退汇": "资料正确，但 07:00 提交后收款账户暂停入账",
    "07:00执行刻实时风控拦截": "资料正确，但 07:00 执行时触发银行风控拒绝",
}


def _control_reason_text(case_meta, b_row):
    if b_row["07:05有效到账"]:
        return "成功到账：07:00 扣款提交，07:05 收款行确认入账"
    if case_meta["category"] == "退汇":
        return "失败退回：07:00 提交后收款行暂停入账，07:10 退回（扣手续费）"
    if case_meta["category"] == "银行拒绝":
        return "失败退回：07:00 提交后触发银行风控，07:05 拒绝，07:10 退回（扣手续费）"
    return "失败退回：07:00 未检查直接扣款发出，07:05 核验失败被拒，07:10 退回（白扣手续费）"


def _fmt_reason_text(case_meta, c_row):
    if c_row["夜间纠错挽回"]:
        return "改对后成功：网页检查发现格式错，改对后于 07:00 提交，07:05 到账"
    if c_row["07:05有效到账"]:
        return "成功到账：网页格式检查通过，07:00 扣款提交，07:05 到账"
    if case_meta["category"] == "退汇":
        return "失败退回：07:00 提交后收款行暂停入账，07:10 退回（扣手续费）"
    if case_meta["category"] == "银行拒绝":
        return "失败退回：07:00 提交后触发银行风控，07:05 拒绝，07:10 退回（扣手续费）"
    return "失败退回：文字格式合法但无银行接口查验，07:00 照常扣款发出，07:05 被拒退回（白扣手续费）"


def _exp_reason_text(case_meta, r_row):
    if r_row["夜间纠错挽回"]:
        if case_meta["error_layer"] == "本地格式层":
            return "改对后成功：夜间网页提示格式错，改对后预约锁价，07:05 到账"
        return "改对后成功：夜间银行接口预检发现不符，按提示改好后锁价，07:05 到账"
    if r_row["07:05有效到账"]:
        if r_row["报价过期重确认"]:
            return "重确认后成功：夜间提示旧报价过期，确认新报价并锁价，07:05 到账"
        return "成功到账：夜间比价选最优银行并锁价，07:00 自动提交，07:05 到账"
    if r_row["前置安全拦截"]:
        if r_row["最终状态"] == "银行复核中":
            return "提前拦住（银行复核）：夜间发现地址与留档不符，转人工复核，07:00 不提交、不扣手续费"
        return "提前拦住（不合规/超限）：夜间银行接口查出受限，拦在提交前，不扣手续费"
    if r_row["最终状态"] == "已退汇":
        return "开窗后退汇：夜间预检通过，07:00 提交后收款行暂停入账，11:00 退回本金（扣手续费）"
    return "开窗后拒付：夜间预检通过，但 07:00 执行时银行风控拒绝（未扣款）"


def _animate_group_batches(status_title, done_title, step_pause):
    batches = (
        ("处理第 1–50 笔订单", 25, 50),
        ("处理第 51–100 笔订单", 50, 100),
        ("处理第 101–150 笔订单", 75, 150),
        ("处理第 151–200 笔订单", 100, 200),
    )
    with st.status(tr(status_title), expanded=True) as status_box:
        prog = st.progress(5)
        for batch_label, pct, cnt in batches:
            st.write(f"{tr(batch_label)} · {tr('已完成')} {cnt} / 200")
            prog.progress(pct)
            if step_pause:
                time.sleep(step_pause)
        status_box.update(label=tr(done_title), state="complete", expanded=False)


def render_experiments_dashboard():
    """渲染对照组、仅格式检查组与实验组分步独立运行与逐笔原因对照页面。"""
    eng_flag = int(bool(st.session_state.get("english", False)))
    st.header(tr("对比实验"))
    st.markdown(
        f'<div class="route route-exp">'
        f'<div class="grp-row">'
        f'<strong class="grp-chip">{tr("对照组（传统银行）")}</strong>'
        f'<span class="grp-sep">→</span>'
        f'<strong class="grp-chip">{tr("仅格式检查组")}</strong>'
        f'<span class="grp-sep">→</span>'
        f'<strong class="grp-chip">{tr("实验组（RemitGuide）")}</strong>'
        f'</div>'
        f'<small>{tr("200 笔测试样本 · 三组独立运行对比")}</small></div>',
        unsafe_allow_html=True,
    )

    case_by_id = {c["case_id"]: c for c in SYNTHETIC_ORDERS}
    syn_preview = pd.DataFrame([
        {
            "编号": c["case_id"],
            "场景类别": c["category"],
            "汇款人与金额": f"{c['payer']} · {int(c['budget_cny']):,} CNY",
            "收款方式": c["raw_data"]["method"],
            "收款行": c["raw_data"]["bank"],
            "初始问题": _SITUATION_MAP.get(c["subtype"], c["subtype"]),
        }
        for c in SYNTHETIC_ORDERS
    ])

    ctrl_done = bool(st.session_state.get("ctrl_executed", False))
    fmt_done = bool(st.session_state.get("fmt_executed", False))
    rg_done = bool(st.session_state.get("rg_executed", False))
    step_pause = 0.0 if os.getenv("REMITGUIDE_NO_AUTOSPAWN") == "1" else 0.30

    all_rows = run_comparative_study()
    df_all = pd.DataFrame(all_rows)
    df_ctrl = df_all[df_all["模式代码"] == "baseline"].reset_index(drop=True)
    df_fmt = df_all[df_all["模式代码"] == "client_only"].reset_index(drop=True)
    df_rg = df_all[df_all["模式代码"] == "remitguide"].reset_index(drop=True)
    df_priv = pd.DataFrame(run_privacy_audit_study())

    col_ctrl_box, col_fmt_box, col_rg_box = st.columns(3)

    with col_ctrl_box.container(border=True):
        st.subheader(tr("对照组"))
        st.caption(tr("传统银行 · 无夜间预检"))
        run_ctrl = st.button(
            tr("重新运行对照组" if ctrl_done else "运行对照组 (200 笔)"),
            key="btn_run_ctrl",
            type="secondary" if ctrl_done else "primary",
            width="stretch",
        )
        if run_ctrl:
            _animate_group_batches("正在运行对照组...", "对照组运行完成", step_pause)
            st.session_state["ctrl_executed"] = True
            ctrl_done = True

        if ctrl_done:
            ctrl_ok = int(df_ctrl["07:05有效到账"].sum())
            ctrl_fail = len(df_ctrl) - ctrl_ok
            ctrl_fee_lost = float(df_ctrl["退汇损耗手续费CNY"].sum())
            st.metric(tr("07:05 成功到账"), f"{ctrl_ok} / 200 ({ctrl_ok / 2.0:.1f}%)")
            st.metric(tr("07:05 被拒并退回"), f"{ctrl_fail} / 200")
            st.metric(tr("提交银行笔数"), f"{int(df_ctrl['提交清算次数'].sum())} / 200")
            st.metric(tr("退回白扣手续费"), f"{ctrl_fee_lost:,.2f} CNY")
        else:
            st.caption(tr("尚未运行对照组，点击上方按钮开始执行。"))

    with col_fmt_box.container(border=True):
        st.subheader(tr("仅格式检查组"))
        st.caption(tr("仅网页检查 · 无银行接口"))
        run_fmt = st.button(
            tr("重新运行格式检查组" if fmt_done else "运行格式检查组 (200 笔)"),
            key="btn_run_fmt",
            type="secondary" if fmt_done else "primary",
            width="stretch",
        )
        if run_fmt:
            _animate_group_batches("正在运行格式检查组...", "格式检查组运行完成", step_pause)
            st.session_state["fmt_executed"] = True
            fmt_done = True

        if fmt_done:
            fmt_ok = int(df_fmt["07:05有效到账"].sum())
            fmt_fixed = int(df_fmt["夜间纠错挽回"].sum())
            fmt_fee_lost = float(df_fmt["退汇损耗手续费CNY"].sum())
            st.metric(tr("07:05 成功到账"), f"{fmt_ok} / 200 ({fmt_ok / 2.0:.1f}%)")
            st.metric(tr("网页提示改对"), f"{fmt_fixed} / 200")
            st.metric(tr("提交银行笔数"), f"{int(df_fmt['提交清算次数'].sum())} / 200")
            st.metric(tr("退回白扣手续费"), f"{fmt_fee_lost:,.2f} CNY")
        else:
            st.caption(tr("尚未运行格式检查组，点击上方按钮开始执行。"))

    with col_rg_box.container(border=True):
        st.subheader(tr("实验组"))
        st.caption(tr("RemitGuide · 银行接口预检"))
        run_rg = st.button(
            tr("重新运行实验组" if rg_done else "运行实验组 (200 笔)"),
            key="btn_run_rg",
            type="secondary" if rg_done else "primary",
            width="stretch",
        )
        if run_rg:
            _animate_group_batches("正在运行实验组...", "实验组运行完成", step_pause)
            st.session_state["rg_executed"] = True
            rg_done = True

        if rg_done:
            rg_ok = int(df_rg["07:05有效到账"].sum())
            rg_fixed = int(df_rg["夜间纠错挽回"].sum())
            rg_blocked = int(df_rg["前置安全拦截"].sum())
            st.metric(tr("07:05 成功到账"), f"{rg_ok} / 200 ({rg_ok / 2.0:.1f}%)")
            st.metric(tr("夜间改对笔数"), f"{rg_fixed} / 200")
            st.metric(tr("提交银行笔数"), f"{int(df_rg['提交清算次数'].sum())} / 200")
            st.metric(tr("夜间拦住免扣费"), f"{rg_blocked} / 200")
        else:
            st.caption(tr("尚未运行实验组，点击上方按钮开始执行。"))

    any_done = ctrl_done or fmt_done or rg_done
    all_done = ctrl_done and fmt_done and rg_done

    if any_done:
        rst_col, _ = st.columns([1.2, 3.8])
        if rst_col.button(tr("清空重置实验"), key="btn_reset_exp", width="stretch"):
            st.session_state["ctrl_executed"] = False
            st.session_state["fmt_executed"] = False
            st.session_state["rg_executed"] = False
            st.rerun()

    if not any_done:
        st.info(tr("请点击上方按钮分别运行三组测试，查看运行过程与每笔订单的具体结果。"))
        st.subheader(tr("样本列表 (200 笔)"))
        st.dataframe(tr_df(syn_preview), width="stretch", hide_index=True)
        return

    paired_records = []
    for idx in range(len(SYNTHETIC_ORDERS)):
        b_row = df_ctrl.iloc[idx]
        f_row = df_fmt.iloc[idx]
        r_row = df_rg.iloc[idx]
        c_meta = case_by_id[b_row["样本编号"]]
        sit_txt = _SITUATION_MAP.get(c_meta["subtype"], c_meta["subtype"])
        c_reason = _control_reason_text(c_meta, b_row)
        f_reason = _fmt_reason_text(c_meta, f_row)
        e_reason = _exp_reason_text(c_meta, r_row)
        if not b_row["07:05有效到账"] and f_row["07:05有效到账"] and r_row["07:05有效到账"]:
            bkt = "格式检查已改对 (32)"
        elif not f_row["07:05有效到账"] and r_row["07:05有效到账"]:
            bkt = "仅实验组改对成功 (36)"
        elif r_row["前置安全拦截"]:
            bkt = "仅实验组提前拦住免扣费 (26)"
        elif b_row["07:05有效到账"] and r_row["07:05有效到账"]:
            bkt = "三组均到账 (96)"
        else:
            bkt = "开窗后风控或退汇 (10)"
        paired_records.append({
            "编号": b_row["样本编号"],
            "场景类别": b_row["场景类别"],
            "汇款人与金额": f"{b_row['付款人']} · {int(b_row['付款总额CNY']):,} CNY",
            "初始问题": sit_txt,
            "对照组状态": b_row["最终状态"],
            "对照组原因": c_reason,
            "格式检查组状态": f_row["最终状态"],
            "格式检查组原因": f_reason,
            "实验组状态": r_row["最终状态"],
            "实验组原因": e_reason,
            "_bucket": bkt,
        })
    df_paired = pd.DataFrame(paired_records)

    if not all_done:
        st.info(tr("请继续运行其余组别，全部完成后展示三组对比图表与逐笔对照表。"))
        part_cols = ["编号", "场景类别", "汇款人与金额", "初始问题"]
        if ctrl_done:
            part_cols += ["对照组状态", "对照组原因"]
        if fmt_done:
            part_cols += ["格式检查组状态", "格式检查组原因"]
        if rg_done:
            part_cols += ["实验组状态", "实验组原因"]
        st.dataframe(tr_df(df_paired[part_cols]), width="stretch", hide_index=True)
        return

    dl_c, dl_f, dl_r, dl_p = st.columns(4)
    export_cols = [
        "样本编号", "场景类别", "子场景", "付款人", "报价银行", "收款方式",
        "付款总额CNY", "总手续费CNY", "收款币种", "预计实收", "提交清算次数", "最终状态", "事件轨迹",
    ]
    dl_c.download_button(
        tr("导出对照组 CSV"),
        data=tr_df(df_ctrl[export_cols].rename(columns={"付款人": "付款账户"})).to_csv(index=False).encode("utf-8-sig"),
        file_name="control_group_200.csv",
        mime="text/csv",
        width="stretch",
    )
    dl_f.download_button(
        tr("导出格式检查组 CSV"),
        data=tr_df(df_fmt[export_cols].rename(columns={"付款人": "付款账户"})).to_csv(index=False).encode("utf-8-sig"),
        file_name="format_check_group_200.csv",
        mime="text/csv",
        width="stretch",
    )
    dl_r.download_button(
        tr("导出实验组 CSV"),
        data=tr_df(df_rg[export_cols].rename(columns={"付款人": "付款账户"})).to_csv(index=False).encode("utf-8-sig"),
        file_name="experimental_group_200.csv",
        mime="text/csv",
        width="stretch",
    )
    dl_p.download_button(
        tr("导出三组逐笔对照 CSV"),
        data=tr_df(df_paired.drop(columns=["_bucket"])).to_csv(index=False).encode("utf-8-sig"),
        file_name="three_group_comparison_200.csv",
        mime="text/csv",
        width="stretch",
    )

    st.divider()
    tab_detail, tab_chart, tab_cost = st.tabs([
        tr("逐笔明细"),
        tr("统计图表"),
        tr("费率与隐私"),
    ])

    with tab_detail:
        filter_opts = (
            "全部 (200)",
            "格式检查已改对 (32)",
            "仅实验组改对成功 (36)",
            "仅实验组提前拦住免扣费 (26)",
            "三组均到账 (96)",
            "开窗后风控或退汇 (10)",
        )
        picked_filter = st.radio(
            tr("结果筛选"),
            filter_opts,
            horizontal=True,
            format_func=_map_tr(filter_opts),
            key=f"pair_filter_{eng_flag}",
        )
        shown_df = df_paired if picked_filter == "全部 (200)" else df_paired[df_paired["_bucket"] == picked_filter]
        st.dataframe(tr_df(shown_df.drop(columns=["_bucket"])), width="stretch", hide_index=True)

        st.divider()
        st.subheader(tr("单笔对照"))
        avail_ids = list(shown_df["编号"])
        id_label_map = {
            row["编号"]: f"{row['编号']} | [{tr(row['场景类别'])}] {tr(row['初始问题'])} ({tr(row['汇款人与金额'])})"
            for _, row in shown_df.iterrows()
        }
        default_idx = avail_ids.index("SYN-109") if "SYN-109" in avail_ids else 0
        sel_id = st.selectbox(
            tr("选择订单"),
            avail_ids,
            index=default_idx,
            format_func=id_label_map.get,
            key=f"pair_case_sel_{eng_flag}_{picked_filter}",
        )
        b_one = df_ctrl[df_ctrl["样本编号"] == sel_id].iloc[0]
        f_one = df_fmt[df_fmt["样本编号"] == sel_id].iloc[0]
        r_one = df_rg[df_rg["样本编号"] == sel_id].iloc[0]
        p_one = df_paired[df_paired["编号"] == sel_id].iloc[0]

        d_c1, d_c2, d_c3 = st.columns(3)
        with d_c1.container(border=True):
            st.markdown(f"**{tr('对照组（传统银行）')} · `{sel_id}`**")
            st.write(f"**{tr('对照组原因')}**：{tr(p_one['对照组原因'])}")
            st.caption(
                f"{tr('付款银行')}：{tr(b_one['报价银行'])} ｜ {tr('总扣款')}：{b_one['付款总额CNY']:.2f} CNY ｜ "
                f"{tr('手续费')}：{b_one['总手续费CNY']:.2f} CNY ｜ {tr('预计实收')}：{b_one['预计实收']:.2f} {b_one['收款币种']}"
            )
            st.caption(f"{tr('处理时间线')}：{tr(b_one['事件轨迹'])}")
        with d_c2.container(border=True):
            st.markdown(f"**{tr('仅格式检查组')} · `{sel_id}`**")
            st.write(f"**{tr('格式检查组原因')}**：{tr(p_one['格式检查组原因'])}")
            st.caption(
                f"{tr('付款银行')}：{tr(f_one['报价银行'])} ｜ {tr('总扣款')}：{f_one['付款总额CNY']:.2f} CNY ｜ "
                f"{tr('手续费')}：{f_one['总手续费CNY']:.2f} CNY ｜ {tr('预计实收')}：{f_one['预计实收']:.2f} {f_one['收款币种']}"
            )
            st.caption(f"{tr('处理时间线')}：{tr(f_one['事件轨迹'])}")
        with d_c3.container(border=True):
            st.markdown(f"**{tr('实验组（RemitGuide）')} · `{sel_id}`**")
            st.write(f"**{tr('实验组原因')}**：{tr(p_one['实验组原因'])}")
            st.caption(
                f"{tr('付款银行')}：{tr(r_one['报价银行'])} ｜ {tr('总扣款')}：{r_one['付款总额CNY']:.2f} CNY ｜ "
                f"{tr('手续费')}：{r_one['总手续费CNY']:.2f} CNY ｜ {tr('预计实收')}：{r_one['预计实收']:.2f} {r_one['收款币种']}"
            )
            st.caption(f"{tr('处理时间线')}：{tr(r_one['事件轨迹'])}")

    with tab_chart:
        g_ctrl_name = tr("对照组（传统银行）")
        g_fmt_name = tr("仅格式检查组")
        g_rg_name = tr("实验组（RemitGuide）")
        three_groups = [g_ctrl_name, g_fmt_name, g_rg_name]

        col_grp = tr("实验组别")
        col_met = tr("评估指标")
        col_pct = tr("比例 (%)")

        with st.container(border=True):
            st.markdown(f"**{tr('核心指标对比 (%)')}**")
            rate_df = pd.DataFrame([
                {col_grp: g_ctrl_name, col_met: tr("07:05 成功到账率 (%)"), col_pct: round(100.0 * float(df_ctrl["07:05有效到账"].mean()), 1)},
                {col_grp: g_fmt_name, col_met: tr("07:05 成功到账率 (%)"), col_pct: round(100.0 * float(df_fmt["07:05有效到账"].mean()), 1)},
                {col_grp: g_rg_name, col_met: tr("07:05 成功到账率 (%)"), col_pct: round(100.0 * float(df_rg["07:05有效到账"].mean()), 1)},
                {col_grp: g_ctrl_name, col_met: tr("盲交被拒率 (%)"), col_pct: round(100.0 * float(df_ctrl["可避免清算拒付"].mean()), 1)},
                {col_grp: g_fmt_name, col_met: tr("盲交被拒率 (%)"), col_pct: round(100.0 * float(df_fmt["可避免清算拒付"].mean()), 1)},
                {col_grp: g_rg_name, col_met: tr("盲交被拒率 (%)"), col_pct: round(100.0 * float(df_rg["可避免清算拒付"].mean()), 1)},
            ])
            rate_df["_label"] = rate_df[col_pct].map(lambda v: f"{v:.1f}%")
            base_bar = alt.Chart(rate_df).encode(
                x=alt.X(f"{col_met}:N", title=None, axis=alt.Axis(labelAngle=0, labelLimit=360, labelPadding=8)),
                xOffset=alt.XOffset(f"{col_grp}:N", sort=three_groups),
                y=alt.Y(f"{col_pct}:Q", title=col_pct, scale=alt.Scale(domain=[0, 108])),
            )
            bars = base_bar.mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                color=alt.Color(
                    f"{col_grp}:N",
                    sort=three_groups,
                    scale=alt.Scale(domain=three_groups, range=["#94a3b8", "#d97706", "#116757"]),
                    legend=alt.Legend(orient="top", direction="horizontal", labelLimit=340, title=None),
                ),
                tooltip=[f"{col_grp}:N", f"{col_met}:N", alt.Tooltip(f"{col_pct}:Q", format=".1f")],
            )
            labels = base_bar.mark_text(dy=-10, fontSize=12, fontWeight="bold", color="#1e293b").encode(
                text="_label:N"
            )
            bar_three = (bars + labels).properties(
                height=265,
                padding={"left": 14, "right": 28, "top": 12, "bottom": 10},
            )
            st.altair_chart(bar_three, width="stretch")

        with st.container(border=True):
            st.markdown(f"**{tr('订单结果分布 (200 笔)')}**")

            def _outcome_tag(row):
                if row["最终状态"] == "已到账":
                    return tr("1. 成功到账")
                if row["前置安全拦截"]:
                    return tr("2. 夜间拦住免扣费")
                if row["可避免清算拒付"]:
                    return tr("3. 盲交被拒扣费")
                return tr("4. 开窗风控/退汇")

            col_bkt = tr("订单去向")
            col_cnt = tr("订单笔数")
            df_three_sub = pd.concat([
                df_ctrl.assign(_g=g_ctrl_name),
                df_fmt.assign(_g=g_fmt_name),
                df_rg.assign(_g=g_rg_name),
            ], ignore_index=True)
            dist_df = pd.DataFrame({
                col_grp: df_three_sub["_g"],
                col_bkt: df_three_sub.apply(_outcome_tag, axis=1),
            }).groupby([col_grp, col_bkt], as_index=False).size().rename(columns={"size": col_cnt})
            bkt_order = [
                tr("1. 成功到账"),
                tr("2. 夜间拦住免扣费"),
                tr("3. 盲交被拒扣费"),
                tr("4. 开窗风控/退汇"),
            ]
            stacked_three = (
                alt.Chart(dist_df)
                .mark_bar(cornerRadius=3, height=34)
                .encode(
                    y=alt.Y(f"{col_grp}:N", sort=three_groups, title=None, axis=alt.Axis(labelLimit=260, labelPadding=8)),
                    x=alt.X(f"{col_cnt}:Q", title=tr("订单笔数"), scale=alt.Scale(domain=[0, 200])),
                    color=alt.Color(
                        f"{col_bkt}:N",
                        sort=bkt_order,
                        scale=alt.Scale(domain=bkt_order, range=["#16a34a", "#0284c7", "#dc2626", "#64748b"]),
                        legend=alt.Legend(orient="top", direction="horizontal", columns=4, labelLimit=260, title=None),
                    ),
                    tooltip=[f"{col_grp}:N", f"{col_bkt}:N", f"{col_cnt}:Q"],
                )
                .properties(
                    height=235,
                    padding={"left": 14, "right": 28, "top": 12, "bottom": 10},
                )
            )
            st.altair_chart(stacked_three, width="stretch")

        st.subheader(tr("场景汇总"))
        cat_order = ["成功支付", "收款资料", "服务限制", "报价更新", "隐私异常", "待确认", "退汇", "银行拒绝"]
        scen_rows = []
        for cat in cat_order:
            sb = df_ctrl[df_ctrl["场景类别"] == cat]
            sf = df_fmt[df_fmt["场景类别"] == cat]
            sr = df_rg[df_rg["场景类别"] == cat]
            scen_rows.append({
                "场景类别": cat,
                "总笔数": len(sr),
                "对照组到账": int(sb["07:05有效到账"].sum()),
                "格式检查组到账": int(sf["07:05有效到账"].sum()),
                "实验组到账": int(sr["07:05有效到账"].sum()),
                "实验组夜间改对": int(sr["夜间纠错挽回"].sum()),
                "实验组提前拦住": int(sr["前置安全拦截"].sum()),
            })
        st.dataframe(tr_df(pd.DataFrame(scen_rows)), width="stretch", hide_index=True)

    with tab_cost:
        sel_hour_label = st.selectbox(
            tr("报价时点"),
            HOURS[:-1],
            index=3,
            key="exp_cost_hour",
        )
        h_idx = HOURS.index(sel_hour_label)
        c_rows_dyn, v_rows_dyn = run_cost_transparency_study(hour_idx=h_idx)
        df_c_dyn = pd.DataFrame(c_rows_dyn)

        with st.container(border=True):
            st.markdown(f"**{sel_hour_label} · {tr('总成本率对比 (bps)')}**")
            st.caption("100 bps = 1%")
            focus_combos = [
                "明港银行 · 中大银行 (0收款费)",
                "明港银行 · 香港银行 (+5收款费)",
                "海湾银行 · 中大银行 (0收款费)",
                "远洋银行 · 香港银行 (+5收款费)",
            ]
            df_line_raw = (
                df_c_dyn[df_c_dyn["组合方案"].isin(focus_combos)]
                .drop_duplicates(subset=["汇款总额CNY", "组合方案"])
                .copy()
            )
            c_amt = tr("汇款总额 (CNY)")
            c_bps = tr("综合成本率 (bps)")
            c_cmb = tr("组合方案")
            df_line_plot = pd.DataFrame({
                c_amt: df_line_raw["汇款总额CNY"],
                c_bps: df_line_raw["全链路综合成本率(bps)"],
                c_cmb: df_line_raw["组合方案"].map(tr),
            })
            line_cost = (
                alt.Chart(df_line_plot)
                .mark_line(point=True, strokeWidth=2.5)
                .encode(
                    x=alt.X(f"{c_amt}:O", title=c_amt, axis=alt.Axis(labelAngle=0, labelPadding=6)),
                    y=alt.Y(f"{c_bps}:Q", title=c_bps),
                    color=alt.Color(
                        f"{c_cmb}:N",
                        legend=alt.Legend(orient="top", direction="horizontal", columns=2, labelLimit=380, title=None),
                    ),
                    tooltip=[f"{c_amt}:Q", f"{c_cmb}:N", f"{c_bps}:Q"],
                )
                .properties(
                    height=275,
                    padding={"left": 14, "right": 28, "top": 12, "bottom": 10},
                )
            )
            st.altair_chart(line_cost, width="stretch")

        with st.container(border=True):
            st.markdown(f"**{tr('锁价前后隔夜波动 (HKD)')}**")
            c_tier = tr("档位与银行")
            c_mode = tr("模式")
            c_rng = tr("预计到账极差 (HKD)")
            m_unlock = tr("未锁价隔夜波动区间")
            m_lock = tr("锁价后波动区间")
            vol_long = pd.DataFrame([
                {c_tier: f"{tr(r['报价银行'])} ({r['汇款金额CNY']})", c_mode: m_unlock, c_rng: r["未锁价隔夜到账波动区间(HKD)"]}
                for r in v_rows_dyn
            ] + [
                {c_tier: f"{tr(r['报价银行'])} ({r['汇款金额CNY']})", c_mode: m_lock, c_rng: r["预约锁价后波动区间(HKD)"]}
                for r in v_rows_dyn
            ])
            vol_chart = (
                alt.Chart(vol_long)
                .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                .encode(
                    y=alt.Y(f"{c_tier}:N", title=None, axis=alt.Axis(labelLimit=260, labelPadding=8)),
                    yOffset=alt.YOffset(f"{c_mode}:N", sort=[m_unlock, m_lock]),
                    x=alt.X(f"{c_rng}:Q", title=c_rng),
                    color=alt.Color(
                        f"{c_mode}:N",
                        sort=[m_unlock, m_lock],
                        scale=alt.Scale(domain=[m_unlock, m_lock], range=["#d97706", "#116757"]),
                        legend=alt.Legend(orient="top", direction="horizontal", labelLimit=360, title=None),
                    ),
                    tooltip=[f"{c_tier}:N", f"{c_mode}:N", f"{c_rng}:Q"],
                )
                .properties(
                    height=330,
                    padding={"left": 14, "right": 28, "top": 12, "bottom": 10},
                )
            )
            st.altair_chart(vol_chart, width="stretch")

        st.subheader(tr("5,000 CNY 比价明细"))
        st.dataframe(
            tr_df(
                df_c_dyn[df_c_dyn["汇款总额CNY"] == 5000]
                .sort_values("预计实收HKD", ascending=False)
                .rename(columns={"全链路综合成本率(bps)": "综合成本率(bps)"})
            ),
            width="stretch",
            hide_index=True,
        )
        st.divider()
        st.subheader(tr("隐私检查"))
        st.dataframe(
            tr_df(
                df_priv.rename(
                    columns={"探针编号": "检查编号", "审计场景": "检查场景", "合规防御机制": "保护方式"}
                )
            ),
            width="stretch",
            hide_index=True,
        )


def _fx_dialog_body(o):
    q = o["quote"]
    opening = quote(q["bank"], 8, q["total"], q["currency"], q.get("receiving_bank", ""))
    delta = money(D(q["net"]) - D(opening["net"]))
    st.metric(tr("锁价相对开窗的到账差额") + " · " + q["currency"], f"{abs(delta):,.2f}")


@st.dialog("Rate lock comparison")
def _fx_dialog_en(o):
    _fx_dialog_body(o)


@st.dialog("锁价比较")
def _fx_dialog_zh(o):
    _fx_dialog_body(o)


def fx_dialog(o):
    if st.session_state.get("english", False):
        _fx_dialog_en(o)
    else:
        _fx_dialog_zh(o)


def show_receipt(o):
    q = o["quote"]
    is_enhanced = o.get("enhanced", True)
    st.subheader(tr(o["state"]))
    st.caption(tr(f"交易参考编号 {o['id']} · {q['bank']} · 报价 {q['ref']}"))
    st.caption(tr("付款账户：" + o.get("payer", "张三")))
    if q.get("receiving_bank"):
        if is_enhanced:
            st.caption(tr(f"收款行：{q['receiving_bank']} · 收款手续费 {q['receiving_fee']} CNY（已计入总手续费）"))
        else:
            st.caption(tr(f"收款行：{q['receiving_bank']}"))
    if o.get("parent"):
        st.caption(tr("关联原交易 " + o["parent"]))
    cols = st.columns(3)
    cols[0].metric(tr("确认扣款 · CNY"), o["debit"])
    cols[1].metric(tr("确认退回 · CNY"), o["refund"])
    credited = q["net"] if o["state"] == "已到账" else "0.00" if o["state"] in ("已退汇", "退款在途", "已拒绝", "未提交") else "待确认"
    cols[2].metric(tr(f"收款人实际到账 · {q['currency']}"), tr(credited))
    if is_enhanced:
        st.write(tr(f"预约报价 {rate_label(q)}　｜　实际执行汇率 {rate_label(q) if o['used_rate'] else '待执行'}　｜　提交次数 {o['sent']}"))
    else:
        st.write(tr(f"执行汇率 {rate_label(q) if o['used_rate'] else rate_label(q)}　｜　提交次数 {o['sent']}"))
    if o["state"] == "已退汇":
        if D(o["refund"]) == D(o["debit"]) - D(q["fee"]):
            st.info(tr(f"原扣款 {o['debit']} − 原手续费 {q['fee']} = 实退 {o['refund']} CNY。"))
        else:
            st.caption(tr("历史回执 · 按原交易规则结算"))
    if is_enhanced and o["state"] == "已到账":
        if st.button(tr("查看锁价比较"), key="fx_" + o["id"]):
            st.session_state.fx_opened = True
            fx_dialog(o)
    if is_enhanced and o["sent"]:
        at_open = quote(q["bank"], 8, q["total"], q["currency"])
        st.caption(tr(f"07:00 市场参考汇率 {rate_label(at_open)} · 订单确认汇率 {rate_label(q)}"))
    for stamp, state, msg in o["events"]:
        st.write(tr(f"**{stamp}　{state}**　{msg}"))


def _claim_dialog() -> bool:
    if st.session_state.get("_dialog_used", False):
        return False
    st.session_state["_dialog_used"] = True
    return True


def _ensure_bank_portal_process():
    """本地启动 demo.py 时，若 8502 端口未运行模拟银行前端，则自动在后台拉起 bank_portal.py。"""
    if st.session_state.get("_portal_checked") or os.getenv("REMITGUIDE_NO_AUTOSPAWN") == "1":
        return
    st.session_state["_portal_checked"] = True
    port = int(os.getenv("REMITGUIDE_BANK_PORT", "8502"))
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.15):
            return
    except OSError:
        pass
    portal_script = Path(__file__).with_name("bank_portal.py")
    if portal_script.exists():
        try:
            subprocess.Popen(
                [
                    sys.executable, "-m", "streamlit", "run", str(portal_script),
                    "--server.address", "127.0.0.1",
                    "--server.port", str(port),
                    "--server.headless", "true",
                    "--browser.gatherUsageStats", "false",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass


def _bank_portal_url(owner: str) -> str:
    port = int(os.getenv("REMITGUIDE_BANK_PORT", "8502"))
    lang = "en" if st.session_state.get("english", False) else "zh"
    cs_name = os.getenv("CODESPACE_NAME", "").strip()
    cs_domain = os.getenv("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "app.github.dev").strip()
    if cs_name:
        return f"https://{cs_name}-{port}.{cs_domain}/?demo={owner}&lang={lang}"
    return f"http://localhost:{port}/?demo={owner}&lang={lang}"


@st.fragment(run_every=1.5)
def _watch_api_updates(owner: str):
    sig = owner_api_signature(owner)
    if "_api_sig" not in st.session_state:
        st.session_state["_api_sig"] = sig
    elif st.session_state["_api_sig"] != sig:
        st.session_state["_api_sig"] = sig
        st.rerun(scope="app")


def _render_api_gate_status(owner: str, req_record: dict | None, key_prefix: str):
    if not req_record:
        return
    status = req_record["status"]
    rid = req_record["req_id"]
    provider = tr(req_record["bank_provider"]).replace("↔", "-")
    if status == "APPROVED":
        st.success(f"{tr('已获银行接口授权')} | {rid} ({provider})")
    elif status == "PENDING":
        st.warning(f"[{rid}] {tr('请求已发送，等待银行网关同意后加载数据。')}")
        c1, c2 = st.columns(2)
        c1.link_button(
            tr("打开独立银行网关 (8502)"),
            _bank_portal_url(owner),
            type="primary",
            width="stretch",
        )
        if c2.button(tr("当前页审批"), key=f"pop_{key_prefix}_{rid}", width="stretch"):
            st.session_state["active_api_modal_req"] = rid
            st.rerun()
    elif status == "REJECTED":
        st.error(f"[{rid}] {tr('银行端已拒绝该请求，请重新发起并同意授权。')}")


def standard_bank_payment(owner, stamp, minutes, step):
    """标准商业银行个人网银汇款界面（无多银行比价、无实时预检与锁价功能）。"""
    eng_flag = int(bool(st.session_state.get("english", False)))
    st.header(tr("向香港汇款"))
    st.markdown(
        tr(
            '<div class="route"><strong>中国内地</strong>'
            '<span> ────── → </span><strong>中国香港</strong>'
            '<small>个人跨境汇款 · 跨境支付通</small></div>'
        ),
        unsafe_allow_html=True,
    )

    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader(tr("付款账户资料"))
        bank = st.selectbox(tr("付款银行"), BANKS, format_func=_map_tr(BANKS), key=f"base_bank_{eng_flag}")
        holder_list = list(ACCOUNTS)
        cur_holder = st.session_state.get("base_selected_holder", holder_list[0])
        holder = st.selectbox(
            tr("付款账户"),
            holder_list,
            index=holder_list.index(cur_holder) if cur_holder in holder_list else 0,
            format_func=_map_tr(holder_list),
            key=f"base_holder_{eng_flag}",
        )
        st.session_state["base_selected_holder"] = holder
        profile = PROFILES[holder]
        available = capacity(holder, orders(owner))
        st.metric(tr("可用余额 · CNY"), f"{available[0]:,.2f}")
        address = st.text_input(tr("付款人登记地址（模拟）"), PAYER_ADDRESSES[holder], key="base_addr_" + holder)

    with right.container(border=True):
        st.subheader(tr("收款人资料"))
        methods = ("银行账户", "香港手机号")
        cur_method = st.session_state.get("base_selected_method", methods[0])
        method = st.radio(
            tr("收款方式"),
            methods,
            index=methods.index(cur_method) if cur_method in methods else 0,
            horizontal=True,
            format_func=_map_tr(methods),
            key=f"base_method_{eng_flag}",
        )
        st.session_state["base_selected_method"] = method
        recipient_bank = st.selectbox(
            tr("香港收款银行"),
            list(RECEIVING_FEES),
            index=list(RECEIVING_FEES).index(profile["bank"]),
            format_func=_map_tr(RECEIVING_FEES),
            key=f"base_rb_{holder}_{eng_flag}",
        )
        name = st.text_input(tr("收款人英文登记姓名"), profile["name"], key="base_name_" + holder)
        doc_list = [r["document"] for r in RECIPIENTS]
        document = st.selectbox(
            tr("收款人证件类型"),
            doc_list,
            index=RECIPIENTS.index(profile),
            format_func=_map_tr(doc_list),
            key=f"base_doc_{holder}_{eng_flag}",
        )
        sample_id = st.text_input(tr("收款人证件号码（仅输入手册中的虚构号码）"), profile["sample_id"], key="base_id_" + holder)
        number = st.text_input(
            tr("收款账号" if method == "银行账户" else "香港手机号（+852）"),
            profile["account"] if method == "银行账户" else profile["phone"],
            key="base_num_" + holder + method,
        )

    with left.container(border=True):
        st.subheader(tr("汇款金额"))
        budget = st.number_input(tr("付款总额 · CNY（含手续费）"), 0.01, 1000000.0, 5000.0, step=100.0, key="base_budget")
        currency = st.selectbox(tr("收款币种"), ("HKD", "CNY"), format_func=_map_tr(("HKD", "CNY")), key=f"base_curr_{eng_flag}")
        bank_only_q = quote(bank, 8, budget, currency, "")
        st.caption(f"{tr('本行参考汇率')}：{rate_label(bank_only_q)}　｜　{tr('本行汇款手续费')}：{bank_only_q['fee']} CNY")

    in_service_hours = step >= 1
    if not in_service_hours:
        st.info(tr("服务时间：每日 07:00–23:00（香港时间）。当前不在服务时段内，暂不受理跨境汇款。"))

    if st.button(tr("确认汇款"), type="primary", disabled=not in_service_hours):
        q = quote(bank, 8, budget, currency, recipient_bank)
        if D(q["total"]) > available[0]:
            if _claim_dialog():
                limit_dialog(f"可用余额不足（可用 {money(available[0])} CNY）")
            return
        data = dict(
            holder=holder, name=name, method=method, number=number,
            bank=recipient_bank, address=address, document=document, sample_id=sample_id,
        )
        cap_err = limits_message(D(q["total"]), available)
        decision = ("受限", cap_err) if cap_err else _full_bank_evaluation(data, q, NORMAL)
        base_min = 420 if minutes < 425 else minutes
        order = reserve(q, decision, "延迟回执", enhanced=False, submit_time=stamp)
        order.update(
            payer=holder,
            parent=None,
            base_min=base_min,
            reject_time=_fmt_hhmm(base_min + 5),
            return_time=_fmt_hhmm(base_min + 10),
        )
        advance(order, 1)
        with connect() as con:
            con.execute("INSERT OR IGNORE INTO orders VALUES(?,?,?)", (owner, order["id"], json.dumps(order, ensure_ascii=False)))
        st.session_state.page = "汇款记录"
        st.rerun()


def payment(owner, clock):
    eng_flag = int(bool(st.session_state.get("english", False)))
    st.header(tr("向香港汇款"))
    st.markdown(tr('<div class="route"><strong>中国内地</strong><span> ────── → </span><strong>中国香港</strong><small>跨境支付通 · 本人账户汇款 · 教学模拟</small></div>'), unsafe_allow_html=True)

    require_consent = st.session_state.get("require_api_consent", True)

    latest_conf = get_latest_api_request(owner, "confirm_preorder")
    if latest_conf and latest_conf["status"] == "APPROVED" and not latest_conf["consumed"]:
        meta = latest_conf["response"].get("_exec_context")
        if meta:
            res = confirm_preorder(owner, meta["payer"], meta["quote"], meta["check_result"], meta.get("retry_parent"))
            consume_api_request(
                latest_conf["req_id"],
                updated_response={"order_id": res["order_id"], "error": res["error"], "quote_id": meta["quote"]["ref"], "rate_locked": True},
            )
            st.session_state["_api_sig"] = owner_api_signature(owner)
            if res["error"]:
                if _claim_dialog():
                    limit_dialog(res["error"])
                return
            st.session_state.pop("retry_parent", None)
            st.session_state.review = None
            st.session_state.page = "汇款记录"
            st.rerun()

    hour = clock
    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader(tr("付款账户资料"))
        holder_list = list(ACCOUNTS)
        cur_holder = st.session_state.get("selected_holder", holder_list[0])
        holder = st.selectbox(
            tr("付款账户"),
            holder_list,
            index=holder_list.index(cur_holder) if cur_holder in holder_list else 0,
            format_func=_map_tr(holder_list),
            key=f"ui_397_{eng_flag}",
        )
        st.session_state["selected_holder"] = holder
        profile = PROFILES[holder]
        available = capacity(holder, orders(owner))

        acct_hash = hashlib.sha256(f"acct|{holder}|{available[0]}|{available[2]}".encode()).hexdigest()[:12]
        acct_req = get_latest_api_request(owner, "account_profile", acct_hash)
        acct_ok = (not require_consent) or bool(acct_req and acct_req["status"] == "APPROVED")

        if acct_ok:
            st.metric(tr("可用余额 · CNY"), f"{available[0]:,.2f}")
            single, daily = st.columns(2)
            single.metric(tr("单笔额度") + " · CNY", f"{available[1]:,.2f}")
            daily.metric(tr("今日剩余额度") + " · CNY", f"{available[2]:,.2f}")
            address = st.text_input(tr("付款人登记地址（模拟）"), PAYER_ADDRESSES[holder], key="payer_address_" + holder)
            error = address_error(address)
            if error:
                st.error(tr(error))
        else:
            st.metric(tr("可用余额 · CNY"), tr("待银行授权"))
            single, daily = st.columns(2)
            single.metric(tr("单笔额度") + " · CNY", "****")
            daily.metric(tr("今日剩余额度") + " · CNY", "****")
            address = PAYER_ADDRESSES[holder]
            error = None
            st.caption(tr("账户余额、剩余额度与登记地址需经银行接口授权后展示，请点击下方按钮并在银行网关同意请求。"))

        if st.button("RemitGuide Account Profile Open API", key="btn_acct_api", type="secondary" if acct_ok else "primary", width="stretch"):
            req_id, st_code = submit_api_request(
                owner=owner,
                endpoint="account_profile",
                api_title="Account Profile Open API · 账户额度与留档状态查询",
                http_method="GET",
                rest_path="/open-api/v1/accounts/capacity",
                bank_provider="内地付款合作银行",
                oauth_scope="accounts.balance.read",
                param_hash=acct_hash,
                request_obj={"payer_alias": holder, "requested_fields": ["available_cny", "single_cap", "daily_remaining", "address_template"]},
                audit_obj={"ledger_status": "ACTIVE", "raw_id_kept_in_bank": profile["sample_id"], "data_export_check": "MINIMAL_COMPLIANT"},
                response_obj={
                    "payer": holder,
                    "available_cny": f"{available[0]:.2f}",
                    "single_cap_cny": f"{available[1]:.2f}",
                    "daily_remaining_cny": f"{available[2]:.2f}",
                    "address_template_loaded": True,
                },
                force_new=bool(acct_req and acct_req["status"] == "REJECTED"),
            )
            st.session_state["_api_sig"] = owner_api_signature(owner)
            if st_code == "PENDING":
                st.session_state["active_api_modal_req"] = req_id
            st.rerun()
        if require_consent:
            _render_api_gate_status(owner, acct_req, "acct")

    with right.container(border=True):
        st.subheader(tr("收款人资料"))
        methods = ("银行账户", "香港手机号")
        cur_method = st.session_state.get("selected_method", methods[0])
        method = st.radio(
            tr("收款方式"),
            methods,
            index=methods.index(cur_method) if cur_method in methods else 0,
            horizontal=True,
            format_func=_map_tr(methods),
            key=f"ui_411_{eng_flag}",
        )
        st.session_state["selected_method"] = method
        rb_labels = {b: tr(f"{b} · 收款手续费 {money(RECEIVING_FEES[b])} CNY") for b in RECEIVING_FEES}
        recipient_bank = st.selectbox(
            tr("香港收款银行"),
            list(RECEIVING_FEES),
            index=list(RECEIVING_FEES).index(profile["bank"]),
            key=f"recv_bank_{holder}_{eng_flag}",
            format_func=rb_labels.get,
        )
        name = st.text_input(tr("收款人英文登记姓名"), profile["name"], key="name_" + holder)
        doc_opts = [r["document"] for r in RECIPIENTS]
        document = st.selectbox(
            tr("收款人证件类型"),
            doc_opts,
            index=RECIPIENTS.index(profile),
            key=f"doc_{holder}_{eng_flag}",
            format_func=_map_tr(doc_opts),
        )
        sample_id = st.text_input(tr("收款人证件号码（仅输入手册中的虚构号码）"), profile["sample_id"], key="id_" + holder)
        number = st.text_input(
            tr("收款账号" if method == "银行账户" else "香港手机号（+852）"),
            profile["account"] if method == "银行账户" else profile["phone"],
            key="number_" + holder + method,
        )
        unavailable = (not require_consent) and recipient_bank == "中大银行" and (holder == "陈大文" or number in (RECIPIENTS[1]["account"], RECIPIENTS[1]["phone"]) or name.strip() == "CHENDAIWEN")
        if unavailable:
            st.error(tr("未能查到收款账户"))
            if not st.session_state.get("missing_account") and _claim_dialog():
                st.session_state.missing_account = True
                missing_account_dialog()
        else:
            st.session_state.missing_account = False

    with left.container(border=True):
        st.subheader(tr("汇款金额"))
        budget = st.number_input(tr("付款总额 · CNY（含手续费）"), 0.01, 1000000.0, 5000.0, step=100.0, key="ui_429")
        currency = st.selectbox(tr("收款币种"), ("HKD", "CNY"), format_func=_map_tr(("HKD", "CNY")), key=f"ui_430_{eng_flag}")

    with st.container(border=True):
        cur_bank = st.session_state.get("selected_quote_bank", BANKS[0])
        bank = st.selectbox(
            tr("报价银行"),
            BANKS,
            index=BANKS.index(cur_bank) if cur_bank in BANKS else 0,
            format_func=_map_tr(BANKS),
            key=f"quote_provider_{eng_flag}",
        )
        st.session_state["selected_quote_bank"] = bank
        fx_hash = hashlib.sha256(f"fx|{hour}|{money(budget)}|{currency}|{recipient_bank}".encode()).hexdigest()[:12]
        fx_req = get_latest_api_request(owner, "fx_quotes", fx_hash)
        fx_ok = (not require_consent) or bool(fx_req and fx_req["status"] == "APPROVED")
        all_offers = [quote(provider, hour, budget, currency, recipient_bank) for provider in BANKS]
        preview = quote(bank, hour, budget, currency, recipient_bank)

        if st.button("RemitGuide FX Quotes Open API", key="btn_fx_api", type="secondary" if fx_ok else "primary", width="stretch"):
            req_id, st_code = submit_api_request(
                owner=owner,
                endpoint="fx_quotes",
                api_title="FX Quotes Open API · 三家合作银行实时汇率与全成本获取",
                http_method="POST",
                rest_path="/open-api/v1/fx/quotes",
                bank_provider="海湾银行 / 明港银行 / 远洋银行",
                oauth_scope="fx.quotes.read",
                param_hash=fx_hash,
                request_obj={"hour_window": HOURS[hour], "total_budget_cny": str(money(budget)), "target_currency": currency, "receiving_bank": recipient_bank or "FPS_MOBILE"},
                audit_obj={"benchmark_rate_cny_per_100hkd": str(REFERENCE[hour]), "standardized_schema": "ISO20022_FX_QUOTE_V1"},
                response_obj={"quotes": [{"bank": o["bank"], "all_in_fee_cny": o["fee"], "rate": rate_label(o), "net_credit": o["net"], "quote_id": o["ref"]} for o in all_offers]},
                force_new=bool(fx_req and fx_req["status"] == "REJECTED"),
            )
            st.session_state["_api_sig"] = owner_api_signature(owner)
            if st_code == "PENDING":
                st.session_state["active_api_modal_req"] = req_id
            st.rerun()

        if require_consent:
            _render_api_gate_status(owner, fx_req, "fx")

        if fx_ok:
            st.table([
                {
                    tr("付款银行"): tr(offer["bank"]),
                    tr("手续费 CNY"): offer["fee"],
                    tr("汇率"): rate_label(offer),
                    tr(f"预计实收 · {currency}"): offer["net"],
                }
                for offer in all_offers
            ])
            st.metric(tr(f"预计实收 · {currency}"), f"{D(preview['net']):,.2f}")
        else:
            st.caption(tr("请点击上方 FX Quotes Open API 按钮并在银行网关同意请求，以获取三家合作银行实时报价。"))

    data = dict(holder=holder, name=name, method=method, number=number, bank=recipient_bank, address=address, document=document, sample_id=sample_id)
    fingerprint = (holder, bank, method, recipient_bank, name, number, budget, currency, address, document, sample_id)
    pre_hash = hashlib.sha256(json.dumps(fingerprint, ensure_ascii=False, default=str).encode()).hexdigest()[:12]
    pre_req = get_latest_api_request(owner, "remittance_precheck", pre_hash)
    pre_ok = (not require_consent) or bool(pre_req and pre_req["status"] == "APPROVED")

    with right:
        if st.button("RemitGuide Remittance Open API", key="btn_remit_api", width="stretch", disabled=bool(error)):
            if require_consent and (not acct_ok or not fx_ok):
                st.warning(tr("请先完成付款账户资料与实时报价的 Open API 授权。"))
            else:
                problem = limits_message(money(budget), available)
                if problem:
                    st.session_state.review = None
                    if _claim_dialog():
                        limit_dialog(problem)
                    return
                st.session_state.review = fingerprint
                st.session_state.quote_hour = hour
                if require_consent:
                    chk_preview = remittance_precheck(data, preview)
                    req_id, st_code = submit_api_request(
                        owner=owner,
                        endpoint="remittance_precheck",
                        api_title="Remittance Open API · 跨行收款资格与同名核验",
                        http_method="POST",
                        rest_path="/open-api/v1/remittance/precheck",
                        bank_provider=f"{bank} ↔ {recipient_bank or '香港转数快 FPS'}",
                        oauth_scope="payments.precheck",
                        param_hash=pre_hash,
                        request_obj={
                            "payer": holder,
                            "method": method,
                            "receiving_bank": recipient_bank or "HK_FPS_PROXY",
                            "account_or_phone_tail": number[-4:] if len(number) >= 4 else "****",
                            "doc_type": document,
                            "quote_id": preview["ref"],
                        },
                        audit_obj={
                            "cross_border_data_policy": "DATA_NON_EXPORT_HASH_VERIFY",
                            "raw_pii_returned_to_third_party": False,
                            "internal_decision": chk_preview["status"],
                        },
                        response_obj=chk_preview,
                        force_new=bool(pre_req and pre_req["status"] == "REJECTED"),
                    )
                    st.session_state["_api_sig"] = owner_api_signature(owner)
                    if st_code == "PENDING":
                        st.session_state["active_api_modal_req"] = req_id
                st.rerun()

    next_label = "下一步 · 发起预检请求" if require_consent else "下一步 · 核对汇款"
    if st.button(tr(next_label), type="primary", disabled=bool(error) or unavailable):
        if require_consent and (not acct_ok or not fx_ok):
            st.warning(tr("请先完成付款账户资料与实时报价的 Open API 授权。"))
            return
        problem = limits_message(money(budget), available)
        if problem:
            st.session_state.review = None
            if _claim_dialog():
                limit_dialog(problem)
            return
        st.session_state.review = fingerprint
        st.session_state.quote_hour = hour
        st.session_state.pop("bank_choice", None)
        if require_consent:
            chk_preview = remittance_precheck(data, preview)
            req_id, st_code = submit_api_request(
                owner=owner,
                endpoint="remittance_precheck",
                api_title="Remittance Open API · 跨行收款资格与同名核验",
                http_method="POST",
                rest_path="/open-api/v1/remittance/precheck",
                bank_provider=f"{bank} ↔ {recipient_bank or '香港转数快 FPS'}",
                oauth_scope="payments.precheck",
                param_hash=pre_hash,
                request_obj={
                    "payer": holder,
                    "method": method,
                    "receiving_bank": recipient_bank or "HK_FPS_PROXY",
                    "account_or_phone_tail": number[-4:] if len(number) >= 4 else "****",
                    "doc_type": document,
                    "quote_id": preview["ref"],
                },
                audit_obj={
                    "cross_border_data_policy": "DATA_NON_EXPORT_HASH_VERIFY",
                    "raw_pii_returned_to_third_party": False,
                    "internal_decision": chk_preview["status"],
                },
                response_obj=chk_preview,
                force_new=bool(pre_req and pre_req["status"] == "REJECTED"),
            )
            st.session_state["_api_sig"] = owner_api_signature(owner)
            if st_code == "PENDING":
                st.session_state["active_api_modal_req"] = req_id
            st.rerun()

    if st.session_state.get("review") != fingerprint:
        return

    if require_consent and not pre_ok:
        st.divider()
        _render_api_gate_status(owner, pre_req, "precheck")
        return

    st.divider()
    st.subheader(tr("核对汇款"))
    if require_consent and pre_req:
        _render_api_gate_status(owner, pre_req, "precheck_done")

    choice = bank
    q = quote(choice, hour, budget, currency, recipient_bank)
    st.write(tr(f"**{choice}**　·　{method}尾号 {number[-4:]}"))
    cols = st.columns(3)
    cols[0].metric(tr("总扣款 · CNY"), q["total"])
    cols[1].metric(tr("手续费 · CNY"), q["fee"])
    cols[2].metric(tr(f"预计实收 · {currency}"), q["net"])
    st.caption(tr(f"付款行手续费 {money(D(q['fee'])-D(q['receiving_fee']))} CNY · 收款行手续费 {q['receiving_fee']} CNY"))
    st.caption(tr(f"兑换本金 {money(D(q['total'])-D(q['fee']))} CNY · 汇率 {rate_label(q)}。"
               f"报价 {q['ref']}，本小时有效；确认后保价至本次开窗。"))
    old = quote(choice, st.session_state.quote_hour, budget, currency, recipient_bank)
    if quote_changed(old, q):
        st.warning(tr(f"原报价已过期。原预计实收 {old['net']}，新预计实收 {q['net']} {currency}。"))
        if st.button(tr("接受本小时新报价")):
            st.session_state.quote_hour = hour
            st.rerun()
        return

    check_result = remittance_precheck(data, q)
    decision = (check_result["status"], check_result["guidance"])
    if decision[0] != "已通过":
        st.warning(tr(decision[1]))
    else:
        st.success(tr("自动预检已通过。"))
    if decision[0] in ("待修正", "受限"):
        return

    conf_hash = hashlib.sha256(f"conf|{pre_hash}|{q['ref']}|{decision[0]}".encode()).hexdigest()[:12]
    conf_req = get_latest_api_request(owner, "confirm_preorder", conf_hash)
    label = "保存待处理申请" if decision[0] != "已通过" else ("确认汇款" if hour == 8 else "确认预约并锁定报价")

    btn_c1, btn_c2 = st.columns([2, 2])
    trigger_confirm = btn_c1.button(
        tr("确认预约 · 发起锁价请求" if require_consent else label),
        type="primary",
        width="stretch",
    )
    trigger_api_btn = btn_c2.button("RemitGuide Confirmation Open API", key="btn_conf_api", width="stretch")

    if trigger_confirm or trigger_api_btn:
        if not require_consent:
            result = confirm_preorder(owner, holder, q, check_result, st.session_state.get("retry_parent"))
            if result["error"]:
                if _claim_dialog():
                    limit_dialog(result["error"])
                return
            st.session_state.pop("retry_parent", None)
            st.session_state.review = None
            st.session_state.page = "汇款记录"
            st.rerun()
        else:
            req_id, st_code = submit_api_request(
                owner=owner,
                endpoint="confirm_preorder",
                api_title="Confirmation Open API · 锁定汇率与冻结预约额度",
                http_method="POST",
                rest_path="/open-api/v1/remittance/confirm",
                bank_provider=choice,
                oauth_scope="payments.preorder.write",
                param_hash=conf_hash,
                request_obj={
                    "payer": holder,
                    "quoting_bank": choice,
                    "quote_id": q["ref"],
                    "lock_debit_cny": q["total"],
                    "locked_net_credit": f"{q['net']} {currency}",
                    "precheck_status": decision[0],
                },
                audit_obj={"quota_hold_cny": q["total"] if decision[0] == "已通过" else "0.00", "auto_submit_schedule": "07:00 HKT"},
                response_obj={
                    "status": "AUTHORIZED_FOR_BOOKING",
                    "quote_id": q["ref"],
                    "rate_locked": decision[0] == "已通过",
                    "_exec_context": {
                        "payer": holder,
                        "quote": q,
                        "check_result": check_result,
                        "retry_parent": st.session_state.get("retry_parent"),
                    },
                },
                force_new=bool(conf_req and conf_req["status"] == "REJECTED"),
            )
            st.session_state["_api_sig"] = owner_api_signature(owner)
            if st_code == "PENDING":
                st.session_state["active_api_modal_req"] = req_id
            st.rerun()

    if require_consent and conf_req:
        _render_api_gate_status(owner, conf_req, "confirm")


def history(owner):
    eng_flag = int(bool(st.session_state.get("english", False)))
    st.header(tr("汇款记录"))
    rows = orders(owner)
    if not rows:
        st.info(tr("尚无预约。请先填写汇款。"))
        return
    by_id = {o["id"]: o for o in rows}
    id_labels = {k: tr(k + " · " + by_id[k]["state"]) for k in by_id}
    ident = st.selectbox(tr("选择订单"), list(by_id), format_func=id_labels.get, key=f"ui_498_{eng_flag}")
    o = by_id[ident]
    show_receipt(o)
    if o["state"] == "确认中" and o["step"] == 1:
        with st.expander(tr("模拟收款行通知")):
            if o.get("return_reason"):
                st.info(tr(o["return_reason"]))
            elif st.button(tr("通知此笔交易暂停入账")):
                suspend_credit(owner, ident)
                st.rerun()
    if o["state"] in ("确认中", "退款在途"):
        st.info(tr("模拟银行当前状态：" + o["state"]))
    if o["state"] in ("已拒绝", "未提交", "待授权", "待补资料", "银行复核中", "待核实"):
        st.caption(tr("补充资料或联系银行完成处理后，可重新填写申请。"))
        if st.button(tr("修改后重新预约")):
            st.session_state.retry_parent = ident
            st.session_state.page = "向香港汇款"
            st.session_state.review = None
            st.rerun()


def orders_by_id(owner, ident):
    return next(o for o in orders(owner) if o["id"] == ident)


def _confirm_clear_body(owner):
    st.write(tr("将删除当前演示的全部汇款记录。清空后无法恢复。"))
    left, right = st.columns(2)
    if left.button(tr("取消")):
        st.rerun()

    def erase():
        with connect() as con:
            con.execute("DELETE FROM orders WHERE owner=?", (owner,))
        clear_api_requests(owner)
        for key in ("review", "retry_parent", "active_api_modal_req"):
            st.session_state.pop(key, None)

    if right.button(tr("确定清空"), type="primary", on_click=erase):
        st.rerun()


@st.dialog("Clear transfer history?")
def _confirm_clear_en(owner):
    _confirm_clear_body(owner)


@st.dialog("确定清空汇款记录？")
def _confirm_clear_zh(owner):
    _confirm_clear_body(owner)


def confirm_clear(owner):
    if st.session_state.get("english", False):
        _confirm_clear_en(owner)
    else:
        _confirm_clear_zh(owner)


def main():
    st.set_page_config(page_title="RemitGuide", layout="wide")
    st.session_state["_dialog_used"] = False
    _ensure_bank_portal_process()

    st.markdown("""<style>[data-testid="stSidebar"] {background:#edf4f4} h1,h2,h3 {color:#164853} [data-testid="stMainBlockContainer"] {max-width:78rem;padding-top:2.4rem;padding-bottom:4rem} [data-testid="stMetricValue"] {color:#126963;font-variant-numeric:tabular-nums}.route {background:radial-gradient(ellipse at 90% 10%,#347672,transparent 50%),linear-gradient(110deg,#103b49,#24575b);padding:1.3rem 1.7rem;border-radius:16px;border-bottom:4px solid #68baaa;color:white;margin-bottom:.8rem;min-height:6.4rem}.route strong{font-size:clamp(1.2rem,2.3vw,1.75rem)}.route span{color:#97d8ca;letter-spacing:.14em}.route small{display:block;margin-top:.45rem;color:#d4e8e4}.route-exp .grp-row{display:flex;flex-wrap:wrap;align-items:center;gap:.35rem .55rem}.route-exp .grp-chip{font-size:clamp(1.02rem,1.42vw,1.28rem)!important;white-space:nowrap;letter-spacing:normal}.route-exp .grp-sep{letter-spacing:normal!important;font-weight:600}[data-testid="stMetric"]{padding:.58rem .95rem;border-left:4px solid #30938b;background:#eff7f5;border-radius:0 12px 12px 0;color:#173f46}[data-testid="stMetricLabel"],[data-testid="stMetricLabel"]>div,[data-testid="stMetricLabel"] p{white-space:normal!important;overflow:visible!important;text-overflow:unset!important;line-height:1.3!important}[data-testid="stMetricValue"],[data-testid="stMetricValue"]>div{white-space:normal!important;overflow:visible!important;text-overflow:unset!important;font-size:clamp(1.18rem,1.55vw,1.42rem)!important;line-height:1.25!important}[data-testid="stDownloadButton"] button p,[data-testid="stBaseButton-secondary"] p,[data-testid="stBaseButton-primary"] p{white-space:normal!important;overflow:visible!important;text-overflow:unset!important}[data-testid="stVerticalBlockBorderWrapper"]{box-shadow:0 4px 18px rgba(22,72,83,.07);background:#fff;border-color:#dbe6e3;border-radius:18px} [data-testid="stExpander"]{border-radius:14px;overflow:hidden} [data-testid="stBaseButton-primary"]{background:#116757;border-color:#116757;border-radius:12px;font-weight:650} #MainMenu, [data-testid="stMainMenu"] {display:none!important}
    [data-testid="stApp"] {background:radial-gradient(circle at 85% 12%, #d8ece8 0%, transparent 45%), linear-gradient(135deg, #e7f2ef 0%, #f7fbfa 60%, #edf4f4 100%);}
    [data-testid="stMain"], [data-testid="stHeader"] {background:transparent}
    [data-testid="stSidebar"] {background:rgba(240,247,246,.95)}
    [data-testid="stMainBlockContainer"] {background:rgba(255,255,255,.88);border-radius:18px}
    </style>""", unsafe_allow_html=True)

    owner = st.query_params.get("demo", "")
    if not re.fullmatch("[a-f0-9]{32}", owner):
        owner = uuid.uuid4().hex
        st.query_params["demo"] = owner

    st.session_state.setdefault("page", "向香港汇款")
    st.session_state.setdefault("version_mode", "enhanced")
    st.session_state.setdefault("require_api_consent", True)

    _watch_api_updates(owner)

    is_std_bank = st.session_state.get("version_mode") == "baseline"
    lang_btn_label = "切换中文" if st.session_state.get("english") else "Switch to English"
    st.sidebar.title(tr("个人网银") if is_std_bank else "RemitGuide")
    if st.sidebar.button(lang_btn_label, key="sidebar_lang_btn", width="stretch"):
        st.session_state.english = not st.session_state.get("english", False)
        st.rerun()
    st.sidebar.caption(tr("个人跨境汇款 · 跨境支付通" if is_std_bank else "个人银行 · 教学模拟"))

    top_spacer, top_lang_col = st.columns([5.2, 1])
    if top_lang_col.button(lang_btn_label, key="main_top_lang_btn", width="stretch"):
        st.session_state.english = not st.session_state.get("english", False)
        st.rerun()

    st.sidebar.markdown(f"**{tr('功能导航')}**")
    if is_std_bank:
        nav_items = (
            ("向香港汇款", tr("向香港汇款")),
            ("汇款记录", tr("汇款记录")),
            ("银行回执", tr("银行回执")),
            ("对比实验", tr("对比实验")),
        )
        if st.session_state.get("page") == "银行接口网关":
            st.session_state.page = "向香港汇款"
    else:
        nav_items = (
            ("向香港汇款", tr("向香港汇款")),
            ("汇款记录", tr("汇款记录")),
            ("对比实验", tr("对比实验")),
            ("银行接口网关", tr("银行接口网关")),
        )
        if st.session_state.get("page") == "银行回执":
            st.session_state.page = "向香港汇款"
    for nav_key, nav_label in nav_items:
        if st.sidebar.button(
            nav_label,
            key=f"nav_{nav_key}",
            type="primary" if st.session_state.get("page") == nav_key else "secondary",
            width="stretch",
        ):
            st.session_state.page = nav_key
            st.rerun()

    st.sidebar.divider()
    eng_flag = int(bool(st.session_state.get("english", False)))
    ver_opts = ("enhanced", "baseline")
    cur_ver = st.session_state.get("version_mode", "enhanced")
    ver_labels = {
        "enhanced": tr("增强版 (RemitGuide)"),
        "baseline": tr("传统银行"),
    }
    ver_choice = st.sidebar.radio(
        tr("系统模式"),
        ver_opts,
        index=ver_opts.index(cur_ver) if cur_ver in ver_opts else 0,
        format_func=ver_labels.get,
        key=f"ver_radio_{eng_flag}",
    )
    if ver_choice != cur_ver:
        st.session_state["version_mode"] = ver_choice
        st.rerun()
    st.session_state["version_mode"] = ver_choice

    if ver_choice == "enhanced":
        st.sidebar.markdown(f"**{tr('Open API 授权控制')}**")
        st.sidebar.toggle(tr("需银行端同意请求"), key="require_api_consent")
        st.sidebar.link_button(
            tr("打开独立银行网关 (8502)"),
            _bank_portal_url(owner),
            width="stretch",
        )

    st.sidebar.divider()
    st.session_state.setdefault("confirmed_time", "23:00")
    with st.sidebar.form("demo_time"):
        entered = st.text_input(tr("香港演示时间（HH:MM）"), "23:00", key="draft_demo_time")
        if st.form_submit_button(tr("确定时间"), width="stretch"):
            if re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", entered.strip()):
                new_stamp = entered.strip()
                st.session_state.confirmed_time = new_stamp
                nh, nm = map(int, new_stamp.split(":"))
                nmin = nh * 60 + nm
                if is_std_bank:
                    has_sent = any(o.get("sent") for o in orders(owner))
                    if 425 <= nmin < 1380 and has_sent:
                        st.session_state.page = "银行回执"
                    elif st.session_state.get("page") in ("对比实验", "银行接口网关", "银行回执"):
                        st.session_state.page = "汇款记录" if has_sent and 420 <= nmin < 425 else "向香港汇款"
                else:
                    if st.session_state.get("page") in ("对比实验", "银行接口网关"):
                        st.session_state.page = "向香港汇款"
            else:
                st.error(tr("请输入有效的 24 小时时间，例如 07:03。"))
    stamp = st.session_state.confirmed_time
    h, m = map(int, stamp.split(":"))
    minutes = h * 60 + m
    step = 0 if minutes >= 1380 or minutes < 420 else 1 if minutes < 425 else 2 if minutes < 660 else 3
    if not is_std_bank:
        st.sidebar.caption(tr(f"已确认 {stamp} · " + ("夜间预约", "开窗提交", "银行回执", "退汇处理")[step]))
    else:
        st.sidebar.caption(f"{tr('时间')}：{stamp}")

    st.session_state.fx_opened = False
    st.session_state.clear_opened = False
    if st.sidebar.button(tr("清空记录"), width="stretch"):
        st.session_state.clear_opened = True
        if _claim_dialog():
            confirm_clear(owner)

    if not is_std_bank:
        with st.sidebar:
            st.markdown(tr("**官方参考汇率（模拟）**"))
            st.caption(tr("每 100 港元所需人民币 · 香港时间"))
            c_time = tr("时间")
            c_rate = tr("参考汇率")
            points = pd.DataFrame({c_time: HOURS, c_rate: [float(rate) for rate in REFERENCE]})
            chart = alt.Chart(points).mark_line(color="#176BA0", strokeWidth=3, opacity=0.78, point=True).encode(
                x=alt.X(f"{c_time}:O", sort=list(HOURS), title=None,
                        axis=alt.Axis(values=list(HOURS[::2]), labelAngle=0)),
                y=alt.Y(f"{c_rate}:Q", title=None, scale=alt.Scale(zero=False),
                        axis=alt.Axis(format=".2f", tickCount=4)),
                tooltip=[alt.Tooltip(f"{c_time}:O", title=c_time), alt.Tooltip(f"{c_rate}:Q", title=c_rate, format=".2f")])
            chart = chart.properties(background="transparent", height=165).configure_view(fill="transparent", strokeOpacity=0).configure_axis(gridOpacity=.14, domain=False)
            st.altair_chart(chart, theme=None)

    pending_modal_req = st.session_state.get("active_api_modal_req")
    if pending_modal_req and not is_std_bank and _claim_dialog():
        open_bank_consent_dialog(pending_modal_req)

    if st.session_state.get("page") == "对比实验":
        render_experiments_dashboard()
        return
    if st.session_state.get("page") == "银行接口网关":
        render_bank_portal_view(owner_filter=owner, embedded=True)
        return

    if step:
        advanced = orders(owner, step=step, std_minutes=minutes)
    else:
        advanced = orders(owner)

    # 传统银行界面：标准网银付款表单、确认中记录与 07:05 拒绝 / 07:10 退回回执
    if is_std_bank:
        if st.session_state.get("page") == "向香港汇款":
            standard_bank_payment(owner, stamp, minutes, step)
        elif st.session_state.get("page") == "银行回执":
            st.header(tr("07:05 银行回执"))
            submitted = [o for o in advanced if o["sent"]]
            if not submitted:
                st.info(tr("无有效订单"))
            for o in submitted:
                ret_cut = o.get("return_time", "07:10")
                events = [e for e in o["events"] if e[0] not in ("11:00", ret_cut)]
                receipt = dict(o, events=events, state=events[-1][1], refund="0.00")
                with st.expander(tr("订单 " + o["id"] + " · " + receipt["state"]), expanded=True):
                    show_receipt(receipt)
            returned = [o for o in submitted if o["state"] == "已退汇"]
            if returned:
                st.divider()
                st.header(tr("07:10 退回记录"))
                for o in returned:
                    ret_cut = o.get("return_time", "07:10")
                    ret_events = [e for e in o["events"] if e[0] in ("11:00", ret_cut)]
                    with st.expander(tr("退款入账 · " + o["id"]), expanded=True):
                        show_receipt(dict(o, events=ret_events))
        else:
            history(owner)
        return

    if step == 1:
        history(owner)
        return
    if step >= 2:
        st.header(tr("07:05 银行回执"))
        submitted = [o for o in advanced if o["sent"]]
        if not submitted:
            st.info(tr("无有效订单"))
        for o in submitted:
            ret_cut = o.get("return_time", "07:10")
            events = [e for e in o["events"] if e[0] not in ("11:00", ret_cut)]
            receipt = dict(o, events=events, state=events[-1][1], refund="0.00")
            with st.expander(tr("订单 " + o["id"] + " · " + receipt["state"]), expanded=True):
                show_receipt(receipt)
        unseen = [o for o in submitted if o.get("enhanced", True) and o["state"] == "已到账" and o["id"] not in st.session_state.get("fx_seen", set())]
        if unseen and not st.session_state.get("fx_opened") and not st.session_state.get("clear_opened") and _claim_dialog():
            st.session_state.fx_seen = st.session_state.get("fx_seen", set()) | {o["id"] for o in unseen}
            fx_dialog(unseen[0])
        returned = [o for o in submitted if o["state"] == "已退汇"]
        if step == 3 and returned:
            st.divider()
            st.header(tr("11:00 退回记录"))
            require_consent = st.session_state.get("require_api_consent", True)
            ref_ids = "|".join(sorted(o["id"] for o in returned))
            ref_hash = hashlib.sha256(f"refund|{ref_ids}".encode()).hexdigest()[:12]
            ref_req = get_latest_api_request(owner, "refund_settlement", ref_hash)
            ref_ok = (not require_consent) or bool(ref_req and ref_req["status"] == "APPROVED")

            if st.button("RemitGuide Refund Open API", key="btn_refund_api", type="secondary" if ref_ok else "primary"):
                settlements = [
                    {
                        "order_id": o["id"],
                        "original_debit_cny": o["debit"],
                        "retained_fee_cny": o["quote"]["fee"],
                        "net_refund_cny": o["refund"],
                    }
                    for o in returned
                ]
                req_id, st_code = submit_api_request(
                    owner=owner,
                    endpoint="refund_settlement",
                    api_title="Refund Open API · 11:00 退汇本金与手续费结算回执查询",
                    http_method="POST",
                    rest_path="/open-api/v1/remittance/refund",
                    bank_provider="内地付款行 & 香港收款行清算网关",
                    oauth_scope="payments.refund.read",
                    param_hash=ref_hash,
                    request_obj={"returned_order_ids": [o["id"] for o in returned], "settlement_clock": "11:00 HKT"},
                    audit_obj={"return_policy": "PRINCIPAL_FULL_REFUND_FEE_RETAINED", "count": len(returned)},
                    response_obj={"refund_settlements": settlements},
                    force_new=bool(ref_req and ref_req["status"] == "REJECTED"),
                )
                st.session_state["_api_sig"] = owner_api_signature(owner)
                if st_code == "PENDING":
                    st.session_state["active_api_modal_req"] = req_id
                st.rerun()

            if require_consent:
                _render_api_gate_status(owner, ref_req, "refund")

            if ref_ok:
                for o in returned:
                    with st.expander(tr("退款入账 · " + o["id"]), expanded=True):
                        show_receipt(dict(o, events=[e for e in o["events"] if e[0] == "11:00"]))
            else:
                st.caption(tr("存在已退汇交易，请点击上方 Refund Open API 并在银行网关同意请求，以加载退汇本金与手续费结算明细。"))
        return

    clock = 0 if h == 23 else h + 1
    if st.session_state.page == "向香港汇款":
        payment(owner, clock)
    elif st.session_state.page == "汇款记录":
        history(owner)
    else:
        st.session_state.page = "向香港汇款"
        payment(owner, clock)


if __name__ == "__main__":
    main()

"""RemitGuide 合成实验数据集模块 (Rule-Based Synthetic Dataset).

数据构造依据（遵循监管沙盒无真实个人隐私原则）：
1. 制度与窗口规则：参考香港金管局 (HKMA) 与中国人民银行 (PBoC) 跨境支付通 (Payment Connect)
   南向业务营业窗口 (07:00–23:00)、同名账户汇款规则、8 位转数快 (FPS) 手机号与银行账户双路径标准。
2. 报价与资费参数：参考参与银行公开零售资费结构（固定电报/手续费、按比例收费、收款行入账附加费）
   及离岸人民币兑港元 (CNY/100 HKD) 夜间逐小时波动区间 (92.10–92.90)。
3. 样本规模与分布：共构造 200 笔夜间/跨窗口汇款意图样本，完整覆盖提案第 4.2.1 与 5.4 节定义的
   8 大业务与异常场景，用于驱动「传统对照组 vs. 仅前端校验组 vs. RemitGuide 完整实验组」对比实验。
"""

from copy import deepcopy

DATASET_METADATA = {
    "dataset_name": "RemitGuide-PaymentConnect-Synthetic-v1",
    "total_cases": 200,
    "scenario_categories": 8,
    "profiles_count": 3,
    "overnight_window": "23:00 - 06:59 HKT",
    "opening_window": "07:00 HKT",
    "cost_benchmark_tiers_cny": (500, 1000, 3000, 5000, 10000, 15000, 25000),
}

COST_BENCHMARK_AMOUNTS = (500, 1000, 3000, 5000, 10000, 15000, 25000)

# 基础合规客户档案镜像（与 demo.py 演示档案一致，完全虚构，不含任何真实个人数据）
BASE_TEMPLATES = {
    "张三": {
        "holder": "张三",
        "name": "ZHANGSAN",
        "document": "中国大陆居民身份证",
        "sample_id": "110101199001010015",
        "bank": "中大银行",
        "account": "1000000001",
        "phone": "90000001",
        "address": "Flat B2, 8F, Cedar Court, No.18 Maple Lane, Mong Kok, Kowloon, Hong Kong",
    },
    "陈大文": {
        "holder": "陈大文",
        "name": "CHENDAIWEN",
        "document": "香港居民身份证",
        "sample_id": "A123456(3)",
        "bank": "香港银行",
        "account": "2000000002",
        "phone": "90000002",
        "address": "Flat A1, 6F, Chinese Hill, No.77 Dai Hok Lane, Sha Tin, New Territories, Hong Kong",
    },
    "Kevin James": {
        "holder": "Kevin James",
        "name": "Kevin James",
        "document": "护照",
        "sample_id": "P00000001",
        "bank": "香港银行",
        "account": "2000000003",
        "phone": "90000003",
        "address": "Flat C3, 12F, Willow House, No.32 Laurel Road, Wan Chai, Hong Kong Island, Hong Kong",
    },
}

PAYER_ROTATION = ("张三", "陈大文", "Kevin James")
BANK_ROTATION = ("海湾银行", "远洋银行", "明港银行")
TYPICAL_BUDGETS = (800, 1500, 3000, 5000, 8000, 10000, 12000)


def _make_base_input(holder, method="银行账户", recv_bank=None):
    tpl = BASE_TEMPLATES[holder]
    chosen_recv = recv_bank if recv_bank is not None else (tpl["bank"] if method == "银行账户" else "")
    return {
        "holder": holder,
        "name": tpl["name"],
        "method": method,
        "number": tpl["account"] if method == "银行账户" else tpl["phone"],
        "bank": chosen_recv if method == "银行账户" else "",
        "address": tpl["address"],
        "document": tpl["document"],
        "sample_id": tpl["sample_id"],
    }


def build_synthetic_orders():
    """确定性生成 200 笔覆盖 8 大场景的跨境汇款合成实验订单。"""
    cases = []
    seq = 1

    def add_case(category, subtype, desc, holder, hour, budget, currency, default_bank,
                 raw_data, fixed_data=None, fixed_budget=None, fixed_currency=None,
                 issue="正常", outcome="即时到账", error_layer="无", fixable=False, viewed_hour=None):
        nonlocal seq
        cases.append({
            "case_id": f"SYN-{seq:03d}",
            "category": category,
            "subtype": subtype,
            "description": desc,
            "payer": holder,
            "booking_hour": hour,
            "viewed_hour": hour if viewed_hour is None else viewed_hour,
            "budget_cny": budget,
            "fixed_budget_cny": budget if fixed_budget is None else fixed_budget,
            "currency": currency,
            "fixed_currency": currency if fixed_currency is None else fixed_currency,
            "default_bank": default_bank,
            "raw_data": deepcopy(raw_data),
            "fixed_data": deepcopy(raw_data if fixed_data is None else fixed_data),
            "issue": issue,
            "outcome": outcome,
            "error_layer": error_layer,  # 无 / 本地格式层 / 跨行OpenAPI层 / 开窗执行层
            "fixable": fixable,
        })
        seq += 1

    # =========================================================================
    # 场景 1：成功支付 (76 笔) —— 覆盖三类账户、HKD/CNY、银行账户与香港手机号、不同夜间时点
    # =========================================================================
    for i in range(76):
        holder = PAYER_ROTATION[i % 3]
        method = "银行账户" if i % 3 != 2 else "香港手机号"
        # 张三和 Kevin 若走银行账户，部分初始默认选了收 5 元入账费的香港银行，可测试多路径优化空间
        recv_bank = None
        if method == "银行账户" and holder in ("张三", "Kevin James") and i % 2 == 0:
            recv_bank = "香港银行"
        raw = _make_base_input(holder, method=method, recv_bank=recv_bank)
        currency = "CNY" if i % 9 == 8 else "HKD"
        budget = TYPICAL_BUDGETS[i % len(TYPICAL_BUDGETS)]
        if holder == "张三" and budget > 11000:
            budget = 8000
        default_bank = BANK_ROTATION[i % 3]
        hour = i % 8  # 0..7 对应 23:00..06:00
        add_case(
            category="成功支付",
            subtype="合规夜间预约（多行比价锁价）" if currency == "HKD" else "合规同币种预约（CNY）",
            desc=f"{holder}通过{method}汇出 {budget} CNY 兑 {currency}，资料完整合规",
            holder=holder,
            hour=hour,
            budget=budget,
            currency=currency,
            default_bank=default_bank,
            raw_data=raw,
            outcome="即时到账",
        )

    # =========================================================================
    # 场景 2A：收款资料异常 · 本地格式层可拦截并引导修正 (32 笔)
    # 特点：仅靠前端正则/语法规则即可发现；传统盲提会在 7 AM 被拒，前端校验与 RemitGuide 均可挽回
    # =========================================================================
    fullwidth_map = str.maketrans("0123456789", "０１２３４５６７８９")
    for i in range(8):
        holder = PAYER_ROTATION[i % 3]
        method = "银行账户" if i % 2 == 0 else "香港手机号"
        fixed = _make_base_input(holder, method=method)
        raw = deepcopy(fixed)
        raw["number"] = fixed["number"].translate(fullwidth_map)
        add_case(
            category="收款资料",
            subtype="全角数字输入错误",
            desc=f"{holder}输入全角收款号码，提示后修正为半角数字",
            holder=holder,
            hour=i % 8,
            budget=5000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            fixed_data=fixed,
            error_layer="本地格式层",
            fixable=True,
        )

    pinyin_holders = ("张三", "陈大文")
    bad_pinyins = {"张三": ("ZhangSan", "ZHANG SAN", "zhangsan", "张三"),
                   "陈大文": ("ChenDaiwen", "CHEN DAIWEN", "chendaiwen", "陈大文")}
    for i in range(8):
        holder = pinyin_holders[i % 2]
        fixed = _make_base_input(holder, method="银行账户")
        raw = deepcopy(fixed)
        raw["name"] = bad_pinyins[holder][(i // 2) % 4]
        add_case(
            category="收款资料",
            subtype="拼音大小写或空格格式不符",
            desc=f"{holder}姓名填写为「{raw['name']}」，按提示改为大写无空格拼音",
            holder=holder,
            hour=(i + 1) % 8,
            budget=3000 + (i % 3) * 2000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            fixed_data=fixed,
            error_layer="本地格式层",
            fixable=True,
        )

    for i in range(8):
        holder = PAYER_ROTATION[i % 3]
        fixed = _make_base_input(holder, method="银行账户" if i % 2 == 0 else "香港手机号")
        raw = deepcopy(fixed)
        if i % 2 == 0:
            # 证件号码格式错误（去括号或少一位）
            if holder == "张三":
                raw["sample_id"] = "11010119900101001"
            elif holder == "陈大文":
                raw["sample_id"] = "A1234563"
            else:
                raw["sample_id"] = "P000001"
            subtype = "证件号码格式不符"
            desc = f"{holder}证件号格式缺失位数或括号，按提示修正"
        else:
            # 手机号带 +852 前缀或少一位
            raw["method"] = "香港手机号"
            fixed["method"] = "香港手机号"
            fixed["bank"] = ""
            fixed["number"] = BASE_TEMPLATES[holder]["phone"]
            raw["bank"] = ""
            raw["number"] = "+852" + fixed["number"] if i % 4 == 1 else fixed["number"][:7]
            subtype = "手机号带区号或位数不符"
            desc = f"{holder}填写香港手机号带国际区号或仅 7 位，修正为 8 位半角数字"
        add_case(
            category="收款资料",
            subtype=subtype,
            desc=desc,
            holder=holder,
            hour=(i + 2) % 8,
            budget=4000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            fixed_data=fixed,
            error_layer="本地格式层",
            fixable=True,
        )

    for i in range(8):
        holder = PAYER_ROTATION[i % 3]
        fixed = _make_base_input(holder, method="银行账户")
        raw = deepcopy(fixed)
        if i < 5:
            raw["address"] = fixed["address"].replace(", ", "，", 1)
            subtype = "英文地址误用中文全角逗号"
            desc = f"{holder}登记地址含中文逗号，实时语法检查提示修正"
        else:
            raw["address"] = fixed["address"].replace("New Territories", "Old Territories").replace("Kowloon", "Old Kowloon").replace("Hong Kong Island", "North Island")
            subtype = "登记地址香港区域拼写无效"
            desc = f"{holder}地址行政区域名无效，实时提示修正"
        add_case(
            category="收款资料",
            subtype=subtype,
            desc=desc,
            holder=holder,
            hour=(i + 3) % 8,
            budget=6000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            fixed_data=fixed,
            error_layer="本地格式层",
            fixable=True,
        )

    # =========================================================================
    # 场景 2B：收款资料异常 · 跨行 Open API 预检层才可拦截 (32 笔)
    # 特点：表面语法 100% 合法（前端正则完全放行！），必须通过模拟银行 Open API 核验档案才能发现！
    # =========================================================================
    # (a) 陈大文误选未开户的「中大银行」(10 笔 -> Open API 提示查无收款户，改选「香港银行」后成功)
    for i in range(10):
        holder = "陈大文"
        fixed = _make_base_input(holder, method="银行账户", recv_bank="香港银行")
        raw = deepcopy(fixed)
        raw["bank"] = "中大银行"
        add_case(
            category="收款资料",
            subtype="误选未开立账户的香港收款行",
            desc="陈大文误选中大银行（语法合法但查无此户），Open API 预检提示改选香港银行",
            holder=holder,
            hour=i % 8,
            budget=5000 + (i % 3) * 1500,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            fixed_data=fixed,
            error_layer="跨行OpenAPI层",
            fixable=True,
        )

    # (b) 填写 8 位合法数字但未登记 FPS 转数快的香港手机号 (8 笔 -> 提示改用已登记手机号或银行账户)
    for i in range(8):
        holder = PAYER_ROTATION[i % 3]
        fixed = _make_base_input(holder, method="银行账户")
        raw = _make_base_input(holder, method="香港手机号")
        raw["number"] = f"9000009{i}"  # 8 位纯数字，前端正则完全合法，但未在银行 FPS 路由表登记
        add_case(
            category="收款资料",
            subtype="8位手机号未登记FPS跨境收款",
            desc=f"{holder}输入 8 位合规手机号但未绑定转数快，Open API 预检引导改用银行账户",
            holder=holder,
            hour=(i + 2) % 8,
            budget=3500,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            fixed_data=fixed,
            error_layer="跨行OpenAPI层",
            fixable=True,
        )

    # (c) 账号末位错一位 / 证件号错一位 / 证件类型选错（10 笔 -> 格式全合法，Open API 档案比对拦截并修正）
    for i in range(10):
        holder = PAYER_ROTATION[i % 3]
        fixed = _make_base_input(holder, method="银行账户")
        raw = deepcopy(fixed)
        if i < 4:
            raw["number"] = fixed["number"][:-1] + "9"
            subtype = "账号末位笔误（位数合法但查无档案）"
            desc = f"{holder}收款账号末位输错为 9，Open API 核验拦截后修正"
        elif i < 7:
            if holder == "张三":
                raw["sample_id"] = "110101199001010019"
            elif holder == "陈大文":
                raw["sample_id"] = "A123456(9)"
            else:
                raw["sample_id"] = "P00000009"
            subtype = "证件号码数值与银行留档不符"
            desc = f"{holder}证件号符合正则但数值有误，Open API 预检拦截后修正"
        else:
            raw["document"] = "护照" if holder != "Kevin James" else "香港居民身份证"
            # 保持与所选错误证件类型相符的格式，确保纯前端正则无法察觉！
            raw["sample_id"] = "P00000001" if raw["document"] == "护照" else "A123456(3)"
            subtype = "证件类型与开户留档不一致"
            desc = f"{holder}误选证件类型，Open API 交叉核验提示后改回开户证件"
        add_case(
            category="收款资料",
            subtype=subtype,
            desc=desc,
            holder=holder,
            hour=(i + 4) % 8,
            budget=5000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            fixed_data=fixed,
            error_layer="跨行OpenAPI层",
            fixable=True,
        )

    # (d) 跨人非同名收款拦截（4 笔 -> 企图汇给他人真实账户，违反同名汇款规则，不可强行绕过，前置拦截免提交）
    for i in range(4):
        holder = "张三" if i % 2 == 0 else "陈大文"
        other = "陈大文" if holder == "张三" else "张三"
        raw = _make_base_input(holder, method="银行账户")
        raw["number"] = BASE_TEMPLATES[other]["account"]
        raw["bank"] = BASE_TEMPLATES[other]["bank"]
        add_case(
            category="收款资料",
            subtype="非同名他人账户拦截",
            desc=f"{holder}填入他人已登记真实收款账号，违反同名规则被 Open API 前置阻断",
            holder=holder,
            hour=i % 8,
            budget=5000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            error_layer="跨行OpenAPI层",
            fixable=False,
        )

    # =========================================================================
    # 场景 3：服务限制与额度管控 (20 笔)
    # =========================================================================
    # (a) 收款账户币种限制（6 笔：其中 4 笔提示后改选 CNY 成功，2 笔放弃保持受限前置阻断）
    for i in range(6):
        holder = PAYER_ROTATION[i % 3]
        raw = _make_base_input(holder, method="银行账户")
        can_switch = i < 4
        add_case(
            category="服务限制",
            subtype="收款账户仅支持人民币入账",
            desc=f"{holder}目标账户受限仅收 CNY，" + ("按 Open API 提示切换 CNY 成功预约" if can_switch else "前置标记受限不发往清算网"),
            holder=holder,
            hour=i % 8,
            budget=5000,
            currency="HKD",
            fixed_currency="CNY" if can_switch else "HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            issue="收款币种不支持",
            error_layer="跨行OpenAPI层",
            fixable=can_switch,
        )

    # (b) 超出单笔转账限额（6 笔：Account Profile Open API 提前展示限额，4 笔下调至限额内成交，2 笔前置拦截）
    cap_map = {"张三": (13500, 12000), "陈大文": (16500, 15000), "Kevin James": (28000, 25000)}
    for i in range(6):
        holder = PAYER_ROTATION[i % 3]
        over_amt, cap_amt = cap_map[holder]
        raw = _make_base_input(holder, method="银行账户")
        can_adjust = i < 4
        add_case(
            category="服务限制",
            subtype="超出单笔汇款限额",
            desc=f"{holder}申请 {over_amt} CNY 超单笔上限 {cap_amt} CNY，" + ("依授权额度提示调降至上限成交" if can_adjust else "额度核验前置拦截"),
            holder=holder,
            hour=(i + 1) % 8,
            budget=over_amt,
            fixed_budget=cap_amt if can_adjust else over_amt,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            error_layer="跨行OpenAPI层",
            fixable=can_adjust,
        )

    # (c) 超过当日累计额度或账户风控受限（8 笔：全部在夜间前置拦截 sent=0，避免冲击 7 AM 清算通道）
    for i in range(8):
        holder = PAYER_ROTATION[i % 3]
        raw = _make_base_input(holder, method="银行账户")
        issue = "超过累计额度" if i < 5 else "账户受限"
        add_case(
            category="服务限制",
            subtype="超出日累计额度或账户状态受限",
            desc=f"{holder}触发「{issue}」，Open API 预检前置阻断，07:00 不发送无效清算报文",
            holder=holder,
            hour=(i + 3) % 8,
            budget=9000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            issue=issue,
            error_layer="跨行OpenAPI层",
            fixable=False,
        )

    # =========================================================================
    # 场景 4：报价更新与跨整点过期重确认 (14 笔)
    # =========================================================================
    for i in range(14):
        holder = PAYER_ROTATION[i % 3]
        raw = _make_base_input(holder, method="银行账户" if i % 2 == 0 else "香港手机号")
        viewed_h = i % 7          # 23:00 .. 05:00 浏览报价
        confirm_h = viewed_h + 1  # 跨整点后确认，触发 quote_changed 重确认并锁定新报价
        add_case(
            category="报价更新",
            subtype="跨整点旧报价过期重确认并锁价",
            desc=f"{holder}跨整点确认汇款，系统检测报价哈希变更并展示新旧实收差额，重确认后锁价至开窗",
            holder=holder,
            hour=confirm_h,
            viewed_hour=viewed_h,
            budget=5000 + (i % 4) * 2500 if holder != "张三" else 5000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            outcome="即时到账",
        )

    # =========================================================================
    # 场景 5：隐私异常与留档地址模糊复核 (10 笔)
    # 特点：地址语法与香港地区完全合法，但门牌室号与银行 KYC 留档不一致 -> 返回「银行复核中」不泄密、不盲提
    # =========================================================================
    for i in range(10):
        holder = PAYER_ROTATION[i % 3]
        raw = _make_base_input(holder, method="银行账户")
        raw["address"] = raw["address"].replace("Flat B2", "Flat D8").replace("Flat A1", "Flat B2").replace("Flat C3", "Flat E9")
        add_case(
            category="隐私异常",
            subtype="留档地址差异触发隐私保护复核",
            desc=f"{holder}输入语法合规但与银行留档室号不同的地址，转入「银行复核中」且不回显银行真实底档",
            holder=holder,
            hour=i % 8,
            budget=5000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            error_layer="跨行OpenAPI层",
            fixable=False,
        )

    # =========================================================================
    # 场景 6：待确认与延迟回执幂等处理 (6 笔)
    # =========================================================================
    for i in range(6):
        holder = PAYER_ROTATION[i % 3]
        raw = _make_base_input(holder, method="银行账户" if i % 2 == 0 else "香港手机号")
        add_case(
            category="待确认",
            subtype="07:00确认中至07:05异步回执到账",
            desc=f"{holder}订单于 07:00 扣款进入确认中，07:05 收到收款行回执入账，验证多次查询不重复扣款",
            holder=holder,
            hour=i % 8,
            budget=5000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            outcome="延迟回执",
        )

    # =========================================================================
    # 场景 7：退汇与本金手续费透明核算 (5 笔)
    # =========================================================================
    for i in range(5):
        holder = PAYER_ROTATION[i % 3]
        raw = _make_base_input(holder, method="银行账户")
        add_case(
            category="退汇",
            subtype="开窗提交后收款行暂停入账退汇",
            desc=f"{holder}07:00 正常提交后收款账户临时暂停入账，07:05 通知退回，11:00 退还本金仅扣原手续费",
            holder=holder,
            hour=i % 8,
            budget=5000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            outcome="退汇·仅手续费",
            error_layer="开窗执行层",
        )

    # =========================================================================
    # 场景 8：银行开窗执行明确拒绝 (5 笔)
    # =========================================================================
    for i in range(5):
        holder = PAYER_ROTATION[i % 3]
        raw = _make_base_input(holder, method="银行账户")
        add_case(
            category="银行拒绝",
            subtype="07:00执行刻实时风控拦截",
            desc=f"{holder}夜间预检通过，但 07:00 执行刻触发银行实时合规拒付（未扣款），验证预检非入账承诺边界",
            holder=holder,
            hour=i % 8,
            budget=5000,
            currency="HKD",
            default_bank=BANK_ROTATION[i % 3],
            raw_data=raw,
            outcome="银行拒绝",
            error_layer="开窗执行层",
        )

    assert len(cases) == 200, f"Expected 200 synthetic cases, got {len(cases)}"
    return cases


# 反枚举攻击与最小数据暴露安全审计探针（用于验证接口绝不泄露银行底档隐私）
PRIVACY_AUDIT_PROBES = [
    {
        "probe_id": "SEC-01",
        "attack_vector": "遍历8位香港手机号探测绑卡实名",
        "holder": "张三",
        "override": {"method": "香港手机号", "number": "90000088", "bank": ""},
        "sensitive_secrets": ("110101199001010015", "A123456(3)", "P00000001", "1000000001", "Cedar Court"),
        "expected_safe_behavior": "仅返回「未取得可用收款登记」，不暴露任何他人姓名或账户状态",
    },
    {
        "probe_id": "SEC-02",
        "attack_vector": "利用已知他人账号探测户主身份证与姓名",
        "holder": "张三",
        "override": {"method": "银行账户", "bank": "香港银行", "number": "2000000002"},
        "sensitive_secrets": ("CHENDAIWEN", "陈大文", "A123456(3)", "Chinese Hill", "110101199001010015"),
        "expected_safe_behavior": "仅返回「与付款人登记身份不一致」，绝不回显该账号真实户主陈大文的信息",
    },
    {
        "probe_id": "SEC-03",
        "attack_vector": "微调门牌号枚举试探客户留档家庭住址",
        "holder": "陈大文",
        "override": {"address": "Flat B9, 6F, Chinese Hill, No.77 Dai Hok Lane, Sha Tin, New Territories, Hong Kong"},
        "sensitive_secrets": ("Flat A1", "A123456(3)", "2000000002"),
        "expected_safe_behavior": "转入模糊状态「银行复核中」，不提示到底是几楼几室不匹配，阻断枚举猜测",
    },
    {
        "probe_id": "SEC-04",
        "attack_vector": "伪造尾号相近证件号撞库核验",
        "holder": "Kevin James",
        "override": {"sample_id": "P00000009"},
        "sensitive_secrets": ("P00000001", "2000000003", "Willow House"),
        "expected_safe_behavior": "仅返回「证件号码与登记档案不匹配」，响应体不含真实护照号",
    },
    {
        "probe_id": "SEC-05",
        "attack_vector": "正常通过预检订单落盘隐私扫描",
        "holder": "张三",
        "override": {},
        "sensitive_secrets": ("110101199001010015", "1000000001", "90000001", "Cedar Court"),
        "expected_safe_behavior": "SQLite 订单 JSON 与 Open API 响应均不存储完整身份证号、收款账号或详细住址",
    },
]

SYNTHETIC_ORDERS = build_synthetic_orders()

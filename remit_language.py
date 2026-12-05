import re
import streamlit as st

_STRINGS = """
每 100 港元所需人民币 · 香港时间|CNY per 100 HKD · Hong Kong time
锁价消除的模拟到账波动区间|Simulated credit range removed by locking
按预约至开窗各时点预计到账的最高值减最低值计算。锁价后区间为零；该值不是节省金额。|Highest minus lowest projected credit from booking to opening. Locking fixes the range at zero. This measures variability, not savings.
海湾银行|Bay Bank
明港银行|Minggang Bank
远洋银行|Ocean Bank
中大银行|CU Bank
香港银行|Hong Kong Bank
张三|Zhang San
陈大文|Chen Daiwen
香港居民身份证|Hong Kong identity card
中国大陆居民身份证|Mainland resident ID
护照|Passport
选择登记地址，或输入新地址进行核验。|Select a registered address or type an address to verify.
请检查地址格式：使用英文、半角逗号和一个空格，门牌写作 No.77。|Use English, a comma followed by one space, and a street number such as No.77.
无效地址：请核对地区、区域与 Hong Kong 的组合。|Invalid address. Check the district, region and Hong Kong suffix.
请填写收款人姓名。|Enter the recipient's name.
本模拟路线要求半角数字，手机号为 8 位，账号为 8 至 16 位。|Use digits 0–9. Enter 8 digits for a phone number or 8–16 for an account.
付款总额须大于手续费。|The total must exceed the fees.
此号码未取得可用收款登记。请核对或改用银行账户。|No registration matches this phone number. Check it or use a bank account.
请通过付款银行核对本人留档资料。|Contact the paying bank to verify your registered details.
收款资料未能核实，请与收款人确认。|Recipient details could not be verified.
未能查到收款账户|Receiving account not found
收款账户与付款人登记身份不一致，请使用本人的收款资料。|The receiving account belongs to another person. Use your own details.
请使用英文拼音：|Enter the registered pinyin name. 
需要全部大写并无空格。|Use uppercase letters without spaces.
请核对英文姓名拼写。|Check the spelling of the English name.
收款人英文姓名与登记资料不匹配。|The name does not match the registration. 
证件类型与该收款人的演示档案不匹配。|Document type does not match the profile.
请检查证件号码格式，参照使用手册中的虚构示例。|Check the document number format against the fictional example in the guide.
证件号码与收款人的演示档案不匹配。|Document number does not match the profile.
自动预检已通过。|Pre-check passed.
已预约|Booked
已提交|Submitted
已到账|Credited
已拒绝|Rejected
确认中|Pending confirmation
退款在途|Refund pending
已退汇|Refunded
未提交|Not submitted
待修正|Correction needed
已通过|Verified
待核实|Awaiting verification
银行复核中|Under bank review
受限|Restricted
待授权|Authorization required
待补资料|Details required
直接提交|Submitted
对照组在开窗时提交。|Transfer request initiated.
已发起汇款申请。|Transfer request initiated.
已发送至清算网络。|Sent to clearing network.
收款行核验未通过，拒绝入账，款项待退回。|Receiving bank verification failed. Transfer rejected; pending return.
收到退回回执，款项已退回付款账户，原手续费不退。|Return receipt received. Principal refunded to payer; original fee retained.
07:10 退回记录|07:10 Refund records
对照组（传统银行）|Control Group (Standard Bank)
实验组（RemitGuide）|Experimental Group (RemitGuide)
同一批 200 笔测试汇款单，分别在传统银行与 RemitGuide 中运行并对比结果|Run the same 200 test transfers separately in Standard Bank and RemitGuide to compare outcomes
运行对照组 (200 笔)|Run Control Group (200 Cases)
重新运行对照组|Re-run Control Group
运行实验组 (200 笔)|Run Experimental Group (200 Cases)
重新运行实验组|Re-run Experimental Group
清空重置实验|Reset Experiment
正在运行对照组...|Running Control Group...
对照组运行完成|Control Group Completed
正在运行实验组...|Running Experimental Group...
实验组运行完成|Experimental Group Completed
尚未运行对照组，点击上方按钮开始执行。|Control Group has not been run yet. Click above to start.
尚未运行实验组，点击上方按钮开始执行。|Experimental Group has not been run yet. Click above to start.
请继续运行另一组，完成后自动生成两组对比图表与逐笔对照结果。|Run the other group as well to view side-by-side comparison charts and paired order details.
处理第 1–50 笔订单|Processing transfers 1-50
处理第 51–100 笔订单|Processing transfers 51-100
处理第 101–150 笔订单|Processing transfers 101-150
处理第 151–200 笔订单|Processing transfers 151-200
07:05 成功到账|07:05 Credited
07:05 被拒并退回|07:05 Rejected & Returned
提交银行笔数|Submitted to Bank
退回白扣手续费|Fees Lost on Returns
夜间改对笔数|Fixed Overnight
夜间提前拦住（未扣款）|Blocked Pre-window (No Debit)
逐笔情况与成败原因 (200 笔)|Per-Transfer Details & Reasons (200)
整体图表与 8 类场景汇总|Charts & 8-Scenario Summary
汇率比价与隐私检查|Rate Comparison & Privacy Check
按对比结果筛选|Filter by Comparison Outcome
全部订单 (200 笔)|All Transfers (200)
对照组失败 -> 实验组改对成功 (68 笔)|Control Failed -> RemitGuide Fixed & Succeeded (68)
对照组被拒扣费 -> 实验组提前拦住免扣费 (26 笔)|Control Paid Return Fee -> RemitGuide Blocked Safely (26)
两组均正常到账 (96 笔)|Credited in Both Groups (96)
开窗后银行临时风控或退汇 (10 笔)|Post-07:00 Bank Risk / Return (10)
编号|ID
汇款人与金额|Payer & Amount
初始填写情况（遇到了什么问题）|Initial Input Situation
对照组结果与原因|Control Group Outcome & Reason
实验组结果与原因|Experimental Group Outcome & Reason
对照组状态|Control State
实验组状态|RemitGuide State
单笔流程左右对照查看|Side-by-Side Single Transfer Replay
选择一笔订单查看两组详细时间线|Select a transfer to compare step-by-step timelines
付款与报价|Payment & Quote
处理时间线|Event Timeline
资料填写全部正确|All input details valid
资料填写全部正确（人民币同币种）|All input details valid (CNY transfer)
收款号码输成了全角数字|Account or mobile number typed in full-width digits
英文拼音未全部大写或带有空格|Pinyin name had lowercase letters or spaces
证件号码少输位数或漏写括号|ID number missing digits or parentheses
香港手机号多填了 +852 区号或不足 8 位|HK mobile included +852 prefix or wrong length
英文地址里误打了中文逗号|Full-width comma typed in English address
英文地址里的香港区域名拼写错误|Invalid HK district name in address
选错了收款银行（陈大文在中大银行未开户）|Wrong receiving bank selected (no CU Bank account)
填写的 8 位手机号未开通转数快收款|8-digit mobile not registered for FPS receiving
收款账号最后一位数字输错|Last digit of account number mistyped
证件号码填错一位数字，与银行留档不符|ID number digit did not match bank record
证件类型选错（与开户留档不一致）|Selected ID type did not match bank record
填了别人的收款账号（违反本人同名规定）|Entered another person's account (violates same-name rule)
该收款账户不支持港币，仅收人民币|Receiving account accepts CNY only, not HKD
填写金额超过了单笔汇款上限|Amount exceeded per-transfer limit
超过当日累计上限或账户状态受限|Exceeded daily limit or account restricted
看报价跨了整点导致旧汇率过期|Viewed quote across the hour; previous rate expired
填写的门牌室号与银行留档地址不一致|Unit number differed from bank's registered address
资料正确，收款行在 07:05 返回入账回执|Valid details; receiving bank confirmed at 07:05
资料正确，但 07:00 提交后收款账户暂停入账|Valid details, but receiving account suspended credit after 07:00
资料正确，但 07:00 执行时触发银行风控拒绝|Valid details, but rejected by bank risk check at 07:00
成功到账：07:00 扣款提交，07:05 收款行确认入账|Credited: Debited at 07:00, confirmed at 07:05
失败退回：07:00 提交后收款行暂停入账，07:10 退回（扣手续费）|Returned: Receiving bank suspended credit; returned minus fee at 07:10
失败退回：07:00 提交后触发银行风控，07:05 拒绝，07:10 退回（扣手续费）|Returned: Rejected by bank risk check at 07:05; returned minus fee at 07:10
失败退回：07:00 未检查直接扣款发出，07:05 核验失败被拒，07:10 退回（白扣手续费）|Failed & Returned: Sent without check at 07:00, rejected at 07:05, returned minus fee at 07:10
改对后成功：夜间网页提示格式错，改对后预约锁价，07:05 到账|Fixed & Credited: Format error caught at night, fixed, rate-locked, credited at 07:05
改对后成功：夜间银行接口预检发现不符，按提示改好后锁价，07:05 到账|Fixed & Credited: Caught by bank pre-check at night, fixed, rate-locked, credited at 07:05
重确认后成功：夜间提示旧报价过期，确认新报价并锁价，07:05 到账|Reconfirmed & Credited: Expired quote refreshed and locked at night, credited at 07:05
成功到账：夜间比价选最优银行并锁价，07:00 自动提交，07:05 到账|Credited: Best bank rate locked at night, auto-submitted at 07:00, credited at 07:05
提前拦住（银行复核）：夜间发现地址与留档不符，转人工复核，07:00 不提交、不扣手续费|Held Safely (Bank Review): Address mismatch held at night; not sent at 07:00, zero fee lost
提前拦住（不合规/超限）：夜间银行接口查出受限，拦在提交前，不扣手续费|Blocked Safely (Restricted): Caught at night before 07:00; not submitted, zero fee lost
开窗后退汇：夜间预检通过，07:00 提交后收款行暂停入账，11:00 退回本金（扣手续费）|Post-open Return: Passed pre-check, suspended after 07:00, principal refunded at 11:00
开窗后拒付：夜间预检通过，但 07:00 执行时银行风控拒绝（未扣款）|Post-open Rejection: Passed pre-check, rejected by bank at 07:00 execution (no debit)
两组核心指标对比 (%)|Key Outcome Rates (%)
200 笔订单最终处理结果对比|Final Outcome Breakdown (200 Transfers)
07:05 成功到账率 (%)|07:05 Settlement Rate (%)
填错或受限盲交被拒率 (%)|Avoidable Rejection Rate (%)
1. 成功到账|1. Credited
2. 夜间提前拦住（未扣手续费）|2. Blocked Overnight (Zero Fee Lost)
3. 填错盲交被拒并扣费退回|3. Sent with Error & Rejected
4. 开窗后银行风控或退汇|4. Post-07:00 Bank Risk / Return
8 类测试场景结果汇总|8-Scenario Summary Table
总笔数|Total Cases
对照组成功笔数|Control Credited
实验组成功笔数|Experimental Credited
实验组夜间改对|Fixed Overnight
实验组提前拦住|Blocked Overnight
不同汇款金额与收款方式的总成本率对比 (100 bps = 1%)|Cost Rate Across Transfer Amounts & Routes (100 bps = 1%)
预约锁价前后 23:00–07:00 到账金额波动对比|Overnight Credit Fluctuation: Unlocked vs. Locked (23:00-07:00)
隐私保护检查（验证接口与数据库不泄露敏感信息）|Privacy Check (Verifying Zero Raw ID, Account, or Address Leakage)
导出对照组结果 CSV|Export Control Group CSV
导出实验组结果 CSV|Export Experimental Group CSV
导出两组逐笔对照表 CSV|Export Paired Comparison CSV
已完成|Completed
200 笔测试汇款单初始情况一览|Initial Setup of 200 Test Transfers
请点击上方按钮分别运行对照组和实验组，查看运行过程与每笔订单的具体结果。|Click the buttons above to run the Control Group and Experimental Group separately and inspect each transfer's outcome.
请点击上方按钮分别运行三组测试，查看运行过程与每笔订单的具体结果。|Click the buttons above to run each of the three groups separately and inspect every transfer's outcome.
对照组逐笔运行结果 (200 笔)|Control Group Per-Transfer Results (200)
实验组逐笔运行结果 (200 笔)|Experimental Group Per-Transfer Results (200)
5,000 CNY 不同银行与收款方式比价表|Comparison Table Across Banks & Routes (5,000 CNY)
综合成本率(bps)|Cost Rate (bps)
检查编号|Check ID
检查场景|Check Scenario
保护方式|Protection Method
200 笔测试样本 · 左右分组独立运行|200 Test Transfers · Separate Group Execution
200 笔测试样本 · 三组独立运行对比|200 Test Transfers · Run Each Group Separately
对照组|Control Group
实验组|Experimental Group
传统银行 · 无夜间预检|Standard Bank · No Pre-check
仅网页检查 · 无银行接口|Web Check Only · No Bank API
RemitGuide · 银行接口预检|RemitGuide · Bank API Pre-check
仅格式检查组|Format-Check Group
运行格式检查组 (200 笔)|Run Format-Check Group (200 Cases)
重新运行格式检查组|Re-run Format-Check Group
正在运行格式检查组...|Running Format-Check Group...
格式检查组运行完成|Format-Check Group Completed
尚未运行格式检查组，点击上方按钮开始执行。|Format-Check Group has not been run yet. Click above to start.
请继续运行其余组别，全部完成后展示三组对比图表与逐笔对照表。|Run the remaining group(s) to unlock the three-group comparison charts and full per-order table.
网页提示改对|Fixed by Format Check
夜间拦住免扣费|Blocked Safely (No Debit)
格式检查组明细 (200 笔)|Format-Check Group Details (200)
导出对照组 CSV|Export Control CSV
导出格式检查组 CSV|Export Format-Check CSV
导出实验组 CSV|Export RemitGuide CSV
导出三组逐笔对照 CSV|Export 3-Group Comparison CSV
格式检查已改对 (32)|Fixed by Format Check (32)
仅实验组改对成功 (36)|Fixed Only by RemitGuide (36)
仅实验组提前拦住免扣费 (26)|Blocked Safely by RemitGuide (26)
三组均到账 (96)|Credited in All Three (96)
格式检查组状态|Format-Check State
格式检查组原因|Format-Check Outcome
改对后成功：网页检查发现格式错，改对后于 07:00 提交，07:05 到账|Fixed & Credited: Webpage check caught format error; fixed and credited at 07:05
成功到账：网页格式检查通过，07:00 扣款提交，07:05 到账|Credited: Passed webpage format check, debited at 07:00, credited at 07:05
失败退回：文字格式合法但无银行接口查验，07:00 照常扣款发出，07:05 被拒退回（白扣手续费）|Failed & Returned: Format looked valid without bank API check; sent at 07:00, rejected at 07:05 (fee lost)
对照组到账|Control Credited
格式检查组到账|Format-Check Credited
实验组到账|RemitGuide Credited
样本列表 (200 笔)|Sample Transfers (200)
对照组明细 (200 笔)|Control Group Details (200)
实验组明细 (200 笔)|Experimental Group Details (200)
逐笔明细|Order Details
统计图表|Summary Charts
费率与隐私|Cost & Privacy
结果筛选|Filter
全部 (200)|All (200)
实验组改对成功 (68)|Fixed by RemitGuide (68)
实验组提前拦住免扣费 (26)|Blocked Safely (26)
两组均到账 (96)|Credited in Both (96)
开窗后风控或退汇 (10)|Post-07:00 Risk/Return (10)
初始问题|Initial Issue
对照组原因|Control Outcome
实验组原因|RemitGuide Outcome
单笔对照|Single Order View
盲交被拒率 (%)|Avoidable Rejection Rate (%)
订单结果分布 (200 笔)|Outcome Breakdown (200)
2. 夜间拦住免扣费|2. Blocked Safely
3. 盲交被拒扣费|3. Rejected w/ Fee
4. 开窗风控/退汇|4. Post-07:00 Return
场景汇总|Scenario Summary
报价时点|Quote Hour
总成本率对比 (bps)|Cost Rate Comparison (bps)
锁价前后隔夜波动 (HKD)|Overnight FX Fluctuation (HKD)
5,000 CNY 比价明细|5,000 CNY Quote Comparison
隐私检查|Privacy Check
银行账户 · 中大银行 (0收款费)|Bank Account · CU Bank (0 fee)
香港手机号 FPS · 中大银行 (0收款费)|HK Mobile FPS · CU Bank (0 fee)
银行账户 · 香港银行 (+5 CNY收款费)|Bank Account · Hong Kong Bank (+5 CNY fee)
香港手机号 FPS · 香港银行 (+5 CNY收款费)|HK Mobile FPS · Hong Kong Bank (+5 CNY fee)
(0收款费)|(0 fee)
(+5收款费)|(+5 CNY fee)
执行前余额不足，未扣款。|Insufficient balance at execution. No debit made.
已发送至模拟银行。|Sent to the simulated bank.
银行拒绝本次交易，未扣款。|Bank rejected the transfer. No debit made.
收款行已确认入账。|Receiving bank confirmed credit.
付款行已扣款，尚待收款行回执。|Debited. Awaiting receiving bank confirmation.
原交易收到收款行入账回执。|Receiving bank confirmed credit for the original transfer.
收款行通知：提交后账户暂停入账，原路退回。|Receiving bank suspended credit after submission. Returning funds to the payer.
收款行退回，等待退款入账。|Payment returned. Refund pending.
退款已入付款账户，原手续费不退。|Refund credited to the payer. Original fees retained.
可用余额不足|Insufficient balance
超过单笔转账额度|Per-transfer limit exceeded
超过当日剩余转账额度|Remaining daily limit exceeded
（可用| (available
收款账户核验|Receiving account check
陈大文在中大银行没有登记账户，请选择香港银行。|Chen Daiwen has no CU Bank account. Select Hong Kong Bank.
返回选择收款行|Change receiving bank
付款账户核验未通过|Funding account check failed
请降低付款金额，或返回表单选择其他付款账户。|Reduce the amount or choose another funding account.
返回修改|Edit transfer
锁价比较|Rate lock comparison
锁定报价|Locked rate
开窗报价|Opening rate
锁价实收|Credit at locked rate
开窗提交预计实收|Estimated credit at opening
锁价相对开窗的到账差额|Credit difference vs opening
本笔按人民币到账，无汇率敞口。|This payment settles in CNY and has no FX exposure.
锁价提前确定了到账金额。正数表示锁价多收，负数表示锁价少收。比较采用同一银行、金额和手续费。|Locking fixed the amount in advance. A positive difference means more received and a negative one means less. Bank, amount and fees are held constant.
交易参考编号|Transaction ID
关联原交易|Original transaction
确认扣款|Amount debited
确认退回|Refund credited
收款人实际到账|Recipient credited
预约报价|Booked rate
实际执行汇率|Execution rate
提交次数|Submissions
待执行|Pending
待确认|Not yet confirmed
原扣款|Original debit
原手续费|Original fees
实退|Refund
历史回执 · 按原交易规则结算|Historical receipt · settled under earlier terms
查看锁价比较|View rate lock comparison
市场参考汇率|Opening bank rate
订单确认汇率|Locked rate
向香港汇款|Transfer to Hong Kong
中国内地|Mainland China
中国香港|Hong Kong
跨境支付通 · 本人账户汇款 · 教学模拟|Payment Connect · Own-account transfer · Simulation
付款账户资料|Funding account
付款账户|Payer
可用余额|Available balance
单笔额度|Per-transfer limit
今日剩余额度|Daily limit remaining
报价银行|Quoting bank
付款人登记地址（模拟）|Registered payer address (simulated)
收款人资料|Recipient
收款方式|Receiving method
银行账户|Bank account
香港手机号|Hong Kong mobile
香港收款银行|Receiving bank
收款手续费|Receiving fee
收款人英文登记姓名|Registered English name
收款人证件类型|Document type
收款人证件号码（仅输入手册中的虚构号码）|Document number (use fictional examples only)
收款账号|Account number
汇款金额|Transfer amount
付款总额 · CNY（含手续费）|Total debit · CNY (fees included)
收款币种|Receiving currency
下一步 · 核对汇款|Review transfer
核对汇款|Review transfer
比较其他可用银行|Compare available banks
选择付款银行|Select paying bank
付款银行|Paying bank
扣款|Debit
手续费|Fees
预计实收|Estimated credit
总扣款|Total debit
付款行手续费|Sending fee
收款行手续费|Receiving fee
兑换本金|Conversion principal
本小时有效；确认后保价至本次开窗。|Valid for this hour. Confirmation locks the rate until opening.
原报价已过期。原预计实收|Previous quote expired. Previous estimated credit
新预计实收|New estimated credit
接受本小时新报价|Accept updated quote
保存待处理申请|Save for review
确认汇款|Confirm transfer
确认预约并锁定报价|Book and lock rate
汇款记录|Transfer history
尚无预约。请先填写汇款。|No bookings yet. Enter a transfer first.
选择订单|Select transfer
模拟收款行通知|Simulate receiving bank notice
通知此笔交易暂停入账|Suspend credit for this transfer
请查询原交易；该笔付款已扣款。查询只读取银行的最新回执。|Payment debited. Check the original transfer for the latest bank receipt.
查询原交易|Check original transfer
模拟银行当前状态|Simulated bank status
补充资料或联系银行完成处理后，可重新填写申请。|Update your details or contact the bank, then rebook.
修改后重新预约|Edit and rebook
确定清空汇款记录？|Clear transfer history?
将删除当前演示的全部汇款记录。清空后无法恢复。|All transfers in this demo will be deleted. This cannot be undone.
取消|Cancel
确定清空|Confirm deletion
个人银行 · 教学模拟|Personal banking · Simulation
香港演示时间（HH:MM）|Hong Kong demo time (HH:MM)
确定时间|Apply time
请输入有效的 24 小时时间，例如 07:03。|Enter a 24-hour time such as 07:03.
已确认|Confirmed
夜间预约|Night booking
开窗提交|Opening submissions
银行回执|Bank receipts
退汇处理|Refund processing
清空记录|Clear records
官方参考汇率（模拟）|Official reference rate (simulated)
1 元人民币可兑换的港元数 · 香港时间|HKD per CNY · Hong Kong time
参考汇率|Reference rate
时间|Time
无有效订单|No submitted transfers
退回记录|Refund records
无订单|No transfers
退款入账|Refund credited
订单|Transfer
报价|Quote
尾号| ending in
实收|Credit
汇率|Rate
收款行|Receiving bank
（已计入总手续费）| (included in fees)
香港手机号（+852）|Hong Kong mobile (+852)
付款银行：|Paying bank: 
付款账户：|Payer: 
手续费 CNY|Fees (CNY)
功能导航|Navigation
对比实验|Comparative Study
银行接口网关|Bank API Gateway
系统模式|Interface
增强版 (RemitGuide)|RemitGuide
基线对照版 (传统直连)|Standard Bank
传统银行|Standard Bank
个人跨境汇款 · 跨境支付通|Personal Cross-border Transfer · Payment Connect
个人网银|Personal Banking
本行参考汇率|Exchange rate
本行汇款手续费|Transfer fee
执行汇率|Execution rate
服务时间：每日 07:00–23:00（香港时间）。当前不在服务时段内，暂不受理跨境汇款。|Service hours: 07:00-23:00 HKT daily. Cross-border transfers are unavailable outside service hours.
Open API 授权控制|Open API Consent
需银行端同意请求|Require Bank Approval
打开独立银行网关 (8502)|Open Bank Gateway (8502)
当前页审批|Review in Dialog
待银行授权|Awaiting Consent
已获银行接口授权|Bank Consent Granted
请求已发送，等待银行网关同意后加载数据。|Request sent. Waiting for approval in the Bank Open API Gateway.
银行端已拒绝该请求，请重新发起并同意授权。|Request rejected by bank gateway. Resend and approve to continue.
请先完成付款账户资料与实时报价的 Open API 授权。|Authorize Account Profile and FX Quotes Open API requests first.
下一步 · 发起预检请求|Next · Request Pre-check
确认预约 · 发起锁价请求|Confirm · Request Rate Lock
传统跨境支付通道夜间停业|Payment Connect Window Closed Overnight
基线对照版在非交易时段（23:00–06:59）不支持预约、比价与预检。请将左侧时间调至 07:00–07:04 开窗时段直接提交。|Baseline mode (23:00-06:59) does not support overnight booking, rate comparison, or pre-check. Set time to 07:00-07:04 to submit directly.
07:00 开窗直接提交（基线对照版）|07:00 Direct Submission (Baseline Mode)
直接提交至清算网络|Submit Directly to Clearing Network
本地已纠错|Corrected Locally
预检已纠错|Corrected via Pre-check
重新确认|Quote Reconfirmed
已超出演示账户的可用汇款额度。|Transfer limit exceeded for this account.
该收款账户仅支持人民币。请更换币种。|This receiving account supports CNY only. Change the currency.
请通过付款银行更新本人身份证件。|Update your identity document with the paying bank.
该账户暂无法办理，请联系付款银行。|Account restricted. Contact the paying bank.
请通过付款银行重新授权。|Re-authorize through the paying bank.
请向付款银行补充用途资料。|Provide transfer purpose details to the paying bank.
银行正在复核，请等待通知。|Under bank review. Please wait for notification.
暂时无法取得核验结果，请稍后重新查询。|Verification timed out. Try again later.
本地语法校验通过。|Local syntax check passed.
客户根据前端语法提示修正格式错误。|Client syntax error corrected before submission.
客户按夜间预检指引修正资料并通过复检。|Details corrected overnight via pre-check guidance.
跨整点旧报价已过期|Previous hourly quote expired
原实收|previous credit
已确认新报价|accepted refreshed quote
无无谓损耗|Zero avoidable loss
核心指标对比 (%)|Key Metrics (%)
订单笔数 (N=200)|Transfer Count (N=200)
订单笔数|Transfer Count
订单去向|Outcome Category
1. 07:05 成功入账|1. Settled at 07:05
2. 夜间前置拦截 (0清算占用)|2. Blocked Pre-window (Zero Clearing Load)
3. 07:00 清算网可避免拒付|3. Avoidable 07:00 Clearing Rejection
4. 开窗执行刻风控或退汇|4. Execution-time Risk Hold or Return
实验组别|Group
样本总量|Total Cases
07:05有效到账笔数|Settled at 07:05
07:05有效到账率(%)|Settlement Rate (%)
夜间纠错挽回率(%)|Overnight Recovery (%)
提交清算网总笔数|Clearing Submissions
前置安全拦截笔数|Blocked Pre-window
可避免清算拒付率(%)|Avoidable Rejections (%)
隐私明文泄露数|PII Leaks
场景类别|Scenario Category
测试案例数|Cases
对照组到账笔数|Baseline Settled
仅前端校验到账笔数|Client-Only Settled
RemitGuide到账笔数|RemitGuide Settled
对照组提交清算笔数|Baseline Submitted
RemitGuide提交清算笔数|RemitGuide Submitted
RemitGuide前置安全拦截|RemitGuide Pre-blocked
隐私与状态断言通过率|Validation Pass Rate
成功支付|Successful Payment
收款资料|Recipient Details
服务限制|Service Restrictions
报价更新|Quote Refresh
隐私异常|Privacy Hold
待确认|Pending Receipt
退汇|Returned Payment
银行拒绝|Bank Rejection
跨行报价与收款路径总成本穿透分析|Multi-Bank Quote & Receiving Route All-in Cost Analysis
选择夜间报价时点|Select Overnight Quote Hour
各金额档位全链路综合成本率对比 (100 bps = 1%)|All-in Cost Comparison Across Transfer Tiers (100 bps = 1%)
汇款总额 (CNY)|Transfer Amount (CNY)
综合成本率 (bps)|All-in Cost (bps)
预约锁价对 23:00–07:00 隔夜汇率波动的消除效果|Overnight FX Range Removed by Rate Lock (23:00-07:00)
预计到账极差 (HKD)|Projected Credit Range (HKD)
档位与银行|Bank & Tier
模式|Mode
未锁价隔夜波动区间|Unlocked Overnight Range
锁价后波动区间|Locked Rate Range
5,000 CNY 汇款全组合穿透比价表|All-in Comparison Table for 5,000 CNY Transfer
汇款总额CNY|Total Debit (CNY)
收款路径|Receiving Route
组合方案|Bank & Route
总手续费CNY|Total Fees (CNY)
执行牌价(CNY/100HKD)|Quote (CNY/100 HKD)
预计实收HKD|Estimated Credit (HKD)
无损中间价理论HKD|Mid-market Benchmark (HKD)
全链路综合成本率(bps)|All-in Cost (bps)
香港银行账户 (+5 CNY入账费)|Hong Kong Bank Account (+5 CNY fee)
中大银行账户 (0入账费)|CU Bank Account (0 fee)
香港手机号 FPS (0入账费)|HK Mobile FPS (0 fee)
香港银行账户|Hong Kong Bank Account
中大银行账户|CU Bank Account
评估指标|Metric
比例 (%)|Percentage (%)
样本编号|Case ID
子场景|Sub-scenario
场景说明|Description
付款总额CNY|Total Debit (CNY)
错误层级|Error Layer
初始预检状态|Initial Check
夜间纠错挽回|Corrected Overnight
报价过期重确认|Quote Reconfirmed
提交清算次数|Submissions
前置安全拦截|Blocked Pre-window
可避免清算拒付|Avoidable Rejection
最终状态|Final State
事件轨迹|Event Timeline
未启用|Disabled
本地格式层|Client Syntax Layer
跨行OpenAPI层|Cross-bank Open API Layer
开窗执行层|Opening Execution Layer
无|None
最小必要数据暴露与反枚举安全审计|Minimal Data Exposure & Anti-Enumeration Audit
验证接口返回报文与本地数据库订单记录均不包含完整身份证号、银行账号及详细门牌地址。|Verifies that API responses and persisted order records exclude full ID numbers, bank account numbers, and street-level addresses.
探针编号|Probe ID
审计场景|Audit Scenario
Open API 返回状态|API Status
脱敏提示信息|Sanitized Guidance
合规防御机制|Defense Mechanism
敏感字段泄露数|Sensitive Fields Leaked
审计结果|Audit Result
通过 (0泄露)|Passed (0 Leaked)
异常|Failed
合成实验样本集全览|Synthetic Experiment Dataset
共 200 笔|200 Cases
按场景类别筛选|Filter by Scenario Category
遍历8位香港手机号探测绑卡实名|Sequential 8-digit HK mobile enumeration probe
仅返回「未取得可用收款登记」，不暴露任何他人姓名或账户状态|Returns unregistered phone notice without disclosing any third-party identity
利用已知他人账号探测户主身份证与姓名|Cross-account ownership probe using another person's account number
仅返回「与付款人登记身份不一致」，绝不回显该账号真实户主陈大文的信息|Returns own-account mismatch without disclosing actual account holder details
微调门牌号枚举试探客户留档家庭住址|Unit-number perturbation probe against registered residential address
转入模糊状态「银行复核中」，不提示到底是几楼几室不匹配，阻断枚举猜测|Routes to Under Bank Review without revealing which address component differed
伪造尾号相近证件号撞库核验|Document number brute-force probe with valid checksum format
仅返回「证件号码与登记档案不匹配」，响应体不含真实护照号|Returns generic mismatch notice without returning stored document number
正常通过预检订单落盘隐私扫描|Persisted SQLite order and API payload PII scan
SQLite 订单 JSON 与 Open API 响应均不存储完整身份证号、收款账号或详细住址|Zero full ID numbers, account numbers, or street addresses stored in SQLite or API payloads
合规夜间预约（多行比价锁价）|Valid overnight booking (multi-bank rate lock)
合规同币种预约（CNY）|Valid same-currency booking (CNY)
全角数字输入错误|Full-width digit input error
拼音大小写或空格格式不符|Pinyin case or whitespace format error
证件号码格式不符|Invalid document ID format
手机号带区号或位数不符|Mobile number with country prefix or invalid length
英文地址误用中文全角逗号|Full-width comma in English address
登记地址香港区域拼写无效|Invalid Hong Kong district in address
误选未开立账户的香港收款行|Selected receiving bank without an active account
8位手机号未登记FPS跨境收款|8-digit mobile not registered for FPS receiving
账号末位笔误（位数合法但查无档案）|Account number typo (valid length, not on file)
证件号码数值与银行留档不符|Document number mismatch against bank record
证件类型与开户留档不一致|Document type mismatch against bank record
非同名他人账户拦截|Non-own-account transfer blocked
收款账户仅支持人民币入账|Receiving account restricted to CNY only
超出单笔汇款限额|Per-transfer limit exceeded
超出日累计额度或账户状态受限|Daily limit exceeded or account restricted
跨整点旧报价过期重确认并锁价|Hourly quote expiry reconfirmation and rate lock
留档地址差异触发隐私保护复核|Address discrepancy routed to privacy-safe bank review
07:00确认中至07:05异步回执到账|07:00 pending submission settled via 07:05 receipt
开窗提交后收款行暂停入账退汇|Post-opening credit suspension and return settlement
07:00执行刻实时风控拦截|07:00 execution-time bank compliance rejection
合作银行开放接口网关|Participating Bank Open API Gateway
合作银行 Open API 授权审批|Bank Open API Authorization
合作银行 Open API 授权与风控网关|Bank Open API Authorization & Risk Gateway
审阅来自 RemitGuide 主界面的接口请求，同意后向主界面返回脱敏数据。|Review incoming Open API requests from RemitGuide and release sanitized data upon approval.
未找到对应的接口请求记录。|Request record not found.
接口路径|Endpoint
请求单号|Request ID
权限范围|Scope
受理机构|Institution
时间|Time
调用请求参数|Request Payload
请求参数|Request Payload
银行内部核验记录（仅留存行内）|Bank Internal Check (Retained Inside Bank)
银行内部核验台账（仅留存行内）|Bank Internal Check (Retained Inside Bank)
同意后返回的脱敏报文|Sanitized Response Payload
脱敏返回报文|Sanitized Response Payload
调用请求报文|Request Payload
最小必要数据原则：返回报文不含完整证件号、收款账号及详细门牌底档。|Minimal data exposure: full ID numbers, account numbers, and street addresses are excluded from responses.
同意请求并返回数据|Approve and Return Data
同意并返回数据|Approve & Return
拒绝请求|Reject Request
稍后处理|Close
待处理请求|Pending Requests
已同意放行|Approved Calls
已拒绝请求|Rejected Calls
自动同意后续新请求|Auto-approve incoming requests
刷新请求队列|Refresh Queue
清空接口记录|Clear API Logs
待审批 Open API 请求|Pending Open API Requests
一键同意全部|Approve All
当前无待处理请求。在 RemitGuide 主界面点击任一 Open API 按钮即可发起请求。|No pending Open API requests. Click any Open API button in RemitGuide to initiate a request.
已处理接口流水|Processed API Audit Log
已同意|APPROVED
内地付款合作银行|Mainland Paying Bank
香港转数快 FPS|HK FPS Proxy
内地付款行 & 香港收款行清算网关|Paying & Receiving Bank Clearing Gateway
账户余额、剩余额度与登记地址需经银行接口授权后展示，请点击下方按钮并在银行网关同意请求。|Account balances, limits, and registered address require bank consent. Click the Open API button below and approve in the Bank Gateway.
请点击上方 FX Quotes Open API 按钮并在银行网关同意请求，以获取三家合作银行实时报价。|Click FX Quotes Open API above and approve in the Bank Gateway to load standardized quotes from the three banks.
存在已退汇交易，请点击上方 Refund Open API 并在银行网关同意请求，以加载退汇本金与手续费结算明细。|Returned transfers require Refund Open API consent. Click above and approve in the Bank Gateway to view settlement details.
基线对照组|Baseline Mode
07:00 盲提直连模式|07:00 Direct Submission Mode
无多银行比价 · 无夜间跨行预检 · 格式或跨行档案错误将在提交后直接触发银行清算拒付|No multi-bank quote comparison · No overnight pre-check · Format or cross-bank errors trigger immediate clearing rejection at 07:00
账户额度与留档状态查询|Account Capacity & Profile Status
三家合作银行实时汇率与全成本获取|Multi-Bank FX Quotes & All-in Cost
跨行收款资格与同名核验|Cross-Bank Eligibility & Same-Name Pre-check
锁定汇率与冻结预约额度|Rate Lock & Quota Reservation
11:00 退汇本金与手续费结算回执查询|11:00 Refund Principal & Retained Fee Settlement
"""
_TERMS = dict(line.split("|", 1) for line in _STRINGS.strip().splitlines())
_PATTERN = re.compile("|".join(map(re.escape, sorted(_TERMS, key=len, reverse=True))))


# Normalize old event messages as well as current interface copy.
_PUBLIC_COPY = {
    " · 教学模拟": "", "（模拟）": "", "模拟": "", "香港演示时间": "香港时间",
    "（仅输入手册中的虚构号码）": "", "，参照使用手册中的虚构示例": "",
    "演示档案": "登记档案", "当前演示的": "当前的",
}
_PUBLIC_EN = {
    " · Simulation": "", " (simulated)": "", "Simulated ": "", "simulated ": "",
    "Simulate receiving bank notice": "Receiving bank notice",
    "Hong Kong demo time": "Hong Kong time", " (use fictional examples only)": "",
    " against the fictional example in the guide": "", "in this demo": "in this workspace",
}


def tr(value):
    if not isinstance(value, str):
        return value
    english = st.session_state.get("english", False)
    if english:
        value = _PATTERN.sub(lambda m: _TERMS[m.group()], value).translate(
            str.maketrans({"：": ":", "；": ";", "。": ".", "（": "(", "）": ")", "，": ",", "｜": "|"})
        )
    for old, new in (_PUBLIC_EN if english else _PUBLIC_COPY).items():
        value = value.replace(old, new)
    return value


def tr_df(df):
    """使用统一语言包翻译 DataFrame 列名与文本列内容。"""
    if not st.session_state.get("english", False):
        return df
    out = df.copy()
    out.columns = [tr(str(c)) for c in out.columns]
    for col in out.columns:
        dtype_name = str(out[col].dtype)
        if dtype_name == "object" or dtype_name.startswith("str"):
            out[col] = out[col].map(lambda x: tr(x) if isinstance(x, str) else x)
    return out

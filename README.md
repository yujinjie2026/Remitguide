# RemitGuide Demo Manual

[Chinese manual](README_CN.md)

RemitGuide simulates personal same-name cross-border remittances from Mainland China to Hong Kong under Payment Connect (FPS-IBPS). It implements standardized multi-bank FX cost comparison, overnight pre-flight validation with rate locking, a local Participating Bank Open API consent gateway (`bank_portal.py`), and a 200-case comparative evaluation suite (`synthetic_data.py`). All customer profiles, quotes, and bank records are fictional teaching data. Full identity document numbers, bank account numbers, and street-level addresses are never exposed in API responses or persisted on order receipts.

## 1. Startup, Gateway, and Navigation

Start the main RemitGuide application on port 8501 from the project directory:

```bash
python -m streamlit run demo.py --server.address 0.0.0.0 --server.port 8501
```

When `demo.py` starts, it automatically launches the local Participating Bank Open API Gateway (`bank_portal.py`) in the background on port 8502 if that port is not already active. You can also run the bank gateway in a separate terminal:

```bash
python -m streamlit run bank_portal.py --server.address 0.0.0.0 --server.port 8502
```

* **Language Switch**: Use the `Switch to English` / `切换中文` button at the top of the sidebar or the top-right corner of the main workspace. All views, tables, charts, and gateway screens share the unified language pack in `remit_language.py`.
* **Navigation**: Switch at any time between `Transfer to Hong Kong`, `Transfer history`, `Comparative Study`, and `Bank API Gateway` in the sidebar.
* **Interface**: Switch between `RemitGuide` and `Standard Bank` in the sidebar. `Standard Bank` presents a conventional single-bank online remittance form (unavailable overnight `23:00-06:59`; when submitted at `07:00` with recipient/account errors, it debits and enters `Pending confirmation`, displays `Rejected` in `07:05 Bank receipts`, and settles principal minus retained fees in `07:10 Refund records`).
* **Reset**: Click `Clear records` in the sidebar and confirm to delete all transfers and Open API consent records for the current session and restore opening account balances.

### Funding Accounts and Limits (CNY)

| Funding account | Opening balance (CNY) | Per-transfer limit | Daily limit |
| --- | ---: | ---: | ---: |
| Zhang San | 18,000 | 12,000 | 24,000 |
| Chen Daiwen | 32,000 | 15,000 | 20,000 |
| Kevin James | 45,000 | 25,000 | 35,000 |

Select the funding account independently of the quoting bank. Verified bookings reserve the total debit including fees; manual-review requests reserve nothing. At `07:00`, reservations convert into debits. Refunds restore the returned principal to the available balance while daily turnover remains used.

### Demo Clock and Four Stages

Enter a 24-hour `HH:MM` value in the sidebar and click `Apply time`:
* `23:00-06:59`: Overnight booking, pre-flight validation, and hourly quote comparison;
* `07:00-07:04`: Opening window submission (automatic for booked orders, manual for Baseline mode) and optional receiving-bank credit suspension notice;
* `07:05-10:59`: Bank settlement receipts and locked-rate vs. opening-rate comparison;
* `11:00-22:59`: Retains settlement receipts and displays returned payment refund breakdowns when applicable.

Try `23:30`, `07:03`, `09:15`, and `15:00` in sequence. The sidebar line chart displays the simulated overnight reference rate (`CNY per 100 HKD`) from `23:00` to `07:00`.

## 2. Valid Payers and Recipients

The default quoting bank is Bay Bank; Minggang Bank and Ocean Bank are also available. Simulated receiving bank surcharges apply by receiving bank for both bank account and Hong Kong mobile (FPS) transfers: `CNY 0` at CU Bank and `CNY 5` at Hong Kong Bank. Total fees are deducted from the total CNY budget prior to FX conversion.

| Payer | Registered address |
| --- | --- |
| Zhang San | Flat B2, 8F, Cedar Court, No.18 Maple Lane, Mong Kok, Kowloon, Hong Kong |
| Chen Daiwen | Flat A1, 6F, Chinese Hill, No.77 Dai Hok Lane, Sha Tin, New Territories, Hong Kong |
| Kevin James | Flat C3, 12F, Willow House, No.32 Laurel Road, Wan Chai, Hong Kong Island, Hong Kong |

| Payer | Registered English name | Document type | Fictional document number | Receiving bank | Account | Hong Kong mobile |
| --- | --- | --- | --- | --- | --- | --- |
| Zhang San | ZHANGSAN | Mainland resident ID | 110101199001010015 | Either bank | 1000000001 | 90000001 |
| Chen Daiwen | CHENDAIWEN | Hong Kong identity card | A123456(3) | Hong Kong Bank | 2000000002 | 90000002 |
| Kevin James | Kevin James | Passport | P00000001 | Either bank | 2000000003 | 90000003 |

## 3. Bank Open API Authorization Workflow

Under `Open API Consent` in the sidebar, `Require Bank Approval` is enabled by default to demonstrate consent-gated, minimal-exposure data exchange between RemitGuide and participating banks:

1. **Send Request**: Click any of the five Open API buttons (`Account Profile`, `FX Quotes`, `Remittance`, `Confirmation`, or `Refund`) in `demo.py`. A `PENDING` request is recorded in the shared local SQLite database.
2. **Inspect and Authorize**: Approve the request directly in the consent dialog, in the embedded `Bank API Gateway` view, or in the standalone bank portal on port `8502` (`Open Bank Gateway (8502)`). Each request displays the incoming payload, internal bank verification notes (retained inside the bank), and the sanitized response payload.
3. **Automatic Sync**: Once `Approve and Return Data` is clicked, `demo.py` automatically detects the approval and loads the authorized balances, quotes, pre-check results, booking confirmation, or refund breakdown. Rejecting a request blocks data access until re-authorized.
4. **Instant Mode**: Turn off `Require Bank Approval` in the sidebar (or enable `Auto-approve incoming requests` in the bank gateway) to bypass manual per-call approval during rapid testing.

## 4. Run a Complete Remittance Timeline

1. Set the sidebar time to `02:00`. Keep the default payer (`Zhang San`), `Bay Bank`, `CNY 5,000` total debit, `HKD` currency, and `CU Bank`.
2. Authorize `Account Profile Open API` and `FX Quotes Open API` (if `Require Bank Approval` is enabled) to load the `CNY 18,000.00` balance and side-by-side quotes across the three banks. Bay Bank charges a `CNY 10.00` fee, converts `CNY 4,990.00` at `92.62 CNY / 100 HKD`, and estimates `HKD 5,387.61` credited.
3. Click `Next · Request Pre-check` (or `Review transfer` in instant mode) and approve `Remittance Open API`. The review panel confirms `Pre-check passed`.
4. Click `Confirm · Request Rate Lock` and approve `Confirmation Open API` to reserve capacity, lock the rate, and navigate to `Transfer history`.
5. Set the clock to `07:00` (`Apply time`). The booked transfer enters `Pending confirmation`, debited at the locked `92.62` rate.
6. Advance the clock to `07:05` to view the bank settlement receipt and rate-lock comparison dialog.
7. **Simulate a Return**: At `07:00`, open the pending transfer in `Transfer history`, expand `Receiving bank notice`, and click `Suspend credit for this transfer`. Advance to `07:05` to inspect the return notice, then advance to `11:00` and authorize `Refund Open API` to view the returned CNY principal and retained fee breakdown.

## 5. Field-by-Field Validation Reference

| Input modification | Expected behavior |
| --- | --- |
| Clear the recipient name | Prompts to enter the recipient's name |
| Select CU Bank for Chen Daiwen | Pre-check reports `Receiving account not found` (opens account-check dialog immediately in instant mode) |
| Change the last digit of Zhang San's account to 9 | Recipient details could not be verified |
| Enter fewer than 8 or more than 16 account digits, spaces, letters, or full-width digits | Reports ASCII digit and length requirements |
| Enter a 7-digit phone, `+852` prefix, or full-width digits | Phone must contain 8 ASCII digits |
| Change the mobile number to `90000009` (8 ASCII digits) | No registration matches this phone number |
| Set Bay Bank total debit to `CNY 10` or less | Total must exceed the fees |
| Start fresh with Zhang San and enter `12,001` | Per-transfer limit exceeded dialog; `12,000` is accepted |
| Book `12,000` with Zhang San, then request `6,001` | Insufficient available balance (`6,000` remaining) |
| Book `15,000` with Chen Daiwen, then request `5,001` | Remaining daily limit exceeded (`5,000` remaining) |
| Confirm `24:00` or `07:60` | Invalid time warning; previous confirmed time remains active |
| Open review at `01:00`, then change time to `02:00` before confirming | Quote expired warning showing old and new estimated credit; requires clicking `Accept updated quote` |
| Enter `ZhangSan`, `ZHANG SAN`, or Chinese characters for a pinyin profile | Requires uppercase letters without spaces |
| Change `ZHANGSAN` to `ZHANGSI` or `Kevin James` to `Kevin Jones` | Name does not match registration |
| Enter `kevin  james` for `Kevin James` | Accepted after whitespace and case normalization |
| Choose `Passport` for `ZHANGSAN` | Document type does not match profile |
| Shorten Mainland ID, remove HKID parentheses, or shorten passport number | Invalid document number format |
| Change one digit in a valid document number | Document number does not match profile |
| Replace an English comma in the address with a full-width comma | Immediate address punctuation format error |
| Change `New Territories` to `Old Territories` | Invalid Hong Kong district combination |
| Change only `Flat A1` to `Flat B2` | Routed to `Under bank review`; reserves zero quota and prevents blind 07:00 submission |
| Use another registered recipient's account with the original payer's name and ID | Blocked for violating own-account transfer rules |
| Rewind and re-advance the clock or query repeatedly | Idempotent state machine preserves the same transaction ID without duplicate debits |

## 6. Comparative Study (`synthetic_data.py`)

Open `Comparative Study` in the sidebar to run the same **200 rule-based test transfers** (`synthetic_data.py`, covering all 8 remittance and exception scenario categories) separately across three groups, inspect every transfer's exact input issue and outcome reason, and export CSV results:

1. **Separate Group Execution**:
   * **Control Group (Standard Bank)**: Click `Run Control Group (200 Cases)`. Without overnight checks or multi-bank comparison, all 200 orders are submitted and debited at `07:00`; `96 / 200` (`48.0%`) settle at `07:05`, while `104 / 200` are rejected and returned at `07:10` with `CNY 1,639.00` in fees lost on returns.
   * **Format-Check Group**: Click `Run Format-Check Group (200 Cases)`. Webpage syntax checks catch and fix `32` format errors, lifting `07:05` settlement to `128 / 200` (`64.0%`); however, without bank API checks, unlinked receiving banks, unregistered FPS numbers, profile mismatches, and limit errors still go out at `07:00` and fail with return fees.
   * **Experimental Group (RemitGuide)**: Click `Run Experimental Group (200 Cases)`. Overnight format checks and bank Open API pre-validation guide users to fix `68` correctable errors, hold `26` restricted or review cases before `07:00` with zero fee loss, and lift `07:05` settlement to `164 / 200` (`82.0%`).
2. **Order Details**: Lists each order's `Initial Issue`, `Control Outcome`, `Format-Check Outcome`, and `RemitGuide Outcome`, with outcome filters and a three-column `Single Order View` timeline viewer.
3. **Summary Charts**: Full-width charts comparing key outcome rates across the three groups, final outcome breakdown across all 200 transfers, and the 8-scenario summary table.
4. **Cost & Privacy**: Evaluates cost rates (`bps`) across 7 transfer tiers (`CNY 500` to `CNY 25,000`), 3 banks, and both receiving banks (applying identical receiving-bank fees to both bank account and FPS transfers), compares unlocked vs. locked overnight FX ranges, and verifies `0` raw ID, account, or street-address leaks.

## 7. Core Open API Interface Contracts

| Interface | Simulated Endpoint | Request Summary | Sanitized Response & Failure Handling |
| --- | --- | --- | --- |
| Account Profile Open API | `GET /open-api/v1/accounts/capacity` | Payer alias and requested capacity fields | Available balance, single-transfer cap, and remaining daily cap; raw ID stays inside the bank |
| FX Quotes Open API | `POST /open-api/v1/fx/quotes` | Hour window, total CNY debit, target currency, receiving route | Standardized total fees, exchange rates, estimated net credit, and quote IDs for all three banks |
| Remittance Open API (`remittance_precheck`) | `POST /open-api/v1/remittance/precheck` | Masked account/phone tail, route, document type, quote ID | Quote ID, pre-check status, and safe guidance; excludes ID numbers, full account numbers, and addresses |
| Confirmation Open API (`confirm_preorder`) | `POST /open-api/v1/remittance/confirm` | Session, payer, quote, and pre-check decision | Order ID on success with quota reservation and rate lock; blocks executable booking if restricted or over limit |
| Refund Open API (`refund_settlement`) | `POST /open-api/v1/remittance/refund` | Returned transfer awaiting or completing refund | Order ID, CNY principal refunded, and retained original fee; rejects non-returned states |

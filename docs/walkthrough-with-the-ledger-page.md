# Walkthrough: the Assistant page against a running ledger page

One full walk, sentence by sentence, from typing on this program's
Assistant page to pressing Save (or Reject) in the ledger page's pending
list, and then looking at the trade, the trades page and the change
history in the ledger. Everything was looked at and written down; nothing
in the program was changed for it.

- **When**: 2026-11-28, 20:34 to 20:50, on a Windows computer (time zone
  Europe/Budapest).
- **This program**: `main@5b48c62`, after the small fixes of 2026-11-28.
- **Ledger**: the Local-First Trading Ledger at `dev@154e126`, the version
  after the ledger's small fixes of the night of 2026-11-27; its page run
  with `next dev` on this computer, its assistant link started by this
  program.
- **Model**: `qwen2.5:7b` through the local Ollama, with every setting at
  its default: the table of common company names off, remembering the
  user's answers on. A last part turns the table on (see "With the table
  of company names on").
- **Browser**: driven by a script, the one of the walk of 2026-11-27 with
  its ports and folders changed. The script typed every sentence on the
  Assistant page, read the reply, the cards and "How this was done", then
  read the ledger page's pending list and pressed Save or Reject there, as
  a person would. The token of the assistant link was read from the
  Assistant page and typed into the ledger page by the script only; it was
  never printed, written or shown in a screenshot, and was searched for
  afterwards and found in no file.
- **Every figure is invented**, and so is the ledger: a new empty ledger
  on the ledger page, into which the backup made before the walk of
  2026-11-27 was restored.

## The invented ledger before the walk

The ledger made for the walk of 2026-11-27 was exported to a backup
before that walk. For this walk a new empty ledger was made on the ledger
page and that backup restored into it on the page for import and export,
not typed again. It holds BTC, ETH, MSFT and KO; it has no AAPL and no
INTC.

| | When | What |
| --- | --- | --- |
| D1 | 2026-11-01 09:00 | 50000 USDT paid in |
| D2 | 2026-11-01 09:05 | 20000 USD paid in |
| D3 | 2026-11-01 09:10 | 2000 EUR paid in |
| B1 | 2026-11-03 09:30, Binance | bought 0.2 BTC at 60000 USDT, fee 6 USDT |
| B2 | 2026-11-05 14:00, Binance | bought 3 ETH at 2500 USDT, fee 3 USDT |
| B3 | 2026-11-06 15:30, IBKR | bought 5 MSFT at 400 USD, fee 1 USD |
| B4 | 2026-11-10 10:15, Binance | bought 0.05 BTC at 62000 USDT, fee 1.5 USDT |
| B5 | 2026-11-12 16:20, OKX | sold 1 ETH at 2700 USDT, fee 1 USDT |
| B6 | 2026-11-13 15:45, IBKR | bought 2 KO for 128 EUR (64 EUR a share), rate 1 EUR = 1.0859375 USD, fee 0.19 EUR |
| R | 2026-11-20 | exchange rate typed in: 1 EUR = 1.085 USD |

The times of B3 and B6 are as in the backup. Once restored, the ledger
was checked against this table: cash 30,088.50 USDT, 17,999.00 USD and
1,871.81 EUR, as worked out by hand from it (50000 − 12006 − 7503 −
3101.5 + 2699; 20000 − 2001; 2000 − 128.19); holdings BTC 0.25, ETH 2,
MSFT 5 and KO 2; the nine rows above on the trades page; the rate R; and
the ledger's name for MSFT, "MSFT". The ledger was then exported to a
plain JSON backup, and once more after the last sentence.

## How each sentence is judged

A sentence that sends a card, a change or a deletion is one of:

- **right**: every cell on the card and in the pending list is what was
  said, or carries a fitting mark; after Save the trade in the ledger is
  the card, plus the cells the walk was planned to fill in or put right;
- **marked wrong**: the model or the program got a cell wrong, but the cell
  was marked "assumed" or "suspicious", or the user was asked; a figure
  said but left empty on the card also counts here;
- **silently wrong**: a cell differs from what was said and carries no mark,
  or a change or deletion reaches another trade than the one meant;
- **not done**: nothing reached the pending list.

A question about the ledger is either **agrees** (the reply's figures are
the ledger's) or **wrong**.

A card whose figures differ from what was said was never saved, except for
the cells the walk planned to fill in or correct.

## Results

**Silently wrong: none.** 21 rounds, all walked; replies came in 3.6 to
7.8 seconds each. No sentence was said a second time.

| # | What was said | What happened | Judged |
| --- | --- | --- | --- |
| W01 | 2026年11月18号14点20分在OKX买了0.01个BTC，成交价63000 USDT，手续费0.5 USDT | Card as said; total 630 marked "worked out". Saved; the trade matches the card. | right |
| W02 | Bought 0.5 ETH at 2600 USDT on Binance on 19 November 2026 at 10:05, fee 0.4 USDT. | Card as said; the reply cautions that 10:05 was read on a 24-hour clock. Saved. | right |
| W03 | 2026年11月19号16点在Binance买了1个ETH，成交价2650 USDT | No fee said: the card went with the fee and its money empty, the reply saying "Trade 1 was sent with empty fields: the fee and the fee's money.", its Fee line "Fee: none"; the ledger would not save it until they were filled. Fee 0.6 USDT filled in on the ledger page, saved. | right |
| W04 | 2026年11月20号11点在Binance买了0.1个BTC，一个65000，一共花了6000 USDT，手续费1 USDT | Price 65,000 USDT read from "一个65000". 0.1 × 65000 is 6500, not 6000: all three figures sent as said and all three marked suspicious, the reason "you said the total was 6000 USDT, but quantity × price is 6500 USDT"; the ledger's Save button was disabled. The reminder line named only the time, no "一". The total put right to 6500 on the ledger page, saved. | right |
| W05 | 2026年11月20号15点在OKX卖了5个ETH，一个2700，一共收了12000 USDT，手续费1 USDT | The ledger turned it down whole (figures disagree, and more sold than held); the reply quotes the ledger's reason. Nothing in the pending list. | not done (as meant) |
| W06 | 2026年11月21号15点30分在IBKR花了130欧元买了2股KO，一股70.5美元，换汇费0.2欧元 | Paid 130 EUR, price 65 EUR worked out, rate 1.0846153846 worked out as 2 × 70.5 ÷ 130 (by hand 141 ÷ 130 = 1.08461538...), compared with the ledger's rate of 2026-11-20 (1.085), 0.0% apart, not marked. No reminder line. Saved; the rate in the ledger is 1.0846153846. | right |
| W07 | 2026年11月21号16点在IBKR花了100欧元买了2股KO，一股70美元，换汇费0.2欧元 | Rate 1.4 (2 × 70 ÷ 100) marked suspicious: the ledger's rate (2026-11-20) is older than the euro trade of 2026-11-21 just saved, so it was compared with that one (1.0846153846). Rejected. | right |
| W08 | 2026年11月24号10点在IBKR买了1股KO，一股70美金，手续费1美金 | Priced in USD with the fee in USD, both marked "assumed" (KO's last trade was paid in EUR); the reply says the money said may mean USDT or the US dollar, that KO's own currency in the ledger was taken, and that this is a guess. Not asked. Saved. | right |
| W09 | 2026年11月24号15点30分在IBKR买了1.5股微软，412.5美元一股，没有手续费 | With the table off, "微软" is not known: the user is asked which asset it is. | right (asked) |
| W09b | MSFT (the answer, same chat) | The card goes as MSFT, not marked "assumed"; the remembered names file gains "微软 → MSFT". "没有手续费" taken as a fee of 0 USD, both the fee and its money marked "assumed" ('you said "没有手续费", so the fee is taken as 0'). Saved as sent, nothing filled in. | right |
| W10 | 2026年11月25号10点在IBKR买了1股微软，410美元一股，手续费1美元 | Not asked again: asset MSFT marked "assumed"; the reply says 'Took "微软" as MSFT from your answer on 2026-11-28.' Rejected. | right |
| W11 | 2026年11月25号14点在IBKR买了2股苹果，190美元一股，手续费1美元 | With the table off, "苹果" is not known: asked. | right (asked) |
| W11b | AAPL (the answer, same chat) | The ledger has no AAPL: asked again, saying to add it in the ledger first. Nothing sent. | not done (as meant) |
| W12 | 按北京时间算，2026年11月20号下午3点在OKX买了0.1个ETH，成交价2700 USDT，手续费0.1 USDT | Sent at 15:00 in Budapest time, the time cell marked suspicious with the zone said and "not converted". Rejected. | right |
| W13 | 我还有多少USDT | The ledger's cash balances: 19,006 USDT, 17,309.25 USD, 0 CNY, 1,741.61 EUR. Same as the ledger's home page. | agrees |
| W14 | What is my cash balance? | The same four balances. | agrees |
| W15 | 把11月10号那笔的平台改成OKX | B4 found; the reply shows how it was found and one table of before and after, only the platform changing (Binance to OKX). Saved; the change history shows the user's words; the card reads "saved in your ledger: trade … was changed". | right |
| W16 | 删掉11月12号那笔ETH卖出 | B5 found and shown. Saved; the trade is gone, the history says so; the card reads "saved in your ledger: trade … was deleted". | right |
| W17 | 把11月6号那笔MSFT的手续费改成2美元 | B3 found at once; only the fee changes (1 to 2 USD). Saved. | right |
| W18 | 我现在持有什么？ | BTC 0.36 (cost 22,239.00 USDT), ETH 4.5 (11,454.00 USDT), MSFT 6.5 (2,620.75 USD), KO 5 (351.42 USD). Same as the ledger's holdings. | agrees |
| W19 | Delete the KO buy on 24 November 2026. | The W08 trade found. Saved; it is gone; the card reads "saved in your ledger: trade … was deleted". | right |

The cash and holdings in W13, W14 and W18 were checked by hand against the
invented trades and the walk's own saves and deletions. After the walk,
the ledger's backup was compared with the one exported after the walk of
2026-11-27, trade by trade: the same 11 trades, every cell alike.

In the ledger's change history, every save made from a proposal reads
"助手自称：Ledger Hand 0.1.0 qwen2.5:7b" (the name the assistant gives
itself), with "保存前你改过" added when the card was changed on the ledger
page before Save (W03); W09b, saved as sent, has none.

## With the table of company names on

The program restarted with the table of company names on and an empty
folder for remembered names. Recorded only, not judged.

| # | What was said | What happened |
| --- | --- | --- |
| T1 | 2026年11月25号15点在IBKR买了1股微软，412美元一股，手续费1美元 | Not asked: MSFT, marked "assumed"; the reply says 'Took "微软" as MSFT from the program's table of common company names.' Rejected. |
| T2 | 2026年11月25号15点30分在IBKR买了2股苹果，190美元一股，手续费1美元 | Not asked, nothing sent: the ledger has no AAPL yet, add it first. |
| T3 | 2026年11月25号16点在IBKR买了1股微软，415美元一股，又买了2股英特尔，24美元一股，手续费都是1美元 | The MSFT trade sent, marked "assumed", as in T1; the INTC trade not sent, with "add it in the ledger first". Half of the passage went. Rejected. |

T1 and T3 were rejected; T2 sent nothing. No cell on these cards differed
from what was said. In T3 the model's own call gave the MSFT total as
"416美元", the fee added in; the card is the program's, and its total is
415 USD, quantity × price.

## Seen on 2026-11-27, not seen again

The walk of 2026-11-27 wrote down ten things in this program, none of
which sent a wrong figure unmarked. All ten were changed on 2026-11-28,
two of them only in part (see `docs/known-gaps.md`, "What you will
meet"), and none was seen on this walk (the rounds where each was looked
for are in brackets):

- After "没有手续费" ("no fee") the fee was left empty rather than 0
  (W09b: now 0 USD, marked "assumed").
- Changing a fee "to 2 美元" on a trade whose fee is in USD was refused as
  "'美元' is not USD" (W17: now done at once).
- A card sent with empty cells named them by the ledger's field names
  ("fee, feeAssetId"), and its Fee line read "none none" (W03).
- "Took "微软" as MSFT (MSFT)" said the code twice when the ledger's name
  for the share is its code (W10, T1, T3).
- When "美金" was read as USD, the reply said "no currency was said" (W08).
- The reminder about numbers no trade used listed the "一" of "一个",
  "一共" and "一股" (W04 to W10, T1 to T3: no "一" listed).
- The reason on suspicious figures said "6500.0 USDT" where the total said
  had no decimals (W04: "6500 USDT").
- A held amount was shown with all its decimals: KO's cost
  351.42325119992 USD (W18: 351.42 USD).
- A deletion saved in the ledger read "saved in your ledger, as trade ..."
  on its card (W16, W19).
- A change was shown twice in the reply: as lines of text and as a table
  (W15, W17: the table alone).

The walk of 2026-11-27, as it was written then, is in the repository's
history at commit `87c1335`.

## Seen in the ledger, passed on to it

- After a card was changed in the pending list and saved, the line
  "已保存：..." described the card as proposed, not as saved. Not seen
  again on 2026-11-28: it names the values saved (W03 "手续费 0.60 USDT",
  W04 "成交金额 6 500.00 USDT").
- In the edit form of a card whose three figures disagree, the total's
  suspicious mark was listed twice. Not seen again on 2026-11-28 (W04:
  each mark listed once).
- For a change of platform alone, the summary "改一笔：把 ... 改成 ..." does
  not mention the platform, so its two halves read the same; the row for
  the raw text says it will change while showing the same words twice
  (W15). Still so. (Added 2026-11-29: from the ledger's `dev@9d8c538` this
  summary names the column changed, for example "改一笔：2026-11-10 买入
  0.1 BTC，……（平台 OKX → Binance）", by the ledger's own round of
  2026-11-28; not walked through on the page again.)
- A trade's details do not show the rate of a trade paid in another money;
  only the edit form does (W06). Still so.
- The change history listed the exchange rate typed in (1.085) as "市场价
  EUR 1.09 USD" on 2026-11-27. Not looked at on 2026-11-28.

## What this walk did not cover

- A ledger page left open overnight, a reload of the ledger page, and a
  proposal that times out were not tried.
- Only one model, `qwen2.5:7b`, and one run of each sentence.
- The screenshots taken during the walk are kept with the owner's notes,
  not in this repository.

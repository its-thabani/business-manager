# StayLit Apparel — how to use this app

This is the private business manager for StayLit Apparel. It answers three questions:

1. **Have I made money?** (Overview, Cash & profit)
2. **Are my prices right?** (Pricing)
3. **What is the shop doing?** (Visitors, Orders, Customers)

Profit always comes from **Monzo**: what actually came in and went out. Shopify and Inkthreadable explain where it came from. A sale is booked when the customer orders; the money lands in Monzo a few days later, minus card fees. So Shopify sales and bank money never match pound-for-pound.

The menu on the left (**Menu** on a phone) has five groups: **Overview**, **Money**, **Products**, **Shop** and **Settings**. **Help** opens this guide.

---

## Sign in

Open [https://staylit-business-manager.onrender.com](https://staylit-business-manager.onrender.com).

The first click after a quiet spell can take up to a minute while the free host wakes up. After that, pages are quick.

- **Username:** `laura`
- **Password:** the one you set. Forgotten it? Ask Thabani to reset it in Admin.

**Change password** is at the bottom of the menu. A number-only password is refused. **Log out** is next to it. **Admin** is the technical back office; you should not need it day to day.

---

## Keeping it up to date

**Shopify and Inkthreadable update themselves.** When you open the app and the last update is more than 12 hours old, it fetches new orders, products, payouts, visitor numbers and print jobs in the background. A blue bar says so while it runs; reload after a minute or two. **Update now** on the Overview does the same thing straight away.

**Monzo is the one manual step.** Monzo can't be connected on this plan, so every few weeks:

1. In the Monzo app, export a CSV of your business account (the whole thing is fine).
2. Open **Settings → Data & sync** and upload it under **Bank (Monzo)**.

Rows already in the app are skipped. Categories you set by hand are kept. The Overview reminds you when the bank figures are more than 10 days behind.

---

## Each month (about 10 minutes)

1. Upload the latest Monzo CSV on **Settings → Data & sync**.
2. Open **Overview** and work through **To do**. **Bank rows without a category** opens Transactions filtered to those rows.
3. Glance at **Pricing → Needs a look** after changing prices or blanks.
4. Download any table you want to keep (**Download this table (CSV)** on most pages).

Shopify, payouts, visitors and Inkthreadable update by themselves.

---

## Dates

Most pages have a period drop-down (Year to date, Last 30 days, Last month, All time, and so on). For any other range, press **Pick dates**, choose From and To, then **Apply dates**.

Cash & profit and the Overview compare with the **same dates last year**. Product pages compare with the period just before.

Shopify started on **16 July 2025** (order #1001). Bank rows before that are from the Wix shop. They count on Cash & profit but have no Shopify payout.

---

## Overview

**What it is for:** the first page. Did I make money, what needs doing, and what's worth knowing.

- **Profit**, big: money in from sales minus money out on running the shop, from Monzo. Owner pay and tithe are **not** part of profit. The line underneath says how much came in and went out, and how it compares with last year.
- On the right: **Shopify sales**, what you **kept** after printing, postage and card fees, what was left **after owner pay and tithe**, and the date the bank figures run to.
- **Is the shop paying its way?** Five figures:
  - **Orders a month**, compared with the same dates last year (counted from the first Shopify sale, 16 July 2025).
  - **Kept per order** after printing, postage and card fees.
  - **Running costs a month** from the bank: software, hosting, ads and the like.
  - **Orders to cover running costs**: running costs ÷ kept per order, rounded up. *Covered* means you average at least a quarter more than that; *Only just covered* means you're close; *Not covered* means the orders don't pay the running costs.
  - **Money in Monzo**: the balance on the latest bank row (main account, not pots).
- **Money in and out, last 12 months**: blue bars are money in, orange bars are money out, and the green line is profit. Hover for figures, or press **Show as table**. A month the bank hasn't reached yet (no Monzo upload) is left blank, not shown as £0.
- **Orders a month**: paid orders in each complete month, against the same month a year before.
- **To do**: only things that need you, such as an old bank upload, rows with no category, a payout not found in the bank, products priced below your markup, or costs in Shopify that look out of date. Each has a button to the fix. When nothing needs doing it says **All caught up**.
- **Worth knowing**: three to five plain findings with numbers: best seller and what you kept on each, what free orders cost, card fees, visitors, and what pricing to your markup would have earned.

---

## Money

### Cash & profit

**What it is for:** the full bank picture (the old Finance Dashboard).

- **Money in**, **Money out**, **Profit** and **Card fees**. Profit also says how many pence of every £1 you keep.
- **Profit / After owner pay & tithe** switches the view. Profit never includes owner pay or tithe; the second view shows what was left after them.
- **Month by month** chart (money in, money out, profit line).
- **Where the money went**: spending only, biggest first. Sales are not in this chart.
- **Profit and loss** table, and **Every category** (press to open).
- A yellow note if some rows have no category, showing money in and money out separately, with a link to fix them.

Card fees show £0 in the P&L because Shopify takes them before the money reaches Monzo. The **Card fees** tile shows the real figure from Shopify payouts.

### Transactions

**What it is for:** checking and correcting any bank row. The bank is the source of truth for profit, so this is where a wrong figure gets fixed.

- Every Monzo row, money **in** and **out**, newest first, 100 to a page.
- Filter by **Show** (in and out, money in, money out), **Category** (including *Needs a category*, *Not in profit* and *Set by you*) and **Search** (name, description or an amount such as `2000`).
- Change a row's **Category** from its drop-down and it saves straight away. The row shows 🔒 **Set by you**: a new Monzo upload, **Update now** or **Apply rules** will never change it.
- **↺ Let the rules decide** (in the drop-down of a row you set) hands it back to the rules.
- **Counts as** says how the row affects profit: Sales, Cost of sales, Running cost, Owner pay or giving (not in profit) or Not in profit.

Categories that are **not** part of profit:

- **Salary** and **Tithe**: money you take out or give. Shown separately, never in profit.
- **Between my accounts**: money moved to or from your own savings, investment or personal accounts and pots.
- **Ignore**: money that isn't the business's, or that went out and came back (for example a payment that was returned). It was called EXCLUDE in the spreadsheet.

The **Spending by category** tab is the old Expenses page: every outgoing in a period, grouped by category.

### Shopify payouts

**What it is for:** each payment Shopify sent to Monzo, exactly as Shopify reports it: card sales, refunds, the fee Shopify kept, the amount paid out, and which orders were in it.

- Each payout is matched to the Monzo deposit of **exactly the same amount** from a day before to five days after Shopify issued it. A tick and date in **In Monzo** means it was found.
- **Not found in the bank** lists payouts with no matching deposit. If you can see it in Monzo under a different amount or date, pick it from the drop-down and press **Link**. Your choice is never changed automatically.
- **Not in Monzo yet** totals payouts made after your latest bank upload. They match once you upload the next CSV.
- A negative payout means Shopify took money back for refunds.

### Printer bills

Every Inkthreadable charge in Monzo, matched to the invoice it paid. **Suggested matches** (same amount, a few days apart) wait for **Confirm** or **Confirm all**. **Charges with no invoice** are usually several jobs paid in one charge. They are already counted as costs, so there's nothing to do unless one looks wrong.

---

## Products

### Pricing

**What it is for:** “Are my prices right, and what should I change?”

Each active product is checked against your rule: **landed cost + 40% markup**.

**Prices to review** (top of the page) is the to-do list. It covers products that sold in the last 12 months and need you, most valuable first:

- **Raise the price**: the current price, the suggested one, what you'd gain per sale and over a year like the last, and what you'd keep per sale before and after.
- **Cost out of date**: Inkthreadable charged more than Shopify's Cost per item. Update the cost; if the price is then below your markup, the suggested price uses what the printer actually charged.
- **Add a cost**: no Cost per item, so the markup can't be checked.

Each has the product photo, **Change in Shopify ↗** (opens the product in Shopify admin) and a **Done** tick. The tick is remembered on that phone or computer only. The real check is the product leaving the list after the next update. The first three show straight away; **Show more** opens the rest. Beside the list: how many products are on target, below target or without a cost, and the markup on what sold.

- **Cost** is the *Cost per item* you enter in Shopify: the full checkout cost, including print, postage and VAT. If it is blank, the app uses Inkthreadable's price list plus typical postage plus VAT, and says “price list”.
- **You keep** is price − cost − card fee. The card fee rate is what Shopify actually took over the last year (about 2.7%).
- **Markup** is (price − cost) ÷ cost, the way you price.
- **Status**: *On target*, *Below target*, *Too low*, *Losing money* or *No cost*.
- **What to do** gives the exact price that would reach your markup (ending .99), how much more each sale would make, and roughly what that would have added over the last year. It also warns when Inkthreadable has recently charged more than the Shopify cost, or when a product is cheaper than most others on the same blank.

The chart shows markup on your best sellers, with your target as a dashed line. **Same blank, different prices** shows, for the blanks you sell at several prices, each price in use; the outlined one is the most common. That can be right (embroidery, back prints), but it's worth a glance. **Product margins** is the full table, with photos. Filters: **Sold in the last 12 months**, **Needs a look**, **All active**. **How prices are suggested** at the bottom explains the sums.

The postage customers pay at checkout is extra and not counted, because your cost already includes the printer's postage.

The other two tabs are **Price a new product** (for a garment that hasn't sold yet) and **What if…** (replays real orders with a different price or cost).

### Products

**What it is for:** which garments sold, and whether they made contribution profit.

**What you see**

- Shop totals: units, net sales, contribution profit, cost coverage.
- A table of products (sortable), including each row’s share of net sales and how many units were refunded in the selected window.
- Free £0 downloads, archived listings, and products with no orders hidden by default (toggles at the top). The share % is of the rows still shown.

**What you can do**

- Change dates; sort by name, units, orders, refunds, revenue, share, profit or margin.
- Open a product for the detail page.
- Download the table.

**What it can tell you**

- What is actually selling in this window.
- Which lines have no cost yet.
- Whether a best seller is profitable once the printer is paid.

A **green or red** profit with a complete pill is the real total — every sold line has a cost. A **~** figure labelled **approx.** (dashed card) is the margin of the items that already have a cost, applied to the rest. That is not the books.

A **red / negative** profit is usually a refund or exchange: the customer was paid back, but the print was already done so the cost stays. A **—** with **add cost** means there is still no printer cost for that product. Click it and map the blank. Do not read a group approximation as that line’s profit.

Profit uses **VAT-inclusive** printer prices (what Inkthreadable charged, including VAT, because it is not claimed back) and **keeps** VAT the customer paid at checkout in sales. Double-sided and neck-label extras are included only when that job’s invoice (or mapped SKU) includes them. If a linked invoice has no VAT line, 20% is estimated on net print plus postage.

To replace an approximation with a real total: map the variant on **Product mapping**, run **Link supplier orders** on Data & sync, or enter **Cost per item** on the Shopify variant.

---

### Product detail (click a product)

**What it is for:** one garment in the period you picked.

**What you see**

- The product name in the heading (and the browser tab).
- Units, net sales, contribution profit, refund rate, each vs the previous window of the same length.
- Monthly sales chart.
- Size mix and colour mix of what sold. **Sizes returned** opens Refunds filtered to this product.
- Variants that sold, with profit when cost is known.
- The full catalogue of variants (size, colour, SKU, price).
- Links back to Products and to Mapping.

**What it can tell you**

- Whether XS is the size that sells.
- Whether a colour is returning more than others.
- Whether this hoodie is carrying a complete profit, an **approx.** total, or still **—**.

---

### Groups

**What it is for:** tees vs hoodies vs sweatshirts vs digital, from product titles (Shopify’s product type is empty).

**What you see**

- The same style of totals as Products, per group.
- A pie of net sales by group for the selected dates.
- A table of groups; **Products** is how many Shopify listings sit in that group. Click through for the products in the group.
- **~ approx.** profit / margin when only some items in the group have a printer cost. Complete groups stay green or red.

**What it can tell you**

- Which garment family is carrying the shop.
- A rough tee vs hoodie margin before every mapping is finished (labelled estimate).
- Where to add a cost so the estimate becomes a real total (Mapping, Data & sync, or Shopify Cost per item).

---

## Shop

### Visitors

**What it is for:** who comes to the shop and whether they buy. These are Shopify Analytics' own figures, updated twice a day.

- **Visits in the last 30 days** compared with the 30 days before, and how many bought.
- **Visits per month** and **share of visits that bought** over the last year.
- **Pages people land on first.** Product names link to that product's profit page.
- **Where visitors came from** (search, social, typed in) and **phone or computer**.

If visits jump but buyers don't, the page says so. That pattern (mostly computers, typed-in address, almost nobody buying) is usually bots, not people. Phone visitors are the better guide to real interest.

**Open in Shopify** goes to Shopify's Analytics for anything deeper.

---

### Customers

**What it is for:** who bought, who is new, who came back.

**What you see**

- Counts of identified buyers, new vs returning, repeat rate, average order value.
- A table of customers (orders, spend).
- Click a customer for their orders in the period.

**What you can do**

- Paid orders only (default) vs including £0 downloads.
- **All buyers / New only / Returning only** on the table (snapshot, no hunting).
- Change dates; sort; download.

**What it can tell you**

- Whether the shop is mostly one-off buyers.
- Who the repeat customers are.

Guests with no email stay **unidentified** and are left out of rates rather than guessed.

---

### Orders

Discounts, Refunds and Shipping are tabs at the top of Orders.

**What it is for:** every countable Shopify order, with profit when costs are known.

**What you see**

- A sortable list: name, date, customer, status, total, profit.
- £0 digital downloads hidden by default.

**Click an order** for the full breakdown:

- Product revenue, postage charged, discounts, refunds, tax.
- Inkthreadable product and postage **net of VAT**, the VAT on the printer invoice (included in contribution), and the amount paid to Inkthreadable.
- Card fees (actual or estimated — it says which).
- Contribution profit (print + postage + printer VAT + fees).
- Line items and any refunds.

**What it can tell you**

- Whether a specific order made money.
- Why profit is **—** (unlinked printer job or unmapped variant).

Refunded garments still cost money. Print-on-demand does not get the shirt back.

Sale / already-printed listings and size exchanges are not a separate type yet. A reprint looks like a new Inkthreadable cost; a sale listing with no new print still uses the mapped blank cost unless you mark it digital or set a shipping-only override. Discount rows that look like “exchanges” are often Shopify workarounds (add/remove lines to change colour).

---

### Shipping

**What it is for:** what customers paid for postage vs what Inkthreadable charged.

**What you see**

- Charged, supplier cost (when known), postage result.
- Free-postage impact on physical orders only.
- Mix by destination country.
- Per-order charged vs cost.

**What you can do**

- Filter to free postage only.
- Change dates; download.

**What it can tell you**

- Whether “free UK delivery” is eating contribution.
- Which countries you ship to, and what they paid.

Cost is **—** until the fulfilment is linked. A −£ postage result means you collected less than the printer charged (free shipping, or a reprint/exchange).

---

### Discounts

**What it is for:** codes and automatic discounts — what was given away.

**What you see**

- Total discounted, share of list price.
- Profit impact **only** on orders whose costs are complete (otherwise **—**).
- Ranked codes, and the orders that used them.

**What it can tell you**

- Which code is actually costing margin.
- Whether automatic discounts are larger than named codes.

---

### Refunds

**What it is for:** what came back, on sales in the period you picked.

**What you see**

- Refunded amount and rate (of what customers paid / of units).
- Ranked products and variants.
- Individual refund events.

**What you can do**

- Merchandise only vs including digital.
- Restrict to one product; download.

**What it can tell you**

- Whether one SKU is coming back more than others.
- The cash total of refunds (that is the cash figure — not a guess).

---

### Pricing → What if…

**What it is for:** “what if I change the price / blank cost / postage / discount?” It does **not** write the books. It replays **actual orders** in the period you picked.

**What you can do**

Leave every box blank except the one change you care about.

- Pick dates and optionally one product (or the whole shop).
- **Either** a new unit price **or** a £ price change — not both.
- Optionally change volume (%).
- **Either** a new supplier cost **or** a £ / % cost change.
- Optionally an extra discount (%) or tick **Pretend shipping was free**.
- **Run scenario**.

**What you see**

- A yellow list of every assumption used.
- Revenue now vs if; profit now vs if (profit stays **—** if costs are incomplete).
- **Printer product** is net print cost (no postage). Contribution still includes printer postage and printer VAT (not claimed back). It comes from linked Inkthreadable jobs when they exist, otherwise the mapped blank’s price list.
- A comparison chart.
- Break-even volume when you change shipping.

**What it can tell you**

- Whether a £2 price rise covers a dearer blank.
- What free postage would have done to last month’s real orders.
- How much volume you would need to break even on a postage change.
- Bookmark the URL to keep a scenario. Nothing is saved into the books.

### Pricing → Price a new product

**What it is for:** a garment that has not sold yet, such as a jacket. It does not use past orders and it does not write the books.

**What you can do**

- Type Inkthreadable’s product price and postage **before VAT**, and a markup (40% is the usual starting point).
- **Work out a price**.

**What you see**

- A free-shipping price: product + postage + VAT, marked up, rounded up to a .99 price. Postage is already inside it, so free shipping does not reduce what you keep.
- What you pay Inkthreadable, and what you keep after the card fee.
- A range 10 points under and over that markup.
- “Garment if postage is extra” is the lower sticker price if the customer pays postage separately. Using that lower price *and* free shipping drops the margin.
- A comparison with what hoodies already sell for, so a price that has run away from the rest of the range is obvious.

---

## Settings

### Product mapping

**What it is for:** telling the app which Shopify product is printed on which Inkthreadable garment (the “blank”), so profit can be calculated when there is no linked fulfilment — and as a fallback when there is.

**How it works, in order**

1. Inkthreadable invoices already in the app become rows on **Blanks** (JH001 hoodie, AT002 tee, …).
2. On **Mapping**, each Shopify product is assigned one of those blanks.
3. Each size/colour is matched to an Inkthreadable SKU (for example `AT002-DBL-L`) so the unit cost is the price they actually charged.

**The AWDis 180 t-shirt (most StayLit tees)**

That garment is Inkthreadable code **AT002**: [The AWDis 180 T-shirt](https://www.inkthreadable.co.uk/the-awdis-180-t-shirt). It does **not** appear on Blanks until invoices have been turned into catalogue rows. Inkthreadable puts the Shopify design name on the line (“Perfect Peace Graphic T-Shirt”) and the real blank in the SKU (`AT002-…`).

To get it in:

1. **Data & sync** → **Link supplier orders**. Leave the page open until it finishes. That rebuilds blanks from stored invoices. You should then see **The AWDis 180 T-shirt** / **AT002** on Blanks.
2. **Data & sync** → **Suggest product mappings** (or the same button on Mapping). Confirmed maps stay put.
3. Open **Mapping**, filter **Needs review**, and confirm the tees that now say AT002.

Do not map those tees onto a hoodie or a Stanley/Stella Rocker just because that blank is in the list. If AT002 is still missing after step 1, add it on Blanks (name `The AWDis 180 T-shirt`, code `AT002`, brand `AWDis`), assign it on a product, then **Create missing variants** with the unit cost from an Inkthreadable invoice (not a guess).

**What you see**

- How many sold units have a cost vs still unknown.
- How many products need review.
- How many are marked digital (cost is £0 on purpose).
- A table of products and mapping status.

**What you can do**

- Filter: needs review / all / digital / confirmed. Never-sold drafts and archived leftovers stay hidden. Archived products that sold stay on the list (labelled archived) so a cost can still be mapped. Use **Show drafts & archived** for the rest.
- **Suggest mappings** (safe to re-run; confirmed matches stay).
- Open a product to confirm a suggested blank, pick a blank, mark **digital / no supplier**, or leave it unmapped. The same blank (AT002, JH001) can be reused on every tee / hoodie / sweatshirt.
- Map individual variants when sizes or single vs double sided differ.
- Create a blank on the product page if it has never been invoiced.

**What it can tell you**

- Why Products still shows **—** on profit.
- Which lead magnets should be digital so they stop looking like missing prices.

---

### Product mapping → Blanks

**What it is for:** the Inkthreadable garments this shop has been charged for, grouped by product code (AT002, JH001, STTU758, …). There is no public catalogue API.

**What you see**

- Each blank, code, brand, variant count, how many shop products use it.
- **Phased out** when Inkthreadable stopped using it. Old costs are kept.

**What you can do**

- Search by name or code (try `AT002` or `180`).
- Open a blank to see variants, historic unit costs, and which shop products use it.
- Add a blank that has never been invoiced, then assign it on Mapping and set a unit cost.
- Rebuild from invoices via Data & sync → Link supplier orders.

**What it can tell you**

- What you have actually been charged for over time.
- That a discontinued hoodie can still explain last year’s profit.

---

### Data & sync

- **Update everything** runs every step in order: Shopify, payouts, visitors, Inkthreadable, linking print jobs to orders, mapping suggestions, bank-match suggestions and payout matching. Each step is listed with a tick or the reason it failed. One failing step does not stop the others.
- **Bank (Monzo)**: upload the CSV export.
- **Data sources** shows when each source last updated.
- **Advanced** runs one step at a time, and imports the old Finance Dashboard spreadsheet (read only). You should rarely need it.

### Categories

Rules that file Monzo rows into categories. The lowest priority number is tried first and the first match wins. **Apply rules** never changes a row you categorised by hand, and edits you make to rules are kept. Two rules were added in December 2026:

- Money **in** from “SHOPIFY INC” is a **Shopify Payout**. Since September 2026 Shopify Payments deposits arrive under that name instead of Stripe. They had been filed as Store Hosting.
- Monzo **pot** transfers (for example “Ad Spend Pot”) are your own money moving, so they are filed as **Ignore**.

To fix a single row, use **Transactions** instead of a rule.

---

## What the symbols mean

| You see | It means |
| --- | --- |
| **—** | The app does not have enough to state a number. Not zero. |
| Green dot | On target / found / fine |
| Amber dot or **!** | Worth a look |
| Red dot | Too low or losing money |
| Hollow dot | Can't be checked (no cost) |
| **~£** | Approximate: some items sold have no cost, so the margin of the rest is applied |
| **actual** | From Inkthreadable's invoice or Shopify's payout |
| **Shopify** cost | Cost per item in Shopify, including postage and VAT |
| **price list** | Inkthreadable's catalogue price + typical postage + VAT |

---

## What this app will not do

- Invent a cost, a bank match, or a supplier link.
- Change a category, mapping or match you chose by hand.
- Count a supplier refund or pot transfer as sales.
- Write a profit figure when a cost is missing.
- Change real books from **What if…**.
- Overwrite the Finance Dashboard workbook.

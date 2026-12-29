# Agents, offers, prepaid orders and milestone payouts

| Add-on | What it adds |
|---|---|
| `ordershed_agents` | buyer stock with QR labels, reorder drafts, read-only Outlook, approval by email, alerts in Slack / Teams / Google Chat |
| `ordershed_deals` | offers side by side with the best fit, prepaid orders, shops paid at milestones |

Nothing below is on until someone switches it on.

## What agents may do

An agent only drafts. Approving a draft asks OrderShed for a price; it never buys. The quote that follows is still accepted on the portal.

* **Stock:** at or below the minimum, one reorder is drafted. The same item is not drafted again while it waits, is on the way, or was rejected in the last 7 days.
* **Email:** new Inbox mail is checked every 5 minutes. Mail that is not a parts request is not stored. With the AI on, only mail with a buying word goes to the model, and any quantity or word that is not in the email is thrown away. With the AI off, lines like `20 nos M8 bolt` are read by fixed rules.
* **Approval link:** opening it changes nothing; a button must be pressed. It lasts 14 days. Chat channels get a link that needs a login, never the personal one.
* **Shelf label:** records used or received for that one item without a login. It shows no price.

## Switching on Outlook

1. In Microsoft Entra, register an app for accounts in any organisation. Redirect address (Web): `https://<floor address>/my/agents/outlook/back`.
2. Delegated permissions: `offline_access`, `User.Read`, `Mail.Read`. Nothing else.
3. In Floor, Settings > Technical > System Parameters: `ordershed_agents.ms_client_id` and `ordershed_agents.ms_client_secret`. Type them there; never send them in chat or email.
4. Other companies' IT may block apps from an unverified publisher, so complete Microsoft's publisher verification.

Gmail is not built. Reading Gmail for customers needs Google's restricted-scope review and a yearly security assessment. A refresh token gives access to mail: it is readable by the settings group only, so keep database backups private.

## Offers and prepaid

* Company > Offers and payouts: "Buyers pay before work starts", and how many supplier quotes show the offers by themselves (0: the team presses "Show offers to the buyer" on the job).
* The job needs "For buyer order".
* Score: price 50, date 25, delivery record 25. An offer in time always comes before a late one. Our markup is not in the score. A record shows after 3 finished orders.
* A prepaid order is confirmed by an online payment of the full amount, or when accounts press "Money received". Then the chosen shop's order is placed by itself. If the shop changed its quote meanwhile, a person gets a to-do instead.
* Buyers with approved terms are not prepaid.

## Milestone payouts

| Milestone | Share | Proof |
|---|---|---|
| Order placed | 30% | shop order confirmed, buyer's money in |
| Inspection passed | 40% | every report on the order says pass |
| Buyer accepted | the rest | buyer said it arrived, or no complaint for 5 days after shipping; shop invoice posted and matching. Also released when the promised or legal pay-by date comes with no dispute |

A person is asked when: an inspection failed or passed with conditions, a problem is open, the bank account is new or changed, the payment is over the one-payment limit (₹2,00,000) or the day's limit (₹10,00,000), or the buyer's order was cancelled.

These orders are left out of the weekly payout batch, so a shop is not paid twice.

**Without RazorpayX:** choose due payments in Accounting > Vendors > Milestone payouts, download the bank file, pay, then "Mark as paid".

**With RazorpayX:** set `ordershed_deals.razorpayx_key_id`, `..._key_secret`, `..._account`. Allow the server's IP address in RazorpayX. Start with test keys and one small payment. Every try for one milestone carries the same idempotency key, so a timeout cannot pay twice.

Before showing offers, set the GST rate on the product "Part made to drawing" (Sales Taxes). Offers cannot be shown to a buyer without it, because the buyer pays the total in full.

The buyer's screens (menu, home, one style on every page) are the add-on `ordershed_app`. It installs by itself once `ordershed_agents` and `ordershed_deals` are both installed. Visitors, shops that only sell and the team see no change.

It starts switched off. System Parameters: `ordershed_app.pilots` = logins that see it, comma-separated (try it yourself first); `ordershed_app.on` = `1` shows it to every buyer.

Ask the CA before going live: TDS on shop payments (it is not deducted from the first two milestones), GST on advances received from buyers, and the wording of the prepaid and refund terms.

## Control: one page to run OrderShed

Floor > Control (add-on `ordershed_control`). Three columns, Buyers, Suppliers and Our team, show what is waiting; a click opens the list.
Administrators also see the switches: Decibyl for the team, Decibyl for everyone else, the AI model, the new buyer screens (first for chosen logins), and prepaid orders.
"Save switches" applies them at once. Keys are never shown or typed there.

## Agents that prepare our team's work (`ordershed_crew`)

Decibyl > Work to approve. Every half hour the agents compare Floor's records with fixed rules (`models/rules.py`) and draft what is due. Switches: Control > Agents that prepare work. All off after installing.

| Agent | Prepares |
|---|---|
| Request | part lines from the buyer's text, Excel or CSV (PDF and photos with the AI on), and one question about what is missing |
| Price | a price request to matching verified shops, up to 2 reminders, then "show the offers" or "call them" |
| Chasing | accept the order (after 1 day), certificates (3 days before the date), an update (after 2 to 5 quiet days), late orders; after 2 emails without an answer, a call |
| Buyer | a new date later than asked, quotes without an answer (3 days), chosen but not paid (1 day); at most 2 each |

- A person can change the words and the shops before approving. Skip counts as handled.
- The rule is checked again at the moment of approval. If the shop answered meanwhile, nothing is sent.
- "Reminders to shops go out without asking us" covers only reminders to shops, Monday to Saturday, 9 to 18. Price requests, offers and every message to a buyer always wait for a person.
- No draft names the buyer to a shop or the shop to a buyer. Check what you type yourself.
- The AI only reads requests. A quantity or part that is not in the buyer's text is dropped; what it reads from a file is marked for checking. For the AI, the server's AWS role needs the Bedrock permission in docs/DECIBYL.md.

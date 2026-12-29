# Decibyl, the assistant

Its first name was AKBAR, so the add-ons, settings and code still say `akbar`. People using it only see Decibyl.

One assistant in three places: ordershed.com, the buyer and supplier portal, and inside Floor.
Every answer comes from Floor's own records or from answers the team wrote. The AI finds and words them.

| Add-on | For | What it adds |
|---|---|---|
| `floor_akbar` | any Floor | the chat window, stored chats, review queue, written answers, look-ups in every app the person may open, to-dos |
| `floor_akbar_buy` | any Floor with Purchase (installs by itself) | the whole purchase cycle, from request to paid |
| `ordershed_akbar` | the OrderShed back office | buyers, suppliers, the 12-step order path, shop updates, rate card, chasing stuck orders |

## The fixed order path

A step counts only when Floor holds the record that proves it (`ordershed_akbar/models/order_path.py`). The AI cannot move an order.

| | Step | Proof in Floor | What Decibyl does |
|---|---|---|---|
| 1 | Requirement received | enquiry or quotation | takes the requirement and files, asks for what is missing |
| 2 | Being priced | quotation has lines | reads the drawing, rough estimate from our rate card, shows jobs to suppliers and takes their price |
| 3 | Quote sent | quotation sent | tells the buyer and links the quote |
| 4 | Order confirmed | quotation accepted | |
| 5 | Placed for manufacturing | all purchase orders confirmed | |
| 6 | In manufacturing | shop update, or our production order | asks the shop for updates, warns the team of delays |
| 7 | Testing and inspection | receipt, shop update or an inspection report | |
| 8 | Passed and packed | every report passed | a failed report shows as a problem |
| 9 | Shipped | every delivery done | carrier, tracking number, documents |
| 10 | Delivered | buyer or team recorded it | takes "arrived" or "something is wrong" |
| 11 | Invoiced in full | nothing left to invoice | amount to pay |
| 12 | Paid and closed | every invoice paid | |

A daily job (`_os_chase`) gives the order's owner one to-do when a step that waits for us or the shop takes too long. Limits are in `STEPS`.

**For the path to work, link the shop's work to the buyer's order:** set "For buyer order" on the supplier job. Jobs made with
"AI read requirement" are linked by themselves. A purchase order that has the order number as its source is found too.

## Buying (request to paid)

Staff can type what they want, attach a paper, or only use the buttons. After each step Decibyl shows the next one, already filled in.

| Step | Decibyl does it with | Fixed check before it is saved |
|---|---|---|
| Request | Ask to buy (anyone in the company) | items matched to Floor; new ones are marked |
| Ask vendors | Ask vendors for prices, up to 5, with email | vendor name must fit one vendor; not asked twice |
| Price | Enter a vendor's price | every item needs a price |
| Compare | table: total, delivery date, past on-time orders | plain arithmetic; Decibyl marks the lowest and never chooses |
| Order | Confirm an order | approval rules hold; others can be cancelled |
| Approve | Approve or reject | only the named approver; a reason to reject |
| Goods in | Receive goods, all or part, with a lot or heat number | never more than ordered |
| Bill | Enter a vendor's bill, from a photo or typed | same bill twice is refused; total compared with order and receipt |
| Post | Check and post a bill | ordered, received and billed must agree, and the paper's total within 1 rupee |
| Paid | Record a payment made | never more than is due. It records; it moves no money |

Also: add a vendor, remind a vendor, cancel an order, low stock, price history, new enquiry, draft quotation.
Every action runs with the person's own rights. If the document changed after it was shown, Decibyl stops and asks to start again.
Not covered: goods sent back, credit notes, serial numbers, foreign-currency landed cost, paying through a bank.

## Rules in code

- A person sees records only when signed in, or after typing a six-digit code sent to their email. An email typed in a form proves nothing.
- A contact without a login sees only what is in their own name. Suppliers never see the buyer; buyers never see the shop or our costs.
- Decibyl prepares, the person presses Confirm, fixed code saves the values that were on the screen. Each one runs once.
- A sentence with a price, "48 hours" or "guarantee" that is not in our records is cut, and the chat is put up for review.
- Limits: 60 messages a day per chat, 1,000 AI answers a day in total, 2 AI answers at the same time, so Floor stays quick for everyone.
- With the AI off or failing, buttons, forms, tracking and written answers still work.

## Fixing a wrong answer

Floor > Decibyl > To check. Open the chat, press "Write the right answer", save, then "Mark as fixed". It is used from the next question.
A chat gets there when Decibyl had no answer, hit an error, was marked not helpful, cut a price, or someone asked for a person or reported a problem.

## Going live

1. `scripts/server_deploy.sh`, then on the back office database: `odoo -d nautomationlabs -i ordershed_akbar --stop-after-init`
   (for a factory's own Floor: `-i floor_akbar`).
2. Settings > Technical > System Parameters:

| Key | Start | Meaning |
|---|---|---|
| `floor_akbar.on` | 1 | 0 hides Decibyl everywhere |
| `floor_akbar.public` | 0 | 1 lets website visitors and portal users chat |
| `floor_akbar.ai` | 0 | 1 uses the AI model |
| `floor_akbar.team_email` | empty | who hears about new requirements and people who want a person (empty: the company's email) |
| `floor_akbar.model`, `floor_akbar.region` | Nova Pro, Mumbai | the Bedrock model |
| `floor_akbar.ai_tokens_per_month` | 5000000 | stops the AI for this Floor until the 1st; buttons and forms keep working |
| `floor_akbar.ai_calls_per_day`, `ai_at_once`, `messages_per_chat_day`, `keep_days` | 1000, 2, 60, 365 | limits, and days a chat is kept |

3. For the AI, the server's own AWS role needs one permission (no key is stored):
   `bedrock:InvokeModel` on `arn:aws:bedrock:*:<account>:inference-profile/apac.amazon.nova-pro-v1:0` and
   `arn:aws:bedrock:*::foundation-model/amazon.nova-pro-v1:0`. Containers also need the instance's metadata hop limit at 2.
4. Fill Decibyl > Rate card for rough estimates. While it is empty, Decibyl gives none.

## Daily check from the Agent-AKBAR repo

`GET /akbar/v1/review` with a reviewer's API key returns counts, reasons and links. No names or chat text leave Floor.

## Tests

`odoo -d <db> -u floor_akbar,ordershed_akbar --test-tags /floor_akbar,/floor_akbar_buy,/ordershed_akbar --stop-after-init`

`akbar.js` is copied to the website repo (`orsdershed-site/akbar.js`). Change it here first.

## One AI for all of Floor

Control > AI. One switch, a first choice and a backup, used by Decibyl, the agents and "Read requirement with AI" (`ordershed_crew/models/one_ai.py`).
If the first choice does not answer, the backup does, in the same request. "Test the AI" asks each one a tiny question and shows the result.

| Choice | Needs | Where data goes |
|---|---|---|
| Amazon Nova Pro, on Bedrock (first) | the server's AWS role: `bedrock:InvokeModel` for `apac.amazon.nova-pro-v1:0` | Asia-Pacific |
| Claude, with our Anthropic key (backup) | `ordershed.ai_api_key` in System Parameters | to Anthropic, may leave India |
| Claude Sonnet 4.6, on Bedrock | the same AWS right for `global.anthropic.claude-sonnet-4-6`, and Anthropic's use case form filled in by the account owner | may leave India |

The daily, monthly and "at once" limits count for all of them. With the switch off, "Read requirement with AI" works as before, with its own key.

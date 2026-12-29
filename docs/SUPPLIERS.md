# Supplier app (`ordershed_vendor`)

Switch: Control > Supplier app. Off after installing. While off, the old supplier pages stay as they were.

| Step | Supplier | Our team in Floor |
|---|---|---|
| Join | `/suppliers/join`: company, email code, password | |
| Verify | Company profile: business, work, bank, documents, agreement | Suppliers > Verification: pass or send back each section, confirm the bank account by phone |
| Work | Picks processes and machines, or a catalogue, or both | Set the process on a job; only shops with it see the job |
| Order | Accept with a date, or decline (stock goes back) | A declined order makes a to-do |
| Make | Updates, delays with a new date | Control > Problems reported by shops |
| Certificates | Uploads. Needed files block the shipment until uploaded | Suppliers > Certificates: accept, ask again, show to buyer |
| Ship | Boxes, labels, packing list, transporter | Receive the parts: the shipment closes by itself |
| Invoice and payouts | Uploads the invoice, follows each payment and its UTR | Accounts posts the bill and pays |

Rules
- No drawing or quote before the business details and the agreement. No order before verification.
- No payout before the shop accepts the order, or to an account nobody confirmed by phone. A changed account must be confirmed again.
- A shop never sees the buyer. A buyer never sees the shop. A certificate reaches the buyer only after "Show to buyer": check first that the shop's name is not in it.

Not connected yet: live GSTIN lookup and bank penny test (a person checks both). The agreement text needs a lawyer.

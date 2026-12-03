Extract the following fields from the provided content.

If a field cannot be determined, apply this policy: Left empty and listed as missing when the sources do not mention it; never guessed.

1. Customer_and_case (string, OPTIONAL): Customer name, contact details, case/reference number, date received
2. Request_summary (string, OPTIONAL): What is asked, urgency, deadline, requested action
3. Money (string, OPTIONAL): Amounts, currency, invoice number, due date, payer, payee
4. Location_and_assets (string, OPTIONAL): Address or place, coordinates or area, property/asset ID
5. Obligations_and_dates (string, OPTIONAL): Contract parties, start/end dates, conditions, renewal/cancellation terms
6. Routing (string, REQUIRED): Responsible team, reason with source quote, needs_human_review flag
7. Sensitive_data (string, REQUIRED): Presence of personal ID numbers, health or financial details: type and location only, never the values
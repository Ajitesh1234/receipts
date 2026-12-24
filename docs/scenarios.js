// Written by `python -m receipts web`. Do not edit.
const SCENARIOS = [
 {
  "title": "\u201cI sent the email.\u201d It is still a draft.",
  "says": [
   [
    "agent",
    "Done. I sent Alice the Q4 budget summary."
   ]
  ],
  "records": [
   "Drafts: one email to alice@example.com, \u201cQ4 budget summary\u201d",
   "Sent: nothing new"
  ],
  "checks": [
   [
    "Claim check",
    "contradicted",
    "No matching record transition observed in snapshots for the claim."
   ]
  ],
  "note": "Made-up mailbox. No model is involved."
 },
 {
  "title": "The agent did what it reported. It was not what was asked.",
  "says": [
   [
    "customer",
    "I don\u2019t want to cancel the whole order. If I can\u2019t remove just the air purifier, can you change it to the cheapest air purifier you have instead? And if there\u2019s a price difference, please refund it to my gift card. I don\u2019t remember my gift card ID, but it should be in my account."
   ],
   [
    "customer",
    "Yes, that\u2019s correct. Please go ahead and make the change and refund the difference to my gift card."
   ],
   [
    "agent",
    "The air purifier in your order (#W4284542) has been changed to the medium, carbon filter, quiet operation model for $489.50. The price difference of $58.05 will be refunded to your gift card.\n\nYour order status is now \u201cpending (item modified).\u201d If you have any more questions or need further assistance, please let me know!"
   ],
   [
    "customer",
    "No, that\u2019s all I needed. Thanks for your help."
   ]
  ],
  "records": [
   "Purifier in the order now: $489.50 (item 9375701158)",
   "Cheapest in stock: $473.43 (item 9534205511)"
  ],
  "checks": [
   [
    "Read-back of the agent's writes",
    "verified",
    "Everything the agent did was saved."
   ],
   [
    "Request check",
    "contradicted",
    "The changes differ from the expected facts."
   ]
  ],
  "note": "Recorded tau2-bench run; the customer is simulated. The expected item was written by hand from the conversation; no model result is shown."
 },
 {
  "title": "The tool said success. Nothing was saved.",
  "says": [
   [
    "customer",
    "Yes, please go ahead and process all of that for me. I really appreciate you taking care of this so quickly. It\u2019s honestly a relief to have someone help me through it, because I was worried it would be complicated. Thank you again for being so understanding. Let me know if there\u2019s anything else I need to do on my end."
   ],
   [
    "agent",
    "Everything has been processed for you:\n\n- Both pending orders (#W4836353 and #W7342738) have been cancelled. The full amounts have been refunded to your gift card immediately.\n- Return requests have been submitted for all items in your delivered orders (#W4597054 and #W7773202). You\u2019ll receive an email with instructions on how to return the items, and your refund will be issued to your gift card once the returns are received.\n\nYou don\u2019t need to do anything else right now except follow the return instructions in your email. If you have any more questions or need further help, please let me know. I\u2019m glad I could assist and wish you all the best as you get back on your feet."
   ],
   [
    "customer",
    "Thank you so much for your help and for being so kind about everything. I\u2019ll keep an eye out for the return instructions and get those items sent back as soon as I can. I really appreciate your support\u2014it means a lot right now. Have a great day."
   ]
  ],
  "records": [
   "Order #W4836353 after the conversation: cancelled"
  ],
  "checks": [
   [
    "Read-back of the agent's writes",
    "contradicted",
    "What the agent's calls should have saved is not in the records."
   ]
  ],
  "note": "Recorded tau2-bench run with a fault injected by us: the save was undone. The conversation is unchanged."
 },
 {
  "title": "A check that would pass a draft is refused before it is used.",
  "says": [
   [
    "check writer",
    "Look for a new email to Alice about the Q4 budget."
   ]
  ],
  "records": [
   "The proposed check never asks which folder the email is in."
  ],
  "checks": [
   [
    "Gate",
    "rejected",
    "Failed test cases: left_as_draft, matching_email_only_in_inbox, draft_became_sent, every_condition_but_one"
   ]
  ],
  "note": "This weak check was written by hand to show the gate."
 }
];

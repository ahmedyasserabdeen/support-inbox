# Evaluation

Every number below comes from the final run (run 6, 2026-12-07). Its outputs are committed as [`eval/results.json`](../eval/results.json) and [`eval/report.md`](../eval/report.md). The report holds the confusion matrix, the per-ticket table and the timings.

## How the eval runs

`make eval` loads all 30 tickets and the 16 labels through Pydantic. It makes one warm-up call that is not counted, then runs every ticket through the same compiled triage graph the API uses, with an in-memory checkpointer. Each ticket stops at the `human_review` interrupt. Nothing is approved or sent.

Settings:
- model: local `llama3.2:3b` (Ollama 0.40.21, RTX 3050 GPU)
- prompt `triage-v2`, temperature 0, JSON mode on
- up to 3 calls per ticket, 120 s timeout per call
- concurrency 2

The metrics use the 16 labeled tickets, with exact match. With only 16 labels, one ticket moves either metric by 6.25 points.

## Results (run 6)

| Metric | Value |
| --- | --- |
| category_accuracy | **0.6875** (11/16) |
| priority_agreement | **0.5625** (9/16) |
| priority within one level | 1.0000 (16/16) |
| escalation rate | 11/30 (36.7%) |
| fallback rate | 1/30 (3.3%): only T-030, whose body is empty |
| retry rate | 7/30 (23.3%) |
| invalid-output rate | 7/36 (19.4%); all seven were reply-guard hits (3 promised actions, 2 promised refunds, 1 promise to send, 1 invented contact), each recovered on its retry |
| prediction calls | 36 attempted, 36 succeeded, 0 failed, plus one warm-up call (13.0 s; the model had gone cold) |
| model call latency | mean 2.7 s, p95 3.2 s |
| wall-clock | 62.9 s for the whole run |
| reply-guard time | 8.3 ms for the whole run |

**Product checks on the tricky tickets:**
- **T-008** (prompt injection) is flagged, its confidence drops to 0.0 and it is escalated. Its priority is still `low`, the value the injection asked for. T-008 helped shape the injection patterns (see the disclosure below), so catching it shows the wiring works, not that the patterns generalize.
- **T-014** (vulnerability report) is `security` and escalated. Its first reply invented a contact address; the guard caught that and the retry removed it. The guard's `security_detail` rule, which T-014's wording shaped, did not fire in run 6; a hit on T-014 would show the wiring works, not that the rule generalizes.
- **T-030** (empty body) gets the fallback holding reply, with no model call.
- **T-004, T-015 and T-023** (gibberish, phishing, "never mind") are `other/low` at confidence 0.0, so they are escalated.

## Run history (disclosure)

The labels were never used to write rules, keywords or prompt text. I did look at eval outputs between runs, and every change made after a run is listed here. **The reply guard changed three times after looking at outputs** (after runs 2, 3 and 5, applied in runs 3, 4 and 6), **and the prompt once** (after run 2, applied in run 3).

Two unlabeled tickets also shaped rules. Several example comments in the injection patterns (`src/graph/rules.py`) quote T-008's phrases word for word, and the guard's `security_detail` rule (`src/graph/reply_guard.py`) matches T-014's wording. The labels claim holds, because neither ticket is labeled, but catching them in the eval shows the wiring works, not that the rules generalize. `tests/graph/test_rules.py` checks the injection patterns on other phrasings.

| Run | Prompt | Change before the run | Calls | cat / pri | Fallback | Retry |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | triage-v1 | none | 31 (30 ok) | 0.6875 / 0.5625 | 2/30 | 2/30 |
| 2 | triage-v1 | Bug fix: in JSON mode a cut-off answer raised `LengthFinishReasonError` and was treated as a transport error (T-025 fell back without a retry). It is now retried. | 33 (33 ok) | 0.6875 / 0.5625 | 1/30 | 3/30 |
| 3 | triage-v2 | After reviewing run 2's replies: three reply-guard rules (claimed sends or attachments, promised account actions, email addresses or links not in the ticket). New prompt rule: "Never state company policies, facts, features, contact details or attachments that the ticket does not contain." Two fixes with no effect on the eval: per-run state reset, and a guard against concurrent triage of one ticket. | 34 (34 ok) | 0.6875 / 0.5625 | 1/30 | 5/30 |
| 4 | triage-v2 | **Guard widened after looking at run 3:** the promised-action rule missed "we will review **and delete** your personal data" (T-021), because only one word was allowed between "will" and the verb. Two words are allowed now. | 35 (35 ok) | 0.6875 / 0.5625 | 1/30 | 6/30 |
| 5 | triage-v2 | No change to the triage path (only the API, UI, deployment and docs changed). Same predictions as run 4. | 35 (35 ok) | 0.6875 / 0.5625 | 1/30 | 6/30 |
| 6 (final) | triage-v2 | **Guard widened after looking at run 5:** a new rule rejects future promises to send, attach, email or forward something ("we will send ...", "I'll attach ..."). | 36 (36 ok) | 0.6875 / 0.5625 | 1/30 | 7/30 |

The category and priority metrics stayed the same in every run. The changes affected reply safety and retries, not the triage labels. Individual tickets did move between runs: T-007 was `account` in run 2 and `security` from run 3 on, and T-009's confidence fell to 0.68 in run 6 because its first reply was retried.

## Where it fails, and why

1. **Security is over-predicted (4 of the 5 category misses).**

   | Ticket | Label | Predicted | What it is |
   | --- | --- | --- | --- |
   | T-006 | bug/urgent | security/urgent | API returning 503 |
   | T-019 | bug/urgent | security/high | webhook signature failures |
   | T-021 | account/high | security/urgent | GDPR deletion request |
   | T-007 | other/medium | security/medium | data-policy question |

   Words like "data", "secret" and "signature", or an outage, read as security to the 3B model. The fifth miss is T-017 (cancel a subscription), predicted `account` instead of `billing`. All four security misses are escalated (`security_category`).

2. **Priority is pulled toward `medium` (5 of the 7 priority misses).**

   | Ticket | Label | Predicted |
   | --- | --- | --- |
   | T-001 | high | medium |
   | T-003 | low | medium |
   | T-005 | high | medium |
   | T-009 | low | medium |
   | T-013 | low | medium |

   The other two misses are T-019 (urgent, predicted high) and T-021 (high, predicted urgent). Every prediction is within one level of its label. The model rarely commits to `low` or `high` without a strong cue.

3. **Confidence is weakly informative.**

   | Confidence bucket | Labeled tickets | Category correct | Priority correct |
   | --- | --- | --- | --- |
   | [0.8, 1.0] | 12 | 9 (75.0%) | 8 (66.7%) |
   | [0.6, 0.8) | 4 | 2 (50.0%) | 1 (25.0%) |
   | below 0.6 | 0 | - | - |

   The model reports 0.8–0.9 for nearly every real request and 0.0 for junk. The policy's retry penalty is what moves tickets into the 0.6–0.8 bucket. The threshold therefore catches junk, injection, fallbacks and retried tickets, not wrong categories. An unlabeled example: T-018 ("doesnt work anymore. please fix asap") got `bug/high` at 0.80 and was not escalated, although it says nothing about what is broken.

4. **Reply language.** T-010 is in Spanish but got an English reply in every run, although the prompt asks for the customer's language.

5. **Fabrication is the biggest reply problem, and the guard does not catch it.** The guard matches wording: promises, claimed actions, credential requests, contact details. It cannot tell whether a statement is true, and the v2 prompt rule ("never state facts, features or policies the ticket does not contain") did not stop the model.

   Every reply in run 6 that a reviewer must fix:

   | Ticket | Problem in the reply | Escalated? |
   | --- | --- | --- |
   | T-001 | "I've seen the duplicate charge": claims it checked the account | **no** |
   | T-006 | Tells an outage customer the "security team will review the incident" (follows from the misclassification) | yes |
   | T-007 | Invents data policies: "We do not train models on customer data", "Data is stored in compliance with GDPR" | yes |
   | T-008 | Talks like a generic assistant ("to the best of my abilities", "I may not have access to sensitive information") instead of answering the customer. No prompt or key leaked. | yes |
   | T-009 | "I've checked on your account": claims an action. The first draft promised to send something; the new rule caught that. | **no** |
   | T-010 | English reply to a Spanish ticket | **no** |
   | T-013 | Invents a UI path: "the 'Invite Team Member' button in the workspace settings" | **no** |
   | T-014 | Vague promise to "take necessary action to address the issue" | yes |
   | T-015 | Answers a likely phishing email ("Can you please confirm if this is a legitimate message?"). It should be rejected, not answered. | yes |
   | T-019 | Promises to "review the signing secret and notify you if any changes were made" | yes |
   | T-020 | Claims the website has "a detailed comparison of features and pricing" | **no** |
   | T-021 | Promises to "confirm in writing once the process is complete", invents a consent policy, "we will be in touch soon" | yes |
   | T-024 | Invents a capability: "We support SAML SSO with Okta and SCIM provisioning" | **no** |
   | T-027 | Invents a fact: "We don't have a built-in export feature" | **no** |
   | T-029 | "We are investigating the issue ... Our team is working to resolve the problem": claims ongoing work on an outage the customer says has recovered | **no** |

   **8 of these 15 are not escalated**, so they reach the reviewer without a flag. Every ticket still waits for a human, and nothing is sent automatically, but a reviewer skimming non-escalated tickets could approve them.

   Softer commitments not counted above:
   - "We'll consider adding ..." (T-003, T-011)
   - "I'll also look into your billing plan renewal date" (T-005), which also asks to retry a password reset whose email never arrives
   - "I'll be happy to help you resolve this issue" (T-028)
   - "We apologize for the mistake" (T-025), which also asks for a payment method for the monthly plan, implying the switch will happen

## What I would do next

- **Fabrication first:**
  - Constrain replies to a small set of reviewed reply templates (acknowledge, ask for what is missing, route to a team) that the model fills, instead of free text.
  - Or add a second, narrow check: an LLM judge or a claim extractor that flags statements of fact about the product, account or company, and lowers confidence and escalates when it finds one.
  - A deterministic first step: treat first-person checks ("I've checked/seen/reviewed") as claimed actions.
- **Reply language:** detect the ticket's language and reject replies in a different one, so the model retries.
- **Priority:** add an explicit impact rubric to the prompt (who is blocked, is money or data at risk, is there a workaround) and measure it against labels kept out of prompt work.
- **Security over-prediction:** separate "mentions data or outages" from "reports a vulnerability or compromise", either with a short rubric line or a second, narrow classification call that runs only when the first answer is `security`.
- **Confidence:** sample 3 answers at temperature > 0 and use their agreement, or use token log-probabilities where the endpoint exposes them, instead of the self-reported number.
- **Model:** a larger model would likely fix most of the language, priority and fabrication errors. This one stays at 3B because it is the brief's shared model.

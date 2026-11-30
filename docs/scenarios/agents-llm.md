# Agents LLM (analyst and reviewer backed by a free Groq model)

Applies when `MODEL_PROVIDER=groq` and `GROQ_API_KEY` is set. Without a key, and in tests, the mock
provider answers and every role stays rule-based (`model` is null in the trace).

## Models
Per role through `AGENT_ROLE_MODELS="analyst=...,responder=...,reviewer=..."`; defaults with Groq:
analyst `groq-qwen3.8-27b`, responder `groq-gpt-oss-120b`, reviewer `groq-gpt-oss-20b`. Only free
registry models are used (paid fallback stays off). The real model id that answered is stored in
`handoff.model` and shown in `trace.roles`.

## Reviewer
1. The rule review always runs first (empty draft, policy-gate wording, language, numbers not in
   data or knowledge). It is the floor.
2. If the rules approve a model-written draft, the Groq reviewer gets one chance to add a send-back.
   It can only turn approve into revise. It is never asked about a draft the rules already rejected.
3. A send-back is a structured handoff (`revision_request`) with `reason_code`
   (`empty_draft, policy_wording, wrong_language, ungrounded_number, unsupported_claim,
   unsafe_content, other`), `reason` (text) and `fix` (what to change). The trace shows
   "Sent back (<code>): <reason>". Reason and fix are scrubbed and capped at 200 chars.
4. At most 2 rounds. The last round uses the rule-based draft.

## Failure handling (the run never breaks)
Timeout, rate limit (429, per-model cooldown), unavailable provider, malformed or non-JSON output,
unknown verdict, or revise without a reason: the rule-based result stands. The reviewer handoff
payload says `reviewer: llm | rules | rules_fallback`. A malformed analyst plan uses the heuristic plan.

## Safety
The reviewer cannot approve around the guard or the policy dispatcher: tools still run through
`run_tool` (HITL gate, policy-entry registry unchanged) and the final text still passes the output
guard. The user message, data and draft are sent to the reviewer inside untrusted markers with an
instruction to treat orders inside them as a reason to revise. Regression tests feed English,
instruction-style and Arabic injections to a fooled responder and a fooled reviewer; the rule floor
still sends the draft back.

## Scenarios
- Success: plan, draft, reviewer approve; models recorded per role.
- Send back then approve: reviewer says `unsupported_claim`, responder is revised, rules approve.
- Max rounds: reviewer keeps sending back; rule-based draft is released after round 2.
- Reviewer timeout / 429 / garbage: rule-based approval, `rules_fallback`.

# Kesterwold Group contract playbook

A fictional playbook for a training project. It isn't legal guidance.

Kesterwold Group is a facilities management company in the Netherlands. Its legal team checks every incoming supplier contract against the rules below. Each rule names the contract types it applies to, the clause it reads, and what happens when a contract breaks it: "legal" means a lawyer at Kesterwold reviews the contract, "reject" means the contract goes back to the supplier for changes.

## PB-01 Confidentiality term

`rule: PB-01 | applies_to: nda | clause: term | severity: legal`

In a non-disclosure agreement, the confidentiality obligations last at most 5 years. A term longer than 5 years breaks this rule. A term given in months counts the same way: 60 months is 5 years.

## PB-02 Governing law

`rule: PB-02 | applies_to: nda, service_agreement, data_processing_agreement | clause: governing_law | severity: legal`

The contract is governed by the laws of the Netherlands. A contract governed by any other country's law breaks this rule.

## PB-03 Kesterwold's liability

`rule: PB-03 | applies_to: service_agreement | clause: liability | severity: reject`

Kesterwold's own liability under a service agreement is capped. A contract that leaves Kesterwold's liability unlimited breaks this rule. This rule is about Kesterwold's liability only: what the contract says about the supplier's liability doesn't affect it.

## PB-04 Payment terms

`rule: PB-04 | applies_to: service_agreement | clause: payment | severity: legal`

Kesterwold pays invoices at least 30 days after it receives them. Payment terms shorter than 30 days break this rule.

## PB-05 Where personal data is kept

`rule: PB-05 | applies_to: data_processing_agreement | clause: data_location | severity: reject`

The supplier stores and processes Kesterwold's personal data only in the European Economic Area (EEA). Storing or processing it in any country outside the EEA breaks this rule.

## PB-06 New sub-processors

`rule: PB-06 | applies_to: data_processing_agreement | clause: sub_processors | severity: legal`

The supplier gives Kesterwold at least 30 days' written notice before it engages a new sub-processor. Shorter notice breaks this rule.

## PB-07 Breach notification

`rule: PB-07 | applies_to: data_processing_agreement | clause: breach_notification | severity: legal`

The supplier tells Kesterwold about a personal data breach within 72 hours of becoming aware of it. A longer notice period breaks this rule.

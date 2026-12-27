---
# Made-up example. Not a real agreement or company.
nda_id: N1
counterparty_id: C1
counterparty: Acme Corporation
aliases: [ACME Corp]
our_entity: Example Corp
nda_type: Evergreen
direction: Mutual
effective_date: 2014-05-01
termination_notice_days: 30
survival_basis: From end
survival_months: 36
affiliate_coverage: "Yes"
affiliate_confirmed_by: Sample Attorney
purpose_scope: evaluating a supply relationship
governing_law: Delaware
signed_status: Fully
review_status: Verified
source_url: https://sharepoint.example.com/sites/Legal/NDAs/N1-acme.pdf
sha256: f1fafba3a5c21bcaeb5b153e9db5d05d8ea9e153316feb1d01aec1c8d71b7788
signatories:
  - nda_id: N1
    party: Us
    name: Jordan Sample
    title: General Counsel
    signed_date: 2014-05-01
    evidence: {page: 2, quote: "/s/ Jordan Sample, General Counsel, 2014-05-01"}
  - nda_id: N1
    party: Them
    name: Alex Placeholder
    title: President
    signed_date: 2014-05-01
    evidence: {page: 2, quote: "/s/ Alex Placeholder, President, 2014-05-01"}
confidence:
  counterparty: 0.99
  our_entity: 0.99
  nda_type: 0.95
  direction: 0.97
  effective_date: 0.98
  termination_notice_days: 0.94
  survival_basis: 0.95
  survival_months: 0.95
  affiliate_coverage: 0.92
  purpose_scope: 0.93
  governing_law: 0.98
  signed_status: 0.97
evidence:
  counterparty: {page: 1, quote: "Acme Corporation"}
  our_entity: {page: 1, quote: "Example Corp"}
  nda_type: {page: 2, quote: "shall continue until terminated by either party"}
  direction: {page: 1, quote: "MUTUAL NONDISCLOSURE AGREEMENT"}
  effective_date: {page: 1, quote: "effective as of May 1, 2014"}
  termination_notice_days: {page: 2, quote: "thirty (30) days' written notice"}
  survival_basis: {page: 2, quote: "three (3) years after termination of this Agreement"}
  survival_months: {page: 2, quote: "three (3) years after termination of this Agreement"}
  affiliate_coverage: {page: 1, quote: "each party and its Affiliates"}
  purpose_scope: {page: 1, quote: "evaluating a supply relationship"}
  governing_law: {page: 2, quote: "laws of the State of Delaware"}
  signed_status: {page: 2, quote: "/s/ Alex Placeholder, President, 2014-05-01"}
---
## Page 1

MUTUAL NONDISCLOSURE AGREEMENT

This Agreement is effective as of May 1, 2014 between Example Corp and Acme Corporation for
the purpose of evaluating a supply relationship. It applies to each party and its Affiliates,
meaning any entity controlled by that party.

## Page 2

Term. This Agreement shall continue until terminated by either party on thirty (30) days'
written notice.

Survival. Confidentiality obligations continue for three (3) years after termination of this
Agreement.

Governing law. This Agreement is governed by the laws of the State of Delaware.

Signed for Example Corp: /s/ Jordan Sample, General Counsel, 2014-05-01

Signed for Acme Corporation: /s/ Alex Placeholder, President, 2014-05-01

---
# Made-up example. Not a real agreement or company.
nda_id: N3
counterparty_id: C4
counterparty: Initech Holdings
our_entity: Example Corp
nda_type: Engagement
direction: Mutual
effective_date: 2023-06-01
outer_limit_months: 24
survival_basis: From end
survival_months: 24
affiliate_coverage: Unclear
purpose_scope: Project Falcon
signed_status: Fully
review_status: Unreviewed
source_url: https://sharepoint.example.com/sites/Legal/NDAs/N3-initech.pdf
sha256: d6d6a238042c3d801687b181e4dfae7c30e06262d2134355d4bcfdb7cf9eb763
engagements:
  - id: G1
    name: Project Falcon
    counterparty_id: C4
    start_date: 2023-06-01
    end_date: null # not stated in the NDA
signatories:
  - nda_id: N3
    party: Us
    name: Jordan Sample
    title: General Counsel
    signed_date: 2023-06-01
    evidence: {page: 2, quote: "/s/ Jordan Sample, General Counsel, 2023-06-01"}
  - nda_id: N3
    party: Them
    name: Casey Example
    title: Director
    signed_date: 2023-06-01
    evidence: {page: 2, quote: "/s/ Casey Example, Director, 2023-06-01"}
confidence:
  counterparty: 0.98
  our_entity: 0.99
  nda_type: 0.92
  direction: 0.97
  effective_date: 0.97
  outer_limit_months: 0.93
  survival_basis: 0.94
  survival_months: 0.94
  purpose_scope: 0.95
  signed_status: 0.95
evidence:
  counterparty: {page: 1, quote: "Initech Holdings"}
  our_entity: {page: 1, quote: "Example Corp"}
  nda_type: {page: 2, quote: "until completion of Project Falcon"}
  direction: {page: 1, quote: "MUTUAL NONDISCLOSURE AGREEMENT"}
  effective_date: {page: 1, quote: "effective as of June 1, 2023"}
  outer_limit_months: {page: 2, quote: "no later than twenty-four (24) months after the effective date"}
  survival_basis: {page: 2, quote: "two (2) years after this Agreement ends"}
  survival_months: {page: 2, quote: "two (2) years after this Agreement ends"}
  purpose_scope: {page: 1, quote: "Project Falcon"}
  signed_status: {page: 2, quote: "/s/ Casey Example, Director, 2023-06-01"}
---
## Page 1

MUTUAL NONDISCLOSURE AGREEMENT

This Agreement is effective as of June 1, 2023 between Example Corp and Initech Holdings in
connection with Project Falcon.

## Page 2

Term. This Agreement continues until completion of Project Falcon, and in any case ends no
later than twenty-four (24) months after the effective date.

Survival. Confidentiality obligations continue for two (2) years after this Agreement ends.

Signed for Example Corp: /s/ Jordan Sample, General Counsel, 2023-06-01

Signed for Initech Holdings: /s/ Casey Example, Director, 2023-06-01

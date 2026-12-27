---
# Made-up example. Not a real agreement or company.
nda_id: N5
counterparty_id: C7
counterparty: Vandelay Imports
our_entity: Example Corp
nda_type: Evergreen
direction: One-way (we disclose)
effective_date: 2019-03-01
termination_notice_days: 30
survival_basis: None # looked for, no survival clause in the document
affiliate_coverage: Unclear
signed_status: Fully
review_status: Verified
events: [E2]
source_url: https://sharepoint.example.com/sites/Legal/NDAs/N5-vandelay.pdf
sha256: 7eeca27e9ff5bf59907949e06f95b069712bfdbc0e42ebef513a9b1099073f60
signatories:
  - nda_id: N5
    party: Us
    name: Jordan Sample
    title: General Counsel
    signed_date: 2019-03-01
    evidence: {page: 1, quote: "/s/ Jordan Sample, General Counsel, 2019-03-01"}
  - nda_id: N5
    party: Them
    name: Taylor Dummy
    title: Owner
    signed_date: 2019-03-01
    evidence: {page: 1, quote: "/s/ Taylor Dummy, Owner, 2019-03-01"}
confidence:
  counterparty: 0.98
  our_entity: 0.99
  nda_type: 0.93
  direction: 0.95
  effective_date: 0.98
  termination_notice_days: 0.94
  signed_status: 0.96
evidence:
  counterparty: {page: 1, quote: "Vandelay Imports"}
  our_entity: {page: 1, quote: "Example Corp"}
  nda_type: {page: 1, quote: "has no fixed end date"}
  direction: {page: 1, quote: "disclosed by Example Corp to Vandelay Imports"}
  effective_date: {page: 1, quote: "effective as of March 1, 2019"}
  termination_notice_days: {page: 1, quote: "thirty (30) days after written notice is received"}
  signed_status: {page: 1, quote: "/s/ Taylor Dummy, Owner, 2019-03-01"}
---
## Page 1

ONE-WAY NONDISCLOSURE AGREEMENT

This Agreement is effective as of March 1, 2019. It covers confidential information disclosed
by Example Corp to Vandelay Imports.

Term. This Agreement has no fixed end date. Either party may end it, effective thirty (30)
days after written notice is received.

Signed for Example Corp: /s/ Jordan Sample, General Counsel, 2019-03-01

Signed for Vandelay Imports: /s/ Taylor Dummy, Owner, 2019-03-01

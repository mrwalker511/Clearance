---
# Made-up example. Not a real agreement or company.
nda_id: N4
counterparty_id: C5
counterparty: Hooli Holdings
our_entity: Example Corp
nda_type: AutoRenew
direction: Mutual
effective_date: 2020-01-01
term_months: 12
renewal_term_months: 12
nonrenewal_notice_days: 60
day_basis: business
survival_basis: Perpetual
trade_secret_carveout: true
affiliate_coverage: Unclear
signed_status: Fully
review_status: Unreviewed
source_url: https://sharepoint.example.com/sites/Legal/NDAs/N4-hooli.pdf
sha256: e12a8b8162c9c0285569fa594f7ee4fe143c67247fcb3c707ed734cb06700b41
signatories:
  - nda_id: N4
    party: Us
    name: Jordan Sample
    title: General Counsel
    signed_date: 2020-01-01
    evidence: {page: 2, quote: "/s/ Jordan Sample, General Counsel, 2020-01-01"}
  - nda_id: N4
    party: Them
    name: Morgan Mockup
    title: Chief Operating Officer
    signed_date: 2020-01-01
    evidence: {page: 2, quote: "/s/ Morgan Mockup, Chief Operating Officer, 2020-01-01"}
confidence:
  counterparty: 0.98
  our_entity: 0.99
  nda_type: 0.95
  direction: 0.97
  effective_date: 0.98
  term_months: 0.96
  renewal_term_months: 0.95
  nonrenewal_notice_days: 0.93
  day_basis: 0.93
  survival_basis: 0.94
  trade_secret_carveout: 0.92
  signed_status: 0.96
evidence:
  counterparty: {page: 1, quote: "Hooli Holdings"}
  our_entity: {page: 1, quote: "Example Corp"}
  nda_type: {page: 2, quote: "renews automatically for successive twelve (12) month periods"}
  direction: {page: 1, quote: "MUTUAL NONDISCLOSURE AGREEMENT"}
  effective_date: {page: 1, quote: "effective as of January 1, 2020"}
  term_months: {page: 2, quote: "initial term of twelve (12) months"}
  renewal_term_months: {page: 2, quote: "successive twelve (12) month periods"}
  nonrenewal_notice_days: {page: 2, quote: "sixty (60) business days before the period ends"}
  day_basis: {page: 2, quote: "sixty (60) business days"}
  survival_basis: {page: 2, quote: "survive indefinitely"}
  trade_secret_carveout: {page: 2, quote: "Trade secrets remain protected for as long as they qualify as trade secrets"}
  signed_status: {page: 2, quote: "/s/ Morgan Mockup, Chief Operating Officer, 2020-01-01"}
---
## Page 1

MUTUAL NONDISCLOSURE AGREEMENT

This Agreement is effective as of January 1, 2020 between Example Corp and Hooli Holdings.

## Page 2

Term. This Agreement has an initial term of twelve (12) months. It then renews automatically
for successive twelve (12) month periods unless either party gives notice of non-renewal at
least sixty (60) business days before the period ends.

Survival. Confidentiality obligations survive indefinitely. Trade secrets remain protected for
as long as they qualify as trade secrets.

Signed for Example Corp: /s/ Jordan Sample, General Counsel, 2020-01-01

Signed for Hooli Holdings: /s/ Morgan Mockup, Chief Operating Officer, 2020-01-01

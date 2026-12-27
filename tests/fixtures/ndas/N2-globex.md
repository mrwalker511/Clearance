---
# Made-up example. Not a real agreement or company.
nda_id: N2
counterparty_id: C3
counterparty: Globex Inc.
aliases: [Globex Systems]
our_entity: Example Corp
nda_type: Fixed
direction: One-way (they disclose)
effective_date: 2022-01-15
term_months: 24
survival_basis: From disclosure
survival_months: 60
affiliate_coverage: "No"
governing_law: Delaware
signed_status: Fully
review_status: Verified
events: [E1]
source_url: https://sharepoint.example.com/sites/Legal/NDAs/N2-globex.pdf
sha256: 6d409427a62f921fb047141b6d30304045d8c64819e72013d2027f891635a5ad
signatories:
  - nda_id: N2
    party: Us
    name: Jordan Sample
    title: General Counsel
    signed_date: 2022-01-15
    evidence: {page: 2, quote: "/s/ Jordan Sample, General Counsel, 2022-01-15"}
  - nda_id: N2
    party: Them
    name: Robin Specimen
    title: Vice President
    signed_date: 2022-01-15
    evidence: {page: 2, quote: "/s/ Robin Specimen, Vice President, 2022-01-15"}
confidence:
  counterparty: 0.99
  our_entity: 0.99
  nda_type: 0.93
  direction: 0.92
  effective_date: 0.98
  term_months: 0.91
  survival_basis: 0.74
  survival_months: 0.74
  affiliate_coverage: 0.92
  governing_law: 0.98
  signed_status: 0.97
evidence:
  counterparty: {page: 1, quote: "Globex Inc."}
  our_entity: {page: 1, quote: "Example Corp"}
  nda_type: {page: 2, quote: "for a period of twenty-four (24) months"}
  direction: {page: 1, quote: "disclosed by Globex Inc. to Example Corp"}
  effective_date: {page: 1, quote: "effective as of January 15, 2022"}
  term_months: {page: 2, quote: "for a period of twenty-four (24) months"}
  survival_basis: {page: 2, quote: "five (5) years from the date of each disclosure"}
  survival_months: {page: 2, quote: "five (5) years from the date of each disclosure"}
  affiliate_coverage: {page: 1, quote: "does not extend to affiliates of either party"}
  governing_law: {page: 2, quote: "laws of the State of Delaware"}
  signed_status: {page: 2, quote: "/s/ Robin Specimen, Vice President, 2022-01-15"}
---
## Page 1

ONE-WAY NONDISCLOSURE AGREEMENT

This Agreement is effective as of January 15, 2022. It covers confidential information
disclosed by Globex Inc. to Example Corp. It does not extend to affiliates of either party.

## Page 2

Term. This Agreement remains in effect for a period of twenty-four (24) months.

Survival. Each item of confidential information stays protected for five (5) years from the
date of each disclosure.

Governing law. This Agreement is governed by the laws of the State of Delaware.

Signed for Example Corp: /s/ Jordan Sample, General Counsel, 2022-01-15

Signed for Globex Inc.: /s/ Robin Specimen, Vice President, 2022-01-15

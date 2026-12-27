"""Settings for extraction. Change the numbers after measuring them on the labelled test set."""

import os

# The local model. llama-server ignores the model name unless it serves several models.
LLM_URL = os.environ.get("CLEARANCE_LLM_URL", "http://127.0.0.1:8080")
LLM_MODEL = os.environ.get("CLEARANCE_LLM_MODEL", "local")
LLM_TIMEOUT_SECONDS = 600
LLM_MAX_TOKENS = 4096

# Bands. High is used right away. Medium and Low go to the review queue.
HIGH = 0.9
MEDIUM = 0.6

# Scores for a value whose quote was found. Without its quote a value is rejected, not scored.
BOTH_AGREE = 0.95  # regex and the model gave the same value
RULE_ALONE = 0.75
LLM_ALONE = 0.7
CONFLICT = 0.3  # two different values were found
# The most a value can score if OCR was unsure of a word in its quote. Also the most nda_type can
# score if a page has no readable words. Keep it below HIGH: the rules engine trusts HIGH and up.
WEAK_WORD_LIMIT = 0.5

# Taken off the score.
IMPLAUSIBLE_PENALTY = 0.4
POOR_OCR_PENALTY = 0.2

# A page whose OCR score is below this counts as scanned badly.
POOR_OCR_QUALITY = 0.9

# What counts as implausible.
EARLIEST_YEAR = 2009
LATEST_YEAR = 2027
LONGEST_TERM_MONTHS = 120

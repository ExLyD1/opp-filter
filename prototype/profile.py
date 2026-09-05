"""
Editable eligibility profile for opp-filter.

The actual profile text -- age, location, citizenship, and everything else
Claude uses to judge eligibility -- lives in profile.local.py, which is
gitignored: it is personal data and has no business in version control.
Copy this file's PLACEHOLDER_PROFILE into profile.local.py as MY_PROFILE and
fill in your own details.

This string is passed to Claude as the ground truth about who you are, for
judging ELIGIBILITY ONLY (age, location/citizenship/residency, education
level, language requirements) -- not whether an opportunity is a good fit,
interesting, or worth doing. Keep it updated as your situation changes.
"""

PLACEHOLDER_PROFILE = """
PERSONAL PROFILE (for eligibility screening only):

- Age: <your age>.
- Gender: <your gender, and note any gender-restricted-opportunity rule you want applied>.
- Citizenship: <your citizenship>.
- Current location / residency: <city, country>.
- Education level: <e.g. "final year of secondary school", "2nd-year CS student">.
- Field of study / interest: <e.g. "Computer Science, IT, software development">.
- Languages: <language: proficiency, ...>.

INTEREST FILTER:
<Describe what you actually want to see -- e.g. "entrepreneurship, startups,
tech, leadership" -- and what to filter out even if eligible, e.g. "generic
volunteering", "camps with no relevant focus". Be as specific as your real
preferences; a vague filter here is a noisy digest later.>

WHAT TO JUDGE:
Two things, independently, for each message:
1. ELIGIBILITY: age, citizenship/residency, education level, language, and any
   other hard requirement stated above.
2. INTEREST MATCH: "high", "medium", or "low" per the INTEREST FILTER above.
   "low" is filtered out entirely even when eligible.
"""

try:
    from prototype.profile_local import MY_PROFILE
except ImportError:
    MY_PROFILE = PLACEHOLDER_PROFILE

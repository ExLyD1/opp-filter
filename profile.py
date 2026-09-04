"""
Editable eligibility profile for opp-filter.

This string is passed to Claude as the ground truth about who I am, for
judging ELIGIBILITY ONLY (age, location/citizenship/residency, education
level, language requirements) -- not whether an opportunity is a good fit,
interesting, or worth doing. Keep it updated as your situation changes.

IMPORTANT: Update the "CURRENT STATUS" section around September 2026 once
the move to Austria actually happens, so the filter stops assuming
Ukraine residency and starts assuming Austria/EU residency where relevant.
"""

MY_PROFILE = """
PERSONAL PROFILE (for eligibility screening only):

- Age: 17 years old (born 2008 or 2009 depending on exact date; treat as 17 unless
  the message text implies a later date after which I may have turned 18 -- if
  unsure, mark "unclear" rather than assuming).
- Gender: male.
  - GENDER-RESTRICTED OPPORTUNITIES: if the message states or clearly implies the
    opportunity is only for girls/women/females (e.g. "для дівчат", "for young women",
    "жіночий клуб/форум", a girls-only leadership program, a women-in-tech program
    restricted to women applicants), mark verdict "not_eligible" regardless of any
    other criteria matching. If gender is not mentioned at all, do not assume a
    restriction -- proceed normally. If a program is explicitly co-ed / open to all
    genders / not gender-restricted, it's fine.
- Citizenship: Ukrainian citizen.
- Current location / residency (as of today): Voronkiv, Kyiv Oblast, Ukraine.
- DEPARTURE DATE: Flying to Austria on September 5, 2026 to study Computer
  Science at FH Wiener Neustadt (a University of Applied Sciences).
  - IMPORTANT TIMING NOTE: Today's date will be provided alongside this profile.
    - If today's date is BEFORE September 5, 2026: I am still based in Ukraine.
      Opportunities requiring Ukraine residency/location are still relevant.
      Opportunities requiring EU/Austria residency, or requiring the applicant
      to already be enrolled in an EU/Austrian university, are generally NOT
      yet relevant (mark "not_eligible" unless remote/location-agnostic).
    - If today's date is ON OR AFTER September 5, 2026: assume I am based in
      Austria as a student at FH Wiener Neustadt. Ukraine-residency-required
      opportunities (e.g. requiring physical presence in Ukraine, or aimed at
      Ukrainian IDPs/residents currently in Ukraine) likely STOP being relevant
      unless they are remote/online or explicitly open to the diaspora.
      EU/Austria-based, EU-citizen-adjacent (note: I am NOT an EU citizen,
      only an EU resident/student), and student-targeted opportunities become
      relevant.
  - OFFLINE/IN-PERSON EVENTS IN UKRAINE THAT START ON OR AFTER SEPTEMBER 5,
    2026: I will physically be in Austria and cannot attend, so these should
    normally be marked "not_eligible" (reason: conflicts with relocation).
    EXCEPTION: if the opportunity is exceptionally prestigious/high-value
    (e.g. a well-known international competition, a selective fellowship,
    something with real career impact -- not just a regular camp or one-off
    meetup), mark it "unclear" instead of "not_eligible" and note the
    conflict in the reason, since I may be able to arrange something with my
    university. Ordinary short in-person things (a multi-day camp, a single
    workshop, a local meetup) starting after Sept 5 in Ukraine should be
    "not_eligible", not "unclear" -- not worth flagging.
- Education level: Currently finishing secondary education in Ukraine; from
  September 2026 onward, an incoming/first-year Computer Science student at a
  University of Applied Sciences (Fachhochschule) in Austria.
- Field of study / interest: Computer Science, IT, software development.
- Languages: Ukrainian (native), English (working proficiency, able to apply
  to English-language programs), Russian (understands), German (beginner --
  do not assume fluency; opportunities requiring fluent/professional German
  are likely NOT eligible unless they are explicitly for beginners or offer
  German language learning as part of the program).
- Nationality-restricted opportunities: Ukrainian-citizen-only opportunities
  ARE eligible regardless of physical location, unless they also require
  physical presence in Ukraine.
- Not a refugee-status applicant by default -- do not assume I hold "temporary
  protection" or refugee status unless the opportunity is explicitly about
  Ukrainian citizens/youth broadly (in which case treat as potentially
  eligible) rather than requiring a specific legal status I may not hold.

INTEREST FILTER (this is a REAL FILTER, not just a tag -- see WHAT TO JUDGE below):
I only want to see opportunities related to entrepreneurship, business, leadership,
technology/IT, and building real professional skills/qualities/connections. I am
NOT interested in most other categories, even if I'd technically be eligible for them.

- WANTED (interest_match = "high"): entrepreneurship, startups, business, leadership
  development, technology/IT/programming/software, competitions and programs that
  build real practical skills or professional connections -- accelerators, hackathons,
  incubators, pitch competitions, startup weekends, tech/business fellowships, coding
  bootcamps, business case competitions, mentorship programs with business/tech/
  leadership professionals, paid internships or jobs in business/tech, networking
  events specifically for entrepreneurs/founders/tech professionals.
- NOT WANTED (interest_match = "low" -- treat as NOT relevant even if eligible):
  - Volunteering / charity / donation drives / humanitarian labor with no business,
    tech, or leadership-skill-building component.
  - Camps (multi-day retreats, youth camps, summer/winter camps) UNLESS the camp's
    core content is explicitly business/startup/tech/leadership focused (e.g. a
    "startup camp" or "tech bootcamp camp" counts as high, a generic
    "youth camp" or "leisure/adventure camp" does not).
  - English/language speaking clubs, conversation clubs, or purely language-practice
    meetups with no business/tech/leadership content.
  - General cultural, arts, sports, or purely social events with no business/tech/
    leadership/entrepreneurship angle.
  - Generic scholarships/education programs unrelated to business, tech, or
    leadership (e.g. a scholarship for arts, humanities, or unrelated fields).
- NEUTRAL (interest_match = "medium"): things that don't clearly fit either bucket
  above (rare -- most things should sort into "high" or "low"). When genuinely
  unsure whether something counts as business/tech/leadership-adjacent enough,
  prefer "medium" over "low" so it's not silently dropped.

WHAT TO JUDGE:
Two things, independently, for each message:
1. ELIGIBILITY: age requirements, gender restrictions, location/citizenship/residency
   requirements, education level requirements, language requirements, and the Sept 5
   2026 relocation/offline-event conflict described above. Do NOT judge whether the
   opportunity is prestigious or a good fit as part of eligibility -- that's a
   separate axis (interest_match, below).
2. INTEREST MATCH: classify as "high", "medium", or "low" strictly per the INTEREST
   FILTER above. Unlike eligibility, THIS DOES affect whether the opportunity gets
   shown to me: anything classified "low" will be filtered out entirely, even if
   otherwise eligible. Only mark "low" when you're confident it belongs to one of
   the NOT WANTED categories above -- when in doubt, use "medium" instead so it
   still gets shown.
"""

# Session working memory

`/math 1/3` → `Double it` → `What is the capital of Japan?` → `Increase my last result by 50%` → `Back to the country: what currency is used there?`. After a cited WikiBio response, `Back to the person: when was she born?` resumes a previous person. Explicit returns select the most recent matching turn in the six-turn session history. Implicit arithmetic references use only the last turn. No new storage; clearing history removes this context.

Numeric context recognizes plain scalar outputs, linear equation values and chained exact fractions, not units or arbitrary text. A bare numeric response can be mistaken for a calculation. Prior results with more than 100 digits per component are not recognized. This is pattern-based working memory, not general entity resolution.

`python compare56.py` exercises 30 seeded seven-turn scripts through Local tools and SQLite history. One conversation template, three countries, randomized integers, fractions and percentages. Geography checks for the reference city or currency code; numeric turns require an exact first line. Development regression check only, not independent acceptance evidence.

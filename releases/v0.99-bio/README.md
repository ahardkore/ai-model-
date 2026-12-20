# Biographical dates in ordinary chat

Try “When was Alan Turing born?” or “What year did Ada Lovelace die?”
`python bio99.py` extracts dates from lead paragraphs in wiki16.db and simple47.db
(build16.py and library47.build). Bundled factual index: 9,610 title keys,
Wikipedia and Simple English Wikipedia contributors, CC BY-SA, https://creativecommons.org/licenses/by-sa/4.0/ .
Use the displayed title on the named wiki; source snapshots may be outdated.
First/last-name matches when one name lacks middle names are marked possible;
uniqueness in this small index does not establish identity. Missing or conflicting
dates fall through to normal chat. English date formats only.

Run `python compare_bio99.py /tmp/nobel` using the checksum-pinned CSV from
https://github.com/rfordatascience/tidytuesday/blob/main/data/2019/2019-05-14/nobel_winners.csv .
One record per individual ID, valid ISO dates only. Two fixed question templates,
fresh Local tools sessions, exact first line, missing answers count as wrong.
Baseline disables this handler. Exact titles (results.json) 577/1460; middle-name
retest (retest.json) 674/1460, 21 disagreements out of 695 biography responses.
Same sample, not blind; dates may differ between sources. Not general trivia accuracy.

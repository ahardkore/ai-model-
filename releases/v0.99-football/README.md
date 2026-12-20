# Historical FIFA results

`games.json` is a modified subset of [The Fjelstul World Cup Database](https://www.github.com/jfjelstul/worldcup),
© 2023 Joshua C. Fjelstul, Ph.D. The original and this derived dataset are licensed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/legalcode).
`python football99.py matches.csv` selects date, stage, team, score, shootout and
location fields from data-csv/matches.csv at 35a8667f518b07469182ae16d35574dd0e7a00fb,
grouped by year. Men's 1930–2022 and women's 1991–2019. Unqualified World Cup
means FIFA. 1950 used a final round, not a knockout final.

`python compare_football99.py archive.tgz` uses
https://codeload.github.com/openfootball/worldcup.json/tar.gz/80111f3af1dc58cadda66ac90f139cd440ad1dd4 .
Men's matches through 2022 only, excluding a canceled fixture. Group by unordered
pair and year, compare ordered list of winners/draws including shootouts, exact
names. 964 games, 948 prompts. Initial 915, same-set alias retest 933. The reference
archive is incomplete. Does not evaluate women’s matches, scores or hosts.

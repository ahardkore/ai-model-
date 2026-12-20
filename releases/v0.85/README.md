# Offline reference data

`build85.py` extracts factual fields from checksum-pinned inputs. Only the builder needs pyreadr, pandas<3 and periodictable 2.1.0. The resulting gzip tables ship with Grove; runtime lookup uses the standard library and existing atlas. Table counts are not accuracy measurements. The first call to each topic decompresses its table and caches it for the process lifetime.

* `nouns`: Princeton WordNet 3.0, Copyright 2006 Princeton University. See [notice and disclaimer](WORDNET-LICENSE). 117,798 noun keys linked to up to two senses, 82,115 noun glosses. Historical English dictionary, not a current encyclopedia. Ambiguous senses may be unrelated to the user's intent.
* `titles`: English title, first line or abbreviated title, author name and Project Gutenberg ID facts extracted from Project Gutenberg catalog metadata via [rOpenSci gutenbergr](https://github.com/ropensci/gutenbergr/tree/82746e4f90729b17a9732a4cefc3a1c53d0af025) (package GPL-2). No book text or R code. 66,151 normalized keys including aliases. Catalog roles, initials and abbreviated titles can be ambiguous.
* `elements`: public-domain element names, atomic numbers and symbols from [periodictable](https://pypi.org/project/periodictable/2.1.0/).
* `areas`: modified [mledoze/countries](https://github.com/mledoze/countries/tree/6c664e0cd98199a5b5073f3349a3e44bf5279fac), ODbL 1.0, [license](../v0.32/LICENSE-countries.md). Country code and area only, keyed to v32. Americas split by subregion, other continent answers reflect atlas regions; these conventions are not universal.
* `population`: latest per-code observations, World Bank SP.POP.TOTL via [datasets/population](https://github.com/datasets/population/tree/e4add90c036201a59e6d31b684386e43568c6600) (package PDDL 1.0). World Bank [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Year included, not a live estimate.

See [v87](../v0.87/README.md) for evaluation, caveats and rebuild steps.

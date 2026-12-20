# Contemporary title catalog

`catalog.json.gz` is an adaptation of **Goodbooks-10k** by Zygmunt Zając, [books.csv](https://github.com/zygmuntz/goodbooks-10k/tree/6dd165b555a7b47b2dd36743a425776e641ff50c), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The adapted catalog remains under that same license. `build86.py` normalizes the original and display titles, adds shorter aliases, and retains only the first listed contributor and Goodreads book ID. 16,819 keys can represent different editions and aliases. Not a complete author list. Multiple matching entries are displayed together rather than silently choosing one. V85 Gutenberg is a fallback, not independent corroboration.

See [v87](../v0.87/README.md) for evaluation, caveats and rebuild steps.

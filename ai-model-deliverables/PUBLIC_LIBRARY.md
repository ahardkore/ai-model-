# Public-domain library for Grove

This covers the work added in this session. Nothing here changes `tiny-modern.patch`.

## What is in the library

Built by `experiments/ai-model-patch/bench/corpus_public.py` from pinned sources (see
`bench/corpus_public_manifest.json` for URLs, SHA-256 hashes and licences). The text itself is
not in Git.

| Subject | Sources |
| --- | --- |
| Literature | Tiny Shakespeare (char-rnn repo), The Complete Works of William Shakespeare |
| Theology | King James Bible (one verse per line, all 66 books), Augustine's *Confessions* |
| History | Gibbon's *Decline and Fall*, vol. 2; Plutarch's *Lives*, vol. 1 |
| Military | Sun Tzu's *Art of War* (Giles) |
| History (firearms) | *Rifles and Riflemen at the Battle of Kings Mountain* (history only) |
| Medical | Cobb's *Anatomy* (1900), *A Treatise on Physiology and Hygiene*, *History of Sanitation*, *Health on the Farm* (rural sanitation) |
| Survival | Nessmuk's *Woodcraft and Camping*, *The Boy Scouts Handbook* (1911) |
| Homesteading (water, food, shelter, tools, livestock) | Cato and Varro on farm management, *Rural Hygiene*, *The Art and Mystery of Curing, Preserving and Potting Meats, Game and Fish*, *Secrets of Meat Curing and Sausage Making*, *Carpentry*, *Rustic Carpentry*, *The History of the Water Supply of the World*, *Water Purification* (ASCE 1911), *ABC of Vegetable Gardening*, *Poultry for Profit*, *Making a Poultry House*, *Fireplaces and Chimneys* (USDA 1889), *USDA Farmhouse Plans* (1738), *Knots, Splices and Rope Work*, *Canning and Drying* (Woman's Institute) |
| Encyclopedia | Encyclopaedia Britannica 11th ed., vol. 9 slice 5 (English history) |

Totals: 30 sources, 20.4M training characters and 2.3M held-out characters, about 22.7M in all.
The earlier model (93 symbols, trained on a corpus that included the 1917 manual) is retired; its
weights are deleted. A fresh run is needed before any model uses this corpus. The held-out split holds out about 10% of each source
in 3,000-character blocks, chosen by hash, so every source is trained on.

**Where it came from.** Tiny Shakespeare and the KJV come from GitHub archives. The Gutenberg
texts come from the GITenberg mirror on GitHub, not from gutenberg.org, which this sandbox cannot
reach. Gutenberg headers and footers are removed.

**Not included, and not planned.** Manuals whose purpose is making firearms, explosives, poisons, drugs, or distilled spirits are excluded, as are military manuals with demolition or bombing instructions (the 1917 Manual of Military Training was removed for this reason). Firearms history is included. Water, shelter, food, sanitation, first aid, tools, livestock, fire and navigation are in scope.

## Grove chat interface (`grove-chat-ui.patch`)

The dashboard's root page is now a chat interface laid out like common chat apps: a sidebar of
chats with a new-chat button, a message column, and a composer where Enter sends. The previous
dashboard moved to `/classic`. Model and style pickers sit in the header, and a "Speak answers"
toggle appears when a speaker is configured.

The **Learn & train** area has four cards: upload a book or text file, paste a text into the search
index, train a new model on pasted text, and continue training a finished model. Training runs show
the last losses and the log line on the page.

The page is one HTML file with no external scripts, so it works offline. The layout follows common
chat conventions. I did not copy any code or assets from another product. The page was checked
against the running server (chat, ordering, indexing, retrieval with citation, and a short training
run), but not in a browser: no browser is installed here.

Excluded text topics remain excluded from the library and from training runs I build. No safety gate
is implemented in the interface.

## Adding your own texts

```sh
python bench/library_learn.py add my-notes.txt --title "My notes on rainwater" --subject homesteading
python bench/library_learn.py list
```

The text is copied into the library under `user/`, listed in `user_manifest.json`, and is searchable
with a citation straight away. Exact duplicates are refused. There is no content screening here;
safety gates are a separate decision still to be made.

**Training on your texts.** Adding a text does not train the model. A model can be resumed on a
grown corpus with `tiny.py` only when every new character already exists in its vocabulary.
Otherwise it must be trained again from scratch.

## Model result (one run, one seed)

Lean recipe, width 128, 3 layers, 40,000 steps, context 64, 404,736 parameters.

- Full held-out loss: **1.688** (over 2.1M held-out characters)
- Periodic validation at the final step, capped at the first 200k characters: 1.773

The model below was trained on the earlier corpus and is retired. A character-level model of this size writes fluent-looking English fragments but does not reliably
recall procedures. The sample for "To build a gravity fed water pump" came out as nonsense. Do not
expect this model to give accurate instructions. The record is in `bench/public/`.

## Accurate answers: passage search

`bench/library_search.py` searches the library with BM25 over paragraphs and returns the matching
passages with their titles and subjects. Results are copied from the books, not generated.

```sh
python bench/library_search.py "stop severe bleeding from a wound"
python bench/library_search.py "keep bees hive swarm" --subject homesteading --k 3
```

A bleeding query returned passages from the 1911 Boy Scouts Handbook (the military manual match was removed),
and bee queries returned Cato's passages. The search takes about 4 seconds on this box. Tests are
in `bench/test_library_search.py` (7 pass).

## Voice

`voice-00` in this session's audition produced `ai-model-deliverables/audio/sun-tzu-sample.mp3`, a
passage from Sun Tzu. This is cloud TTS for listening only. Grove's offline speech path is still
eSpeak NG in `voice_service.py`, which sounds robotic. A human-sounding offline voice needs a
neural TTS engine (for example Piper) plus a voice model downloaded from Hugging Face. That host is
not reachable from this sandbox, so I have not wired it in.

## Not done in this session

- Grove's chat UI, which is still the existing dashboard. The ChatGPT-style interface you asked for,
  and natural-language commands wired to the library search, are a separate piece of work.
- Reading books aloud through the device speaker with `voice-00`. The device path is still eSpeak NG, and
  `voice-00` is not connected to the device (see the offline TTS note above). Reading aloud is built and
  tested with a swappable speaker; the voice sample for `voice-00` is listed below.
- A model that answers with accurate procedures. The search returns the book's own text, which is
  the reliable path.

## Offline book library

`bench/fetch_books.py` fetches whole public-domain books from GITenberg (a GitHub mirror of Project Gutenberg).
It takes only the plain-text file of each book, removes the Gutenberg credit lines, transcriber notes and
licence block, and writes `books/<id>.txt` plus `books/catalog.json` into the public corpus folder. That folder
is gitignored. `python bench/fetch_books.py` adds the books missing from the curated list and skips the rest.
`python bench/fetch_books.py --reclean` runs the cleaner again over the books on disk.

The first run fetched 57 books (about 34 MB of text): classic novels, philosophy and history such as Meditations, Common
Sense, Franklin's autobiography, Plato's Republic, Homer, and Don Quixote. Every book is English, one edition
each. Some texts still carry book-internal notes (for example a transcriber's note in the front matter of
Frankenstein and Meditations, and errata lists at the end of Dracula and The Odyssey). These are printed
parts of the editions and were left in.

### Modern textbooks (OpenStax, CC BY 4.0 only)

The library holds 4 OpenStax textbooks whose collection file and repository LICENSE both say CC BY 4.0: Physics, Statistics, Introduction to Intellectual Property, and Life, Liberty, and the Pursuit of Happiness. `python bench/fetch_books.py --openstax` fetches them from the OpenStax repositories on GitHub through the GitHub API. Each module's CNXML is converted to plain text (headings, paragraphs, list items). Teacher notes and markup are removed.

Set aside, not in the library: Introduction to Business 2e (its collection file says CC BY-NC-SA, its LICENSE says CC BY; conflicting). OpenStax Chemistry 2e, Chemistry: Atoms First 2e, and Organic Chemistry are CC BY-NC-SA. Calculus, College Algebra, Precalculus, University Physics, College Physics, and the other OpenStax math, engineering and statistics titles checked are also CC BY-NC-SA. They are excluded under the CC BY 4.0-only rule.

Each book in the library has a `basis` field. The 47 books that contain passages naming an excluded substance or device are tagged `fiction` or `educational` and are library reading only: they are never used for training. The tags are: educational (12) for non-fiction such as The Art of War, The Wealth of Nations and Common Sense; fiction (34) for novels, plays and stories; plus Life, Liberty and the Pursuit of Happiness (educational, CC BY 4.0).

The library now holds 183 books (4 OpenStax, 179 public-domain). Ten titles from the planned list have no usable GITenberg English text and are not included. The Mysterious Island is removed. Its passages were procedural, and the Seton camp book is not in the list.

Grove reads a book when asked in plain words, in the chat:

- "read Huckleberry Finn to me", "read Dracula", "read Emma aloud": starts reading from the beginning.
- "pause", "resume" (or "continue"), "stop", "bookmark" (or "mark my place"): control the reading.

The place is saved per chat after every passage, so "resume" carries on after a stop, a pause or a restart.
A request with no matching library title is passed to normal chat. Reading runs on a background thread.
Code: `bench/read_aloud.py` (intent parsing, per-chat position, reader thread), `bench/library_reader.py`
(lists the books next to the public sources), and the assistant hook `_read_aloud_reply` in `assistant.py`.
Tests: `bench/test_read_aloud.py` and `bench/test_library_reader.py` (20 tests, all pass).

Voice sample: `voice-00` reads the opening of Huckleberry Finn in `ai-model-deliverables/audio/huckleberry-finn-opening.mp3`.
The device speaker is not yet connected to this voice, so spoken reading on the device uses the existing
speaker until the offline voice is installed. Installing it needs your permission.

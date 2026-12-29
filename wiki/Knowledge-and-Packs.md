# Knowledge and Packs

Grove answers from material it can look up, not only from what a model
memorized. Two kinds of material feed that lookup: the bundled
**reference packs** and **your own documents**.

## Reference packs

A pack is a curated, offline knowledge collection (encyclopedia
extracts, manuals, science, reference tables) with its source and
license recorded in `packs/catalog.json`. Fifty packs are stocked.
Install them from the dashboard's Read & learn area — one at a time, or
**Download all collections**; a failure in one pack does not stop the
others. Installed packs live in the packs database (`packs.db`),
located by the `packs_db` setting (in the data folder on new installs).

Packs are read-only knowledge: they ship with the program, and the
catalog records each pack's source, version, row count and checksum.
Attribution examples: the countries extract in the program folder is
GeoNames data under CC BY 4.0; every pack's own license travels with
its catalog entry.

## Your documents

Add PDFs and text files through the dashboard (or the document
pipeline) and Grove indexes them into the documents index
(`documents.db`, in the data folder). Questions then retrieve relevant
passages and answer with sources shown, whether the generating model is
a tiny native model or a large Ollama model.

Practical notes:

- **PDF costs are capped by a setting** (`GROVE_PDF_PAGE_LIMIT` in App
  settings, see [Settings and Configuration](Settings-and-Configuration.md))
  so a huge scanned book cannot monopolize a small board.
- **Scanned PDFs** may need OCR; the document pipeline offers it where
  supported. Expect slower jobs and messier text from poor scans.
- Background document jobs run as cancellable job folders in the data
  folder; closing the dashboard does not lose their progress state.
- Retrieval is literal lookup, not understanding: if the right passage
  is not in the index, no model can cite it. Add the material first,
  then ask.

## Web access (optional)

Where enabled in settings, Grove can search and fetch from the
internet (a search API key, if used, is an App setting stored in the
private `settings.json`). Web results are treated as untrusted text to
be checked, not instructions to follow — see the repository's
[INTERNET_RESEARCH.md](../docs/INTERNET_RESEARCH.md) for how research
results are validated. With web access off (or the cable out), packs and
documents still answer offline.

## Teaching without retraining

Adding material to the index teaches Grove new facts immediately —
that is retrieval, not training, and it works on every profile,
including the Pi Zero W (its profile allows document lookup even though
it refuses most model kinds). Retraining is only needed to change how a
model itself writes. See
[Models and Training](Models-and-Training.md#training-tiny-native-models).

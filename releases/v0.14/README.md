# Optional film evidence for /fact

Run `python build14.py` to build the ignored local films14.db. Downloads two checksum-pinned archives, reads only the specified data members, and indexes 36,273 title/year rows, 105,574 cast credits and 5,166 director credits. No repository code is installed. Missing index, ambiguous or unmatched facts fall back to the v0.13 NQ ranker. `/related` remains unchanged. A single match in this snapshot need not be unique in the real world. No current release schedules.

Sources: Peter Rust's https://github.com/prust/wikipedia-movie-data (MIT notice alongside; underlying Wikipedia contributors, CC BY-SA, title/year facts only). TMDB 5000 credits via https://github.com/sanu0004/Movie-Recommendation-System (original https://www.kaggle.com/datasets/tmdb/tmdb-movie-metadata). This product uses TMDB data but is not endorsed or certified by TMDB. Check TMDB terms before use or redistribution, particularly commercial use. No credit data bundled. Revisions and digests in build14.py.

With all v0.8 packs installed: `OPENBLAS_NUM_THREADS=1 python compare14.py /tmp/src08/nqdev`. Same reused NQ-Open development slice and exact scoring as v0.13; not blind. NQ-Open Google/Kwiatkowski et al. and Lee et al., CC BY-SA 3.0 as in v0.13. 614/2610 vs 599, 15 fixes, zero losses; 45% requires 1175. The benchmark scores only the proposed value, not source text.

# W. J. Rushton — A Life at Sea

A map of William James Rushton's merchant navy career, 1918–1963, built from his CRS10 register and the Lloyd's Voyage Record Cards for the ships he served on.

Live site: https://pushpingeo.github.io/rushton/ · How it was built: https://pushpingeo.github.io/rushton/method.html

## Where the data lives

| File | What it is | Edit by hand? |
|---|---|---|
| `transcriptions/engagements.csv` | His engagements, copied from the CRS10 register | Yes |
| `transcriptions/cards.csv`, `IMG_*.csv` | Voyage card transcriptions (method in `transcriptions/README.md`) | Yes |
| `data/ports.csv` | Port names, Lloyd's abbreviations, coordinates | Yes |
| `data/vessels.csv` | Ship details and photos | Yes |
| `data/corrections.csv` | Documented fixes to slips in the register | Yes |
| `data/notes.csv` | Short background notes, each with its basis | Yes |
| `data/card_boxes.csv` | Where a line sits on its card photo (image, seq, x, y, w, h as fractions of the image), for the hover highlight in the Data view | Yes |
| `data/context.js` | Timeline in the Context tab, each item with its basis | Yes |
| `data/voyages.js`, `data/checks.js` | Generated: never edit | No |

## Rebuilding

```
pip install searoute
python3 build/build_voyages.py   # CSVs -> data/voyages.js
python3 build/check_voyages.py   # consistency checks -> data/checks.js
```

Then bump the `?v=` date on the data `<script>` tags in `index.html` and `method.html` so browsers fetch the new data.

`rushton_voyage_register.xlsx` is the older 23-voyage register from before the September 2026 rebuild, kept for reference. It is not used by the site.

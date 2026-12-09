# Tax-Forfeited Land Finder

A map and list of Minnesota tax-forfeited properties that updates itself when a county posts a new list.
Starts with Crow Wing County.

## Put it online (about 5 minutes, free)
1. Create a new GitHub repository and upload everything in this folder.
2. Settings > Pages > Build from branch: `main`, folder `/docs`. Your link will be `https://<you>.github.io/<repo>/`.
3. Settings > Actions > General > Workflow permissions: Read and write.
4. Actions tab > "Refresh listings" > Run workflow. This loads the full Crow Wing list.
5. It then re-checks every morning. When new tracts appear it commits the data and opens an Issue, and GitHub emails you.

## How a refresh works
`scraper/scrape.py` reads the county sale page, downloads the current tract list PDF, parses it, looks up each
parcel outline on the county's public GIS layer, and writes `docs/data/properties.json`. Tracts keep the date
they were first seen (that drives the NEW badge), and tracts that vanish stay visible for 30 days as "removed".
If the PDF layout changes and fewer than half the tracts parse, nothing is overwritten and the run fails so you get an email.

Run locally: `pip install requests pdfplumber && python scraper/scrape.py`, then `cd docs && python3 -m http.server`.
Tests: `python3 tests/test_scrape.py`.

## Adding a county
Each county posts differently, so each needs a small entry in `COUNTIES` in `scraper/scrape.py` (sale page, list
link words, public parcel GIS layer, map link) and, if its list is not laid out like Crow Wing's, a parser.
The page itself needs no changes: the county filter fills in from the data.

## Known limits
- Only Crow Wing's over-the-counter list is read. Online auctions (Public Surplus) are not scraped; a new auction
  document on the county page triggers an Issue so you know to look.
- Photos are satellite imagery of the parcel plus Street View links. Counties do not publish property photos.
- Built from the county's list format as of 12/08/2026; not yet run against the live PDF from GitHub.

## Size rule
Tracts under 10 acres are dropped (`MIN_ACRES = 10` at the top of `scraper/scrape.py`; override per county with
`"min_acres"` in its `COUNTIES` entry). The cutoff is "10.00 or more". If the list leaves acreage blank, the county
parcel layer's acreage is used. The run report shows how many were dropped.

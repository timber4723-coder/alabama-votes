# Alabama in Congress: Voting Records

A free, automatically updating website that shows how Alabama's U.S. Senators and
Representatives vote. It covers roll-call votes since 2023, party-line %, missed votes %,
and votes by topic, all pulled from official House and Senate records.

- **Hosting:** GitHub Pages (free)
- **Updates:** a GitHub Action runs every night, downloads new votes, and redeploys the site
- **Member list:** pulled automatically, so it updates itself when new members take office

## Files

| File | What it does |
|---|---|
| `index.html` | Home page: all members with headline stats + methodology |
| `learn.html` | How Congress works: chain of command chart (names update nightly), the two chambers, leadership roles, how a bill becomes law, how voting works, vote types |
| `recent.html` | Votes page with two tabs: **Recent** (latest votes) and **By issue** (search official Library of Congress topics) |
| `member.html` | One member's page with 4 tabs: Overview (stats, contact, committees, who they vote with), Votes, Bills (sponsored), Money (FEC) |
| `assets/app.js`, `assets/style.css` | Site code and styling |
| `scripts/update_data.py` | Downloads votes and computes stats (no installs needed) |
| `.github/workflows/update-and-deploy.yml` | Nightly update + deploy |
| `data/` | Created automatically by the update. Don't edit by hand. Includes `data/feed.xml`, an RSS feed of new votes |

---

## Setup (phone: Termux + GitHub website)

### 1. Get a free Congress.gov API key
Sign up at **https://api.congress.gov/sign-up/**. The key arrives by email.
It's an api.data.gov key, so the same key covers both Congress.gov (bill titles, topics,
sponsored bills) and the FEC (campaign money). The votes themselves don't need a key.

### 2. Create the repo (GitHub website)
1. Go to github.com → **+** → **New repository**
2. Name it `alabama-votes` and set it to **Public** (free Pages requires public)
3. **Don't** add a README, .gitignore or license. Click **Create repository**.

### 3. Add your API key as a secret (GitHub website)
Repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**
- Name: `CONGRESS_API_KEY`
- Secret: paste your key

### 4. Turn on Pages (GitHub website)
Repo → **Settings** → **Pages** → under **Source**, pick **GitHub Actions**.

### 5. Push the code (Termux)
```bash
pkg install git gh unzip
termux-setup-storage            # allow storage access (only needed once)
cd ~
unzip ~/storage/downloads/alabama-votes.zip
cd alabama-votes

gh auth login                   # choose GitHub.com → HTTPS → log in with browser
gh auth setup-git

git config --global user.name  "Your Name"
git config --global user.email "you@example.com"

git init -b main
git add .
git commit -m "Initial site"
git remote add origin https://github.com/YOUR-USERNAME/alabama-votes.git
git push -u origin main
```

### 6. Wait for the first update
The push starts the Action automatically. Watch it in the repo's **Actions** tab.
- The **first run takes about 1–2 hours** because it downloads every vote since 2023.
- After that, nightly runs take a few minutes.
- Your site: **https://YOUR-USERNAME.github.io/alabama-votes/**

To update the data right away: **Actions** → **Update votes and deploy site** → **Run workflow**.

---

## Votes by issue: how the topic data fills in
Topics and official summaries are looked up for up to 1,200 bills per night, so the API's hourly limit is never hit.
After launch, expect the **By issue** tab to fill in over about 2 nights. Bills that haven't been tagged
by the Library of Congress yet are re-checked weekly.

## RSS feed / Discord
`https://YOUR-USERNAME.github.io/alabama-votes/data/feed.xml` lists the 50 newest votes with how
Alabama's members voted. Feed reader apps can follow it, and a Discord bot can check it to post new votes.

## Planned: "Find your rep"
Hold off until the new congressional map takes effect in January 2027, so lookups
use the new district lines.

## Corrections ("Report an error")
Every page has a **Report an error** link at the bottom. It opens a pre-filled GitHub issue form
(`.github/ISSUE_TEMPLATE/report-error.yml`) that asks for the page, what's wrong and an official source.
You'll get a notification on GitHub when someone files one. Note that visitors need a free GitHub account to use it.
- To also offer email reports, put your address in `REPORT_EMAIL` at the top of `assets/app.js`.
- If you move to a custom domain, set `REPO` at the top of `assets/app.js` to `yourname/alabama-votes`.

## Making changes later
The bot commits new data every night, so **always pull first**:
```bash
cd ~/alabama-votes
git pull
# ...edit files...
git add . && git commit -m "Describe change" && git push
```

## Adding a custom domain later
Buy the domain (Cloudflare or Porkbun have flat renewal prices), then repo
**Settings → Pages → Custom domain**, and follow GitHub's DNS instructions.
No code changes needed.

## How the numbers are calculated
- **Party-line %**: only *party-unity votes* (most Republicans voted opposite most Democrats).
  It's the share where the member voted with their own party's majority.
- **Missed %**: "Not Voting" ÷ all roll calls held while the member was in office.
- **Topics**: the bill's official policy area from Congress.gov. "Procedural" = no bill
  (quorum calls, Speaker elections). "Nominations" = Senate confirmation votes.
- "Not yet categorized" means the bill lookup hasn't run yet (for example, if the API key is missing).

## Sources
- House: Office of the Clerk roll-call XML (`clerk.house.gov/evs/`)
- Senate: U.S. Senate roll-call XML (`senate.gov/legislative/LIS/`)
- Bills: Congress.gov API
- Members and photos: [unitedstates/congress-legislators](https://github.com/unitedstates/congress-legislators) (public domain)
